"""Size-only, opt-in advice; never persist or replace a tool response."""
import json
from . import core


def _advice(size):
    message = f'That output was {size} bytes. If you need it again, save it to a file and run ws digest <file> instead of reading it back.'
    return {'hookSpecificOutput': {'hookEventName': 'PostToolUse', 'additionalContext': message}}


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
    if size <= 40000: return {}
    return _advice(size)
