"""Work that is tried, measured, and kept or undone: `ws check --try "<what was tried>" -- <command>` and `ws task tries`.

One row per try stands in Tasks/logs/<ID>.tries.tsv, outside the repository, so `git reset` does not take it along. Whether a try
was kept is not asked and not stored: Git is asked each time, so an answer cannot get old. `kept` and `undone` need a proof; what
Git cannot tell is `not known`."""
import collections
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from . import core

HEAD = 'time\tcommit\tchange\texit\tresult\ttried\n'
RESULT_CHARS, TRIED_CHARS = 100, 200
SHOWN = 100  # rows of `ws task tries`; the file has them all
LAST_LINES = 20  # of a try that failed
WORDS = 70  # of the line in a brief
ALL = 2  # seconds for all answers of Git together: the hook at the start of a session has ten for everything
MOST = 16 << 20  # bytes of changed lines that are compared
PART, BACK = 'part', 'back'
KEPT, UNDONE, FAILED, OPEN, UNKNOWN = 'kept', 'undone', 'failed', 'not committed', 'not known'
_GIT = ('-c', 'core.fsmonitor=false', '-c', 'log.showSignature=false', '--no-optional-locks')
_until = []  # when the time for all answers is over
_REVERT = re.compile(r'^This reverts commit ([0-9a-f]{4,64})\b', re.M)  # a short name with `git revert --reference`


def path(root, task_id):
    return core.inside(core.vault(root) / 'Tasks' / 'logs' / f'{task_id}.tries.tsv', [root])


def _one_line(text, limit):
    text = ' '.join(core.printable(core.redact(core.strip_private(text))).split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + '…'


def rows(root, task_id):
    """[{time, commit, change, open, exit, result, tried}], the oldest first; a line that somebody damaged is left out, and so are the
    words of one that somebody marked private."""
    try: text = core.read_text(path(root, task_id), [root])
    except (core.WsError, OSError): return []
    found = []
    for line, seen in zip(text.split('\n'), core._private_as_spaces(text).split('\n')):  # a private part can begin in an earlier row, or in the middle of one
        cells = line.rstrip('\r').split('\t')
        if len(cells) != 6 or not re.fullmatch(r'-?\d+', cells[3]) or not re.fullmatch(r'(?:[0-9a-f]{40,64}\+?)?', cells[1]): continue
        private = line != seen or core.marked_private('\n'.join((line, *cells[4:])))
        when = re.search(r'\d{4}-\d\d-\d\dT[\d:]+(?:Z|[+-][\d:]+)?', cells[0])
        found.append({'time': when[0] if when else '', 'commit': cells[1].rstrip('+'), 'change': cells[2], 'open': cells[1].endswith('+'), 'exit': int(cells[3]), 'private': private,
                      'result': '' if private else _one_line(cells[4], RESULT_CHARS), 'tried': '(private)' if private else _one_line(cells[5], TRIED_CHARS)})
    return found


def _raw(repo, *args, data=b''):
    left = min(core.git_timeout(), _until[0] - time.monotonic()) if _until else core.git_timeout()
    if left <= 0: raise subprocess.TimeoutExpired('git', 0)
    done = subprocess.run(['git', *_GIT, '-C', str(repo), *args], input=data, capture_output=True, timeout=left)
    if done.returncode: raise OSError(f'git {args[0]} failed')
    return done.stdout


def _git(repo, *args, data=''): return _raw(repo, *args, data=data.encode()).decode('utf-8', 'replace')


def _patches(repo, commits, back=False):
    """{commit: what it changes, as Git's own number}: the same after a rebase, another one after an amend. `back`: of the opposite change."""
    if not commits: return {}
    text = _git(repo, 'diff-tree', '--stdin', '--root', '-r', '-p', '--full-index', '--no-prefix', '--no-renames', '--no-color', '--no-ext-diff', '--no-textconv',
                *(['-R'] if back else []), data='\n'.join(dict.fromkeys(commits)) + '\n')
    return {commit: patch for patch, commit in map(str.split, _git(repo, 'patch-id', '--stable', data=text).splitlines())}


def _change(repo, commit):
    """The author's time and the number of the change: with them a try is found again after a rebase, also when Git threw the old commit away."""
    try: return f'{_git(repo, "log", "-1", "--no-color", "--format=%at", commit).strip()}.{_patches(repo, [commit])[commit]}'
    except (OSError, KeyError, ValueError, subprocess.SubprocessError): return ''  # a merge or an empty commit has no change


def _changes(repo, pairs, paths=()):
    """{pair of trees: {file: its changed places}}, all in one Git call, without the lines around them. A place: (first line, line behind the last one, old lines, new lines).
    None for a file of which Git shows no lines: a binary file, another mode only."""
    text = _raw(repo, 'diff-tree', '--stdin', '-r', '-p', '-U0', '--inter-hunk-context=0', '--full-index', '--no-prefix', '--no-renames', '--no-color', '--no-ext-diff', '--no-textconv',
                '--diff-algorithm=myers', '--no-indent-heuristic', *(['--', *paths] if paths else []), data=''.join(f'{before} {after}\n' for before, after in dict.fromkeys(pairs)).encode())
    found, files, name = {}, {}, b''
    if len(text) > MOST: return found
    lines = iter(text.split(b'\n'))
    for line in lines:
        if re.fullmatch(rb'[0-9a-f]{40,64} [0-9a-f]{40,64}', line): files = found.setdefault(tuple(line.decode().split()), {})
        elif line.startswith(b'diff --git '): name = line; files[name] = None  # the name of the file in Git's own writing; a file that became a link stands there twice
        elif place := re.match(rb'@@ -(\d+)(?:,(\d+))? \+\d+(?:,(\d+))? @@', line):
            start, old, new = int(place[1]), int(place[2] or 1), int(place[3] or 1)
            start -= bool(old); taken, added = [], []  # Git names the line before a place without old lines
            while len(taken) < old or len(added) < new:
                line = next(lines, None)
                if line is None: return {}  # cut off
                if line[:1] in (b'-', b'+'): (taken if line[:1] == b'-' else added).append(line[1:])
            files[name] = [*(files[name] or []), (start, start + old, taken, added)]
    return found


def _telling(lines):
    """These lines whatever their indent, without blank ones and those with brackets only."""
    return {line for line in (b' '.join(row.split()) for row in lines) if line.strip(b' (){}[];,')}


def _in_files(repo, tip, commits):
    """{commit: what each place of its change says: True when it stands in the files of the branch, False when they have the state before it, None when they cannot tell}.
    `commits`: {commit: its parents}. A squash, an amend or a rebase writes a commit again under another number, often with other changes in it.
    So both are compared with the state before the try: the try itself, and the branch as it is now. At each place that the try changed, the same replacement
    is a yes, and lines that are as before, with the one above and the one below, are a no. Everything else is no proof. PART: a line that the try took out still stands there. BACK: one that it put in does."""
    names = {commit: (f'{before[0]}^{{tree}}', f'{commit}^{{tree}}') for commit, before in commits.items() if len(before) == 1}
    if not names: return {}
    asked = [f'{tip}^{{tree}}', *(name for pair in names.values() for name in pair)]
    said = [line.split() for line in _git(repo, 'cat-file', '--batch-check', data='\n'.join(asked) + '\n').splitlines()]
    tree = {name: cells[0] for name, cells in zip(asked, said) if cells[1:2] == ['tree']}; top = tree.get(asked[0])
    pairs = {commit: (tree[before], tree[after]) for commit, (before, after) in names.items() if before in tree and after in tree}
    if not top or not pairs: return {}
    mine = _changes(repo, pairs.values()); changed = _raw(repo, 'diff-tree', '--stdin', '-r', '-z', '--name-only', '--no-renames', data=''.join(f'{a} {b}\n' for a, b in pairs.values()).encode())
    changed = (re.sub(rb'^(?:[0-9a-f]{40,64} [0-9a-f]{40,64}\n)+', b'', name) for name in changed.split(b'\0'))  # the first name of a pair stands behind the line with the pair
    paths = sorted({':(literal)' + os.fsdecode(name) for name in changed if name})
    if sum(map(len, paths)) > 20_000: return {}  # longer than a command line may be on Windows
    tops = dict.fromkeys((before, top) for before, _ in pairs.values())
    many = _raw(repo, 'diff-tree', '--stdin', '-r', '-z', '--name-only', '--no-renames', data=''.join(f'{a} {b}\n' for a, b in tops).encode()).count(b'\0') > 2_000  # after a rebase over the work of others
    since = _changes(repo, tops, paths if many else ()); oldest = next(iter(tops)); whole = _changes(repo, [oldest]).get(oldest) if many else {}
    if whole is None: return {}
    def lines(files, side): return _telling(line for places in files.values() for place in places or [] for line in place[side])
    out, put = lines(whole, 2), lines(whole, 3)
    def told(files, after):
        gone, new = out | lines(after, 2), put | lines(after, 3)
        for name, places in files.items():
            now = after.get(name, [])
            if places is None or now is None: yield None
            for start, end, taken, added in places or []:
                # The same lines put in or taken out elsewhere: they were moved, or stand side by side with equal ones and Git chose another of them.
                came, went = _telling(added), _telling(taken)
                if (start, end, taken, added) in (now or []): yield None if (went - came) & new else True
                elif near := [one for one in now or [] if one[0] <= end and one[1] >= start]:
                    yield PART if sum(max(0, min(one[1], end) - max(one[0], start)) for one in near) < end - start else None
                    if (came - went) & _telling(line for one in near for line in one[3]): yield BACK
                else: yield None if came & new or went & gone else False
    found = {}
    for commit, (before, after) in pairs.items():
        if (before, after) not in mine or (before, top) not in since: continue
        answers = set(told(mine[before, after], since[before, top]))
        if not any(lines(mine[before, after], side) for side in (2, 3)): continue  # only blank lines and brackets
        found[commit] = answers
    return found


def _on_branch(repo, branch, found):
    """{commit: True, False or None}: whether what this try changed is on the branch now, None when nothing proves it; {} when the branch is gone."""
    tip = core.git_read(repo, 'rev-parse', '--verify', '--quiet', f'refs/heads/{branch}^{{commit}}' if branch else 'HEAD').strip()
    if not tip: return {}
    tried = {row['commit']: row['change'] for row in found}
    known = map(str.split, _git(repo, 'cat-file', '--batch-check', data='\n'.join(tried) + '\n').splitlines())
    there = [cells[0] for cells in known if cells[1:2] == ['commit']]  # Git throws undone commits away after some weeks
    away = set(_git(repo, 'rev-list', '--stdin', data='\n'.join([*there, '^' + tip]) + '\n').split()) if there else set()
    now = {commit: commit for commit in there if commit not in away}  # the commit of each try as it stands on the branch today
    own = [entry.split('\x1f', 2) for entry in _git(repo, 'log', '--no-walk=unsorted', '--stdin', '--no-color', '--format=%x1e%H%x1f%P%x1f%B', data='\n'.join(there) + '\n').split('\x1e')[1:]] if there else []
    only_back = {commit for commit, _, message in own if _REVERT.search(message)}  # what was measured on a revert is in no commit of its own
    # Since the first try, the newest first: commits that a rebase wrote again (it keeps the author's time), and reverts.
    since, order, written, reverts = min((row['time'] for row in found if row['time']), default='@0'), [], {}, []
    for entry in _git(repo, 'log', '--topo-order', '--no-color', f'--since={since}', '--format=%x1e%H%x1f%at%x1f%B', tip, '--').split('\x1e')[1:]:
        commit, made, message = entry.split('\x1f', 2)
        order.append(commit); written.setdefault(made, []).append(commit)
        if names := _REVERT.findall(message): reverts.append((commit, names))
    again = {commit: written.get(change.partition('.')[0], []) for commit, change in tried.items() if commit not in now and change}
    patches = _patches(repo, [new for same in again.values() for new in same])
    for commit, same in again.items():
        if new := next((one for one in reversed(same) if patches.get(one) == tried[commit].partition('.')[2]), None): now[commit] = new  # the oldest: a later one was picked again
    order += [commit for commit in now.values() if commit not in order]
    taken_back, opposite = {}, None  # {commit: its revert}
    several = {commit for commit, names in reverts if len(names) > 1}  # a squash of reverts, perhaps of one and the one that took it back
    for commit, names in reverts:
        if commit in taken_back: continue  # a revert that was reverted
        older = order[order.index(commit) + 1:]
        for name in names:
            old = next((now.get(one, one) for one in (*older, *tried) if one.startswith(name)), None)
            if not old:  # rebased after the revert, so its message names a commit that is gone: the change itself tells
                if opposite is None:
                    of, opposite = [one for one, _ in reverts], {}
                    patches = _patches(repo, [*now.values(), *of]); opposite = _patches(repo, of, back=True)
                old = next((one for one in older if one not in taken_back and patches.get(one) and patches[one] == opposite.get(commit)), None)
            if old: taken_back[old] = commit
    try: files = _in_files(repo, tip, {commit: before.split() for commit, before, _ in own})
    except (OSError, ValueError, LookupError, subprocess.SubprocessError): files = {}
    def proven(commit):
        if commit in only_back: return None
        places = files.get(commit, set())
        if commit not in now: return True if places == {True} else False if places == {False} else None
        # What the history says and one place in the files denies is no proof: a revert with other words, code that somebody took out or put back by hand.
        if now[commit] not in taken_back: return None if places & {False, PART} else True
        if taken_back[now[commit]] in several and places != {False}: return None
        made, _, number = tried[commit].partition('.')
        later = order[:order.index(taken_back[now[commit]])]
        picked = any(one in later and one not in taken_back and one not in now.values() for one in written.get(made, []))  # it keeps the author's time
        again_tried = any(change.partition('.')[2] == number and int(change.partition('.')[0]) > int(made) and other in now and now[other] not in taken_back for other, change in tried.items() if change and made)
        return None if (places & {True, BACK} or picked) and not again_tried else False  # the same change tried again later: that try says that it is kept
    return {commit: proven(commit) for commit in tried}


def with_state(root, task_id, meta=None):
    """The rows with `state`: kept, undone, failed, not committed when it was measured, or not known."""
    found = rows(root, task_id)
    if not found: return []
    _until[:] = [time.monotonic() + ALL]
    try:
        meta = meta or core.task_read(root, task_id, ['Objective'])['meta']
        repo = core._task_repo(root, task_id)
        on = _on_branch(repo, meta.get('branch', ''), [row for row in found if row['commit']]) if repo and any(row['commit'] for row in found) else {}
    except (core.WsError, OSError, ValueError, LookupError, RuntimeError, subprocess.SubprocessError): on = {}
    finally: _until.clear()
    measured = {}  # commit: the words of its first try. Another one on the same commit is in no file of it (a setting, an ignored file), so Git cannot tell
    for row in found:
        other = not row['open'] and measured.setdefault(row['commit'], row['tried']) != row['tried']
        row['state'] = FAILED if row['exit'] else OPEN if row['open'] else UNKNOWN if other else {True: KEPT, False: UNDONE}.get(on.get(row['commit']), UNKNOWN)
    return found


def _count(found):
    states = [row['state'] for row in found]
    return ', '.join(f'{states.count(name)} {name}' for name in (KEPT, UNDONE, FAILED, OPEN, UNKNOWN) if name in states)


def _said(row):
    return row['tried'] if row['private'] else f'{row["tried"]} ({row["result"] or "no result"})'


def lines(root, task_id, meta=None, mcp=False):
    """The line for a brief, the longest first: each shorter one is for a page with less room."""
    found = with_state(root, task_id, meta)
    if not found: return []
    total = f'Tries: {len(found)} measured, {_count(found)}.'
    where = f' All: {"in a shell, " if mcp else ""}ws task tries {task_id}'
    kept = [row for row in found if row['state'] == KEPT]
    now = f' Last kept: {_said(kept[-1])}' + (f'; the one before: {kept[-2]["result"]}.' if kept[1:] and kept[-2]['result'] else '.') if kept else ''
    seen, gone = set(), []
    for row in reversed(found):  # the newest first; one that worked later under the same words is not named
        if row['tried'] not in seen and not row['private'] and row['state'] in (UNDONE, FAILED): gone.append(row)
        seen.add(row['tried'])
    result = []
    for most in (3, 2, 1):
        if len(gone) >= most:
            left = len(gone) - most
            result.append(f'{total}{now} Do not try again without a new reason: {"; ".join(map(_said, gone[:most]))}{f" (+{left} more)" if left else ""}.{where}')
    result += [total + now + where, total + where]
    return [line for line in result if len(line.split()) <= WORDS] or [total + where]


def add(text, found, words, chars):
    """`text` with the longest of these lines that still fits; no line of `text` gives way."""
    return next((longer for line in found if len((longer := f'{text}\n{line}').split()) <= words and len(longer) < chars), text)


def table(root, task_id):
    """What a person reads in the morning: every try with its number and whether it was kept."""
    found = with_state(root, task_id)
    if not found: return f'No tries saved for {task_id}. Save one with: ws check --try "<what was tried>" -- <command that prints the number>'
    shown = found[-SHOWN:]
    first = len(found) - len(shown) + 1
    width = lambda values, most: min(most, max(map(len, values)))
    numbers, results = width([str(len(found))], 6), width([row['result'] for row in shown], 40)
    states = width([row['state'] for row in shown], 20)
    last = next((row for row in reversed(found) if row['state'] == KEPT), None)
    out = [f'{len(found)} tr{"ies" if found[1:] else "y"} on {task_id}: {_count(found)}', '']
    if first > 1: out.append(f'(1 to {first - 1}: {core.HOME_PATH_RE.sub("~", str(path(root, task_id)))})')
    for number, row in enumerate(shown, first):
        out.append(f'{number:>{numbers}}  {row["state"]:<{states}}  {row["result"]:<{results}}  {row["commit"][:7] or "no Git":<7}  {row["tried"]}{"  <- last kept" if row is last else ""}')
    if any(row['state'] == OPEN for row in found): out += ['', 'Not committed: measured before its commit, so ws cannot tell whether it was kept. Commit each try first, then measure it.']
    if any(row['state'] == UNKNOWN for row in found): out += ['', 'Not known: nothing proves whether it was kept. For example, its lines were changed again after a reset, a squash or an amend, Git threw its commit away, or it was measured on the commit of another try.']
    return '\n'.join(out)


def _new_files(here):
    """Files that are not in Git and that Git does not ignore: one of them can be the try itself, or only its results."""
    try: return sorted(row[3:] for row in core.git_read(here, 'status', '--porcelain', '-z').split('\0') if row.startswith('?? '))
    except (core.WsError, OSError, ValueError, subprocess.SubprocessError): return []


def _not_its_own(root, task_id, here, commit):
    """Whether the commit was there before this try: another one was measured on it, or another branch has it too."""
    if any(row['commit'] == commit for row in rows(root, task_id)): return True
    try: names = core.git_read(here, 'for-each-ref', '--format=%(refname)', '--contains', commit, 'refs/heads', 'refs/remotes').split()
    except (core.WsError, OSError, ValueError, subprocess.SubprocessError): return False
    return len({name.split('/', 2 if name.startswith('refs/heads/') else 3)[-1] for name in names}) > 1  # the pushed copy of a branch is the same branch


def run(root, task_id, command, tried, result=None):
    """Run the command, save one row, give the command's exit code back. The task record, its status and its last check stay as they are."""
    from . import check
    core.refuse_private(tried, '')
    tried = _one_line(tried, TRIED_CHARS)
    if not tried: raise core.WsError('`--try` is empty. Say in a few words what this try changed.')
    if not task_id and not core._saving_claim(root): core._adopt_branch_task(root, lambda record: None)  # the first save on a new branch makes its task
    task_id = core.claimed_task_id(root, task_id, 'pass the ID: `ws check --task <id> --try "<what was tried>" -- <command>`')
    record = core.task_read(root, task_id, ['Objective'])
    if record.get('conflicted'): raise core.WsError(core.conflict_hint(root, task_id))
    repo = core._task_repo(root, task_id)
    if repo is not None: core.require_task_checkout(root, task_id, repo)
    here = core.checkout_top(Path.cwd()) if repo is not None else None
    commit = core.git_read(here, 'rev-parse', '--verify', '--quiet', 'HEAD').strip() if here else ''
    unsaved = bool(commit and core.git_read(here, 'status', '--porcelain', '--untracked-files=no').strip())
    new = _new_files(here) if commit and not unsaved else []
    unsaved = unsaved or bool(new) and _not_its_own(root, task_id, here, commit)
    change = _change(here, commit) if commit and not unsaved else ''
    started, heard = core.now(), {'last': '', 'named': ''}
    last = collections.deque(maxlen=LAST_LINES)
    def hear(line):
        if not line.strip(): return
        heard['last'] = line; last.append(check._clip(line))
        if result and (at := line.find(result)) >= 0: heard['named'] = line if len(line) <= RESULT_CHARS else line[at:]
    try: code, _ = check._stream_tail(root, task_id, command, 0, 'try', hear)
    except KeyboardInterrupt: print('\nws check: interrupted; this try is not saved.', file=sys.stderr); return 130
    except check.CommandNotStarted as exc:
        print(f'The command could not start: {core.redact(str(exc.__cause__ or exc))}. Nothing ran or was saved.', file=sys.stderr); return 127
    line = heard['named'] or (heard['last'] if code or not result else '')
    private = core.marked_private(line)
    said = '' if private else _one_line(line, RESULT_CHARS)
    try:
        with core.lock(root):
            place = path(root, task_id)
            fresh = not place.exists() or not place.stat().st_size
            start = HEAD if fresh else '' if place.read_bytes().endswith(b'\n') else '\n'  # a row that was cut off takes no other one with it
            with core.retry_file_access(place.open, 'a', encoding='utf-8', newline='') as stream:
                stream.write(start + '\t'.join((started, commit + '+' * unsaved, change, str(code), said, tried)) + '\n')
    except (core.WsError, OSError) as exc:
        print(f'ws check: the command ran (exit {code}), but this try is not saved: {core.redact(str(exc))}', file=sys.stderr)
        return code or 3
    if code and last: print('\n'.join(last))
    found = with_state(root, task_id)
    before = next((row for row in reversed(found[:-1]) if row['state'] == KEPT), None)
    print(f'Try {len(found)} saved: {said or "no result"}{f" (exit {code})" if code else ""}. ' + (f'Kept before it: {_said(before)}.' if before else 'Nothing was kept before it.'))
    if private: print('ws check: the line with the result is marked private, so it is not saved.', file=sys.stderr)
    if result and not heard['named'] and not code: print(f'ws check: no line of the output has "{core.shown(result, 60)}".', file=sys.stderr)
    if unsaved and not new: print('ws check: this try is not committed, so ws cannot tell later whether it was kept. Commit each try first, then measure it.', file=sys.stderr)
    if new: print(f'ws check: new files that are not in Git: {core.shown(", ".join(new[:3]), 120)}{f" and {len(new) - 3} more" if new[3:] else ""}. If this try needs one, commit it first; ws cannot tell later whether it was kept.', file=sys.stderr)
    return code
