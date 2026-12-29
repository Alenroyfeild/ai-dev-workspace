"""What a new branch builds on: decisions saved on earlier branches, each under the name of its branch. Only read, never copied.

Git does not record a parent of a branch, so two things that this computer noted itself count, and nothing is guessed:
1. the reflog names the branch that was checked out, or given, when the new one was made;
2. the last commit made on an earlier branch is part of the commit where the new one starts (it was merged, also when that branch
   is deleted). The same start commit alone proves nothing: a branch without a commit of its own would look merged everywhere.
Squash merges, `git worktree add` without a start branch, other computers and an expired reflog leave no such note: then nothing is shown."""
import itertools
import re
import shlex
import subprocess

from . import branch_start, core

HEADING = 'No decision is saved on this branch yet. These were saved on the branches it was made from; check that they still hold here:'
MOST, WORDS, CHARS = 3, 60, 450  # decisions, and the room for all of them: a longer one is counted, never cut
ASKED = 8  # branches that Git is asked about, the newest saved first
_ROW = re.compile(r'([0-9a-f]{40,64})\t([^\t]*)@\{(\d+) [+-]\d{4}\}\t(.*)')
HEADS = ('main-worktree/HEAD', 'HEAD')  # a linked worktree has a log of its own; the main folder has the other one
_MOVE = re.compile(r'checkout: moving from (\S+) to (\S+)')
_RENAME = re.compile(r'Branch: renamed refs/heads/\S+ to refs/heads/(\S+)')
_COMMIT = re.compile(r'(?:commit|cherry-pick|revert|am)\b')
_REBASED = re.compile(r'rebase finished|(?:rebase|pull)\b[^:]*\(finish\)')


def _logs(repo, *refs):
    """{ref: its reflog, oldest entry first, as (commit, seconds, what Git noted)}, from one call; a ref that is gone has an empty one."""
    text = core.git_read(repo, 'reflog', 'show', '--ignore-missing', '--date=raw', '--format=%H%x09%gD%x09%gs', *refs, '--')
    logs = {ref: [] for ref in refs}
    for row in map(_ROW.fullmatch, reversed(text.splitlines())):
        if row and row[2] in logs: logs[row[2]].append((row[1], int(row[3]), row[4]))
    return logs


def _last_commits(rows, branch=''):
    """{branch: (seconds, commit)} of the last commit made on each branch; a rebase counts only after a commit."""
    here, last = branch or next((m[1] for m in (_MOVE.match(note) for _, _, note in rows) if m), ''), {}
    for commit, at, note in rows:
        moved = not branch and (_MOVE.match(note) or _RENAME.match(note))
        if moved: here = moved[moved.lastindex]
        elif here and (_COMMIT.match(note) or here in last and _REBASED.match(note)): last[here] = (at, commit)
    return last


def _made(repo, branch, own, head):
    """(the commit where the branch starts, when it was made, the names its source may have); ('', 0, ()) when Git noted none."""
    for commit, at, note in reversed(own):
        found = re.match(r'branch: (?:Created from|Reset to) (\S+)$', note)
        if not found: continue
        name = found[1]
        if name == 'HEAD':  # `git switch -c`: the move to it in the same moment names the branch before it
            name = next((m[1] for _, moved, line in reversed(head) if 0 <= moved - at <= 2 and (m := _MOVE.match(line)) and m[2] == branch), '')
        name = name.removeprefix('refs/heads/').removeprefix('refs/remotes/')
        remote = next((r for r in core.git_read(repo, 'remote').split() if name.startswith(r + '/')), '')
        return commit, at, tuple(n for n in (name, name[len(remote) + 1:] if remote else '') if n and n != branch)
    return '', 0, ()


_PRIVATE_WORD = re.compile(r'(?<!\S)/private(?![\w/.-])', re.I)  # at the start of a line that goes on with the decision; the lines are joined here


def _decisions(root, task_id):
    """What somebody saved as a decision in this task, newest first: no chat, no import, nothing private or replaced."""
    record = core.task_read(root, task_id)
    if record.get('conflicted'): return []
    handoff = core.section(core.strip_private(record['text']), 'Handoff')
    texts = core._decision_texts(re.sub(r'### Imported [^\n]*\n.*?(?:<!-- /ws:imported -->|\Z)', '', handoff, flags=re.S))
    return [text for text in map(core.plain_text, reversed(texts)) if text.strip() and not core.marked_private(text) and not _PRIVATE_WORD.search(text)]


def sources(root, repo, branch):
    """[(branch, task ID, what to know about its time or '', its decisions)]: the branch it was made from, then merged ones, the newest saved first."""
    try:
        logs = _logs(repo, *HEADS, f'refs/heads/{branch}')
        start, born, names = _made(repo, branch, logs[f'refs/heads/{branch}'], logs['HEAD'])
        if not start: return []
        metas = {}
        tasks = [t for t in core.task_list(root, metas) if t['branch'] and t['branch'] != branch and t['status'] != 'conflicted' and t['id'] in metas]
        parent = next((n for n in names if any(t['branch'] == n for t in tasks)), None)
        stamp = lambda t, *keys: getattr(core._last_save(metas[t['id']], keys), 'timestamp', lambda: 0)()
        order = sorted(tasks, key=lambda t: (t['branch'] == parent, stamp(t, 'remembered_at', 'checkpoint_at')), reverse=True)
        usable = ((t, said) for t in order if core.same_repository(root, t['id'], repo, metas[t['id']]) and (said := _decisions(root, t['id'])))
        chosen = list(itertools.islice(usable, ASKED))
        logs.update(_logs(repo, *(f'refs/heads/{t["branch"]}' for t, _ in chosen)))
        made, found = [_last_commits(logs[ref]) for ref in HEADS], []
        for task, decisions in chosen:
            if sum(len(source[3]) for source in found) >= MOST: break
            if sum(t['branch'] == task['branch'] for t in tasks) > 1:  # a name that was used again: only the one whose work is in this branch
                commit = metas[task['id']].get('checkpoint_commit')
                if not commit or core.git_read(repo, 'merge-base', commit, start).strip() != commit: continue
            if (name := task['branch']) == parent:  # deleted and made anew since: what was saved then is about other work
                if branch_start.came_later([row[1:] for row in logs[f'refs/heads/{name}']], name, born, stamp(task, 'remembered_at')): continue
            else:
                own = logs[f'refs/heads/{name}']  # gone with the branch; while it is there it knows every worktree
                last = _last_commits(own, name).get(name) if own else max((m[name] for m in made if name in m), default=None)
                if not last or core.git_read(repo, 'merge-base', last[1], start).strip() != last[1]: continue
            # The other branch can still be open: a decision saved there later may be about work that is not in this one.
            when = 'last decision newer than this branch' if stamp(task, 'remembered_at') > born + 1 else core.saved_age(metas[task['id']], '', '')
            found.append((task['branch'], task['id'], when, decisions))
        return found
    except (core.WsError, OSError, ValueError, TypeError, RuntimeError, subprocess.SubprocessError): return []  # optional: never costs a brief


def lines(found, most=MOST, mcp=False):
    """The text for a brief or a page: every line names the branch, a decision is whole or only counted."""
    shown, told, words, chars = [], set(), WORDS, CHARS
    for branch, task, when, decisions in found:
        name, left = core.redact(branch), 0
        for text in decisions:
            text = ' '.join(text.split())
            if text in told: continue
            if len(told) < most and len(text.split()) <= words and len(text) <= chars:
                shown.append(f'From branch {name}{f" ({when})" if when else ""}: {text}')
                told.add(text); words -= len(text.split()); chars -= len(text)
            else: left += 1
        if left: shown.append(f'(+{left} from branch {name}: {f"read_task tool, {task}" if mcp else f"ws task show {shlex.quote(task)}"})')
    return [HEADING, *shown] if shown else []


def add(text, found, words, chars, mcp=False):
    """`text` with as many of the decisions as the room left over holds; no line of `text` ever gives way."""
    from .resume import SAFETY
    lead = [text] if SAFETY in text else [text, SAFETY]  # saved words are never shown without it
    for most in range(MOST, 0, -1) if found else ():
        longer = '\n'.join((*lead, *lines(found, most, mcp)))
        if len(longer.split()) <= words and len(longer) < chars: return longer
    return text


def for_task(root, task_id, text, meta):
    """The sources for the open task of a checked-out branch on which nobody saved a decision yet; `text` is its whole record."""
    try:
        branch = meta.get('branch')
        if not branch or not meta.get('repo') or meta.get('status') == 'done' or core.conflicted(text) or not no_decision(text): return []
        repo = core.task_checkout(root, task_id, meta)
        return sources(root, repo, branch) if core.current_branch(repo) == branch else []
    except (core.WsError, OSError, ValueError, RuntimeError, subprocess.SubprocessError): return []


def for_branch(root):
    """The same where the next save makes or claims the task of the checked-out branch."""
    try:
        target = core._branch_task_target(root)
        if not target: return []
        repo, branch, task = target
        if core.task_path(root, task).exists():
            text = core.task_read(root, task)['text']
            return for_task(root, task, text, core.parse_meta(text))
        return [] if core._rename_candidate(root, repo, branch) else sources(root, repo, branch)  # a renamed branch keeps its own notes
    except (core.WsError, OSError, ValueError, RuntimeError, subprocess.SubprocessError): return []


def no_decision(text):
    """Whether nobody saved a decision in this record. A captured chat is none; what stands in <private> may be one."""
    handoff = core._drop_captured(core.section(text, 'Handoff'))
    return core.strip_private(handoff) == handoff and not core._decision_texts(handoff)
