"""Read-only list of what is waiting on a person: tasks in review or blocked, conflicted tasks and worker runs to review."""
import json
import re
from pathlib import Path

from . import core, workers
from .check_age import CheckAge, fold

LIMIT = 200  # characters of saved text per item, so the list stays short
OPEN_BOX = re.compile(r'^[ \t]*(?:>[ \t]*)*(?:[-*+]|\d+[.)])[ \t]+\[[ \t]?\]', re.M)  # every Markdown form of an unchecked box
FINISHED = ('done', 'finished', 'complete', 'completed', 'nothing', 'nothing left', 'nothing left to do', 'none')  # the whole next step


def _clip(text):
    text = ' '.join((text or '').split())
    return text if len(text) <= LIMIT else text[:LIMIT - 3].rstrip() + '...'


def _blockers(text):
    """The task template says 'None yet.'; that and 'None' mean no blocker was recorded."""
    return '' if (text or '').strip().lower().rstrip('.') in ('', 'none', 'none yet') else text


def _open(record):
    """Something in the record is not settled: an unchecked box anywhere, or text under Failures or Risks."""
    kept = [re.sub(r'<!--(?:(?!<!--).)*?-->', '', core.section(record, name), flags=re.S).strip() for name in ('Failures', 'Risks')]
    return bool(OPEN_BOX.search(record)) or any(_blockers(text) for text in kept)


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
    """Everything waiting on a person, oldest kind of wait first. Reads only; never changes task memory.

    A task in review whose whole next step says that it is finished is only named, unless something about it is open."""
    found, finished, check_age = [], [], CheckAge(root)
    for task in core.task_list(root):
        status, task_id = task['status'], task['id']
        if status == 'conflicted':
            found.append(dict(kind='conflict', id=task_id, title=task['title'], detail=core.conflict_hint(root, task_id),
                              command=f'ws task show {task_id}'))
        elif status in ('review', 'blocked'):
            try: record = core.task_read(root, task_id)['text']
            except core.WsError: record = None
            raw, sections = ({name: core.section(text, name) for name in ('Next action', 'Blockers', 'Evidence')} for text in (record or '', core.strip_private(record or '')))
            next_action = sections.get('Next action') or task['next']
            check = {'check': said} if (said := check_age(task_id, sections.get('Evidence', ''), task['branch'])) else {}
            if status == 'review':
                # whether it is finished is decided with the private parts, which are only not shown
                if ((raw['Next action'] or next_action).strip().lower().rstrip('.!') in FINISHED and not check and not _blockers(raw['Blockers'])
                        and record and not _open(record) and not check_age(task_id, raw['Evidence'], task['branch'])):
                    finished.append(dict(id=task_id, title=task['title']))
                    continue
                found.append(dict(kind='review', id=task_id, title=task['title'], detail=_clip(next_action),
                                  command=f'ws task show {task_id}', **check))
            else:
                found.append(dict(kind='blocked', id=task_id, title=task['title'], detail=_clip(_blockers(sections.get('Blockers')) or next_action),
                                  command=f'ws task show {task_id} --section Blockers', **check))
    for run in _worker_runs(root):
        reason = run.get('reason') or ''
        verb = _worker_verb(run)
        found.append(dict(kind='worker', id=run['id'], title=f"Worker run for {run.get('task', '?')}",
                          detail=_clip(reason or f"{len(run.get('changed') or [])} changed files"),
                          command=f"ws worker {verb} {run['id']}", action=verb))
    return {'count': len(found), 'items': found, **({'finished': finished} if finished else {})}


def text(report):
    finished = ['Finished and waiting for nothing: ' + ', '.join(f"{t['id']} {t['title']}" for t in report['finished'])] if report.get('finished') else []
    if not report['items']: return '\n'.join(['No pending reviews, blockers or worker requests.', *finished])
    labels = {'conflict': 'Conflict', 'review': 'Review', 'blocked': 'Blocked', 'worker': 'Worker review'}
    worker_labels = {'discard': 'Worker blocked', 'accept': 'Worker approved'}
    lines = [f"Needs you: {report['count']}"]
    folded, unsure = fold(report['items'])
    for item in report['items']:
        lines.append(f"- {worker_labels.get(item.get('action')) or labels[item['kind']]}: {item['id']} {item['title']}")
        if item['detail']: lines.append(f"  {item['detail']}")
        if item.get('check') and item['id'] not in folded: lines.append(f"  {item['check']}")
        lines.append(f"  Next: {item['command']}")
    return '\n'.join(lines + finished + ([unsure] if unsure else []))
