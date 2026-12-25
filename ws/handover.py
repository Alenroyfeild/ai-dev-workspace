"""Local record of when a hook handed the brief to each assistant: client, time, task ID, ws version, a digest of the
checkout and branch, and which parts the task record had, so the next start notices a loss. Handed over is not read by the model."""
import datetime
import json
import os
import tempfile
import time
from . import core

KEEP = 32
LABELS = {'claude': 'Claude Code', 'codex': 'Codex', 'cursor': 'Cursor', 'vscode': 'VS Code', 'gemini': 'Gemini', 'antigravity': 'Antigravity'}


def _folder(root):
    """The record folder, or None when a link leads elsewhere."""
    folder = root / '.ws' / 'handover'
    return None if core.is_link(folder) or core.is_link(folder.parent) else folder


def record(root, client, task, more=None):
    """One file per client and task, replaced atomically without a lock. Never raises: the brief is already printed."""
    try:
        folder = _folder(root)
        if folder is None or client not in LABELS: return
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f'{client}-{core.digest_text(task)[:16]}.json'
        now = time.time()
        row = {**(more or {}), 'client': client, 'task': task, 'at': int(now), 'exact': now, 'ws': core.kit_meta()['version']}
        handle, temporary = tempfile.mkstemp(suffix='.tmp', dir=folder)
        try:
            with os.fdopen(handle, 'w', encoding='utf-8') as stream: json.dump(row, stream)
            os.replace(temporary, path)  # no retry and no fsync: a lost receipt is better than a slow hook
        finally:
            if os.path.exists(temporary): os.unlink(temporary)
        old = [p for p in folder.glob('*.json') if p != path]
        if len(old) >= KEEP:
            for stale in sorted(old, key=lambda p: p.stat().st_mtime, reverse=True)[KEEP - 1:]: stale.unlink()
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        pass


def _entries(root):
    """(valid rows, clients with a damaged file, whether the folder itself cannot be read)."""
    rows, damaged = [], set()
    try:
        folder = _folder(root)
        if folder is None: return rows, damaged, True
        names = os.listdir(folder)
    except FileNotFoundError:
        return rows, damaged, False
    except OSError:
        return rows, damaged, True
    for name in names:
        client = name.split('-', 1)[0]
        if client not in LABELS or not name.endswith('.json'): continue
        try:
            path = folder / name
            if core.is_link(path) or not path.is_file(): raise ValueError('Not a regular file')
            with path.open('rb') as stream: row = json.loads(stream.read(1024).decode('utf-8'))
            task, at, version = row['task'], row['at'], row['ws']
            if (row['client'] != client or type(at) is not int or not 0 < at < 10 ** 11 or not isinstance(version, str)
                    or not isinstance(task, str) or task and not core.ID_RE.fullmatch(task)): raise ValueError('Invalid record')
            exact = row.get('exact')  # two starts can share a second
            rows.append({**{k: row[k] for k in ('place', 'parts', 'seen') if k in row}, 'client': client, 'task': task, 'at': at, 'ws': version,
                         'exact': exact if type(exact) is float and at <= exact < at + 1 else at})
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            damaged.add(client)
    return rows, damaged, False


def last(root, **match):
    """The newest record with these values that a start compares with; {} when there is none."""
    rows = [r for r in _entries(root)[0] if 'parts' in r and all(r.get(k) == v for k, v in match.items())]
    return max(rows, key=lambda r: r['exact'], default={})


def _connected(root):
    """Assistants chosen for this workspace or a started repo, or connected by MCP."""
    from . import repo
    found = set()
    try:
        chosen = core.config(root).get('assistants', [])
        found.update(c for c in chosen if isinstance(c, str))
    except (core.WsError, OSError, ValueError, TypeError, AttributeError): pass
    try:
        for project in core.read_roots(root)[1:]:
            try:
                if (project / repo.LINK).is_file(): found.update(repo.load(project).get('assistants', ['claude', 'codex']))
            except (core.WsError, OSError, ValueError, TypeError): continue
    except (core.WsError, OSError, ValueError, TypeError): pass
    for client in LABELS:
        try:
            if core.client_connected(root, client): found.add(client)
        except (core.WsError, OSError, ValueError, TypeError, AttributeError): continue
    return found


def _notes_newer(root, row, now):
    """A strictly later meaningful save for the recorded task, never a claim of assistant awareness."""
    if not row['task'] or row['exact'] > now: return False
    try:
        task = core.task_read(root, row['task'], ['Next action'])
        meta = task['meta']
        if task.get('conflicted') or meta.get('id') != row['task'] or meta.get('status') not in core.STATUSES or meta.get('status') == 'done':
            return False
        automatic = task['sections']['Next action'].strip() == core.BRANCH_NEXT and meta.get('checkpoint_count') == '1'
        saved = core._last_save(meta, ('remembered_at',) if automatic else ('remembered_at', 'checkpoint_at'))
        # Older receipts without subsecond precision cannot establish an ordering within that second.
        handed = row['exact'] if type(row['exact']) is float else row['at'] + 1
        return bool(saved and handed < saved.timestamp() <= now)
    except (core.WsError, OSError, ValueError, TypeError, OverflowError):
        return False


def _later_assistant(root, row, rows, now):
    """Another assistant's later receipt for the same task, followed by a meaningful save."""
    if not row['task'] or row['exact'] > now: return ''
    handed = row['exact'] if type(row['exact']) is float else row['at'] + 1
    later = max((r for r in rows if r['client'] != row['client'] and r['task'] == row['task']
                 and handed < r['exact'] <= now), key=lambda r: r['exact'], default=None)
    return later['client'] if later and _notes_newer(root, later, now) else ''


def stale_line(handovers):
    return ' '.join(f"{LABELS[item['later_client']]} got the brief of {item['task']} after {LABELS[client]} did, "
                    f"and notes were saved since. For {LABELS[client]}, start a new session or run `ws brief` there."
                    for client, item in handovers.items() if item.get('notes_newer'))


def report(root, *, compare_notes=False):
    """Per connected assistant: the newest hand-over, or why there is none to show."""
    rows, damaged, unreadable = _entries(root)
    now = time.time()
    soon = now + 60
    # An entry dated ahead of this clock (it was set back since) ranks after every real one.
    rows.sort(key=lambda r: (r['at'] <= soon, r['exact']), reverse=True)
    connected = _connected(root) | {r['client'] for r in rows} | damaged
    result = {}
    for client in LABELS:
        if client not in connected: continue
        mine_rows = [r for r in rows if r['client'] == client]
        mine = [{'task': r['task'], 'at': datetime.datetime.fromtimestamp(r['at'], datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
                 'ws_version': r['ws']} for r in mine_rows]
        if mine:
            result[client] = {'state': 'recorded', **mine[0], 'other_tasks': [r for r in mine[1:] if r['task']][:2]}
            if compare_notes and (later := _later_assistant(root, mine_rows[0], rows, now)):
                result[client].update(notes_newer=True, later_client=later)
        else: result[client] = {'state': 'unreadable' if unreadable or client in damaged else 'none'}
    return result


def _age(stamp):
    seconds = time.time() - datetime.datetime.fromisoformat(stamp.replace('Z', '+00:00')).timestamp()
    if seconds < -60: return "(dated ahead of this computer's clock)"
    if seconds < 60: return 'just now'
    for size, unit in ((86400, 'd'), (3600, 'h'), (60, 'min')):
        if seconds >= size: return f'{int(seconds // size)} {unit} ago'


def lines(handovers):
    out = []
    for client, item in handovers.items():
        label = LABELS[client]
        if item['state'] == 'none': out.append(f'{label}: no brief hand-over recorded yet; the next session start records one')
        elif item['state'] == 'unreadable': out.append(f'{label}: unknown; the local hand-over record cannot be read')
        else:
            line = f"{label}: brief handed over {_age(item['at'])} " + (f"for task {item['task']}" if item['task'] else 'with no task selected')
            others = ', '.join(f"{row['task']} {_age(row['at'])}" for row in item['other_tasks'])
            out.append(line + (f' (also {others})' if others else ''))
    return out
