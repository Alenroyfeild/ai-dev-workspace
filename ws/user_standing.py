"""Local, user-scoped standing rules, independent of any workspace."""
import json
import os
from pathlib import Path

from . import core


def _directory():
    configured = os.environ.get('XDG_CONFIG_HOME')
    if not configured and core.WINDOWS:
        configured = os.environ.get('APPDATA')
    base = Path(configured).expanduser() if configured else Path.home() / '.config'
    if not base.is_absolute():
        raise core.WsError('The user config directory must be an absolute path.')
    path = base / 'ai-dev-workspace'
    # Refuse existing repo/workspace ancestors; a user-level file must never land in either.
    resolved = path.resolve()
    for parent in (resolved, *resolved.parents):
        if (parent / '.git').exists() or (parent / 'workspace.json').is_file():
            raise core.WsError('The user config directory must be outside repos and workspaces.')
    for part in (base, path, path / 'standing-rules.json', path / '.ws', path / '.ws/lock'):
        if core.is_link(part):
            raise core.WsError('The user config directory and rule file must not be symlinks.')
    return path


def list_rules():
    path = _directory() / 'standing-rules.json'
    if not path.exists(): return []
    try:
        value = json.loads(core.read_exact(path))
    except (ValueError, OSError) as exc:
        raise core.WsError('Cannot read user standing rules; check the user config file.') from exc
    if not isinstance(value, list) or any(not isinstance(rule, str) for rule in value):
        raise core.WsError('Invalid user standing rules; check the user config file.')
    return [core.plain_text(rule) for rule in value]


def add(text):
    text = ' '.join(core.plain_text(text).split())
    if len(text) < 10: raise core.WsError('Write the lesson as: what happened → rule.')
    if len(text.split()) > core.STANDING_MAX_WORDS:
        raise core.WsError(f'A standing rule must fit in {core.STANDING_MAX_WORDS} words.')
    directory = _directory()
    directory.mkdir(parents=True, exist_ok=True)
    with core.lock(directory):
        _directory()
        rules = list_rules()
        if len(rules) >= core.STANDING_MAX_RULES:
            raise core.WsError(f'At most {core.STANDING_MAX_RULES} user standing rules.')
        if sum(len(rule.split()) for rule in rules) + len(text.split()) > core.STANDING_TOTAL_WORDS:
            raise core.WsError(f'User standing rules share {core.STANDING_TOTAL_WORDS} words.')
        rules.append(text)
        core.atomic_write(directory / 'standing-rules.json', json.dumps(rules, ensure_ascii=False, indent=2) + '\n')
    return {'added': True}


def remove(number):
    directory = _directory()
    if not directory.is_dir(): raise core.WsError('No user standing rules to remove.')
    with core.lock(directory):
        _directory()
        rules = list_rules()
        if type(number) is not int or not 1 <= number <= len(rules):
            raise core.WsError(f'Rule number must be between 1 and {len(rules)}.')
        del rules[number - 1]
        core.atomic_write(directory / 'standing-rules.json', json.dumps(rules, ensure_ascii=False, indent=2) + '\n')
    return {'removed': True}


def brief_fields(repo_rules):
    """Select whole user-first rules within the shared brief limits.

    Return None when there are no user rules so callers can keep legacy rendering.
    """
    user_rules = list_rules()
    if not user_rules: return None
    rules = user_rules + list(repo_rules)
    def select(budget):
        fields, used = [], 0
        for rule in rules:
            words = len(rule.split())
            if not words or words > core.STANDING_MAX_WORDS or used + words > budget or len(fields) >= core.STANDING_MAX_RULES:
                continue
            fields.append(('Standing rule:', rule, words))
            used += words
        return fields
    fields = select(core.STANDING_TOTAL_WORDS)
    if len(fields) < len(rules):
        # Reserve the pointer inside the same shared word budget before selecting again.
        pointer_words = len('+1 standing rules: ws lesson list'.split())
        fields = select(core.STANDING_TOTAL_WORDS - pointer_words)
        omitted = len(rules) - len(fields)
        fields.append(('', f'+{omitted} standing rules: ws lesson list', pointer_words))
    return fields
