"""Work that is tried, measured, and kept or undone: `ws check --try "<what was tried>" -- <command>` and `ws task tries`.

One row per try stands in Tasks/logs/<ID>.tries.tsv, outside the repository, so `git reset` does not take it along. Whether a try
was kept is not asked and not stored: Git is asked each time, so an answer cannot get old."""
import collections
import re
import subprocess
import sys
from pathlib import Path

from . import core

HEAD = 'time\tcommit\tchange\texit\tresult\ttried\n'
RESULT_CHARS, TRIED_CHARS = 100, 200
SHOWN = 100  # rows of `ws task tries`; the file has them all
LAST_LINES = 20  # of a try that failed
WORDS = 70  # of the line in a brief
KEPT, UNDONE, FAILED, OPEN, UNKNOWN = 'kept', 'undone', 'failed', 'not committed', 'not known'
_GIT = ('-c', 'core.fsmonitor=false', '-c', 'log.showSignature=false', '--no-optional-locks')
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
    inside = core._inside_private(text)
    for number, line in enumerate(text.split('\n')):
        cells = line.rstrip('\r').split('\t')
        if len(cells) != 6 or not re.fullmatch(r'-?\d+', cells[3]) or not re.fullmatch(r'(?:[0-9a-f]{40,64}\+?)?', cells[1]): continue
        private = number in inside or core.marked_private('\n'.join(cells[4:]))
        found.append({'time': cells[0], 'commit': cells[1].rstrip('+'), 'change': cells[2], 'open': cells[1].endswith('+'), 'exit': int(cells[3]), 'private': private,
                      'result': '' if private else _one_line(cells[4], RESULT_CHARS), 'tried': '(private)' if private else _one_line(cells[5], TRIED_CHARS)})
    return found


def _git(repo, *args, data=None):
    done = subprocess.run(['git', *_GIT, '-C', str(repo), *args], input=data, capture_output=True, encoding='utf-8', errors='replace', timeout=core.git_timeout())
    if done.returncode: raise OSError(f'git {args[0]} failed')
    return done.stdout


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


def _on_branch(repo, branch, found):
    """{commit: True or False}: whether what this try changed is on the branch now; {} when the branch is gone."""
    tip = core.git_read(repo, 'rev-parse', '--verify', '--quiet', f'refs/heads/{branch}^{{commit}}' if branch else 'HEAD').strip()
    if not tip: return {}
    tried = {row['commit']: row['change'] for row in found}
    known = map(str.split, _git(repo, 'cat-file', '--batch-check', data='\n'.join(tried) + '\n').splitlines())
    there = [cells[0] for cells in known if cells[1:2] == ['commit']]  # Git throws undone commits away after some weeks
    away = set(_git(repo, 'rev-list', '--stdin', data='\n'.join([*there, '^' + tip]) + '\n').split()) if there else set()
    now = {commit: commit for commit in there if commit not in away}  # the commit of each try as it stands on the branch today
    # Since the first try, the newest first: commits that a rebase wrote again (it keeps the author's time), and reverts.
    since, order, written, reverts = min((row['time'] for row in found), default=''), [], {}, []
    for entry in _git(repo, 'log', '--topo-order', '--no-color', f'--since={since}', '--format=%x1e%H%x1f%at%x1f%B', tip, '--').split('\x1e')[1:]:
        commit, made, message = entry.split('\x1f', 2)
        order.append(commit); written.setdefault(made, []).append(commit)
        if names := _REVERT.findall(message): reverts.append((commit, names))
    again = {commit: written.get(change.partition('.')[0], []) for commit, change in tried.items() if commit not in now and change}
    patches = _patches(repo, [new for same in again.values() for new in same])
    for commit, same in again.items():
        if new := next((one for one in same if patches.get(one) == tried[commit].partition('.')[2]), None): now[commit] = new
    order += [commit for commit in now.values() if commit not in order]
    taken_back, opposite = set(), None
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
            if old: taken_back.add(old)
    return {commit: commit in now and now[commit] not in taken_back for commit in tried}


def with_state(root, task_id, meta=None):
    """The rows with `state`: kept, undone, failed, not committed when it was measured, or not known."""
    found = rows(root, task_id)
    if not found: return []
    try:
        meta = meta or core.task_read(root, task_id, ['Objective'])['meta']
        repo = core._task_repo(root, task_id)
        on = _on_branch(repo, meta.get('branch', ''), [row for row in found if row['commit']]) if repo and any(row['commit'] for row in found) else {}
    except (core.WsError, OSError, ValueError, RuntimeError, subprocess.SubprocessError): on = {}
    for row in found:
        row['state'] = FAILED if row['exit'] else OPEN if row['open'] else {True: KEPT, False: UNDONE}.get(on.get(row['commit']), UNKNOWN)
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
    if any(row['state'] == UNKNOWN for row in found): out += ['', 'Not known: the branch of this task is not in this copy of the repository, or Git did not answer in time.']
    return '\n'.join(out)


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
    if unsaved: print('ws check: this try is not committed, so ws cannot tell later whether it was kept. Commit each try first, then measure it.', file=sys.stderr)
    return code
