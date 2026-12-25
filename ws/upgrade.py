"""Previewable, local workspace upgrades; ownership is explicit, never inferred."""
import difflib
import json
import re
import shlex
from pathlib import Path, PurePath, PureWindowsPath
from . import core


def block(body, name='rules'):
    return f'<!--ws:managed:{name}:{core.kit_meta()["version"]}-->\n{body.rstrip()}\n<!--/ws:managed:{name}-->\n'


def skill(text, name):
    header, body = text[4:].split('---\n', 1)
    return '---\n' + header + '---\n' + block(body, 'skill-' + name)


def skills():
    return {f'{client}/skills/{p.parent.name}/SKILL.md': skill(p.read_text(encoding='utf-8'), p.parent.name)
            for client in ('.claude', '.agents') for p in sorted((core.KIT / 'skills').glob('*/SKILL.md')) if p.parent.name in ('handoff', 'pickup', 'lesson')}


def pointer_files():
    return {'.github/copilot-instructions.md': block('Follow the repository root AGENTS.md for project rules.', 'copilot-instructions'),
            'GEMINI.md': block('Follow the repository root AGENTS.md for project rules.', 'gemini-instructions')}


def fingerprint(root):
    from .orchestration import routing_template
    return core.digest_text((core.KIT / 'template/AGENTS.md').read_text(encoding='utf-8') + routing_template() + json.dumps(skills(), sort_keys=True) + json.dumps(pointer_files(), sort_keys=True) + json.dumps([core.memory_hooks(root, c) for c in ('claude', 'codex', 'cursor', 'gemini', 'vscode', 'antigravity')], sort_keys=True))


def markdown(old, new):
    name = re.search(r'<!--\s*ws:managed:([^:]+):', new).group(1)
    pattern = rf'<!--\s*ws:managed:{re.escape(name)}:[^\n]*?-->\r?\n.*?<!--\s*/ws:managed:{re.escape(name)}\s*-->(?:\r?\n)?'
    if len(re.findall(r'<!--\s*ws:managed:' + re.escape(name) + ':', old)) != 1 or len(re.findall(r'<!--\s*/ws:managed:' + re.escape(name) + r'\s*-->', old)) != 1:
        return None
    candidate = re.sub(pattern, lambda m: re.search(pattern, new, re.S).group(), old, count=1, flags=re.S)
    return candidate if re.search(pattern, old, re.S) else None


def managed_command(command):
    """Our hook command, in the old `env WS_ROOT=<dir> python bin/ws ...` form or the portable
    `python bin/ws --workspace-root <dir> ...` form (Windows-safe)."""
    try:
        parts = shlex.split(core.MISSING_WS_GUARD.sub('', command), posix=not core.WINDOWS)  # posix splitting eats the backslashes of Windows paths
        if core.WINDOWS: parts = [p[1:-1] if len(p) > 1 and p[0] == p[-1] == '"' else p for p in parts]
        if parts[:1] == ['powershell.exe']: parts = core.encoded_hook_args(parts)
        parts = core.with_python(parts)
    except ValueError: return False
    path = PureWindowsPath if core.WINDOWS else PurePath  # Path() on a posix host would not split Windows separators
    if len(parts) >= 2 and parts[0] == 'env' and parts[1].startswith('WS_ROOT='):
        parts = parts[2:]
    if len(parts) < 4 or re.fullmatch(r'python(?:\d+(?:\.\d+)?)?(?:\.exe)?', path(parts[0]).name) is None:
        return False
    if path(parts[1]).name != 'ws' or path(parts[1]).parent.name != 'bin':
        return False
    rest = parts[2:]
    if rest[:1] == ['--workspace-root']:
        rest = rest[2:]
    return (len(rest) in (2, 4) and (rest[0] in ('brief', 'nudge', 'paste') or rest[0] == 'guard' and rest[-1:] in (['antigravity'], ['gemini'])) and rest[1] == '--hook'
            and (len(rest) == 2 or rest[2] == '--client' and rest[3] in ('claude', 'codex', 'cursor', 'gemini', 'vscode', 'antigravity')))


_SEGMENT_BREAKS = frozenset({';', '&', '&&', '|', '||', '|&', '(', ')', ';;'})
_PY = re.compile(r'python(?:\d+(?:\.\d+)?)?(?:\.exe)?')


def _invocations(text):
    """Yield (program-args) token lists for every command-position segment of `text`: split on ; & && || |, comments dropped,
    quoted text stays one token (so `echo "ws nudge --hook"` is an echo argument), leading exec/env/command/VAR=x removed.
    Known limit: a call after `then`/`do`/`else` is not at a command position here, so it is not counted (we add ours; a double reminder is the safe error)."""
    for line in text.splitlines():
        try:
            lex = shlex.shlex(line, posix=not core.WINDOWS, punctuation_chars=';&|()')
            lex.whitespace_split, lex.commenters = True, '#'
            tokens = list(lex)
        except ValueError: continue
        if core.WINDOWS: tokens = [t[1:-1] if len(t) > 1 and t[0] == t[-1] == '"' else t for t in tokens]
        segment = []
        for token in [*tokens, ';']:
            if token not in _SEGMENT_BREAKS: segment.append(token); continue
            while segment and (segment[0] in ('exec', 'env', 'command') or re.fullmatch(r'[A-Za-z_]\w*=.*', segment[0])): segment.pop(0)
            if segment: yield segment
            segment = []


def _launched(parts):
    """The arguments inside our own encoded Windows launcher, read without running it; any other command stays as it is."""
    try: return core.encoded_hook_args(parts)
    except ValueError: return parts


def _runs_ws(segment, sub):
    """True when the command-position `segment` is `ws <sub> --hook` (ws, <path>/ws, ws-python -m ws, python[3] -m ws, python[3] <path>/bin/ws)."""
    path = PureWindowsPath if core.WINDOWS else PurePath
    segment = _launched(segment)
    head, rest = segment[0], segment[1:]
    if path(head).name.lower() in ('ws', 'ws.exe'): pass  # py -3 / pythonw launchers are a known limit
    elif path(head).name == 'ws-python' or _PY.fullmatch(path(head).name):
        if rest[:2] == ['-m', 'ws']: rest = rest[2:]
        elif path(head).name != 'ws-python' and rest and path(rest[0]).name.lower() in ('ws', 'ws.exe') and path(rest[0]).parent.name == 'bin': rest = rest[1:]
        else: return False
    else: return False
    if rest[:1] == ['--workspace-root']: rest = rest[2:]
    elif rest[:1] and rest[0].startswith('--workspace-root='): rest = rest[1:]
    return rest[:2] == [sub, '--hook']


def _wraps_hook(command, want, root=None):
    """True when a user command (or a small script inside `root` it runs) already calls the same `ws <sub> --hook` we would add, so adding ours would double it.
    Only a real invocation counts (see _invocations/_runs_ws): not an echo argument, a comment, or ws.py.
    Never true for guard (a comment must not switch off a safety hook) and never reads a script outside `root`."""
    if not isinstance(command, str) or not isinstance(want, str) or len(command) > 65536: return False  # shlex is quadratic: refuse before any tokenizing
    sub = re.search(r'\b(brief|nudge|paste)\s+--hook\b', ' '.join(_launched(want.split())))
    if not sub: return False
    sub = sub.group(1)
    live = lambda text: len(text) <= 65536 and any(_runs_ws(seg, sub) for seg in _invocations(text))
    if live(command): return True
    if root is None: return False
    try:
        tokens = shlex.split(command, posix=not core.WINDOWS)
        top = Path(root).resolve()
    except (ValueError, OSError): return False
    for token in tokens[:6]:
        try:
            file = Path(token).expanduser()
            file = (file if file.is_absolute() else top / file).resolve()  # relative to the repo, not the process cwd
            if top not in file.parents or not file.is_file() or file.stat().st_size > 65536: continue
            if live(file.read_text(encoding='utf-8', errors='replace')): return True
        except (OSError, ValueError): continue
    return False


def hooks(old, new, allow_new=(), remove=(), root=None):
    """Replace only our hook commands (recognized by `ws brief|nudge --hook`); keep every other setting."""
    try:
        data, desired = json.loads(old.lstrip('\ufeff')), json.loads(new)['hooks']
        found, changed = {}, False
        for event in remove:
            entries = data.get('hooks', {}).get(event)
            if isinstance(entries, list):
                from .repo import _user_entries
                kept = _user_entries(entries)
                changed |= entries != kept
                data['hooks'][event] = kept
        for event, groups in data.get('hooks', {}).items():
            for index, group in enumerate(groups):
                for i, hook in enumerate(group.get('hooks', [])):
                    if event in desired and isinstance(hook.get('command'), str) and managed_command(hook['command']):
                        found[event] = found.get(event, 0) + 1
                        want = desired[event][0]['hooks'][0]
                        changed |= hook != want
                        group['hooks'][i] = want
                if event in desired and isinstance(group.get('command'), str) and managed_command(group['command']):
                    found[event] = found.get(event, 0) + 1
                    want = desired[event][0]; changed |= group != want; groups[index] = want
        additions = set(desired) - set(found)
        # All-or-nothing per event: fine while each event has at most one wrappable (brief|nudge|paste) hook; split per hook if that changes.
        for event in list(additions):  # a user's own wrapper that already runs this ws hook stays the only one (our guard is never matched)
            have = data.get('hooks', {}).get(event)
            if not isinstance(have, list): continue
            commands = [h.get('command') for g in have if isinstance(g, dict) for h in (g.get('hooks') if isinstance(g.get('hooks'), list) else [g]) if isinstance(h, dict)]
            wanted = [h.get('command', '') for e in desired[event] for h in (e.get('hooks') if isinstance(e.get('hooks'), list) else [e]) if isinstance(h, dict)]
            if wanted and all(any(_wraps_hook(c, w, root) for c in commands) for w in wanted): additions.discard(event)
        if additions - {'UserPromptSubmit', 'beforeSubmitPrompt', 'BeforeAgent', *allow_new} or any(n != 1 for n in found.values()):
            return None  # Missing lifecycle hooks or duplicate handlers need review.
        for event in additions:
            groups = data.setdefault('hooks', {}).get(event, [])
            if not isinstance(groups, list): return None
            data['hooks'][event] = groups + desired[event]
            changed = True
        return json.dumps(data, indent=2) + '\n' if changed else old
    except (ValueError, AttributeError, KeyError, TypeError, IndexError):
        return None


def _keep_order(value, previous):
    """`value` with dict keys in `previous`'s order (recursively); keys new to `previous` follow in template order."""
    if not isinstance(value, dict) or not isinstance(previous, dict): return value
    ordered = {k: _keep_order(value[k], previous[k]) for k in previous if k in value}
    ordered.update((k, v) for k, v in value.items() if k not in ordered)
    return ordered


def routing(old, new):
    try:
        json.loads(old); marker = r'"_ws_managed"\s*:\s*'
        matches = list(re.finditer(marker, old))
        if len(matches) != 1: return None
        start = matches[0].end(); previous, end = json.JSONDecoder().raw_decode(old, start)
        value = json.loads(new)['_ws_managed']
        if not isinstance(previous, dict) or not isinstance(previous.get('providers', {}), dict): return None
        # Provider data can contain user model mappings; preserve them during migration.
        for name, settings in previous.get('providers', {}).items():
            value['providers'][name] = dict(value.get('providers', {}).get(name, {}), **settings)
        if previous == value: return old
        value = _keep_order(value, previous)  # unchanged keys stay on their lines, so a one-value change is a one-line diff
        lead = old[old.rfind('\n', 0, matches[0].start()) + 1:matches[0].start()]
        indent = lead if not lead.strip() else ''  # the block sits inside the file's object: nest it at the same depth
        newline = '\r\n' if '\r\n' in old else '\n'  # keep the file's line endings (Windows checkouts): every line would differ otherwise
        return old[:start] + json.dumps(value, indent=2).replace('\n', newline + indent) + old[end:]
    except (ValueError, KeyError, TypeError): return None


REASONS = {'routing.json': 'managed routing defaults', '.claude/settings.json': 'hooks for Claude Code', '.codex/hooks.json': 'hooks for Codex', '.cursor/hooks.json': 'hooks for Cursor',
           '.gemini/settings.json': 'hooks for Gemini', '.github/hooks/ai-dev-workspace.json': 'hooks for VS Code',
           '.github/copilot-instructions.md': 'pointer to AGENTS.md for Copilot', 'GEMINI.md': 'pointer to AGENTS.md for Gemini'}


def flat(value, prefix=''):
    if isinstance(value, dict):
        return {k: v for key, item in value.items() for k, v in flat(item, f'{prefix}{key}.').items()} or {prefix.rstrip('.'): {}}
    return {prefix.rstrip('.'): value}


def json_keys(old, new):
    """'+N -N ~N' key counts for a changed JSON object file, or '' when either side is not one."""
    try:
        a, b = flat(json.loads(old)), flat(json.loads(new))
    except ValueError: return ''
    counts = (len(b.keys() - a.keys()), len(a.keys() - b.keys()), sum(1 for k in a.keys() & b.keys() if a[k] != b[k]))
    return ' '.join(f'{sign}{n}' for sign, n in zip('+-~', counts) if n)


def changed_names(old, new):
    """Sorted dotted key names that differ in a changed JSON object file ('' sides that are not JSON give [])."""
    try:
        a, b = flat(json.loads(old)), flat(json.loads(new))
    except ValueError: return []
    return sorted(a.keys() ^ b.keys() | {k for k in a.keys() & b.keys() if a[k] != b[k]})


def summary(changes):
    """One line per file plus totals; the full diff stays behind --diff."""
    lines, added, edited = [], 0, 0
    for c in changes:
        path = c['path']
        if c['new']:
            added += 1; reason = REASONS.get(path) or ('skill for ' + ('Claude Code' if path.startswith('.claude') else 'Codex') if '/skills/' in path else 'proposal to review; your ' + path[:path.index('.ws-new')] + ' is kept' if '.ws-new' in path else '')
            lines.append(f'+ {path} (new{": " + reason if reason else ""})')
        else:
            n = sum(1 for l in c['diff'].splitlines() if l.startswith(('+', '-')) and not l.startswith(('+++', '---')))
            edited += 1; lines.append(f'~ {path} (changed, {n} lines{"; keys " + c["keys"] + (": " + ", ".join(c["names"]) if 0 < len(c.get("names", ())) <= 3 else "") if c.get("keys") else ""})')
    lines.append(f'{added} new, {edited} changed. `ws upgrade --dry-run --diff` shows the full diff.')
    return '\n'.join(lines)


def upgrade(root, dry_run=False, expected=None):
    root = Path(root).resolve()
    def safe(path):
        if any(core.is_link(p) for p in (path, *path.parents) if p != root and root in p.parents):
            raise core.WsError('Upgrade refuses symlinks: ' + str(path.relative_to(root)))
        if any(p.exists() and not p.is_dir() for p in path.parents if p != root and root in p.parents):
            raise core.WsError('Upgrade destination has a non-directory parent: ' + str(path.relative_to(root)))
    safe(root / '.ws')
    safe(root / '.ws/backups')
    for directory in (root / '.ws', root / '.ws/backups', root / '.ws/claims'):
        if directory.exists() and not directory.is_dir(): raise core.WsError('Upgrade requires a directory: ' + str(directory.relative_to(root)))
    with (core.contextlib.nullcontext() if dry_run else core.lock(root)):
        cfg = core.config(root)
        if cfg.get('schema_version', 1) > 2: raise core.WsError('Workspace schema is newer than this upgrade supports.')
        rules = block((core.KIT / 'template/AGENTS.md').read_text(encoding='utf-8'))
        for pack in cfg.get('packs', []):
            if pack not in cfg.get('local_packs', {}): rules = core.pack_rules(rules, pack)
        from .orchestration import routing_template
        try:
            existing_routing = json.loads(core.read_text(root / 'routing.json', [root]))
            if not isinstance(existing_routing, dict): existing_routing = {}
        except (OSError, ValueError): existing_routing = {}
        selected_routing = routing_template(existing_routing.get('preset', 'mixed'), existing_routing.get('assistants'))
        clients = {'.claude/settings.json': 'claude', '.codex/hooks.json': 'codex', '.cursor/hooks.json': 'cursor', '.gemini/settings.json': 'gemini', '.github/hooks/ai-dev-workspace.json': 'vscode', '.agents/hooks.json': 'antigravity'}
        desired = {'AGENTS.md': rules, 'routing.json': selected_routing, **{p: json.dumps(core.memory_hooks(root, c), indent=2) + '\n'
                   for p, c in clients.items() if c in ('claude', 'codex') or (root / p).exists()}, **skills(), **pointer_files()}
        from . import packs
        private = packs.desired(root, cfg, desired)
        pending, operations = [], []
        for relative, candidate in desired.items():
            path = root / relative; safe(path)
            if path.is_dir(): raise core.WsError('Upgrade expected a file: ' + relative)
            before = path.read_bytes() if path.exists() else b''
            if path.exists():
                try:
                    if relative in private:
                        merged = candidate if core.hashlib.sha256(before).hexdigest() == private[relative] else None
                    else:
                        merged = routing(before.decode(), candidate) if relative == 'routing.json' else hooks(before.decode(), candidate, root=root) if relative.endswith('.json') else markdown(before.decode(), candidate)
                        if relative == 'AGENTS.md': merged = packs.merge_rules(before.decode(), merged, cfg)
                except UnicodeError: merged = None
                if merged is None:
                    pending.append(relative)
                    number = 0
                    while True:
                        path = root / (relative + '.ws-new' + (f'.{number}' if number else '')); safe(path)
                        if not path.exists() or path.read_bytes() == (candidate if isinstance(candidate, bytes) else candidate.encode('utf-8')): break
                        number += 1
                    before = path.read_bytes() if path.exists() else b''
                else: candidate = merged
            if before != (candidate if isinstance(candidate, bytes) else candidate.encode('utf-8')): operations.append((path, before, (candidate if isinstance(candidate, bytes) else candidate.encode('utf-8'))))
        cfg.update(schema_version=2, kit_version=core.kit_meta()['version'], content_version=fingerprint(root), upgrade_pending=pending)
        path = root / 'workspace.json'; safe(path)
        before = path.read_bytes(); after = (json.dumps(cfg, indent=2) + '\n').encode()
        if before != after: operations.append((path, before, after))
        claims = root / '.ws/claims'; safe(claims)
        changes = [dict(path=p.relative_to(root).as_posix(), action='write', new=not old, keys=json_keys(old, new), names=changed_names(old, new), diff=''.join(difflib.unified_diff(
            old.decode(errors='replace').splitlines(True), new.decode(errors='replace').splitlines(True),
            fromfile=p.relative_to(root).as_posix(), tofile=p.relative_to(root).as_posix()))) for p, old, new in operations]
        backups = []
        if expected is not None and changes != expected: raise core.WsError('Workspace changed during confirmation; run ws upgrade again.')  # before any write
        if not dry_run and changes:
            stamp = core.now().replace(':', '').replace('+', '-') + '-' + core.uuid.uuid4().hex[:8]
            for path, old, new in operations:
                if path.exists() and path.read_bytes() != old: raise core.WsError('File changed during upgrade; run dry-run again.')
                if old:
                    backup = root / '.ws/backups' / stamp / path.relative_to(root); safe(backup)
                    core.atomic_write(core.long_path(backup), old); backups.append(backup.relative_to(root).as_posix())
                core.atomic_write(path, new)
        if not dry_run:
            claims.mkdir(parents=True, exist_ok=True)  # local, gitignored state: created silently, not reported as an upgrade
        return dict(dry_run=dry_run, changes=changes, pending=pending, backups=backups)


def _reason(error):
    # One short line; WsError text is user-facing and json errors carry positions, not file content.
    return (str(error).splitlines() or [type(error).__name__])[0][:160]


def migration_result(root, result):
    root = Path(root).resolve()
    cli_v = core.kit_meta()['version']
    try:
        cfg = core.config(root)
        if not isinstance(cfg, dict): raise ValueError('workspace.json is not a JSON object')  # noqa: TRY004 - caught below as an unreadable config
        tmpl_v = cfg.get('kit_version') or 'none'
    except (OSError, ValueError) as error: tmpl_v = f'unreadable ({_reason(error)})'
    from . import repo
    repo_problem = None
    try: repos = core.read_roots(root)[1:]
    except (OSError, ValueError) as error: repos, repo_problem = [], _reason(error)
    if repo_problem:
        repo_v = f'could not be read ({repo_problem})'
    elif repos:
        repo_states = []
        for r in repos:
            st = {}
            if (r / '.ws-start.json').is_file():
                try: st = repo.load(r) if hasattr(repo, 'load') else {}
                except (core.WsError, OSError, ValueError):
                    try: st = json.loads(core.retry_file_access((r / '.ws-start.json').read_text, encoding='utf-8', errors='replace'))
                    except (ValueError, OSError): st = {}
            kv = (st.get('kit_version') if isinstance(st, dict) else None) or 'none'
            repo_states.append(f"{r.name}: {kv}" if len(repos) > 1 else kv)
        repo_v = ', '.join(repo_states)
    else:
        repo_v = 'none (no repos linked)'

    changes = result.get('changes', [])
    pending = result.get('pending', [])
    backups = result.get('backups', [])
    changed_count = sum(1 for c in changes if not c.get('new'))
    new_count = sum(1 for c in changes if c.get('new'))
    kept_count = len(pending)

    lines = [
        'Migration result:',
        f'CLI version: {cli_v}',
        f'Template version: {tmpl_v}',
        f'Repo wiring kit_version: {repo_v}',
        f'Files changed: {len(changes)} ({changed_count} updated, {new_count} new), kept: {kept_count}',
    ]
    lines.extend(repo.wiring_hints(repo.wiring_status(root)))
    if pending:
        lines.append(f'Pending proposals (.ws-new): {", ".join(pending)}')
    else:
        lines.append('Pending proposals (.ws-new): none')

    if backups:
        parts = Path(backups[0]).parts
        backup_dir = Path(*parts[:3]).as_posix() if len(parts) >= 3 else Path(backups[0]).parent.as_posix()
        lines.append(f'Backup directory: {backup_dir}')
        lines.append(f'Rollback: copy files back from {backup_dir} to restore previous state')
    else:
        lines.append('Backup directory: none')
        lines.append('Rollback: none (no existing files modified)')

    try:
        val = core.validate(root)
        status = 'valid' if val.get('valid') else 'invalid'
    except Exception as error:  # the migration already ran; name any validate failure, never crash the report
        status = f'failed ({type(error).__name__}: {_reason(error)})' if not isinstance(error, (OSError, ValueError)) else f'failed ({_reason(error)})'
    lines.append(f'Offline config check: {status} (configuration check, not live health)')
    return '\n'.join(lines)
