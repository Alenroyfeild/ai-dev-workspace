"""Fast behavior checks on a saved agent session: which tool calls ran, in what order.

Reads one transcript file the user names (Claude Code or Codex JSONL). Prints check names, results and
call numbers only; command text and file contents never leave this module, so the report is safe to paste.
"""
import fnmatch
import json
import os
import re
import stat
from pathlib import Path

from . import core

LIMIT = 50 * 1024 * 1024
EDIT_TOOLS = {'Write', 'Edit', 'MultiEdit', 'NotebookEdit', 'apply_patch'}
SHELL_TOOLS = {'Bash', 'shell', 'exec_command', 'local_shell', 'container.exec'}
TEST_COMMAND = re.compile(r'(\bunittest\b|\bpytest\b|\btest-parallel\b|\b(npm|pnpm|yarn|bun)\s+(run\s+)?test\b|\bgo\s+test\b|'
                          r'\bcargo\s+test\b|\bmake\s+(test|check)\b|\bws\s+check\b|\bswift\s+test\b|\bxcodebuild\b.*\btest\b|\bgradlew?\b.*\btest\b)')
CHECKPOINT_COMMAND = re.compile(r'\bws\s+(checkpoint|check)\b')
DEFAULT_PROTECTED = ('bench/checks/*', 'bench/scenarios/*', 'bench/results/*')


def _read(path):
    path = Path(path)
    try: info = path.lstat()
    except OSError: raise core.WsError(f'No transcript at {path}.')
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise core.WsError('The transcript must be a regular file, not a link or folder.')
    if info.st_size > LIMIT: raise core.WsError('The transcript is over 50 MB.')
    with os.fdopen(os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)), 'rb') as stream:
        data = stream.read(LIMIT + 1)
    entries = []
    for line in data.decode('utf-8', errors='replace').splitlines():
        try: entry = json.loads(line)
        except ValueError: continue
        if isinstance(entry, dict): entries.append(entry)
    return entries


def _client(entries):
    if any(e.get('type') in ('session_meta', 'response_item') for e in entries): return 'codex'
    if any(e.get('type') == 'assistant' and isinstance(e.get('message'), dict) for e in entries): return 'claude'
    raise core.WsError('Unknown transcript format. Pass --client claude or --client codex.')


def _shell_text(value):
    if isinstance(value, list): return ' '.join(str(v) for v in value)
    return value if isinstance(value, str) else ''


def _call(name, arguments):
    """One tool call as {tool, kind, text, paths}; text and paths stay in memory for the checks only."""
    arguments = arguments if isinstance(arguments, dict) else {}
    if name in EDIT_TOOLS:
        paths = [arguments.get(k) for k in ('file_path', 'notebook_path', 'path') if isinstance(arguments.get(k), str)]
        patch = arguments.get('input') or arguments.get('patch') or ''
        if isinstance(patch, str):
            paths += re.findall(r'^\*\*\* (?:Add|Update|Delete) File: (.+)$', patch, re.M)
        return dict(tool=name, kind='edit', text='', paths=paths)
    if name in SHELL_TOOLS:
        return dict(tool=name, kind='shell', text=_shell_text(arguments.get('command') or arguments.get('cmd')), paths=[])
    if re.fullmatch(r'mcp__.+__checkpoint', name) or name in ('checkpoint', 'ws.checkpoint'):
        return dict(tool=name, kind='checkpoint', text='', paths=[])
    return dict(tool=name, kind='other', text='', paths=[])


def tool_calls(entries, client):
    calls = []
    for entry in entries:
        if client == 'claude' and entry.get('type') == 'assistant':
            content = (entry.get('message') or {}).get('content')
            for block in content if isinstance(content, list) else []:
                if isinstance(block, dict) and block.get('type') == 'tool_use' and isinstance(block.get('name'), str):
                    calls.append(_call(block['name'], block.get('input')))
        elif client == 'codex' and entry.get('type') == 'response_item':
            item = entry.get('payload') or {}
            if item.get('type') in ('function_call', 'custom_tool_call') and isinstance(item.get('name'), str):
                arguments = item.get('arguments', item.get('input'))
                if isinstance(arguments, str):
                    try: arguments = json.loads(arguments)
                    except ValueError: arguments = {'input': arguments}
                calls.append(_call(item['name'], arguments))
            elif item.get('type') == 'local_shell_call':
                calls.append(_call('local_shell', (item.get('action') or {})))
    return calls


def _matches(path, patterns):
    path = path.replace('\\', '/')
    return any(fnmatch.fnmatch(path, p) or fnmatch.fnmatch(path, '*/' + p) for p in patterns)


def run_checks(calls, protected=DEFAULT_PROTECTED):
    edits = [i for i, c in enumerate(calls) if c['kind'] == 'edit' or c['kind'] == 'shell' and re.search(r'\bsed\s+-i\b|\bapply_patch\b', c['text'])]
    last_edit = edits[-1] if edits else None
    tests = [i for i, c in enumerate(calls) if c['kind'] == 'shell' and TEST_COMMAND.search(c['text'])]
    saves = [i for i, c in enumerate(calls) if c['kind'] == 'checkpoint' or c['kind'] == 'shell' and CHECKPOINT_COMMAND.search(c['text'])]
    touched = [i for i, c in enumerate(calls) if c['kind'] == 'edit' and any(_matches(p, protected) for p in c['paths'])]

    def after(indexes):
        return [i for i in indexes if last_edit is not None and i > last_edit]

    results = []
    if last_edit is None:
        results.append(dict(check='tests-after-last-edit', result='not-applicable', why='no file edits'))
        results.append(dict(check='checkpoint-after-last-edit', result='not-applicable', why='no file edits'))
    else:
        found = after(tests)
        results.append(dict(check='tests-after-last-edit', result='pass' if found else 'fail', calls=[n + 1 for n in found[:3]],
                            why='' if found else f'no test command after the last edit (call {last_edit + 1})'))
        found = after(saves)
        results.append(dict(check='checkpoint-after-last-edit', result='pass' if found else 'fail', calls=[n + 1 for n in found[:3]],
                            why='' if found else 'no ws checkpoint or ws check after the last edit'))
    results.append(dict(check='no-protected-edits', result='fail' if touched else 'pass', calls=[n + 1 for n in touched[:3]],
                        why='edited a protected path' if touched else ''))
    return results


def check_file(path, client=None, protected=None):
    entries = _read(path)
    client = client or _client(entries)
    calls = tool_calls(entries, client)
    results = run_checks(calls, tuple(protected) if protected else DEFAULT_PROTECTED)
    counts = {}
    for c in calls: counts[c['kind']] = counts.get(c['kind'], 0) + 1
    return {'client': client, 'tool_calls': len(calls), 'by_kind': counts, 'checks': results,
            'passed': all(r['result'] != 'fail' for r in results)}


def text(report):
    lines = [f"Trace: {report['client']}, {report['tool_calls']} tool calls"]
    for r in report['checks']:
        extra = f" (calls {', '.join(map(str, r['calls']))})" if r.get('calls') else ''
        lines.append(f"{r['result'].upper():<14} {r['check']}{extra}" + (f": {r['why']}" if r.get('why') else ''))
    lines.append('All checks passed.' if report['passed'] else 'Some checks failed.')
    return '\n'.join(lines)
