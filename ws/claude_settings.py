"""Read-only observations of Claude Code settings, not a runtime resolver."""
import json
import os
import stat
import subprocess
from pathlib import Path

_LIMIT = 1024 * 1024
_LOCAL = '.claude/settings.local.json'
RUNTIME_NOTE = (
    'Effective hook state is unknown. Claude Code version (precedence changed in 2.1.353), '
    'worktree and launch mode, managed policy, and session options can change which settings apply. '
    'Check the running session in Claude Code.'
)


def _object(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError('duplicate key')
    return values


def _invalid_constant(value):
    raise ValueError('not JSON')


def _state(path):
    try:
        if not stat.S_ISREG(path.stat().st_mode):
            return 'unreadable'
        with path.open('rb') as stream:
            raw = stream.read(_LIMIT + 1)
    except FileNotFoundError:
        return 'missing'
    except OSError:
        return 'unreadable'
    if len(raw) > _LIMIT:
        return 'unreadable'
    try:
        data = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=_object,
                          parse_constant=_invalid_constant)
    except (ValueError, RecursionError):
        return 'invalid'
    if not isinstance(data, dict):
        return 'invalid'
    if 'cleanupPeriodDays' in data and type(data['cleanupPeriodDays']) not in (int, float):
        return 'invalid'
    if 'disableAllHooks' not in data:
        return 'unset'
    value = data['disableAllHooks']
    return ('true' if value else 'false') if isinstance(value, bool) else 'invalid'


def _git(cwd, *args):
    try:
        result = subprocess.run(['git', '-C', str(cwd), *args], capture_output=True,
                                timeout=5, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout if result.returncode == 0 else None


def observe(cwd):
    """Name candidate files for this invocation and never choose a winning scope."""
    home = Path(os.environ.get('CLAUDE_CONFIG_DIR') or Path.home() / '.claude').expanduser()
    rows = [('user', home.absolute() / 'settings.json')]
    cwd = Path(cwd)
    top = _git(cwd, 'rev-parse', '--show-toplevel')
    worktree = 'not identified'
    if top:
        current = Path(os.fsdecode(top.rstrip(b'\r\n')))
        rows.extend((('project', current / '.claude/settings.json'),
                     ('current checkout local', current / _LOCAL)))
        if cwd.resolve() != current.resolve():  # Claude Code may read project settings from the folder a session starts in
            rows.append(('current folder project', cwd.resolve() / '.claude/settings.json'))
        inventory = _git(current, 'worktree', 'list', '--porcelain', '-z')
        if inventory:
            entries = [entry.split(b'\0') for entry in inventory.split(b'\0\0') if entry]
            listed = [Path(os.fsdecode(entry[0][len(b'worktree '):])).resolve()
                      for entry in entries if entry[0].startswith(b'worktree ')]
            here = current.resolve()
            if listed and len(listed) == len(entries) and here in listed and b'bare' not in entries[0]:
                if listed[0] == here:
                    worktree = 'main checkout'
                else:
                    worktree = 'linked checkout'
                    rows.append(('main checkout local', listed[0] / _LOCAL))
    files = [{'scope': scope, 'file': str(path), 'state': _state(path)} for scope, path in rows]
    states = {row['state'] for row in files}
    attention = ('conflicting disableAllHooks values' if {'true', 'false'} <= states
                 else 'invalid or unreadable settings files' if states & {'invalid', 'unreadable'}
                 else 'disableAllHooks=true observed' if 'true' in states else None)
    return {'files': files, 'worktree': worktree, 'attention': attention, 'note': RUNTIME_NOTE}
