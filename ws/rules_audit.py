"""Broad allow rules that apply to every project, for `ws doctor`: Codex "always allow" lines and Claude user permissions."""
import json
import os
import re
from pathlib import Path

from . import core

# The line Codex appends to $CODEX_HOME/rules/default.rules when the user picks "always allow"; hand-written rules are left alone.
AMEND = re.compile(r'^\s*prefix_rule\(\s*pattern\s*=\s*(\[.*\])\s*(?:,\s*decision\s*=\s*"([a-z-]+)"\s*)?\)\s*$')
BASH = re.compile(r'^Bash(?:\((.*)\))?$')
LONG = 5  # tokens; an allow this specific was usually approved for one command in one project
LIMIT = 10
RULE_CHARS = 200


def _why(tokens):
    if tokens == ['git']: return 'lets the assistant run every git command, push included'
    if tokens[:2] == ['git', 'push']: return 'lets the assistant push'
    if tokens[:2] == ['git', 'clone']: return 'lets the assistant clone any repository'
    if len(tokens) >= LONG or any(t.startswith(('/', '~')) or re.match(r'^[A-Za-z]:[\\/]', t) for t in tokens[1:]):
        return 'looks like a one-off command'
    return ''


def _shown(rule):
    """Rule text safe to print or paste: secrets redacted, terminal controls removed, long rules shortened."""
    rule = core.redact(core.strip_terminal(rule))  # strip first: an escape sequence inside a token must not split it past redaction
    return rule if len(rule) <= RULE_CHARS else rule[:RULE_CHARS] + '...'


def _codex(home):
    found = []
    try: paths = sorted((home / 'rules').glob('*.rules')) if (home / 'rules').is_dir() else []
    except OSError: return []  # an unreadable CODEX_HOME must not stop doctor
    for path in paths:
        try: lines = path.read_text(encoding='utf-8-sig', errors='replace').splitlines()
        except OSError: continue
        for line in lines:
            match = AMEND.match(line)
            if not match or (match.group(2) or 'allow') != 'allow': continue
            try: tokens = json.loads(match.group(1))
            except (ValueError, RecursionError): continue  # RecursionError: absurdly nested JSON must not stop doctor
            if not isinstance(tokens, list) or not all(isinstance(t, str) for t in tokens): continue  # alternatives: not an amend line
            why = _why(tokens)
            if why: found.append(dict(client='codex', file=str(path), rule=_shown(line.strip()), why=why))
    return found


def _claude(directory):
    path = directory / 'settings.json'
    try: allow = json.loads(path.read_text(encoding='utf-8-sig')).get('permissions', {}).get('allow', [])  # -sig: Windows editors may add a BOM
    except (OSError, ValueError, AttributeError, RecursionError): return []
    found = []
    for entry in allow if isinstance(allow, list) else []:
        match = BASH.match(entry) if isinstance(entry, str) else None
        if not match: continue
        spec = (match.group(1) or '').strip()
        spec = spec[:-2] if spec.endswith(':*') else spec.rstrip('*').strip()
        why = 'lets the assistant run every shell command' if not spec else _why(spec.split())
        if why: found.append(dict(client='claude', file=str(path), rule=_shown(entry), why=why))
    return found


def broad_allows():
    """User-level allow rules worth a second look; [] when there are none or the files cannot be read."""
    codex = Path(os.environ.get('CODEX_HOME') or Path.home() / '.codex')
    claude = Path(os.environ.get('CLAUDE_CONFIG_DIR') or Path.home() / '.claude').expanduser()
    return _codex(codex) + _claude(claude)


def text(items):
    """Doctor lines: one per rule, at most LIMIT."""
    names = {'codex': 'Codex', 'claude': 'Claude'}
    lines = [f"{names[i['client']]} allows {i['rule']} in every project ({i['file']}): {i['why']}. Remove it if it was meant for one project."
             for i in items[:LIMIT]]
    if len(items) > LIMIT: lines.append(f'... and {len(items) - LIMIT} more broad allow rules (ws doctor --json lists them).')
    return lines
