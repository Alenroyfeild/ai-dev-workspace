"""Saved decisions that cannot both hold, or that name a file which is gone.

A wrong alarm costs more here than a missed one: it makes people doubt good notes. So only plain cases count, told by the words
alone, and anything that says where or when it applies ("in tests", "for exports") is left out."""
import functools
import re
import shlex
import subprocess
import time

from . import core

_BECAUSE = re.compile(r'(?i)(?<![\s,;:(–—-])[\s,;:(–—-]+(?:because|since|so that|as (?:it|they|we|the)|reason:)\b.*')
_LEAD = re.compile(r"(?i)^(?:(?:no|ok|okay|actually|now|instead|correction|decision|final decision|please|then)[,:]?\s+|(?:we|i)\s+(?:will\s+|now\s+|should\s+|must\s+|decided to\s+|agreed to\s+)?|let'?s\s+|always\s+|from now on,?\s+)+")
_SCOPE = re.compile(r'(?i)\b(?:in|on|for|at|when|where|while|until|till|during|before|after|only|except|unless|if|under|inside|within|per|between|by default|first|temporarily|here|there|but|also|both|or|and|some|most|new|old)\b')
_NEVER = re.compile(r"(?i)^(?:never|do not|don['’]t|must not|should not|cannot|no longer)\s+(?:ever\s+)?")
_VERB = r"(?:use|using|switch(?:ed)?(?: back)? to|move(?:d)? to|migrate(?:d)? to|go(?: back)? to|go with|choose|chose|pick|adopt)"
_NAME = r"([\w`'\".+#/@-]+(?: [\w`'\".+#/@-]+){0,2}?)"
_PICK = re.compile(rf'(?i)^{_VERB}\s+(?:the\s+)?{_NAME}(?=\s*(?:[,;(]|\.?$)|\s+(?:not|instead|rather than|over)\b)')
_NOT = re.compile(rf"(?i)(?:^(?:never use|do not use|don['’]t use|no longer use|avoid|stop using)|[,;(]?\s*\b(?:not|never|instead of|rather than))\s+(?:the\s+)?{_NAME}(?=\s*(?:[,;)]|\.?$))")
# "over" rejects nothing: `Use gRPC over HTTP/2`.
_NUMBER = re.compile(r'(?<![\w.])\d+(?!\d)(?:[.,]\d+(?!\d))*(?![\w]*[/.-]\d)')
_AMOUNT = re.compile(r'(?i)\b(?:to|is|are|be|of|after|within|every|most|least|under|than|use|pin \S+ to)\s*$')
_ORDER = re.compile(r'(?i)^(?:set|keep|use|limit|cap|pin|raise|lower|retry|round|wait|expire|stop|run|allow|give|make|lock|time out|log out|sign out|block|hold|cache|store|poll|refresh|send)\b|\b(?:is|are|must be|should be|expires?|stays?)\b')
_GONE = re.compile(r"(?i)\b(?:delet\w*|remov\w*|drop\w*|replac\w*|renam\w*|mov(?:e|ed|ing)|gone|retir\w*|instead|no longer|not|never|don['’]t|old|former|was|were|split|merg\w*|creat\w*|add\w*|new|generat\w*|writ\w*|will)\b")
_PATH = re.compile(r'(?<![\w./:@~$%{*-])(?:\./)?((?:[\w.@-]+/)+[\w.@-]*\w\.\w{1,8})(?![\w/*}]|\.\w)')
SECONDS = 0.5  # for Git's history in a brief, all files together; without an answer in time nothing is said


def _plain(text):
    text = _BECAUSE.sub('', ' '.join(text.split())).strip().rstrip('.!;, ')
    return _LEAD.sub('', text).strip()


def _same(name): return re.sub(r'[`\'"]', '', name).casefold().strip('. ')


@functools.lru_cache(maxsize=1 << 16)  # more than the decisions of any task: each one is compared with all newer ones
def _read(text):
    """What a comparison needs of one decision, read once: (text, never, rest, numbers, text without numbers, orders something, chosen, refused)."""
    text = _plain(text)
    never = _NEVER.match(text)
    names = (frozenset(), frozenset()) if _SCOPE.search(text) else (frozenset(_same(m[1]) for m in _PICK.finditer(text)), frozenset(_same(m[1]) for m in _NOT.finditer(text)))
    return text, bool(never), _same(text[never.end():] if never else text), [(m.start(), m[0]) for m in _NUMBER.finditer(text)], _NUMBER.sub('#', text).casefold(), bool(_ORDER.search(text)), *names


def against(old, new):
    """Whether two decisions cannot both hold, as far as their words alone prove it."""
    (a, never, rest, numbers, bare, orders, chosen, refused), (b, never_b, rest_b, numbers_b, bare_b, _, chosen_b, refused_b) = _read(old), _read(new)
    if not a or not b or a.casefold() == b.casefold(): return False
    # The same sentence with and without a "never".
    if never != never_b and rest == rest_b: return True
    # The same sentence with another amount.
    if orders and bare == bare_b and numbers and len(numbers) == len(numbers_b):
        other = [at for (at, x), (_, y) in zip(numbers, numbers_b) if x != y]
        if len(other) == 1 and _AMOUNT.search(a[:other[0]]): return True
    # One chooses what the other rejects, and neither says where.
    return bool(chosen & refused_b or chosen_b & refused)


def decisions(record):
    """[(number, text)] of what somebody decided and nobody replaced, the oldest first, under the numbers that `--replaces` takes."""
    body, shown, found = core._handoff_body(record), core._handoff_body(core._private_as_spaces(record)), []  # a private part can begin in an earlier section
    for number, start, end in core._handoff_entries(body):
        if not number or body.startswith(core._CAPTURED_START, start): continue
        text = ' '.join(core.strip_private(core._ITEM_RE.sub('', shown[start:end], count=1)).split())
        if text and not core.marked_private(text): found.append((number, text))
    return found


def contradictions(found):
    """[(the older one, the newest one that contradicts it)]: each older decision once."""
    pairs = []
    for n, old in enumerate(found):
        newer = next((new for new in reversed(found[n + 1:]) if against(old[1], new[1])), None)
        if newer: pairs.append((old, newer))
    return pairs


def gone_files(repo, branch, found, seconds=None):
    """[(decision, path, commit, its new name or '')] for decisions that tell to use a file which this branch had and which is gone there.
    The folder may stand on another branch, or hold only a part of the files (a sparse checkout), so Git is asked and not only the folder."""
    asked = {}
    for item in found:
        if _GONE.search(item[1]): continue  # it speaks of the change itself
        for path in _PATH.findall(item[1]): asked.setdefault(path.removeprefix('./'), item)
    try:
        asked = {path: item for path, item in asked.items() if '..' not in path.split('/') and not core.os.path.lexists(core.os.path.join(str(repo), path))}
        result, tip = [], f'refs/heads/{branch}' if branch else 'HEAD'
        until = time.monotonic() + (seconds or 0)  # for all files together: a brief waits at most this long
        for path, item in list(asked.items())[:5]:
            run = lambda *args: subprocess.run(['git', '-c', 'core.fsmonitor=false', '-C', str(repo), *args], capture_output=True, encoding='utf-8', errors='replace', timeout=until - time.monotonic() if seconds else core.git_timeout()).stdout
            if run('ls-tree', '--full-tree', '--name-only', tip, '--', path).strip(): continue  # still on the branch
            commit = run('-c', 'log.showSignature=false', 'log', '-1', '--no-color', '--diff-filter=D', '--format=%H', tip, '--', f':(top,literal){path}').strip()
            if not commit: continue  # never there, for example in another project, or the branch is gone
            names = run('show', '--no-color', '--no-ext-diff', '--no-textconv', '-M', '--diff-filter=R', '--name-status', '-z', '--format=', commit).split('\0')
            moved = next((names[n + 2] for n in range(0, len(names) - 2, 3) if names[n + 1] == path), '')
            result.append((item, path, commit[:7], moved))
        return result
    except (OSError, subprocess.SubprocessError): return []


def _quote(text, limit=90):
    text = core.redact(text)
    return '“' + (text if len(text) <= limit else text[:limit - 1].rstrip() + '…') + '”'


def _shown(name):
    """A file name for a sentence: on one line, and without a key that stands in it."""
    return ' '.join(core.redact(name).split())


def notes(root, task_id, record, seconds=None, mcp=False):
    """One sentence for each decision to look at again."""
    found = decisions(record)
    if not found: return []
    how = lambda number: ('remember tool with replaces ' + str(number)) if mcp else f'ws remember "<what holds now>" --replaces {number}'
    said = [f'Decision {old[0]}, {_quote(old[1])}, and the newer {_quote(new[1])} contradict each other. Ask which one holds; to retire the old one: {how(old[0])}' for old, new in contradictions(found)]
    repo = None
    if any(_PATH.search(text) for _, text in found):
        try: repo = core._task_repo(root, task_id)
        except (core.WsError, OSError, ValueError): repo = None
    for (number, text), path, commit, moved in gone_files(repo, core.parse_meta(record).get('branch', ''), found, seconds) if repo else ():
        said.append(f'Decision {number}, {_quote(text)}, names {_shown(path)}, which is gone since commit {commit}{f" (now {_shown(moved)})" if moved else ""}. If it changed: {how(number)}')
    return said


def at_save(before, decision):
    """What `ws remember` answers when the new decision contradicts one that stays saved; '' otherwise."""
    old = next((item for item in reversed(decisions(before)) if against(item[1], decision)), None)
    if not old: return ''
    return (f'This contradicts decision {old[0]}, {_quote(old[1])}, and both are saved now. If the new one replaces it: '
            f'ws remember {shlex.quote(decision)} --replaces {old[0]} (MCP: replaces). If both hold, say in each one where it applies.')


def add(text, found, words, chars):
    """`text` with the first of these sentences, when there is room; the others are only counted."""
    if not found: return text
    more = f' (+{len(found) - 1} more: ws validate)' if found[1:] else ''
    longer = f'{text}\nCheck this note: {found[0]}{more}'
    return longer if len(longer.split()) <= words and len(longer) < chars else text
