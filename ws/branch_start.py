"""Whether saved notes belong to the branch that is checked out, or to an earlier one with the same name.

A task names its branch, and a name can be used again: merged, deleted, made anew. Git's own log on this computer says when a
branch was made and from what. A branch that was renamed, reset, rebased or left for a while keeps its log, and one that was
fetched again has the name of the server's branch: their notes are their own. One that was made from a commit ID or a copy may
be the old one brought back: Git cannot tell, and the output says so. No note is ever left out here."""
import re
import subprocess

from . import core

EARLIER, UNSURE = 'earlier', 'unsure'
ABOUT = {EARLIER: 'holds notes from an earlier branch with this name', UNSURE: 'saved before this branch was made; may be from an earlier one', '': ''}
KEY = 'earlier_branch'  # in the task's header once somebody saved on the new branch: `kept`, the notes of both stand there
_ROW = re.compile(r'[^\t]*@\{(\d+)\}\t(.*)')
_NAMED = re.compile(r'Branch: (?:renamed|copied) refs/heads/(.+) to refs/heads/(.+)')
_CREATED = re.compile(r'branch: Created from (.+)')
_COMMIT_ID = re.compile(r'[0-9a-f]{7,64}(?![\w/.-])')


def _log(repo, *what):
    """(seconds, what Git noted) of a reflog, the oldest first; [] when there is none."""
    rows = map(_ROW.fullmatch, core.git_read(repo, 'log', '-g', '--date=unix', '--format=%gd%x09%gs', *what, '--').splitlines())
    return [(int(row[1]), row[2]) for row in rows if row][::-1]


def begun(repo, branch, saved):
    """(when `branch` got its name; whether it was made as a new branch then). (0, False): Git does not say, it is the server's branch of that name, or the last save (`saved`) came later."""
    rows, name = _log(repo, f'refs/heads/{branch}'), branch
    if not rows: return 0, False
    names = [(at, m[1], m[2]) for at, note in rows if (m := _NAMED.fullmatch(note))]
    first = names[0][1] if names else branch
    at = rows[0][0] if first == name else next((at for at, _, new in names if new == name), 0)
    if saved > at: return 0, False
    made, note = rows[0]
    created = _CREATED.fullmatch(note)
    if not created: return (at, False) if not note else (0, False)  # a tool that says nothing; fetched, a first commit, a clone or the rest of an expired log
    source = created[1]
    if source.partition('/')[2] == name or source.startswith('refs/remotes/') and source.endswith(f'/{name}'): return 0, False
    if source == 'HEAD':  # without a branch checked out, that was a commit
        source = next((m[1] for when, moved in _log(repo, '-F', f'--grep-reflog= to {first}', 'HEAD') if abs(when - made) <= 2
                       and (m := re.fullmatch(rf'checkout: moving from (\S+) to {re.escape(first)}', moved))), source)
    back = (_COMMIT_ID.match(source) or '@{' in source or source.endswith('_HEAD') or source == name
            or any(note.startswith('Branch: copied ') for _, note in rows))
    return at, not back


def _was_on(root, task_id, before):
    """Whether ws itself saw this task on its branch before then. A task can also be written for a branch that is still to be made."""
    if re.fullmatch(r'BR-[0-9a-f]{10}', task_id): return True  # only made on the checked-out branch
    from . import handover
    return 0 < handover.last(root, task=task_id).get('at', 0) < before  # a session start there named it


def verdict(root, task_id, meta):
    """EARLIER: the task holds notes from an earlier branch with this name. UNSURE: they are older than the branch, and Git cannot tell. '': its own."""
    return EARLIER if meta.get(KEY) and meta.get('branch') else older(root, task_id, meta)


def at_save(root, task_id, meta):
    """What a save adds to the task's header, so that the line does not end while the old notes still stand there."""
    return {KEY: 'kept'} if older(root, task_id, meta) == EARLIER else {}


def older(root, task_id, meta):
    """The same for a task on which nobody saved since the branch was made; '' once somebody did."""
    try:
        if not (branch := meta.get('branch')) or not meta.get('repo'): return ''
        saved = core._last_save(meta, ('remembered_at', 'checkpoint_at', 'claimed_at', 'updated'))
        if not saved: return ''
        if meta.get('claimed_by') and not core._local_claim_matches(root, task_id, meta): return ''  # another computer's branch
        at, new = begun(core.task_checkout(root, task_id, meta), branch, saved.timestamp())
        if not at: return ''
        if saved.timestamp() == at:  # in one second nothing shows what came first; a task that was claimed before is older, one that followed a rename just now is not
            claimed = core._last_save(meta, ('claimed_at',))
            if not claimed or claimed.timestamp() >= at or saved != core._last_save(meta, ('remembered_at', 'checkpoint_at')): return ''
            new = False
        from . import closed_followup
        record = core.task_read(root, task_id)
        title = re.search(r'^# (.+)$', record['text'], re.M)
        if closed_followup.empty_branch(root, {'id': task_id, 'branch': branch, 'status': meta.get('status'), 'title': title[1] if title else ''}, include_start=True): return ''
        return EARLIER if new and _was_on(root, task_id, at) else UNSURE
    except (core.WsError, OSError, ValueError, TypeError, RuntimeError, subprocess.SubprocessError): return ''
