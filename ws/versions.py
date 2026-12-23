"""Offline observations of local package, workspace and repo wiring versions."""
import os
import re
from pathlib import Path

from . import core, repo

_VERSION = re.compile(r'v?\d+\.\d+\.\d+(?:-beta\.\d+)?')
_SIDECAR = re.compile(r'\.ws-new(?:\.\d+)?$')
_LOCAL_ONLY = 'Local checks only. Latest release and running assistants were not checked. Expected hook or guard activation is not verified; run ws doctor for wiring diagnostics.'


def _relation(value, cli_version):
    if not isinstance(value, str) or not _VERSION.fullmatch(value):
        return 'unknown'
    seen, current = core._vtuple(value), core._vtuple(cli_version)
    return 'behind' if seen < current else 'newer' if seen > current else 'match'


def _sidecars(root):
    found, errors = [], []
    for directory, folders, names in os.walk(root, onerror=errors.append):
        folders[:] = [name for name in folders if not core.is_link(Path(directory) / name)]
        for name in names:
            if _SIDECAR.search(name):
                found.append((Path(directory) / name).relative_to(root).as_posix())
    return sorted(found), bool(errors)


def _workspace(root, cli_version):
    item = {'path': str(root), 'version': None, 'state': 'unreadable', 'next': None}
    try:
        if core.is_link(root / 'workspace.json'):
            item['reason'] = 'workspace.json is a link; review or restore the regular workspace.json from a known backup.'
            return item, None
        cfg = core.config(root)
    except (OSError, ValueError, RecursionError) as exc:
        item['reason'] = f'Cannot read workspace.json: {exc}. Check permissions or restore a known backup.'
        return item, None
    if not isinstance(cfg, dict):
        item['reason'] = 'workspace.json must contain an object; review it or restore a known backup.'
        return item, None
    stored = cfg.get('kit_version')
    item['version'] = stored if isinstance(stored, str) and _VERSION.fullmatch(stored) else None
    schema = cfg.get('schema_version', 1)
    item['schema'] = schema if type(schema) is int else None
    if type(schema) is not int or schema < 1:
        item['reason'] = 'Invalid schema_version in workspace.json; review it or restore a known backup.'
        return item, None
    if schema > 2:
        item.update(state='unsupported', next='ws update')
        return item, None
    repos = cfg.get('repos', [])
    pending = cfg.get('upgrade_pending', [])
    if not isinstance(repos, list) or any(not isinstance(p, str) or not p for p in repos):
        item['reason'] = 'Invalid repos in workspace.json; review it or restore a known backup.'
        return item, None
    if not isinstance(pending, list) or any(not isinstance(p, str) for p in pending):
        item['reason'] = 'Invalid upgrade_pending in workspace.json; review it or restore a known backup.'
        return item, None
    sidecars, unreadable = _sidecars(root)
    relation = _relation(stored, cli_version)
    item.update(recorded_pending=sorted(set(pending)), sidecars=sidecars, version_relation=relation)
    if relation == 'newer':
        item.update(state='newer', next='ws update')
    elif unreadable:
        item.update(state='unreadable', reason='Some proposal paths could not be read; review workspace permissions.')
    elif pending or sidecars:
        item.update(state='pending', next='ws upgrade --dry-run')
    elif relation == 'behind' or (relation == 'match' and schema < 2):
        item.update(state='behind', next='ws upgrade --dry-run')
    else:
        item['state'] = relation
    if item.get('next') == 'ws upgrade --dry-run':
        item['commands'] = [repo.setup_command(['cd', str(root)]), item['next']]
    return item, repos


def _repo_rows(root, declared, cli_version):
    rows, projects = [], []
    for directory in declared:
        try:
            projects.append(core.repo_path(root, directory))
        except (OSError, ValueError, RuntimeError):
            rows.append({'repo': directory, 'version': None, 'state': 'unreadable',
                         'version_relation': 'unknown', 'next': None, 'missing': [], 'blocked_by': []})
    for recorded in repo.wiring_status(root, observed=True, projects=projects):
        directory, version = recorded['repo'], recorded['kit_version']
        relation = _relation(version, cli_version)
        complete = recorded['record_state']
        if complete in ('not_started', 'unreadable', 'missing_checkout', 'mismatched_link'):
            state = complete
        elif relation == 'newer':
            state = 'newer'
        elif complete in ('interrupted', 'undo_unfinished'):
            state = complete
        elif complete != 'complete':
            state = 'unknown'
        elif recorded['blocked_by'] or recorded['missing']:
            state = 'needs_review'
        else:
            state = relation
        action, then, reason, commands = None, None, None, []
        if state == 'newer':
            action = 'ws update'
        elif state in ('behind', 'interrupted'):
            action = 'ws start'
            if state == 'interrupted':
                try: imports = repo.load(Path(directory)).get('import_memory') is True
                except (OSError, ValueError, RecursionError, core.WsError): imports = False
                if not imports: action = 'ws start --no-import'
            commands = [repo.setup_command(['cd', directory]), action]
        elif state == 'undo_unfinished':
            action = 'ws start --undo'
            commands = [repo.setup_command(['cd', directory]), action]
        elif state == 'not_started':
            action = repo.setup_command(['ws', 'start', '--workspace', str(root)])
            commands = [repo.setup_command(['cd', directory]), action]
        elif state == 'needs_review':
            if recorded['blocked_by']:
                reason = 'Review the listed local edits before retrying; do not overwrite them.'
            elif recorded['missing']:
                commands = repo.reconnect_commands(directory)
                if commands:
                    action, then = commands[1:]
                else:
                    reason = 'Review the recorded workspace and assistant selection before undoing setup.'
        rows.append({'repo': directory,
                     'version': version if isinstance(version, str) and _VERSION.fullmatch(version) else None,
                     'state': state, 'version_relation': relation, 'next': action, 'then': then, 'commands': commands,
                     'reason': reason, 'missing': recorded['missing'], 'blocked_by': recorded['blocked_by']})
    return rows, len(rows) == len(declared)


def interrupted(root):
    """The repo rows whose setup or undo stopped half-way, for ws doctor; ws status --versions names the same step."""
    declared = core.config(root).get('repos', [])
    if not isinstance(declared, list): return []
    rows = _repo_rows(root, [d for d in declared if isinstance(d, str) and d], core.kit_meta()['version'])[0]
    return [row for row in rows if row['state'] in ('interrupted', 'undo_unfinished')]


def observe(start, reload_note):
    current = core.kit_meta()['version']
    report = {'cli': {'version': current, 'source': 'installed package' if core.PACKAGED else 'kit checkout'},
              'workspace': {'state': 'not_found', 'version': None}, 'repos': [],
              'repo_status': 'not_inspected', 'records_match': False, 'scope': _LOCAL_ONLY,
              'reload_note': reload_note}
    try:
        root = core.find_root(start)
    except (OSError, ValueError, RuntimeError) as error:
        if not str(error).startswith('No workspace.json found'):
            report['workspace'].update(state='unreadable', reason=str(error))
        return report
    workspace, declared = _workspace(root, current)
    report['workspace'] = workspace
    if declared is None:
        return report
    rows, complete = _repo_rows(root, declared, current)
    report['repos'] = rows
    report['repo_status'] = 'not_linked' if not declared else 'inspected' if complete else 'incomplete'
    report['records_match'] = workspace['state'] == 'match' and complete and all(row['state'] == 'match' for row in rows)
    return report


def text(report):
    def describe(label, item):
        detail = item['state'].replace('_', ' ')
        line = f"{label}: {item.get('version') or 'unknown'} ({detail})"
        if item.get('reason'):
            line += f"; {item['reason']}"
        if item.get('missing'):
            line += '; missing: ' + ', '.join(item['missing'])
        if item.get('blocked_by'):
            line += '; review: ' + ', '.join(item['blocked_by'])
        # Commands are pasted line by line, so nothing else may follow one on its line.
        commands = item.get('commands') or ([item['next']] if item.get('next') else [])
        return '\n'.join([line, *('  ' + command for command in commands)])

    cli, workspace = report['cli'], report['workspace']
    lines = ['Local version records match.' if report['records_match'] else 'Local update status needs attention.',
             f"CLI version: {cli['version']} ({cli['source']})",
             describe('Template version', workspace)]
    if workspace.get('path'):
        lines.append(f"Workspace: {workspace['path']}")
    if workspace.get('recorded_pending') or workspace.get('sidecars'):
        lines.append('Pending proposals (.ws-new): ' + ', '.join(sorted(set(workspace['recorded_pending'] + workspace['sidecars']))))
    lines += [describe('Repo wiring for ' + row['repo'], row) for row in report['repos']]
    if report['repo_status'] != 'inspected':
        lines.append('Linked repos: ' + report['repo_status'].replace('_', ' '))
    return '\n'.join([*lines, report['scope'], report['reload_note']])
