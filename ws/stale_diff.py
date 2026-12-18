"""Bounded, value-free file-change summaries for stale-memory warnings."""
import html
import json
import os
import re
import stat
from pathlib import Path

from . import core

MAX_BYTES = 8192


def _shown(key):
    """Key name, or the redaction marker when it looks like a secret (also checks `_` as `-`: sk_ant_... keys)."""
    dashed = key.replace('_', '-')
    return '[REDACTED]' if core.redact(key) != key or core.redact(dashed) != dashed else key


def preview(root, task_id, saved, name):
    """Summarize changed JSON keys or line counts; never copy file values into memory."""
    try:
        declared = core.task_read(root, task_id, ['Objective'])['meta'].get('repo')
        repo = core.inside(core.repo_path(root, declared), core.read_roots(root))
        path = core.inside(Path(repo) / name, [repo])
        info = os.lstat(path)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES: return ''
        old_size = core._task_git(root, task_id, 'cat-file', '-s', f'{saved}:{name}').strip()
        if not old_size.isdigit() or int(old_size) > MAX_BYTES: return ''
        before = core._task_git(root, task_id, 'show', '--no-ext-diff', '--no-textconv', f'{saved}:{name}')
        after = core.read_text(path, [repo], errors='strict')
        if len(after.encode('utf-8')) > MAX_BYTES or '\0' in before or '\0' in after: return ''
        decoded = html.unescape(before + after)
        if core.PRIVATE_TAG_RE.search(decoded) or re.search(r'#private\b', decoded, re.I): return ''
        try:
            old, new = json.loads(before), json.loads(after)
            if isinstance(old, dict) and isinstance(new, dict):
                missing = object()
                keys = sorted(k for k in old.keys() | new.keys() if isinstance(k, str) and old.get(k, missing) != new.get(k, missing))
                safe = [_shown(k) for k in keys if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.-]{0,39}', k)]
                if safe: return 'changed fields: ' + ', '.join(safe[:5]) + ('…' if len(safe) > 5 else '')
        except (ValueError, RecursionError):
            pass
        counts = core._task_git(root, task_id, 'diff', '--no-ext-diff', '--no-textconv',
                                '--numstat', '-z', saved, '--', name).split('\0', 1)[0].split('\t')
        if len(counts) >= 3 and counts[0].isdigit() and counts[1].isdigit():
            return f'{counts[0]} line(s) added, {counts[1]} removed'
        return ''
    except (OSError, ValueError, TypeError, UnicodeError, core.WsError):
        return ''
