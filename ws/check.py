"""Run one bounded check and save its exit-derived checkpoint."""
import codecs
import collections
import datetime
import errno
import functools
import glob
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

from . import core

MAX_OUTPUT = 64 * 1024  # bytes shown while the command runs, in a terminal or with --full
SHOWN = 2 * 1024  # the same when a program reads the output, as an assistant does; what follows goes to the log
END = 4 * 1024  # bytes shown when a longer output is over: all that is left if it fits, else failures and last lines
PASS_END = 512  # the last lines of a check that passed: its summary
LAST_LINES, FAILURES, CLIP = 40, 10, 300  # last lines, first and last failure lines kept for the end, and characters of each
_BREAK_RE = re.compile(rb'[\r\n]')
_CHUNK = 8192
CHECK_LINE = '- Check passed (exit 0): '
FAIL_LINE = '- Check failed (exit '
MAX_CHECK_LINES = 10
MAX_OPEN_FAILURES = 40
SAVE_SECONDS = 60  # how long a finished check goes on trying to save while others save too
KEEP_CHECK_LOGS = 5


class CommandNotStarted(Exception):
    """Popen failed before a child process existed."""


LOG_CAP = 64 * 1024 * 1024  # log bytes; later output is drained and counted but not written
PIECE = 1 << 20  # read size; pieces of one line are joined before redaction
LINE_CAP = 8 << 20  # longest line redacted as one unit; a longer one is dropped whole
LINE_DROPPED = '[ws: line over 8 MiB dropped]'
BLOCK_CAP = 1 << 20  # longest open private-key block or <private> span held back for redaction


def _open_log(root, task_id, kind='check'):
    """Create a fresh Tasks/logs/<ID>.check-<UTC stamp>.txt (or .try-) next to split-log's file (O_EXCL: never reuses a name)."""
    logs = core.inside(core.vault(root) / 'Tasks' / 'logs', [root])
    logs.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    n = 0
    while True:
        path = logs / (f'{task_id}.{kind}-{stamp}.txt' if not n else f'{task_id}.{kind}-{stamp}-{n:03d}.txt')
        try:
            return path, open(path, 'x', encoding='utf-8', newline='\n')
        except FileExistsError:
            n += 1


def _prune(path, task_id, kind='check'):
    """Keep the file just written plus the newest others of its kind, KEEP_CHECK_LOGS in all; names sort by time."""
    others = sorted((n for n in glob.glob(glob.escape(str(path.parent / f'{task_id}.{kind}-')) + '*.txt') if n != str(path)),
                    key=lambda n: n[:-4])
    for old in others[:max(0, len(others) - (KEEP_CHECK_LOGS - 1))]:
        try: os.remove(old)
        except OSError: pass


_MARKS = (core.PRIVATE_TAG_RE, core.PASTED_TAG_RE)  # text waits while either sees an open <private>: the first also takes one that goes on in the next line
_SEAM_TAIL = 512  # longer than any closing </private ...> tag or private-key END ending


WIDE_DROPPED = '[ws check: UTF-16 output left out, because ws cannot look for secrets in it; write it to a file and run `ws digest <file>`]'


def _is_open(text):
    """'key' while text holds a private-key BEGIN without its END, 'private' for an unclosed <private> span, else ''."""
    pos = 0
    while (begin := core.PRIVATE_KEY_BEGIN_RE.search(text, pos)):
        end = text.find(f"-----END {' '.join(begin[1].split())}-----", begin.end())
        if end < 0: return 'key'
        pos = end
    for marks in _MARKS:
        depth = 0
        for tag in marks.finditer(text):
            depth = depth + 1 if not tag[1] else max(0, depth - 1)
        if depth: return 'private'
    return ''


def _stays_open(state, tail, line):
    """True when `line`, added to a block found open (`tail` ends the text before it), cannot close it: no rescan needed."""
    if not tail.endswith(('\n', '\r')): return False
    if state == 'key':  # an END marker (or a new BEGIN) would have to end in this line
        seam = tail[-9:] + line
        return 'KEY-----' not in seam and 'BLOCK-----' not in seam
    if state != 'private': return False
    return '>' not in line or not any(tag[1] and tag.end() > len(tail) for marks in _MARKS for tag in marks.finditer(tail + line))


class _Seams:
    """What one redaction function sees across lone CRs and line ends."""

    def __init__(self, redact):
        self.redact = redact
        self.carry = ''  # Redacted context across lone CRs, with those CRs removed.
        self.line_tail = ''  # Redacted context across LF/CRLF, with whitespace preserved.
        self.continuing = False
        self.quoted_field = False
        self.env_quote = ''
        self.since = CARRY_CAP + 1  # characters of the carry after the last frame with a sign of a secret; above CARRY_CAP: none is left in it

    def _sign(self, body):
        """Whether a sign of a secret ends in `body`, the text that comes after the carry."""
        return _SIGN_RE.search(self.carry[-_SIGN_REACH:] + body) is not None

    def frames(self, safe):
        """Keep whole-text redaction, then check the CR seams on the remaining text: (shown, ending) for each frame."""
        shown = self.redact(safe)
        # An unfinished .env quote might close in the next progress frame. The
        # first frame is about to be written, so hide it before reading further.
        body = safe.rstrip('\r\n')
        ending = safe[len(body):]
        quote = self.env_quote
        self.env_quote = ''
        if ending == '\r':
            prefix = self.line_tail or (self.carry + '\r' if self.carry else '')
            near = self.line_tail or self.since <= CARRY_CAP or self._sign(body)
            opened = near and _OPEN_ENV_RE.search(prefix + body)
            if quote and quote not in body:
                self.env_quote = quote
            elif opened:
                self.env_quote = opened[1] or opened[2]
        flat = _LONE_CR_RE.sub('', shown)
        if quote or self.env_quote or (flat != shown and self.redact(flat) != flat):
            shown = '[REDACTED]' + ending
        return [self._redact_segment(frame) for frame in _CR_FRAME_RE.split(shown) if frame]

    def _redact_segment(self, shown):
        body = shown.rstrip('\r\n')
        ending = shown[len(body):]
        fresh = ending == '\r' and self._sign(body)  # not for ordinary lines: they are always searched, and nothing is carried on
        near = self.since <= CARRY_CAP  # the carry ends before this frame, so its length does not count yet
        self.since = 0 if fresh else self.since + len(body)
        window, cr_joined, found = '', '', False
        # Without a sign in the carry or in this frame nothing below can match: a progress bar is not searched again at each CR.
        if fresh or near or self.line_tail or ending != '\r':
            # Preserve enough context before a long whitespace run to recognize a
            # credential label and its opening quote.
            start = max(0, len(self.carry.rstrip()) - SEAM_WINDOW)
            window = self.carry[start:]
            if _LONG_START_RE.search(self.carry[:start]) or _URL_USER_RE.search(self.carry):
                window = self.carry
            tail = body if _LONG_START_RE.search(window) else body[:SEAM_AFTER]
            cr_joined = window + tail
            found = bool(window and self.redact(cr_joined) != cr_joined)
        # An opening quote followed by padding is still waiting for its value.
        found |= self.quoted_field and _SECRET_CHAR_RE.match(body.lstrip()) is not None
        # Track the rendered end, so a run remains hidden through multiple CR rewrites.
        found |= self.continuing and _SECRET_CHAR_RE.match(body) is not None
        # Whole-text redaction also recognizes headers whose whitespace crosses
        # LF or CRLF. Keep that separator in the detection context.
        if self.line_tail:
            neighbors = self.line_tail + window + body
            found |= self.redact(neighbors) != neighbors
        result = '[REDACTED]' if found else body
        self.continuing = ending == '\r' and result.endswith('[REDACTED]')
        self.quoted_field = ending == '\r' and (
            (self.quoted_field and not body.strip())
            or bool(_OPEN_FIELD_QUOTE_RE.search(body.rstrip()) or _OPEN_FIELD_QUOTE_RE.search(cr_joined.rstrip()))
        )
        if ending.endswith('\n') and not found:
            context = (self.line_tail + window + body).rstrip()
            prefix = _LINE_FIELD_RE.search(context[-SEAM_WINDOW:])
            self.line_tail = prefix[0] + '\n' if prefix else ''
        elif ending != '\r' or found:
            self.line_tail = ''
        self.carry = (self.carry + body)[-CARRY_CAP:] if ending == '\r' else ''
        if not self.carry: self.since = CARRY_CAP + 1
        return result, ending


class _Redactor:
    """Redact streamed text with core.redact + leave_out_private. Those work on a whole text, and every pattern except
    two is confined to one line, so complete lines are redacted one by one. The two multi-line ones (private-key
    blocks, <private> spans) are held back until closed, up to BLOCK_CAP; past that the rest of the output is
    dropped and replaced by one marker (fail closed). A <private> that is still open when the output ends hides nothing: a
    system log of Apple is full of them."""

    def __init__(self):
        self.held, self.size = [], 0  # lines of a block still open, joined only when it may have closed
        self.tail, self.state = '', ''
        self.dropping = False
        self.wide = False
        # Two views of the same output; a frame is hidden when either hides it. The first reads context redacted without
        # core's added spans, so a label glued after a token still counts for the value on the next line or CR segment.
        views = functools.lru_cache(maxsize=4)(lambda text: core.redact_views(text))  # both mostly ask for the same text
        self.earlier = _Seams(lambda text: views(text)[0])
        self.full = _Seams(lambda text: views(text)[1])

    def feed(self, line):
        if self.dropping: return ''
        if self.wide and '\x00' in line: return ''
        if '\x00' in line and core.WIDE_TEXT_RE.search(line):  # nothing to hide is found in it
            self.wide = True
            return self.finish() + WIDE_DROPPED + '\n'
        self.held.append(line)
        self.size += len(line)
        if not _stays_open(self.state, self.tail, line): self.state = _is_open(''.join(self.held))
        if not self.state: return self._redact(self._take())
        self.tail = (self.tail + line[-_SEAM_TAIL:])[-_SEAM_TAIL:]
        if self.size <= BLOCK_CAP: return ''
        self.held, self.dropping = [], True
        return '[REDACTED: unclosed secret block; rest of output dropped]\n'

    def finish(self):
        if self.dropping or not self.held: return ''
        return self._redact(self._take())

    def _take(self):
        text = ''.join(self.held)
        self.held, self.size, self.tail = [], 0, ''
        return text

    def _redact(self, text):
        safe = core.leave_out_private(text, mark=' ')[0]
        earlier, full = self.earlier.frames(safe), self.full.frames(safe)
        if [ending for _, ending in earlier] != [ending for _, ending in full]:  # one view hid a line break: hide it all
            return '[REDACTED]' + (earlier[-1][1] if earlier else '')  # no line end the earlier view did not print
        return ''.join(('[REDACTED]' if '[REDACTED]' == old else new) + ending for (old, ending), (new, _) in zip(earlier, full))


_LONE_CR_RE = re.compile(r'\r(?!\n)')
# A secret split by a CR starts at most this far before it, except the patterns whose start can be far back (a JWT up to
# ~4.1 KiB of header, a quoted .env value of any length): _LONG_START_RE spots those, and then the whole carry is searched.
# Every other pattern is a prefix plus a minimum length (webhook URLs, the longest, are 571 characters at most).
SEAM_WINDOW = 640
SEAM_AFTER = 128  # characters after the seam that complete a match: the longest minimum length is under 64
_LONG_START_RE = re.compile(r'eyJ|=\s*(?:["\']|\Z)')
_URL_USER_RE = re.compile(r'://\S*\Z')  # a URL still open at the seam: its user part can be any length
_CR_FRAME_RE = re.compile(r'(?<=\r)(?!\n)')
_OPEN_FIELD_QUOTE_RE = re.compile(
    r'''\b(?:api[_-]?key|token|secret|password)(?:\\*["'])?\s*[:=]\s*\\*["']$''', re.I,
)
_OPEN_ENV_RE = re.compile(
    r'''(?<![A-Za-z0-9_])[A-Z][A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD)\s*=\s*(?:(["])[^"\n]*|(['])[^'\n]*)$''',
)
# Only a credential field or scheme that is still waiting for a value can
# bridge a hard newline. Avoid rescanning unrelated prior output.
_LINE_FIELD_RE = re.compile(
    r'''\bBearer$|(?:\b(?:authorization|api[_-]?key|token|secret|password)|(?-i:(?<![A-Z0-9_])[A-Z][A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD)))'''
    r'''(?:\\*["'])?(?:\s*[:=]\s*(?:\\*["'])?(?:\s*(?:basic|bearer|digest|token))?)?$''', re.I,
)
_SECRET_CHAR_RE = re.compile(r'[A-Za-z0-9_\-.~+/=]')
CARRY_CAP = 8192  # longest stretch of earlier CR-ended segments searched for a secret that continues after the CR
# Every text that core.redact_views, _OPEN_ENV_RE or _OPEN_FIELD_QUOTE_RE can match holds one of these signs. `\Z`: the rest may come with the next
# frame. A new pattern in core needs its sign here (tests/test_check_progress_bar.py makes texts from the patterns and looks for it).
_SIGN_RE = re.compile(
    r"""-----BEGIN |Bearer\s|eyJ|(?:github_pat_|sk-|sk\.ant\.|glpat-|AIza|gh[pousr]_|npm_|hf_|[prs]k_(?:live|test)_|pypi-AgE)[\w.-]{20}"""
    r"""|xox[abcdeprs]-[\w-]{10}|A[KS]IA[0-9A-Z]{16}|https://(?i:hooks\.|discord)|://[^\s/@:]*(?:\Z|:[^\s/@]*(?:\Z|@))"""
    r"""|(?i:api[_-]?key|token|secret|password)[\\"'\s]*(?:\Z|[:=]\s*(?:[\\"']|[\w/+.-]{0,11}\Z|[\w/+.-]{12}|(?=[\w/+.-]*\d)(?=[\w/+.-]*[A-Za-z])[\w/+.-]{6}))"""
    r"""|(?i:authorization)[\\"'\s]*(?:[:=]|\Z)|(?:KEY|TOKEN|SECRET|PASSWORD)\s*(?:=|\Z)""")
_SIGN_REACH = 32  # longer than any sign of fixed length; one that goes on without a limit was already seen through its `\Z`
_SEGMENT_RE = re.compile(rb'[^\r\n]*(?:\r\n|\n|\r)')  # a line, ended by LF, CRLF or a lone CR (a progress bar rewriting itself)


class _Display:
    """Only the output reader went away; do not cancel the test or its save."""

    def __init__(self):
        self.closed = False

    def call(self, operation, *args):
        if self.closed: return
        try:
            operation(*args)
        except OSError as exc:
            if not self.reader_gone(exc): raise
            self.closed = True
            # Discard buffered bytes as well, or Python may retry their flush
            # during shutdown and replace the check's real exit status.
            try: sys.stdout.close()
            except OSError as again:
                if not self.reader_gone(again): raise

    @staticmethod
    def reader_gone(exc):
        return isinstance(exc, BrokenPipeError) or core.WINDOWS and exc.errno == errno.EINVAL  # Windows calls a closed pipe an invalid argument


# A line that names a failure in the output of common test programs and compilers, and one that only may: programs also log
# "ERROR" while their tests pass. A line with a good result is neither, whatever its test is called.
_FAILURE_RE = re.compile(
    r"^\s*(?:-+ )?FAIL\b|\bFAILED\b|^\s*not ok\b|^\s*[✗✘✕✖×●]\s|^E {3}|^(?:ERROR|FAIL): |\bpanicked at\b|^panic: "
    r"|\b[Ee]rror(?:\[\w+\]| [A-Z]+\d+)?: |^Test Case .* failed\b|^npm (?:ERR!|error)|\b[Aa]ssertion failed\b|\bSegmentation fault\b")
_MAYBE_RE = re.compile(r"\b(?:ERROR|FATAL|CRITICAL|fatal|Traceback)\b|\b\w*(?:Error|Exception)\b(?::|\s*$)|\b[Ff]ailed\b|^\s*\d+\) \S|_test\.go:\d+: ")
_GOOD_RE = re.compile(r"\b(?:PASSED|PASS|passed|ok|OK)(?:\s*(?:\[ *\d+%\]|\([\d.]+ ?m?s\)))?\s*$|^\s*(?:-+ )?(?:PASS:?|ok|✓|✔)\s"
                      r"|^(?!.*\b[1-9]\d* (?:failed|failures?|errors?)\b).*\b(?:0|no) (?:failed|failures|errors)\b")


_HINTS = ('fail', 'err', 'fatal', 'panic', 'critical', 'exception', 'traceback', 'not ok', 'segm', '_test.go:', '✗', '✘', '✕', '✖', '×', '●', 'E   ', ') ')


def _named(line):
    """(position, True when it surely names a failure) of a line that may name one, else None."""
    low = line.lower()
    if not any(hint in low or hint in line for hint in _HINTS): return None  # most lines: spares three searches
    sure = _FAILURE_RE.search(line)
    found = sure or _MAYBE_RE.search(line)
    return None if not found or _GOOD_RE.search(line) else (found.start(), bool(sure))


class _Log:
    """The full redacted output in Tasks/logs. A log that cannot be written never stops the check."""

    def __init__(self, root, task_id, kind='check'):
        self.root, self.task_id, self.kind = Path(root).resolve(), task_id, kind
        self.path, self.file = _open_log(root, task_id, kind)
        self.lines, self.bytes, self.capped, self.fault = 0, 0, False, ''
        self.name = self.path.relative_to(self.root).as_posix() if self.root in self.path.parents else self.path.as_posix()
        self.shown = self.name if Path.cwd() == self.root else self.path.as_posix()  # a path that opens from the folder of the check

    def _try(self, operation, *args):
        try: operation(*args)
        except OSError as exc: self.capped, self.fault = True, self.fault or exc.strerror or type(exc).__name__

    def add(self, line):
        self.lines += 1
        if self.capped: return
        data = line + '\n'
        size = len(data.encode('utf-8'))
        if self.bytes + size > LOG_CAP:
            self.capped = True
            data = f'[ws check log truncated at {LOG_CAP // (1 << 20)} MiB]\n'
        self.bytes += size
        self._try(self.file.write, data)

    def flush(self):
        if not self.fault: self._try(self.file.flush)

    def close(self):
        self._try(self.file.close)
        _prune(self.path, self.task_id, self.kind)

    def reference(self):
        return f'full output: {self.shown} ({self.lines} lines' + (f'; not complete: {self.fault})' if self.fault else ')')


def _clip(line, at=0):
    """At most CLIP characters of a line, with the character `at` among them."""
    start = max(0, at - CLIP // 2) if len(line) > CLIP else 0
    return ('…' if start else '') + line[start:start + CLIP] + ('…' if len(line) > start + CLIP else '')


def _fitting(lines, room):
    """The first lines that fit into `room` bytes, and always one."""
    kept = []
    for line in lines:
        room -= len(line.encode('utf-8')) + 1
        if room < 0 and kept: break
        kept.append(line)
    return kept


class _Named:
    """The first and the last lines of one kind, each text once, with up to three indented lines that follow: the reason."""

    def __init__(self):
        self.first, self.last, self.seen, self.count = [], collections.deque(maxlen=FAILURES), set(), 0

    def add(self, number, line):
        """The kept entry (number, lines), or None for a text that is there already."""
        if line in self.seen: return None
        if len(self.seen) < 1000: self.seen.add(line)
        self.count += 1
        (self.first if len(self.first) < FAILURES else self.last).append((number, [line]))
        return (self.last or self.first)[-1]

    def ranked(self):
        """From both sides, so that a small space holds the first failure and the last one."""
        both = [*self.first, *self.last]
        return [both[n // 2] if n % 2 == 0 else both[-1 - n // 2] for n in range(len(both))]


class _Rest:
    """Output that is not shown while the command runs: all of it goes to the log, and what matters is kept for the end."""

    def __init__(self, root, task_id, shown):
        self.log, self.fault = None, ''
        try: self.log = _Log(root, task_id)
        except (OSError, core.WsError) as exc: self.fault = core.redact(getattr(exc, 'strerror', None) or str(exc))
        self.count, self.first, self.cr = 0, None, False
        self.whole, self.size = [], 0  # the rest as it came, while it is short enough to show all of it
        self.last, self.sure, self.maybe = collections.deque(maxlen=LAST_LINES), _Named(), _Named()
        self.entry = None  # the failure line that the next indented lines belong to
        for text in shown: self._lines(text)
        self.first = self.count + 1

    def _lines(self, text):
        if self.cr and text.startswith('\n'): text = text[1:]  # a CRLF that was read in two parts
        self.cr = text.endswith('\r')
        for line in text.splitlines():
            self.count += 1
            if self.log: self.log.add(line)
            if self.first is None: continue  # it is on the screen already
            line = line.replace('\x00', '')
            self.last.append(_clip(line))
            found = _named(line[:4096])
            belongs = self.entry and len(self.entry[1]) < 4 and line[:1].isspace() and line.strip()
            if found and (found[1] or not belongs): self.entry = (self.sure if found[1] else self.maybe).add(self.count, _clip(line, found[0]).strip())
            elif belongs: self.entry[1].append(_clip(line))
            else: self.entry = None

    def add(self, text):
        if self.whole is not None:
            self.whole.append(text); self.size += len(text.encode('utf-8'))
            if self.size > END: self.whole = None
        self._lines(text)

    def notice(self):
        return '[ws check: long output; the rest ' + (f'goes to {self.log.shown}]\n' if self.log else f'cannot be saved: {self.fault}]\n')

    def end(self, failed):
        """The text for the end: the whole rest if it is short, else the lines that name a failure and the last lines."""
        reference = (self.log.reference() if self.log else f'full output: not saved ({self.count} lines)') + '\n'
        if self.whole is not None:
            text = ''.join(self.whole)
            return text + ('' if text.endswith('\n') else '\n') + reference
        room = END if failed else PASS_END
        ranked = [*self.sure.ranked(), *self.maybe.ranked()] if failed else []
        last = _fitting(reversed(self.last), room // 2 if ranked else room)[::-1]
        begin = self.count - len(last) + 1  # the number of the first of the last lines
        parts = [f'[ws check: {begin - self.first} lines not shown]', *last]
        hidden = [(number, '\n'.join(lines)) for number, lines in ranked if number < begin]
        if named := _fitting((f'{number}: {text}' for number, text in hidden[:2 * FAILURES]), room // 2):
            more = '; more there' if len(named) < len(hidden) or len(ranked) < self.sure.count + self.maybe.count else ''
            parts[1:1] = [f'[lines that may name a failure, with their number in the log{more}]', *sorted(named, key=lambda text: int(text.split(':', 1)[0])), '[last lines]']
        return '\n'.join(parts) + '\n' + reference


def _stream(root, task_id, command, live):
    """Show child output, redacted segment by segment, while the command runs, up to `live` bytes. A longer output goes on in a
    log, and its end shows what is left of it. Returns the exit code and the log ('' when the output was short).
    A segment ends at a line break or a lone CR; a partial line shows when it ends or the command exits. A line over
    LINE_CAP is dropped whole (never part of a line redacted); memory stays bounded."""
    try:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env={**os.environ, **core.CALLER_GIT})
    except OSError as exc:
        raise CommandNotStarted(exc) from exc
    output = getattr(sys.stdout, 'buffer', None)
    display = _Display()
    decoder = codecs.getincrementaldecoder('utf-8')(errors='replace')
    redactor = _Redactor()
    shown, total, rest = [], 0, None

    def show(text):
        if output is None: display.call(sys.stdout.write, text)
        else: display.call(output.write, text.encode('utf-8'))

    def write(text):
        nonlocal total, rest
        if not text: return
        if rest is None:
            total += len(text.encode('utf-8'))
            if total <= live:
                shown.append(text); show(text); return
            rest = _Rest(root, task_id, shown)
            show(('\n' if shown and not shown[-1].endswith('\n') else '') + rest.notice())
        rest.add(text)

    def flush():
        display.call((output or sys.stdout).flush)
        if rest is not None and rest.log: rest.log.flush()  # so that the output so far is there when somebody stops this program

    def finish(failed):
        if rest is None: return ''
        if rest.log: rest.log.close()
        show(rest.end(failed))
        display.call((output or sys.stdout).flush)
        return rest.log.name if rest.log else ''

    fd = process.stdout.fileno()
    pending, over = bytearray(), False  # pending: the unfinished last line; it never grows past LINE_CAP
    try:
        while (chunk := os.read(fd, PIECE)):
            if display.closed and rest is None: continue  # nobody reads it and no log was begun: drain without redacting
            if over:  # past the line cap: discard until the line ends
                found = _BREAK_RE.search(chunk)
                if not found: continue
                chunk, over = chunk[found.end():], False
            has_break = _BREAK_RE.search(chunk)
            if not has_break and len(pending) + len(chunk) > LINE_CAP:  # over the cap: stop holding bytes, drop to the next break
                pending.clear(); over = True
                write(redactor.feed(LINE_DROPPED + '\n'))
                flush()
                continue
            pending += chunk
            if has_break:
                end = max(pending.rfind(b'\n'), pending.rfind(b'\r')) + 1
                done = bytes(pending[:end]); del pending[:end]
                for match in _SEGMENT_RE.finditer(done):
                    if display.closed and rest is None: break
                    segment = match[0]
                    write(redactor.feed(LINE_DROPPED + '\n' if len(segment) > LINE_CAP else decoder.decode(segment)))
            flush()
        if rest is not None or not display.closed:
            if pending: write(redactor.feed(decoder.decode(bytes(pending), final=True)))
            write(redactor.finish())
        flush()
    except KeyboardInterrupt:
        finish(True)
        raise
    finally:
        process.stdout.close()
    code = process.wait()
    return code, finish(code != 0)


def _stream_tail(root, task_id, command, tail, kind='check', heard=None):
    """Run the command; redact its output line by line into a log file (no raw output reaches disk) and print only
    the last `tail` lines and the path. Memory stays bounded however long the output is. `heard` gets each redacted line too,
    also when the log is full or cannot be written."""
    try:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env={**os.environ, **core.CALLER_GIT})
    except OSError as exc:
        raise CommandNotStarted(exc) from exc
    log = _Log(root, task_id, kind)
    decoder = codecs.getincrementaldecoder('utf-8')(errors='replace')
    redactor = _Redactor()
    shown = collections.deque(maxlen=tail) if tail else None

    def emit(text):
        for line in text.splitlines():
            if shown is not None: shown.append(line.replace('\x00', ''))
            if heard: heard(line.replace('\x00', ''))
            log.add(line)

    try:
        parts, size, over = [], 0, False
        while (piece := process.stdout.readline(PIECE)):
            ended = piece.endswith(b'\n')
            if over:  # past the cap: consume and discard until the line ends
                if ended: over = False
                continue
            parts.append(decoder.decode(piece))
            size += len(piece)
            if size > LINE_CAP:  # never redact part of a line: drop the whole line
                parts, size, over = [], 0, not ended
                emit(redactor.feed(LINE_DROPPED + '\n'))
            elif ended:
                emit(redactor.feed(''.join(parts)))
                parts, size = [], 0
        if parts: emit(redactor.feed(''.join(parts) + decoder.decode(b'', final=True)))
        emit(redactor.finish())
    finally:
        process.stdout.close()
        log.close()
    code = process.wait()
    display = _Display()
    if shown: display.call(sys.stdout.write, ''.join(f'{line}\n' for line in shown))
    display.call(sys.stdout.write, log.reference() + '\n')
    display.call(sys.stdout.flush)
    return code, log.name


def kept_command(text):
    """A command as Evidence keeps it: a long one cut, with a mark that tells it from others with the same beginning, and with its `#private`, which hides the line."""
    if len(text) <= core.CHECK_COMMAND_CHARS: return text
    cut = lambda end='': f'{text[:core.CHECK_COMMAND_CHARS - core.LONG_MARK - len(end)]}…#{core.digest_text(text)[:core.LONG_MARK - 2]}{end}'
    marked = core._PRIVATE_MARK_RE.search
    return cut(' #private') if marked(text) and not marked(cut()) else cut()


def _with_line(evidence, line, since=None, repo=None):
    """Evidence plus this line, without the oldest of `ws check`'s own lines beyond MAX_CHECK_LINES. The newest pass always
    stays: after many failures in a row it is still what the files are compared with. So does the last run of a command that has
    not passed since. Every other line stays as written. A pass goes before a failure that is not in `since`, the lines from
    when it started: it tested the files as they were then, so it does not answer for that failure. `repo` as in `core.failed_earlier`."""
    lines = core._pieces(evidence.replace('\r\n', '\n'), close=False); last = len(lines) - core._left_open(evidence)  # below a private part without its end it would be hidden too
    at = next((n for n, i in enumerate(lines) if i.startswith(FAIL_LINE) and i not in since), last) if since is not None and line.startswith(CHECK_LINE) else last
    lines.insert(at, line)
    ours = [n for n, i in enumerate(lines) if i.startswith((CHECK_LINE, FAIL_LINE))]
    passed = [n for n in ours if lines[n].startswith(CHECK_LINE)][-1:]
    keep = core.open_failures(lines, repo)
    settled = [n for n in ours if n not in passed and n not in keep and n != ours[-1]]
    drop = {*settled[:max(0, len(ours) - MAX_CHECK_LINES)], *sorted(keep)[:max(0, len(keep) - MAX_OPEN_FAILURES)]}
    return '\n'.join(i for n, i in enumerate(lines) if n not in drop).strip('\n')


def _changed_note(first, last):
    """What to do about files that changed while a passing command ran; .gitignore helps only for files that Git does not track."""
    names = sorted(n for n in first.keys() | last.keys() if first.get(n, (0, b''))[1] != last.get(n, (0, b''))[1])
    kept = [n for n in names if (last.get(n) or first[n])[0]]
    shown = ', '.join(f'`{core.printable(core.redact(os.fsdecode(n)))}`' for n in names[:3]) + (f' and {len(names) - 3} more' if len(names) > 3 else '')
    if not kept: advice = 'If the test writes them, add them to .gitignore and run the check again.'
    elif len(kept) == len(names): advice = 'Git tracks what changed, so .gitignore does not help here: run the check again, and if it changes every time, let the test write somewhere else.'
    else: advice = 'If the test writes them, add the new ones to .gitignore and let it write the ones that Git tracks somewhere else. Then run the check again.'
    return f'ws check: files changed while this command ran: {shown}. So ws cannot say later whether the result still counts. {advice}'


def _saved_step(record):
    """The step that a check without `--next` saves again; '' when there is none or all of it is private: then only the result is saved."""
    step = core.saved_next_action(record['sections']['Next action'], record['meta'])
    return step if core.strip_private(step).strip() else ''


def run(root, task_id, command, next_action=None, expected_sha=None, worker=None, token=None, notes=None, tail=None, full=False):
    """Run the command, then save its result: with the next action as a checkpoint; without one only the result, and no step is invented."""
    given = next_action is not None
    if given:  # before a task is made or anything runs
        if not next_action.strip(): raise core.WsError('`--next` is empty. Give the exact next action, or leave `--next` out.')
        core.refuse_placeholder_next(core.plain_text(next_action))
    if not task_id and not core._saving_claim(root):  # the first save on a new branch makes its task, as `ws remember` does
        core._adopt_branch_task(root, lambda record: core.refuse_private_notes(next_action or '', notes, record))
    task_id = core.claimed_task_id(
        root, task_id, 'pass the ID: `ws check --task <id> --next "<exact next action>" -- <command>`')
    snapshot = core.task_read(root, task_id, ['Next action', 'Evidence'], apart=True)
    if snapshot.get('conflicted'):
        raise core.WsError(core.conflict_hint(root, task_id))
    if not given:  # only to refuse early; what is saved is read again after the run
        next_action = _saved_step(snapshot)
        core.refuse_placeholder_next(core.plain_text(next_action))
    core.refuse_private_notes(next_action, notes, core.read_exact(core.existing_task_path(root, task_id)))
    step_before_run = next_action if not given else None

    log_ref = None
    repo = core._task_repo(root, task_id)
    saved = snapshot['meta'].get('repo')
    core.require_task_checkout(root, task_id, repo or (core.repo_path(root, saved).resolve() if saved else None))
    before, why, seen, folder = None, [], ({}, {}), ''
    if repo is not None:  # the tested files: fingerprint them before the command can change anything
        try: top = os.path.realpath(core._git_out(repo, 'rev-parse', '--show-toplevel'))
        except (OSError, subprocess.SubprocessError): top = os.path.realpath(repo)
        try: same = os.path.realpath(core._git_out(Path.cwd(), 'rev-parse', '--show-toplevel')) == top
        except (OSError, subprocess.SubprocessError): same = False  # the command does not run in the task's repo, so nothing here says what it tested
        home, branch = top, snapshot['meta'].get('branch')  # the checkout that has the branch of the task; every folder is named from there
        if branch and core.current_branch(top) != branch: home = next((os.path.realpath(tree) for tree in core._worktree_paths(top) if core.current_branch(tree) == branch), top)
        if same and home == top: folder = core.git_read(Path.cwd(), 'rev-parse', '--show-prefix').strip('/\n')
        else:  # another checkout, or no repository: a pass there says nothing about this one
            try: folder = Path(os.path.relpath(os.path.realpath(Path.cwd()), home)).as_posix(); folder = '' if folder == '.' else folder
            except ValueError: folder = Path.cwd().as_posix()  # another drive
        before = core.tree_fingerprint(root, repo, budget=120, why=why, seen=seen[0]) if same else None
        if same and before is None and why: print(f'ws check: the tested files cannot be recorded ({why[0]}), so ws cannot tell later whether this result still matches them.', file=sys.stderr)
    try:
        if tail is None:
            code, log_ref = _stream(root, task_id, command, MAX_OUTPUT if full or sys.stdout.isatty() else SHOWN)
        else:
            code, log_ref = _stream_tail(root, task_id, command, tail)
    except KeyboardInterrupt:  # the command got the same signal
        print('\nws check: check interrupted; no new result saved; the last recorded check stays as it was.', file=sys.stderr); return 130
    except CommandNotStarted as exc:
        cause = exc.__cause__ or exc
        if core.hide_argv(command[:1]) != command[:1]:  # one quoted command line: the error would repeat it, secret and all
            detail = getattr(cause, 'strerror', None) or type(cause).__name__
        else:
            detail = core.redact(str(cause))
        hint = ' Pass the words unquoted after --.' if len(command) == 1 and any(c.isspace() for c in command[0]) else ''
        print(f'Check could not start: {detail}. Nothing ran or was saved; your last recorded check is unchanged.{hint}', file=sys.stderr)
        return 127
    note_values, own_lines, result_only = dict(notes or {}), '', not next_action
    text_given = note_values.get('Evidence')
    said = ' '.join(core.command_text(command).splitlines())  # one line: a second one would be an entry of its own
    detail = kept_command(core.redact(core.strip_private(f'cd {shlex.quote(folder)} && ')) + said if folder else said)  # the same command in another folder is another check
    if code:
        failure = f'{core.CHECK_FAILURE}{code}: {detail}'
        own = note_values.get('Failures', '').strip()  # the caller's own note stays, above the automatic entry
        if own.lower().rstrip('.') in ('none', 'none yet'): own = ''
        note_values['Failures'] = f'{own}\n{failure}' if own else failure
        own_lines = failure  # a command may hold the word; its result is saved all the same
    try:
        head = core._task_git(root, task_id, 'rev-parse', 'HEAD').strip()
        stamp = core.now().replace('+00:00', 'Z')
        if code == 0:
            tag = core.check_fingerprint_tag(root, task_id, before, core.tree_fingerprint(root, repo, budget=120, why=why, seen=seen[1]) if before else None)
            if not tag and repo is not None and head: tag = ' [files-v1 unrecorded]'  # a new record, but the tested files could not be read
            line = f'{CHECK_LINE}{detail} at {head[:7] or "no-git"} on {stamp}{tag}'
        else:
            line = f'{FAIL_LINE}{code}): {detail} at {head[:7] or "no-git"} on {stamp}'
        if log_ref: line += f' (full output: {log_ref})'
        end = time.monotonic() + SAVE_SECONDS
        while True:
            after = core.task_read(root, task_id, ['Next action', 'Evidence'], apart=True)  # the check may have run long: use the task as it is now
            if after.get('conflicted'):
                raise core.WsError(core.conflict_hint(root, task_id))
            if not given: next_action = _saved_step(after)  # also one saved in another terminal while the check ran
            result_only = not next_action
            evidence = after['sections']['Evidence']
            note_values['Evidence'] = _with_line(evidence if text_given is None else core.with_checks(core.plain_text(text_given), evidence), line, snapshot['sections']['Evidence'].splitlines(), lambda: repo)
            finished = after['meta'].get('status') == 'done'
            if result_only: status = after['meta'].get('status') or ''  # no checkpoint: a pass finishes nothing, and a finished task stays finished
            elif code == 0: status = 'done' if finished else 'review'
            else: status = 'in_progress'
            try:
                saved = core.checkpoint(root, task_id, status, next_action, after['sha'] if expected_sha is None else expected_sha, worker, token,
                                        note_values, own_lines=f"{own_lines}\n{note_values['Evidence']}\n{next_action}", notes_only=result_only, step_given=given)
                break
            except core.TaskChanged:  # another save came between this reading and this save: read again, so that neither is lost
                if expected_sha is not None or time.monotonic() >= end: raise
            except core.WorkspaceBusy:  # it has waited for the lock already; a test run is worth more patience than that
                if time.monotonic() >= end: raise
        if code == 0 and not folder:  # `ws check -- cd ../app && test` would run the test outside `ws check`
            try: core.save_check_run(root, task_id, line, command)
            except (core.WsError, OSError, RuntimeError): pass  # no home folder or a read-only one: the check is saved, the brief then only reports it
        if code == 0 and before and tag.startswith(f' [files-v1 {before[0]} '):
            from . import check_docs
            try: check_docs.save(root, task_id, line, seen[1])
            except (core.WsError, OSError): pass  # the check is saved; the brief then names no document
        if why and line.endswith(' [files-v1 unrecorded]'):
            try: core.save_check_reason(root, task_id, line, why[0])
            except OSError: pass  # the check is saved; freshness then just names no reason
        if result_only:
            hidden = core.saved_next_action(after['sections']['Next action'], after['meta'])  # a step is there, all of it private
            step = '' if finished else ' Next step: private, it stays as it is.' if hidden else f' Next step: not saved. Save it with: ws checkpoint {task_id} --status in_progress --next "<exact next step>"'
            print(f'ws check: {f"failed (exit {code})" if code else "passed"} and recorded.{step}', file=sys.stderr)
        elif code == 0 and status == 'review':
            print(f'Check passed; task status saved as review. Review the work; if it is finished: ws checkpoint {task_id} --status done', file=sys.stderr)
        elif code != 0:
            print(f'Check failed (exit {code}); checkpoint saved with status {status}.', file=sys.stderr)
        else: print(f'ws check: checkpoint saved with status {status}.', file=sys.stderr)
        if code == 0 and not given and step_before_run and next_action == step_before_run and status == 'review':
            print(f'Next step unchanged. To change it: ws checkpoint {task_id} --status in_progress --next "<exact next step>".', file=sys.stderr)
        if code == 0 and tag.startswith(' [files-v1 changed '):
            print(_changed_note(*seen), file=sys.stderr)
        if 'replaced_next' in saved: print(f'ws check: replaced the next step: {core.printable(saved["replaced_next"])}', file=sys.stderr)
        if 'replaced_hint' in saved: print(f'ws check: {saved["replaced_hint"]}', file=sys.stderr)
        if 'kept_blocker' in saved: print(f'ws check: still saved as a blocker: {core.printable(saved["kept_blocker"])}. {saved["blocker_hint"]}', file=sys.stderr)
        from . import resume
        if said := resume.left_out(root, task_id, [next_action if given else '', *(notes or {}).values()]): print(said, file=sys.stderr)
    except (core.WsError, OSError) as exc:
        print(f'ws check: the test ran and {f"failed (exit {code})" if code else "passed"}, but {"its result is" if result_only else "its result and the next step are"} not saved: {core.redact(str(exc))}\n'
              'ws check: solve that first, then run the same command again.', file=sys.stderr)
        if code == 0:
            print('ws check: the check passed but nothing was saved; exiting 3.', file=sys.stderr)
            return 3
    return code
