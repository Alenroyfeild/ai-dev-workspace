"""Read-only list of what is waiting on a person: tasks in review or blocked, conflicted tasks and worker runs to review."""
import json
from pathlib import Path

from . import core, workers

LIMIT = 200  # characters of saved text per item, so the list stays short


def _clip(text):
    text = ' '.join((text or '').split())
    return text if len(text) <= LIMIT else text[:LIMIT - 3].rstrip() + '...'


def _blockers(text):
    """The task template says 'None yet.'; that and 'None' mean no blocker was recorded."""
    return '' if (text or '').strip().lower().rstrip('.') in ('', 'none', 'none yet') else text


def _worker_runs(root):
    storage = Path(root).resolve() / '.ws' / 'workers'
    if not storage.is_dir() or core.is_link(storage.parent) or core.is_link(storage): return []
    runs = []
    for record in sorted(storage.glob('*/run.json')):
        if core.is_link(record.parent) or core.is_link(record): continue
        try: state = json.loads(core.retry_file_access(record.read_text, encoding='utf-8'))
        except (OSError, ValueError): continue
        if not isinstance(state, dict) or state.get('state') != 'needs-review' or state.get('id') != record.parent.name: continue
        runs.append(state)
    return runs


def _worker_verb(run):
    """Blocked runs can only be discarded; a run whose review matches its snapshot can be accepted (accept re-checks the reviewer)."""
    if run.get('blocked'): return 'discard'
    try: approved = isinstance(run.get('review'), dict) and run['review'].get('snapshot') == workers._snapshot(run)
    except core.WsError: approved = False
    return 'accept' if approved else 'review'


def items(root):
    """Everything waiting on a person, oldest kind of wait first. Reads only; never changes task memory."""
    found = []
    for task in core.task_list(root):
        status, task_id = task['status'], task['id']
        if status == 'conflicted':
            found.append(dict(kind='conflict', id=task_id, title=task['title'], detail=core.conflict_hint(task_id),
                              command=f'ws task show {task_id}'))
        elif status in ('review', 'blocked'):
            try: sections = core.task_read(root, task_id, ['Next action', 'Blockers'])['sections']
            except core.WsError: sections = {}
            next_action = sections.get('Next action') or task['next']
            if status == 'review':
                found.append(dict(kind='review', id=task_id, title=task['title'], detail=_clip(next_action),
                                  command=f'ws task show {task_id}'))
            else:
                found.append(dict(kind='blocked', id=task_id, title=task['title'], detail=_clip(_blockers(sections.get('Blockers')) or next_action),
                                  command=f'ws task show {task_id} --section Blockers'))
    for run in _worker_runs(root):
        reason = run.get('reason') or ''
        verb = _worker_verb(run)
        found.append(dict(kind='worker', id=run['id'], title=f"Worker run for {run.get('task', '?')}",
                          detail=_clip(reason or f"{len(run.get('changed') or [])} changed files"),
                          command=f"ws worker {verb} {run['id']}", action=verb))
    return {'count': len(found), 'items': found}


def text(report):
    if not report['items']: return 'Nothing needs you.'
    labels = {'conflict': 'Conflict', 'review': 'Review', 'blocked': 'Blocked', 'worker': 'Worker review'}
    worker_labels = {'discard': 'Worker blocked', 'accept': 'Worker approved'}
    lines = [f"Needs you: {report['count']}"]
    for item in report['items']:
        lines.append(f"- {worker_labels.get(item.get('action')) or labels[item['kind']]}: {item['id']} {item['title']}")
        if item['detail']: lines.append(f"  {item['detail']}")
        lines.append(f"  Next: {item['command']}")
    return '\n'.join(lines)
