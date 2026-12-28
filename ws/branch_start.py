"""Whether saved notes belong to the branch that is checked out, or to an earlier one with the same name.

A task names its branch, and a name can be used again: merged, deleted, made anew. Git's own log on this computer says when a
branch was made and from what. A branch that was renamed, reset, rebased or left for a while keeps its log, and one that was
fetched again has the name of the server's branch: their notes are their own. One that was made from a commit ID or a copy may
be the old one brought back: Git cannot tell, and the output says so. No note is ever left out here."""
import re
import shlex
import subprocess

from . import core

EARLIER, UNSURE, RENAMED = 'earlier', 'unsure', 'renamed'
ABOUT = {EARLIER: 'holds notes from an earlier branch with this name', UNSURE: 'saved before this branch was made; may be from an earlier one',
         RENAMED: 'holds notes from an earlier branch with the old name of this one', '': ''}
KEY = 'earlier_branch'  # in the task's header once somebody saved on the new branch: `kept`, the notes of both stand there (`renamed` once the new one got another name); `closed`, it was finished first
_ROW = re.compile(r'[^\t]*@\{(\d+)\}\t(.*)')
_NAMED = re.compile(r'Branch: (?:renamed|copied) refs/heads/(.+) to refs/heads/(.+)')
_CREATED = re.compile(r'branch: Created from (.+)')
_COMMIT_ID = re.compile(r'[0-9a-f]{7,64}(?![\w/.-])')


def _log(repo, *what):
    """(seconds, what Git noted) of a reflog, the oldest first; [] when there is none."""
    rows = map(_ROW.fullmatch, core.git_read(repo, 'log', '-g', '--date=unix', '--format=%gd%x09%gs', *what, '--').splitlines())
    return [(int(row[1]), row[2]) for row in rows if row][::-1]


def _names(rows, branch):
    """([(since when, name)] of the branch with this log, the oldest first; the name it was made with). A rename takes the log along, and what
    stands before a copy belongs to the branch that was copied."""
    moves = [(at, m[2], m[1]) for at, note in rows if (m := _NAMED.fullmatch(note))]; made = moves[0][2] if moves else branch
    copies = [at for at, note in rows if note.startswith('Branch: copied ')]
    return [(at, name) for at, name in [(rows[0][0], made), *(move[:2] for move in moves)] if not copies or at >= copies[-1]], made


def _name_at(names, when):
    return next((name for at, name in reversed(names) if at < when), '')


def _without_branch(repo, when):
    """Whether no branch was checked out at that time: the last move before it went to a commit, or to a branch that is gone."""
    moves = [m[1] for at, note in _log(repo, 'HEAD') if at <= when and (m := re.fullmatch(r'checkout: moving from \S+ to (\S+)', note))]
    return bool(moves) and not core.git_read(repo, 'rev-parse', '--verify', '--quiet', f'refs/heads/{moves[-1]}')


def begun(repo, branch, saved):
    """(when `branch` got its name; whether it was made as a new branch then). (0, False): Git does not say, it is the server's branch of that name, or the last save (`saved`) came later."""
    rows, name = _log(repo, f'refs/heads/{branch}'), branch
    if not rows: return 0, False
    names, first = _names(rows, branch); at = next((at for at, name in reversed(names) if name == branch), 0)
    if not at or _name_at(names, saved) == branch: return 0, False
    made, note = rows[0]
    created = _CREATED.fullmatch(note)
    if not created: return (at, False) if not note else (0, False)  # a tool that says nothing; fetched, a first commit, a clone or the rest of an expired log
    source = created[1]
    if source.partition('/')[2] == name or source.startswith('refs/remotes/') and source.endswith(f'/{name}'): return 0, False
    if source == 'HEAD':  # without a branch checked out, that was a commit
        source = next((m[1] for when, moved in _log(repo, '-F', f'--grep-reflog= to {first}', 'HEAD') if abs(when - made) <= 2
                       and (m := re.fullmatch(rf'checkout: moving from (\S+) to {re.escape(first)}', moved))), source)
    lost = source == 'HEAD' and _without_branch(repo, made)
    back = (lost or _COMMIT_ID.match(source) or '@{' in source or source.endswith('_HEAD') or source == name
            or any(note.startswith('Branch: copied ') for _, note in rows))
    return at, not back


def made_again(repo, branch, meta):
    """Whether another branch has this name now and had it when the task was saved."""
    saved = core._last_save(meta, ('remembered_at', 'checkpoint_at'))
    try: rows = _log(repo, f'refs/heads/{branch}')
    except (OSError, ValueError, subprocess.SubprocessError): return False  # no branch of this name
    if not rows or not saved: return False
    names = _names(rows, branch)[0]  # where capitals do not count, `Fix` finds the log of the branch that is called `fix` now
    return names[-1][1] == branch and _name_at(names, saved.timestamp()) == branch


def came_later(rows, branch, born, saved):
    """Whether the branch with this log got its name after `born`, and `saved` is a save since then."""
    since = next((at for at, name in reversed(_names(rows, branch)[0]) if name == branch), 0) if rows else 0
    return born < since <= saved


def _was_on(root, task_id, repo, branch, saved, before):
    """Whether the branch was there when the task was saved. A task can also be written for a branch that is still to be made."""
    if re.fullmatch(r'BR-[0-9a-f]{10}', task_id): return True  # only made on the checked-out branch
    from . import handover
    if 0 < handover.last(root, task=task_id).get('at', 0) < before: return True  # a session start there named it, and the next one replaces that
    moves = [m[1] for at, note in _log(repo, 'HEAD') if at <= saved and (m := re.fullmatch(r'checkout: moving from \S+ to (\S+)', note))]
    return moves[-1:] == [branch]


def verdict(root, task_id, meta):
    """EARLIER, RENAMED: the task holds notes from an earlier branch with this name, or with the one before a rename. UNSURE: they are older than the branch, and Git cannot tell. '': its own."""
    if meta.get(KEY) and meta.get('branch'): return RENAMED if meta[KEY] == RENAMED else EARLIER
    return older(root, task_id, meta)


def at_save(root, task_id, meta, done=False, again=False):
    """What a save adds to the task's header, so that the line does not end while the old notes still stand there. `done`: the task
    is finished with this save, before anything else was saved on the new branch, so the next save there gets a task of its own.
    When Git cannot tell, only a task that was done before counts (`again`; the refused save names that step): a first `done` may be the end of this very work."""
    said = older(root, task_id, meta)
    if done: return {KEY: 'closed'} if said == EARLIER or said and again else {}
    return {KEY: 'kept'} if said == EARLIER or meta.get(KEY) == 'closed' else {}


def finished(root, task_id, meta, here=None):
    """Whether this is the finished task of an earlier branch with this name: it stays as it is, and the new branch gets its own."""
    return meta.get('status') == 'done' and (meta.get(KEY) == 'closed' or older(root, task_id, meta, here) == EARLIER)


def taken(root, task_id, repo, branch):
    """Whether an ID made from the name of this branch belongs to another one: an earlier one, or one that was renamed since."""
    try: meta = core.task_read(root, task_id, ['Objective'])['meta']
    except (core.WsError, OSError): return False
    return bool(meta.get('branch')) and (meta['branch'] != branch or finished(root, task_id, meta, repo))


def pointer(root, mcp=False):
    """The line for a new branch without notes, or with older ones: where the finished work of the earlier ones with its name is, or the notes from before a rename; '' when there is none."""
    try:
        here = core._branch_here(root)
        branch, metas = core.current_branch(here) if here else '', {}
        tasks = [t['id'] for t in core.task_list(root, metas) if branch and t['branch'] == branch and t['status'] == 'done' and t['id'] in metas
                 and not core._another_project(root, t['id'], here, metas[t['id']]) and finished(root, t['id'], metas[t['id']], here)]
        newest = max(tasks, key=lambda i: metas[i].get('checkpoint_at', ''), default='')
        kept = core._rename_candidate(root, here, branch, again=True) if branch and not newest else None
        if kept and metas.get(kept[1], {}).get(KEY):  # the save on the new branch found notes of an earlier one there
            return f'This branch was renamed from {kept[0]}. Its earlier notes are in the task of the new {kept[0]}: {f"read_task tool, {kept[1]}" if mcp else f"ws resume {shlex.quote(kept[1])}"}'
        moved = core._rename_candidate(root, here, branch) if branch and not newest and any(meta.get('branch') == branch for meta in metas.values()) else None
        if moved:  # it was renamed to a name that has a task already, so that one shows and its own notes would be gone without a word
            return f'This branch was renamed from {moved[0]}. What was saved there is in another task: {f"read_task tool, {moved[1]}" if mcp else f"ws resume {shlex.quote(moved[1])}"}'
        return newest and f'Finished on an earlier branch with this name: {f"read_task tool, {newest}" if mcp else f"ws task show {shlex.quote(newest)}"}'
    except (core.WsError, OSError, ValueError, TypeError, RuntimeError, subprocess.SubprocessError): return ''


def older(root, task_id, meta, here=None):
    """The same for a task on which nobody saved since the branch was made; '' once somebody did."""
    try:
        if not (branch := meta.get('branch')) or not meta.get('repo'): return ''
        saved = core._last_save(meta, ('remembered_at', 'checkpoint_at', 'updated'))  # a claim saves nothing, and the start of a session makes one
        if not saved: return ''
        if meta.get('claimed_by') and not core._local_claim_matches(root, task_id, meta): return ''  # another computer's branch
        repo = core.task_checkout(root, task_id, meta, here); at, new = begun(repo, branch, saved.timestamp())
        if not at: return ''
        if saved.timestamp() == at:  # in one second nothing shows what came first; a task that was claimed before is older, one that followed a rename just now is not
            claimed = core._last_save(meta, ('claimed_at',))
            if not claimed or claimed.timestamp() >= at or saved != core._last_save(meta, ('remembered_at', 'checkpoint_at')): return ''
            new = False
        from . import closed_followup
        record = core.task_read(root, task_id)
        title = re.search(r'^# (.+)$', record['text'], re.M)
        if closed_followup.empty_branch(root, {'id': task_id, 'branch': branch, 'status': meta.get('status'), 'title': title[1] if title else ''}, include_start=True): return ''
        return EARLIER if new and _was_on(root, task_id, repo, branch, saved.timestamp(), at) else UNSURE
    except (core.WsError, OSError, ValueError, TypeError, RuntimeError, subprocess.SubprocessError): return ''
