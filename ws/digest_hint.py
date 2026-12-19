"""Size-only, opt-in advice; never persist or replace a tool response."""
import json
import time
from pathlib import Path
from . import core

READ_CAP = 300  # remembered reads per session; the oldest are dropped first
STATE_DAYS = 14  # per-session state files older than this are removed when a new one is created


def _context(message):
    return {'hookSpecificOutput': {'hookEventName': 'PostToolUse', 'additionalContext': message}}


def _advice(size):
    return _context(f'Tool output is {size} bytes. If it is saved in a workspace or linked repo file, use ws digest <file> or the digest_file MCP tool before rereading the full output.')


def _prune(directory):
    cutoff = time.time() - STATE_DAYS * 86400
    for old in directory.glob('*.json'):
        try:
            if old.stat().st_mtime < cutoff: old.unlink()
        except OSError: pass
    for old in directory.glob('*.lock'):  # flock never touches a lock's mtime: only drop one whose state file is gone
        try:
            if not old.with_suffix('.json').exists() and old.stat().st_mtime < cutoff: old.unlink()
        except OSError: pass


def _repeat_read(root, payload):
    """Path of a file the assistant already read, unchanged, in this session; '' otherwise. Best effort, never raises.
    State: the discipline pack's per-session file, key 'reads' (hashed path/offset/limit -> mtime_ns, size); no path is stored."""
    try:
        session, tool_input = payload.get('session_id'), payload.get('tool_input')
        if payload.get('tool_name') != 'Read' or not isinstance(session, str) or not session or not isinstance(tool_input, dict): return ''
        name = tool_input.get('file_path')
        if not isinstance(name, str) or not name: return ''
        resolved = Path(name).resolve()
        info = resolved.stat()
        stamp = [info.st_mtime_ns, info.st_size]
        key = core.digest_text(f'{resolved}\0{tool_input.get("offset")}\0{tool_input.get("limit")}')[:16]
        path = core.inside(Path(root) / '.ws' / 'discipline' / (core.digest_text(session)[:16] + '.json'), [Path(root)])
        with core.state_lock(path):
            try: state = json.loads(core.retry_file_access(path.read_text, encoding='utf-8'))
            except (OSError, ValueError): state = {}
            if not isinstance(state, dict): state = {}
            reads = state.get('reads')
            if not isinstance(reads, dict): reads = {}
            newest = bool(reads) and next(reversed(reads)) == key
            if newest and reads[key] == stamp: return str(resolved)  # nothing to record: skip the write (an fsync) on a plain repeat
            seen = reads.pop(key, None)  # re-inserted below so the newest read is last
            reads[key] = stamp
            while len(reads) > READ_CAP: reads.pop(next(iter(reads)))
            state['reads'] = reads
            fresh = not path.exists()
            path.parent.mkdir(parents=True, exist_ok=True)
            if fresh: _prune(path.parent)
            core.atomic_write(path, json.dumps(state) + '\n')
            return str(resolved) if seen == stamp else ''
    except (OSError, ValueError, TypeError, RuntimeError, RecursionError, core.WsError): return ''


def oversize(root, limit):
    """Hint for stdin beyond the read limit: unparseable, but its size alone is the signal."""
    packs = core.config(root).get('packs', [])
    return _advice(f'over {limit}') if isinstance(packs, list) and 'digest' in packs else {}


def hook(root, payload):
    packs = core.config(root).get('packs', [])
    if not isinstance(packs, list) or 'digest' not in packs or not isinstance(payload, dict): return {}
    if payload.get('hook_event_name') != 'PostToolUse' or 'tool_response' not in payload: return {}
    response = payload['tool_response']
    text = response if isinstance(response, str) else json.dumps(response, ensure_ascii=False, separators=(',', ':'))
    size = len(text.encode('utf-8'))
    again = _repeat_read(root, payload)
    parts = []
    if again: parts.append(f'You already read {again} in this session and it has not changed since; if it is still in your context, reuse it, or run ws digest <file> for a summary.')
    if size > 40000: parts.append(_advice(size)['hookSpecificOutput']['additionalContext'])
    return _context(' '.join(parts)) if parts else {}
