"""`ws` command line. Every command prints JSON or plain text and exits non-zero on error."""
import argparse
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

from . import core, assist, native, checkpoint_warning


class InputTooLarge(core.WsError): pass


def _read_limited_stdin():
    limit = core.MAX_READ_BYTES
    stream = getattr(sys.stdin, 'buffer', None)
    if stream is not None:
        raw = stream.read(limit + 1)
        if len(raw) > limit:
            raise InputTooLarge('Input exceeds 50 MB.')
        try: return core.file_text(raw, 'strict')
        except UnicodeDecodeError: raise core.WsError('Paste input must be UTF-8 text; re-save the input as UTF-8.')
    text = sys.stdin.read(limit + 1)
    try: size = len(text.encode('utf-8'))
    except UnicodeEncodeError: raise core.WsError('Paste contains text that cannot be saved as UTF-8; remove the bad characters and retry.')
    if len(text) > limit or size > limit:
        raise InputTooLarge('Input exceeds 50 MB.')
    return text


def _block_prompt(client, reason):
    if client == 'claude':
        print(reason, file=sys.stderr); return 2
    if client == 'cursor': out({'continue': False, 'user_message': reason})
    elif client == 'gemini': out({'decision': 'deny', 'reason': reason})
    else: out({'decision': 'block', 'reason': reason})
    return 0


DAILY_COMMANDS = ('start', 'remember', 'checkpoint', 'brief', 'check', 'demo', 'status', 'resume', 'task', 'claim', 'release', 'search', 'lesson', 'doctor')


class GroupedHelpFormatter(argparse.HelpFormatter):
    def _format_action(self, action):
        if isinstance(action, argparse._SubParsersAction) and action.dest == 'cmd':
            choices = {item.dest: item for item in action._choices_actions}
            output = [' ' * self._current_indent + 'Daily:\n']
            self._indent()
            output.extend(argparse.HelpFormatter._format_action(self, choices[name])
                          for name in DAILY_COMMANDS if name in choices)
            self._dedent()
            return ''.join(output)
        return super()._format_action(action)


def human():
    return sys.stdout.isatty() and not os.environ.get('WS_JSON')


def readable(value, indent=''):
    """Plain key: value lines for people; scripts get JSON (piped output or WS_JSON=1)."""
    if isinstance(value, dict):
        lines = []
        for key, item in value.items():
            if isinstance(item, dict) and item or isinstance(item, list) and not all(isinstance(i, (str, int, float, bool)) for i in item):
                lines.append(f'{indent}{key}:'); lines.append(readable(item, indent + '  '))
            elif isinstance(item, (list, dict)):
                lines.append(f"{indent}{key}: {', '.join(map(str, item)) or 'none'}")
            else:
                lines.append(f"{indent}{key}: {'yes' if item is True else 'no' if item is False else item}")
        return '\n'.join(lines)
    if isinstance(value, list):
        return '\n'.join(readable(item, indent + '  ').replace(indent + '  ', indent + '- ', 1) if isinstance(item, dict)
                         else f'{indent}- {item}' for item in value) or indent + 'none'
    return f'{indent}{value}'


def save_line(value):
    """A one-line preview of saved text, never the raw CLI argument."""
    return ' '.join(core.shown(value, 160).split())


def see_notes(given):
    """The command that shows what was saved. Without an ID a save goes to the task that the brief shows; with one that may be another."""
    return f'ws resume {given}' if given else 'ws brief'


def checkpoint_reply(root, result, given=None):
    """Only add a saved next step for the simple terminal confirmation."""
    if not human(): return result
    original = {k: v for k, v in result.items() if k != 'sha'}
    if set(result) != {'task', 'status', 'sha'} or result['status'] == 'done': return original
    try:
        record = core.task_read(root, result['task'], ['Next action'], shown=True)
    except (core.WsError, OSError, ValueError):
        return original
    if record.get('sha') != result['sha'] or record.get('conflicted'): return original
    step = save_line(record['sections']['Next action'])
    if not step: return original
    return f"Saved to task: {result['task']}\nStatus: {result['status']}\nNext: {step}\nSee saved notes: {see_notes(given)}"


def resume_terminal_layout(value):
    """Break the already rendered ordinary decision list into readable lines."""
    lines = value.split('\n')
    for i, line in enumerate(lines):
        if line.startswith('Handoff: Decision: ') and line.count('; Decision: ') >= 2:
            lines[i] = line.replace('; Decision: ', ';\n  Decision: ')
    return '\n'.join(lines)


def out(value):
    """The one place printed text passes through: raw terminal controls are removed (JSON text is cleaned value by value, so its structure stays)."""
    if isinstance(value, str): print(_stdout_text(core.printable(value)))
    elif human(): print(_stdout_text(core.printable(readable(value))))
    else: print(json.dumps(core.printable_tree(value), indent=2, ensure_ascii=False))


def _stdout_text(value, windows=None):
    """Avoid writing CRCRLF when Windows translates newlines on stdout."""
    if windows is None:
        windows = os.name == 'nt'
    return value.replace('\r\n', '\n') if windows else value


def show(plan, summary):
    """A terminal gets a few readable lines to approve; scripts and pipes keep the full JSON plan."""
    out(summary(plan) if human() else plan)


def text_status(report):
    from . import repo
    lines = [f"Workspace: {report['workspace']}"]
    tasks = ', '.join(f'{name} {count}' for name, count in sorted(report['tasks'].items())) or 'none'
    lines.append('Tasks: ' + tasks)
    for label, key in (('Active claims', 'active_claims'), ('Blocked', 'blocked')):
        lines.append(label + ': ' + ('; '.join(core.shown(item, 200) for item in report[key]) or 'none'))
    lines.extend(f'Conflicted: {hint}' for hint in report.get('conflicted', []))
    lines.extend((f"Open feedback: {report['open_feedback']}", f"Lessons: {report['lessons']}",
                  f"Recent runs: {report['runs']['steps']}"))
    if 'codex_goals' in report:
        lines.append(f"Codex goals: {report['codex_goals']['active']} active, {report['codex_goals']['complete']} complete")
    for state in report.get('repo_wiring', []):
        if state.get('started') is False:
            lines.append(f"Repo wiring: {state['repo']}: not started (no .ws-start.json); run ws start there to wire hooks")
            continue
        blocked = ', '.join(state['blocked_by']) or 'none'
        lines.append(f"Repo wiring: {state['repo']}: {state['kit_version'] or 'unknown'}; "
                     f"current: {str(state['current']).lower()}; blocked_by: {blocked}"
                     + (f"; missing: {', '.join(state['missing'])}" if state.get('missing') else ''))
    lines.extend(repo.wiring_hints(report.get('repo_wiring', [])))
    from . import handover
    lines.extend(handover.lines(report.get('brief_handovers', {})))
    if notice := report.get('brief_handover_notice'): lines.append(notice)
    return '\n'.join(lines)


def text_route(report):
    model = f" / {report['model']}" if report.get('model') else ''
    lines = [f"Role: {report['role']}", f"Provider: {report['provider']}{model}",
             'Available: ' + ('yes' if report['available'] else 'no')]
    if report.get('reason'):
        lines.append('Reason: ' + report['reason'])
    if report.get('mode_error'):
        lines.append('Warning: ' + report['mode_error'])
    if report.get('model_source'):
        lines.append('Model source: ' + report['model_source'])
    if report.get('model_warning'):
        lines.append('Model warning: ' + report['model_warning'])
    if report.get('skipped'):
        lines.append('Skipped: ' + '; '.join(f"{item['provider']} ({item['reason']})" for item in report['skipped']))
    return '\n'.join(lines)


def client_state(name, found):
    """Config files written is 'configured'; nothing here proves the client ran, so never 'connected'."""
    return 'configured' + ('' if found is not False else ' (CLI not found)')


def start_summary(result, terminal=False, *, preview=False):
    """One status line for ws start: only selected clients, and 'configured' until a client is seen working."""
    found = result.get('cli_found', {})
    selected = [c.split(' ')[0] for c in result['assistants']]
    parts = []
    def state(name):
        if terminal and found.get(name) is False:
            return 'configured (setup files saved; CLI not found on PATH)'
        return client_state(name, found.get(name))
    bad = result.get('unconfigured', {})  # a client is only "configured" when its hook file was written or checked in this run
    if 'claude' in selected: parts.append('Claude: ' + (f"NOT configured ({bad['claude']} is missing, not fully wired or not writable; see the messages above, then run ws start --yes)" if 'claude' in bad else state('claude')))
    if 'codex' in selected:
        status = result.get('codex_status', 'connected')
        if 'codex' in bad: parts.append(f"Codex: NOT configured ({bad['codex']} is missing, not fully wired or not writable; see the messages above, then run ws start --yes)")
        elif status == 'manual step pending': parts.append('Codex: manual step pending')
        else:
            note = ' via global config' if status == 'connected via global config' else ''
            if not note and not preview and not result.get('partial') and found.get('codex') is not False:
                parts.append('Codex: setup saved; verify in a fresh Codex session.')
            else:
                parts.append('Codex: ' + state('codex').replace('configured', 'configured' + note, 1))
                if found.get('codex') is not False: parts[-1] += ' (open a new Codex session to verify)'
    return ''.join('; ' + p for p in parts)


def hook_files_verdict(item, names):
    """Needs-attention line for a repo whose hook file is gone, unreadable or no longer ws-wired, with the step that restores it."""
    what = {'missing': 'is missing', 'unreadable': 'cannot be read', 'unwired': 'no longer runs ws hooks'}[item['state']]
    label = names.get(item['client'], item['client'])
    if item.get('detail') == 'symlink':
        what = 'is a symlink ws will not write through'
        fix = 'replace it with a regular file or remove it, then rerun `ws start --yes` in that repo.'
    elif item['state'] == 'unreadable' or item.get('detail'): fix = 'fix or move that file by hand (ws will not overwrite it), then run `ws start --yes` in that repo.'
    else: fix = 'run `ws start --yes --assistants ' + ','.join(item.get('assistants') or [item['client']]) + '` in that repo.'
    return f"Needs attention: {label} hook file {item['file']} {what} in {item['repo']}, so {label} gets no automatic memory. Next: " + fix + ' Until then, run `ws brief` in that repo on the same branch.'


def instruction_file_verdict(item):
    what, fix = {'missing': 'is missing', 'no_block': 'is empty or has lost the ws block', 'unreadable': 'cannot be read'}[item['state']], f"run `{item['command']}`" if item['command'] else item['note']
    return f"Needs attention: {item['client'].title()} instruction file {item['file']} {what} in {item['repo']}. Next: {fix}"


def claude_connected(report):
    return bool(report.get('configured_clients', {}).get('claude') or report.get('claude_selected'))


def doctor_verdict(report):
    """One line first: OK, or what needs attention and the next step."""
    if report.get('workspace_error'): return 'Needs attention: ' + report['workspace_error']
    core = report.get('core', {})
    names = {'claude': 'Claude', 'codex': 'Codex', 'cursor': 'Cursor', 'vscode': 'VS Code', 'gemini': 'Gemini', 'antigravity': 'Antigravity'}
    connected = [names.get(n, n) for n, ok in report.get('configured_clients', {}).items() if ok]
    for key, label in (('python3', 'Python 3'), ('git', 'Git')):
        if key in core and not core[key]: return f'Needs attention: {label} is missing. Next: install {label} for your OS.'
    if not report.get('workspace'):
        next_step = 'ws start --dry-run' if report.get('in_git_worktree') else 'open the Git project you want to connect'
        return f'Needs attention: no workspace found. Next: {next_step}.'
    if not report.get('valid'): return 'Needs attention: workspace invalid. Next: run ws validate.'
    if report.get('upgrade_due'): return 'Needs attention: workspace was written by an older kit. Next: ws upgrade --dry-run.'
    for row in report.get('interrupted_setups', []):
        what, more = ('undo is unfinished', '; it names the files it kept') if row['state'] == 'undo_unfinished' else ('setup was interrupted', '')
        return f"Needs attention: {what} in {row['repo']}. Next: run `{row['next']}` in that repo{more}."
    bad_files = [i for i in report.get('repo_hook_files', []) if i['state'] != 'ok']
    damaged = report.get('repo_instruction_files', [])
    if bad_files and (not damaged or any(i['state'] == 'unreadable' or i.get('detail') for i in bad_files)): return hook_files_verdict(bad_files[0], names)
    if damaged: return instruction_file_verdict(damaged[0])
    if report.get('codex_manual_pending'): return 'Needs attention: Codex needs a manual step. Next: paste the printed Codex config block (see below).'
    if report.get('stale_hooks'):
        if any(i.get('missing') == '--workspace-root' for i in report['stale_hooks']):
            return 'Needs attention: repo hook command is malformed. Next: edit it by hand in that repo.'
        return 'Needs attention: repo hooks point to something missing. Next: run ws start again in that repo.'
    if report.get('unwired_hooks'): return 'Needs attention: a repo hook file is not wired (' + report['unwired_hooks'][0]['file'] + '). Next: inspect the local hook file; see the repo guidance below.'
    around = report.get('notes_in_git')
    if around and not around['tracked']: return f"Needs attention: your private notes lie inside another Git repository ({around['repository']}), and its next `git add -A` would take them along. Next: add the line {around['line']} to {around['exclude']}."
    if found := report.get('open_to_git'): return f"Needs attention: the lines that hide the setup files of ws from Git are missing in {', '.join(found)}. Next: run `ws start` there before the next `git add`."
    settings = report.get('claude_settings', {})
    if settings.get('attention') and claude_connected(report):
        return 'Needs attention: Claude settings files: ' + settings['attention'] + '. Effective hook state is unknown.'
    if older := report.get('other_version'):  # also when they are connected: `ws upgrade` alone, or a `ws start` in one worktree of two
        from .core import current_branch
        step = 'run `ws start` there once' if current_branch(Path(older[0])) else 'choose a branch there (`git switch <branch>`), then run `ws start` once'
        return f"Needs attention: the setup in {older[0]} is from another version of ws. Next: {step}{f', and in {len(older) - 1} more (`ws status --text` names them)' if older[1:] else ''}."
    if not connected: return 'Needs attention: no assistant connected. Next: run ws start --dry-run in your repo.'
    found = report.get('cli_found', {})
    labels = {names.get(c, c): c for c in report.get('configured_clients', {})}
    return 'OK: workspace valid; ' + '; '.join(n + ' ' + client_state(n, found.get(labels.get(n))) for n in connected)


def text_doctor(report):
    core = report.get('core', {})
    lines = [doctor_verdict(report), f"Core: Python 3 {'available' if core.get('python3') else 'missing'}, Git {'available' if core.get('git') else 'missing'}"]
    first = lines[0]
    if first.startswith(('Needs attention: Python 3 is missing.', 'Needs attention: Git is missing.')):
        lines.append('After installing and reopening the terminal, run ws doctor again.')
    elif first.startswith('Needs attention: no workspace found.'):
        lines.append('For a new Git project, run ws start --dry-run there. For standalone memory, use ws init <dir>. For existing memory, select it with ws --workspace-root <dir> doctor --text.')
    elif first.startswith('Needs attention: workspace was written by an older kit.'):
        lines.append('Review the preview before applying ws upgrade --yes.')
    elif first.startswith('Needs attention: no assistant connected.'):
        lines.append('Review the setup preview and select your assistant. In a standalone workspace, see ws connect --help. Manual ws commands still work.')
    if report.get('workspace'):
        lines.append(f"Workspace: {report['workspace']} ({'valid' if report.get('valid') else 'invalid'})")
    if report.get('notes_in_git'):
        from .core import notes_in_git_text
        lines.append(notes_in_git_text(report['notes_in_git']))
    if report.get('team_workspace'):
        pulls = 'enabled (read-only)' if report['team_workspace'].get('auto_pull') is True else 'off (consent required)'
        lines.append('Team privacy: ' + report['team_workspace']['privacy'] + '; automatic pulls ' + pulls)
        if report['team_workspace'].get('problem'): lines.append('Team problem: ' + report['team_workspace']['problem'])
    if report.get('setup'):
        assistants = ', '.join(report['setup']['assistants'])
        lines.append('Setup preset: ' + report['setup']['preset'] + (f' ({assistants})' if assistants else ''))
    for row in report.get('interrupted_setups', []):
        lines.append(('Undo unfinished — ' if row['state'] == 'undo_unfinished' else 'Setup interrupted — ') + row['repo'] + '; run:')
        lines += ['  ' + command for command in row['commands']]
    for path in report.get('codex_manual_pending', []): lines.append('Codex: manual step pending — ' + path)
    for item in report.get('stale_hooks', []):
        if item.get('missing') == '--workspace-root':
            lines.append(f"Hook command is malformed — {item['repo']}/{item['file']}: {item['missing']}; edit it by hand in that repo")
        else:
            lines.append(f"Hooks point to a missing kit or workspace — {item['repo']}/{item['file']}: {item['missing']}; run ws start again in that repo (review any local edits first)")
    for item in (i for i in report.get('repo_hook_files', []) if i['state'] != 'ok'): lines.append(hook_files_verdict(item, {'claude': 'Claude', 'codex': 'Codex'}).replace('Needs attention: ', 'Hook file: ', 1))
    for item in report.get('repo_instruction_files', []): lines.append(instruction_file_verdict(item).replace('Needs attention: ', 'Instruction file: ', 1))
    for item in report.get('unwired_hooks', []):
        from . import repo
        lines.append(f"Hooks not wired — {item['repo']}/{item['file']}: {item['problem']}, so no hook runs; fix it by hand (ws leaves the file untouched)")
        lines.append('After reviewing local edits, optional recovery:\n' + repo.reconnect_text(item['repo']))
    for path in report.get('claude_plugin_duplicates', []): lines.append('Claude: plugin and ws start hooks both active (two briefs per session) — ' + path + '; disable one')
    for path in report.get('claude_plugin_missing', []): lines.append('Claude: the plugin was enabled when ws start ran but is not now, so Claude has no memory hooks — ' + path + '; run ws start to restore Claude hooks')
    settings = report.get('claude_settings')
    claude_lines = []
    if settings:
        claude_lines.append('Claude settings files (' + settings['worktree'] + '; file observations only):')
        for row in settings['files']:
            claude_lines.append(f"  {row['scope']}: {row['file']} (disableAllHooks: {row['state']})")
        claude_lines.append(settings['note'])
        if settings.get('attention') and report.get('configured_clients') and not claude_connected(report):
            claude_lines.append('Note: Claude settings files: ' + settings['attention'] + '. Claude is not connected to this workspace, so the first line does not count this.')
    if claude_connected(report): lines.extend(claude_lines)
    from . import handover
    lines.extend(handover.lines(report.get('brief_handovers', {})))
    if not claude_connected(report): lines.extend(claude_lines)
    if report.get('half_migrated'): lines.append('Half-migrated store: pending .ws-new proposals await review; review them and run ws upgrade')
    clients = report.get('configured_clients', {})
    if clients:
        lines.append('Workspace-level connections: ' + (', '.join(name for name, configured in clients.items() if configured) or 'none'))
    goals = report.get('codex_goals')
    if goals:
        lines.append(f"Codex goals: {goals['active']} active, {goals['complete']} complete" if 'active' in goals
                     else f"Codex goals: skipped ({goals['skipped']})")
    lines.extend(f'Conflicted: {hint}' for hint in report.get('conflicted', []))
    lines.extend(f'Team: {warning}' for warning in report.get('team', {}).get('warnings', []))
    health = report.get('capture_health')
    if report.get('chats'): lines.append(report['chats'])
    elif health:
        outcome = health.get('outcome', 'unknown')
        detail = [health[k] for k in ('client', 'date') if health.get(k)] + ([health['reason']] if health.get('reason') not in (None, outcome) else [])
        lines.append('Last capture: not run yet' if outcome == 'not_run' else f'Last capture outcome: {outcome}' + (f" ({', '.join(detail)})" if detail else ''))
        if health.get('spaces_removed_warning'): lines.append('Captured Handoff text may have lost spaces; inspect it before relying on it.')
    checks = report.get('protocol_checks', {})
    if checks:
        rendered = [f"{name}={value['status']}" + (f" ({value['step']})" if value.get('step') else '')
                    for name, value in checks.items()]
        date = report.get('protocol_check_date', 'unknown')
        lines.append('Last protocol check: ' + ', '.join(rendered) + f' (date: {date})')
    routes = report.get('routes', {})
    if routes:
        rendered = [f"{name}={value['provider']} ({'available' if value.get('available') else 'CLI not on PATH' if not value.get('executable') and not value.get('gateway') else 'unavailable'})"
                    for name, value in routes.items() if isinstance(value, dict) and 'provider' in value]
        lines.append('Routes: ' + (', '.join(rendered) or routes.get('error', 'unavailable')))
    if report.get('mcp_tools'):
        tools = report['mcp_tools']
        lines.append(f"MCP tools listed: {tools['listed']} ({tools['profile']}; set \"mcp_tools\": \"all\" in workspace.json to list every tool)")
    from . import rules_audit
    lines.extend(rules_audit.text(report.get('broad_allows', [])))
    if 'mcp' in report:
        lines.append('MCP checks: ' + (', '.join(f"{item['client']} {'ok' if item['ok'] else 'failed'}" for item in report['mcp']) or 'none configured'))
    return '\n'.join(lines)


def collision_notices(result):
    for message in result.get('collisions', []):
        print(message, file=sys.stderr)


def claude_tool_calls(transcript_path):
    """Return Claude Code tool-use count, or None when the transcript is unusable."""
    uses = claude_tool_uses(transcript_path)
    return None if uses is None else len(uses)


# Claude Code also runs UserPromptSubmit for turns it starts itself, and the hook input names no source.
HARNESS_TAG_RE = re.compile(r'<(task-notification|system-reminder|agent-message)(?=[\s>])')


def harness_prompt(prompt):
    """True for a prompt no person typed: a wrapper at the very start, with its closing tag, or another session's message."""
    if prompt.startswith('Another Claude session sent a message'): return True
    tag = HARNESS_TAG_RE.match(prompt)
    return bool(tag) and f'</{tag.group(1)}>' in prompt


def waiting_on_background(payload):
    """True when Claude's Stop input lists a background task or a one-time wakeup; a recurring cron is not waiting."""
    tasks, crons = payload.get('background_tasks'), payload.get('session_crons')
    return (isinstance(tasks, list) and any(isinstance(entry, dict) for entry in tasks)
            or isinstance(crons, list) and any(isinstance(entry, dict) and entry.get('recurring') is False for entry in crons))


def claude_tool_uses(transcript_path):
    """Return Claude Code tool_use blocks, or None when the transcript is unusable."""
    if not isinstance(transcript_path, str) or not transcript_path:
        return None
    path = Path(transcript_path)
    try:
        if path.stat().st_size > 50 * 1024 * 1024:
            return None
        transcript = path.open(encoding='utf-8', errors='replace')
    except OSError:
        return None
    recognized = False
    uses = []
    try:
        with transcript:
            for line in transcript:
                try:
                    entry = json.loads(line)
                    content = entry['message']['content'] if entry.get('type') == 'assistant' else None
                except (KeyError, TypeError, AttributeError, json.JSONDecodeError):
                    continue
                if not isinstance(content, list):
                    continue
                recognized = True
                uses += [item for item in content if isinstance(item, dict) and item.get('type') == 'tool_use']
    except OSError:
        return None
    return uses if recognized else None


def unrecorded_work(root, uses):
    """Ask once for a checkpoint when this session edited files but never updated its task. A `ws check` updates it only
    when the task has a next step; without one the result is saved, and the next step is still missing."""
    def recorded(use):  # 'checkpoint', 'check' or ''
        name, data = str(use.get('name', '')), use.get('input') if isinstance(use.get('input'), dict) else {}
        if name.endswith('__checkpoint') or name == 'Skill' and data.get('skill') == 'handoff': return 'checkpoint'
        if name != 'Bash': return ''
        from . import trace_checks
        command = data.get('command', '')
        kinds = {kind for kind, _, _ in trace_checks._shell(command)}
        if 'checkpoint' in kinds: return 'checkpoint'
        found = 'check' if 'both' in kinds else ''
        tokens = trace_checks._lex(command)
        if tokens is None: return found
        for words, _, dangling, _ in trace_checks._segments(tokens):
            name, args, unproven = trace_checks._unwrap(words)
            if name != 'ws' or dangling or unproven: continue
            if args[:1] == ['--workspace-root']: args = args[2:]
            elif args and args[0].startswith('--workspace-root='): args = args[1:]
            if not args or args[0] not in ('check', 'checkpoint'): continue
            options = args[1:args.index('--')] if '--' in args else args[1:]
            if {'--help', '-h', '--dry-run'} & set(options): continue
            if args[0] == 'checkpoint': return 'checkpoint'
            found = 'check'
        return found
    if not any(use.get('name') in ('Edit', 'Write', 'MultiEdit', 'NotebookEdit') for use in uses): return ''
    saved = {recorded(use) for use in uses}
    if 'checkpoint' in saved: return ''
    task = core.sole_local_claim(root)
    if not task: return ''
    try:  # '' unless the last check ran here and the code changed since; a reminder comes also when that cannot be told
        evidence = core.for_readers(core.task_read(root, task, ['Evidence'])['sections']['Evidence'])
        older = core._check_freshness(root, task, evidence, suggest=True).partition(core.CHECK_AGAIN)[2]
    except (core.WsError, OSError, ValueError, KeyError): older = ''
    older = f' The last check that passed ran before the newest edits; run it again: `{older}`.' if older else ''
    if 'check' in saved:
        record = core.task_read(root, task, ['Next action'])
        if record['meta'].get('status') == 'done' or core.saved_next_action(record['sections']['Next action'], record['meta']): return ''
        return (f'The test result is saved. {task} has no next step yet. If work remains: `ws checkpoint {task} --status in_progress --next "..."`. '
                f'If it is finished: `ws checkpoint {task} --status done`.{older}')
    return (f'Files changed this session but {task} was not updated. Unfinished: '
            f'`ws check [--next "..."] -- <test>` or `ws checkpoint {task} --status in_progress --next "..."`. '
            f'If objective met: `[<test> &&] ws checkpoint {task} --status done`. '
            f'Skip only if these edits were unrelated to {task}.{older}')


def mcp_main():
    """Console script `ai-dev-workspace`: the stdio MCP server, for uvx and MCP registry launchers; with a command (`uvx ai-dev-workspace demo`) it is ws."""
    if sys.argv[1:] and not sys.argv[1].startswith('-'): return main()
    if sys.stdin is not None and sys.stdin.isatty():
        print('This is the MCP server, and it waits for an assistant. To try the tool: uvx ai-dev-workspace demo. Stop with Ctrl-C.', file=sys.stderr, flush=True)
    import importlib.util
    spec = importlib.util.spec_from_file_location('ws_mcp_server', core.KIT / 'mcp' / 'server.py')
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)  # by path: a top-level 'mcp' import could pick up the unrelated MCP SDK
    server.main()


def ask(prompt=''):
    """y/N answer; a closed stdin is "no confirmation", not a traceback."""
    try: return input(prompt).strip().lower() in ('y', 'yes')
    except EOFError: raise core.WsError('No confirmation; use --yes or --dry-run.')


_DECISION, _NEXT_STEP = '`ws remember "<your decision>"`', '`ws checkpoint --status in_progress --next "<exact next step>"`'
_RUN_TEST = 'To run a test and keep its result: `ws check -- <command>`.'
GUESSES = {  # not commands, but what people type first -> the command that does it
    **dict.fromkeys(('undo', 'uninstall', 'remove', 'disconnect', 'off', 'disable'), 'To remove ws from a repo run `ws start --undo`.'),
    **dict.fromkeys(('install', 'hooks', 'update-hooks', 'refresh'), 'To connect a repo, or to renew its setup: `ws start`.'),
    **dict.fromkeys(('list', 'ls', 'tasks'), 'To list the tasks: `ws task list`. To see where you stopped: `ws resume`.'),
    **dict.fromkeys(('show', 'read', 'notes', 'log', 'history', 'load', 'continue', 'restore', 'summary'), 'To read what is saved: `ws resume`. To search it: `ws search <word>`.'),
    **dict.fromkeys(('find', 'grep'), 'To search what is saved: `ws search <word>`.'),
    **dict.fromkeys(('forget', 'delete', 'rm'), 'To replace a saved decision: `ws remember "<your decision>" --replaces "<words of the old one>"`. To remove ws from a repo: `ws start --undo`.'),
    **dict.fromkeys(('test', 'verify'), _RUN_TEST),
    **dict.fromkeys(('stop', 'end', 'pause'), f'To save where you stop: {_NEXT_STEP}. To finish a task: `ws checkpoint --status done`. To remove ws from a repo: `ws start --undo`.'),
    **dict.fromkeys(('diagnose', 'health'), 'To see whether the setup works: `ws doctor`.'),
    **dict.fromkeys(('example', 'tour', 'tutorial'), 'To see an example that touches nothing of yours: `ws demo`.'),
    **dict.fromkeys(('pull', 'fetch'), 'To get a newer ws: `ws update`. To get the notes of your team: `ws sync`.'),
    **dict.fromkeys(('save', 'note', 'decide', 'add'), f'To save a decision: {_DECISION}. To save where you stop: {_NEXT_STEP}.'),
    **dict.fromkeys(('done', 'finish', 'complete'), 'To finish a task: `ws checkpoint --status done`.')}
MISSING = {  # the command without its arguments -> an example to copy
    'ws': 'New here? `ws demo` shows an example, `ws help` lists the daily commands.',
    'ws remember': f'Example: {_DECISION}.',
    'ws checkpoint': f'Example: {_NEXT_STEP}. When the task is finished: `ws checkpoint --status done`. For a decision: {_DECISION}.',
    'ws init': 'To connect the repo you are in: `ws start`.', 'ws connect': 'To connect the repo you are in: `ws start`.',
    'ws task new': 'Example: `ws task new T-1 "<title>"`, then `ws claim T-1`. In this example, replace T-1 and <title> with your own ID and title. The first save on a branch makes its task by itself.',
    'ws claim': 'Find the ID with `ws task list`, then `ws claim <ID>`.'}
UNQUOTED = {'remember': _DECISION, 'checkpoint': _NEXT_STEP}


def _extra_hint(found, extra):
    """What to type instead of words or options that the command does not know; '' when nothing is known about it."""
    command = getattr(found, 'cmd', None); example = UNQUOTED.get(command)
    if command == 'brief' and len(extra) == 1 and not extra[0].startswith('-'):
        return 'For the task on this branch, use `ws brief`. To read another task, use `ws task show <ID>`.'
    if not any(word.startswith('-') for word in extra): plain = ''  # words alone: parse_args names the quotes
    else: plain = f'Without {extra[0]}: {example}.' if example and extra[0] in ('-m', '--message', '-t', '--text') else f'Its options: `ws {command} --help`.' if command else ''
    if command == 'remember' and extra[0].partition('=')[0] in ('--note', '--next', '--status'):
        return f'Nothing was saved: `ws remember` takes one decision. The rest goes into a second command: {_NEXT_STEP[:-1]} --note "Do not redo=<what failed, and why>"`.'
    if command == 'start' and extra[0] in ('--disconnect', '--remove', '--uninstall', '--stop'): return 'To remove ws from this repo: `ws start --undo`.'
    if command == 'start':
        from . import setup  # lazy: only for a mistyped command
        names = [word.lstrip('-').strip(',') for word in extra]
        if set(names) <= set(setup.assistant_names()):
            return f'Example: `ws start --assistants {",".join(dict.fromkeys(filter(None, (found.assistants or "").split(",") + names)))}`.'
    return plain


class WsParser(argparse.ArgumentParser):
    """Subparsers inherit this class: a mistyped command gets a short hint, not argparse's list of every name."""
    def format_help(self):
        if not getattr(self, '_full_help', False):
            from .help_pages import compact
            page = compact(self, DAILY_COMMANDS)
            if page is not None: return page
        return super().format_help()

    def parse_args(self, args=None, namespace=None):
        found, extra = self.parse_known_args(args, namespace)
        if extra:
            example = UNQUOTED.get(getattr(found, 'cmd', None)) if not any(word.startswith('-') for word in extra) else None
            hint = _extra_hint(found, extra)
            self.error(f'Put the decision or next step in one pair of quotes. Example: {example}. Unrecognized words: {" ".join(extra)}.' if example
                       else 'unrecognized arguments: ' + ' '.join(extra) + (f'\n{hint}' if hint else ''))
        return found

    def error(self, message):
        # Python 3.15 argparse inserts ", maybe you meant 'x'?" before the choices list.
        bad = re.search(r"invalid choice: '(.*?)'(?:, maybe you meant '.*?'\?)? \(choose from (.*)\)$", message)
        if not bad:
            hint = MISSING.get(self.prog) if 'arguments are required' in message else None
            return super().error(f'{message}\n{hint}' if hint else message)
        if self.prog == 'ws' and bad[1] in GUESSES:
            self.print_usage(sys.stderr)
            self.exit(2, f"ws: unknown command '{bad[1]}'. {GUESSES[bad[1]]} Run ws --help\n")
        choices = [c.strip("'") for c in bad[2].split(', ')]
        import difflib  # lazy: only for mistyped commands
        near = difflib.get_close_matches(bad[1], choices, n=3)
        top = self.prog == 'ws'
        hint = f'; did you mean: {", ".join(near)}?' if near else ('. Run ws --help' if top else f'. Choose from: {", ".join(choices)}')
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: unknown {'command' if top else 'choice'} '{bad[1]}'{hint}" + (f' Run {self.prog} --help' if near else '') + (f'. {_RUN_TEST}' if self.prog == 'ws run' else '') + '\n')


RELOAD_NOTE = 'Note: running assistant sessions and MCP servers keep the old code until you start a new session or reload MCP connections.'


class _CleanStream:
    """stderr reaches the same terminal as stdout: every write loses raw terminal controls (and is redacted again if that changed it)."""
    def __init__(self, stream): self._stream = stream
    def write(self, text): return self._stream.write(core.printable(text) if isinstance(text, str) else text)
    def __getattr__(self, name): return getattr(self._stream, name)


def _note_parts(note):
    """Section and text of one `--note`: "Section=Text". "Section: Text" and another case are read too, for the known sections."""
    known = {name.casefold(): name for name in core.NOTE_SECTIONS}
    for sign in sorted('=:', key=lambda sign: note.find(sign) if sign in note else len(note)):  # the first sign in the note counts
        name, found, text = note.partition(sign)
        if found and name.strip().casefold() in known: return known[name.strip().casefold()], text.strip() if sign == ':' else text
    return tuple(note.split('=', 1)) if '=' in note else None


def _notes(given):
    """The texts of `--note SECTION=TEXT` by section; of two for the same section the second goes below the first."""
    notes = {}
    for name, text in map(_note_parts, given): notes[name] = f'{notes[name]}\n{text}' if notes.get(name, '').strip(' .\n').lower() not in ('', 'none', 'none yet') else text
    return notes


def command_error_message(exc, command):
    """User-facing wording only; the failed operation and exit code are unchanged."""
    message = str(exc)
    if isinstance(exc, core.WorkspaceBusy) and command == 'remember':
        return ('Another workspace update is running; nothing was saved. '
                'Next: run the same command again in a moment.')
    if isinstance(exc, core.WorkspaceBusy): return 'Another workspace update is running. Next: run the same command again in a moment.'
    if isinstance(exc, core.WsError) and not any(hint in message.lower() for hint in ('`ws ', ': ws ', 'run ws ', 'see ws ', 'next:')):
        message += ('' if message.endswith(('.', '!', '?', ':')) else '.') + f' Next: run `ws {command} --help`.'
    return message


PATIENT = 'remember', 'checkpoint', 'claim', 'release', 'task'  # no hook runs these, so nothing gives up on them after 10 s


def main(argv=None):
    stderr = sys.stderr
    if stderr is not None: sys.stderr = _CleanStream(stderr)  # fd 2 closed: sys.stderr is None and print() skips it
    try: folder = os.getcwd()
    except OSError: folder = None
    core.drop_caller_git()
    try: return _main(argv)
    except KeyboardInterrupt: print('\nws: stopped with Ctrl-C.', file=sys.stderr); return 130
    finally:
        sys.stderr = stderr; core.PATIENCE.times = 1
        os.environ.update(core.CALLER_GIT); core.CALLER_GIT.clear(); core.CALLER_TREE.clear()
        if folder:  # a hook may have moved to the folder its payload names
            try: os.chdir(folder)
            except OSError: pass


def _main(argv=None):
    if core.WINDOWS:  # the pip/pipx `ws` script skips bin/ws, whose cp1252 pipes cannot carry non-ASCII text
        for stream in (sys.stdin, sys.stdout, sys.stderr): getattr(stream, 'reconfigure', lambda **_: None)(encoding='utf-8')
    p = WsParser(prog='ws', description='AI Dev Workspace: shared memory and coordination for AI-assisted development.',
                 formatter_class=GroupedHelpFormatter,
                 epilog='Updating? `ws update` updates the ws software; then in each repo `ws upgrade --dry-run` previews and `ws upgrade --yes` applies '
                       'managed private-workspace updates, and `ws start` refreshes its wiring.\n'
                       'More: `ws help all` lists every command; `ws <command> --help` shows its options.')
    p.add_argument('--version', action='version', version=f"%(prog)s {core.kit_meta()['version']}")
    p.add_argument('--workspace-root', help='explicit workspace directory (also used by generated hooks)')
    sub = p.add_subparsers(dest='cmd', required=True, title='Commands', metavar='COMMAND')
    sub.add_parser('demo', help='try remembered decisions offline in a disposable workspace')

    s = sub.add_parser('init', help='create a workspace')
    s.add_argument('dir'); s.add_argument('--name')
    s.add_argument('--pack', action='append', default=[], help=f'domain pack: {", ".join(core.available_packs())}')
    s.add_argument('--repo', action='append', default=[], help='code checkout this workspace serves')
    sub.add_parser('packs', help='list available packs')
    s = sub.add_parser('tools', help='list local tools and load estimates'); s.add_argument('--cost', action='store_true')
    s = sub.add_parser('pack', help='plug a pack into this workspace'); s.add_argument('action', choices=['add', 'remove']); s.add_argument('name', nargs='?')
    s.add_argument('--from', dest='source', help='private pack folder (kept outside the kit)')
    s = sub.add_parser('stats', help='local health numbers for long-lived memory: task sizes, checkpoints, capture, versions (no memory text)'); s.add_argument('--text', action='store_true', help='show counts and sizes as a readable summary')
    s = sub.add_parser('status', help='workspace overview'); s.add_argument('--text', action='store_true', help='show a human-readable summary')
    s.add_argument('--versions', action='store_true', help='show local CLI, workspace and repo versions without changing anything')
    s.add_argument('--json', action='store_true', help='print JSON even in a terminal')
    s = sub.add_parser('trace-check', help='run fast behavior checks on one saved session transcript; read-only, prints no command text')
    s.add_argument('transcript'); s.add_argument('--client', choices=('claude', 'codex')); s.add_argument('--protect', action='append', help='glob of paths agents must not edit (repeatable)')
    s.add_argument('--text', action='store_true', help='show a human-readable summary'); s.add_argument('--json', action='store_true', help='print JSON even in a terminal')
    s = sub.add_parser('stage-hunk', help='experimental: stage the one hunk of a tracked file that contains --match; the working tree is untouched')
    s.add_argument('file'); s.add_argument('--match', required=True, help='text found in an added or removed line of exactly one hunk'); s.add_argument('--repo', help='git repository (default: current folder)')
    s = sub.add_parser('needs-you', help='list what is waiting on you: reviews, blockers, conflicts, worker runs; read-only')
    s.add_argument('--text', action='store_true', help='show a human-readable list'); s.add_argument('--json', action='store_true', help='print JSON even in a terminal')
    s = sub.add_parser('route', help='resolve an explicit role binding; PATH availability only'); s.add_argument('role', nargs='?', default='lead'); s.add_argument('--text', action='store_true', help='show a human-readable summary')
    s = sub.add_parser('delegate', help='prepare bounded work or test the read-only worker'); s.add_argument('task', nargs='?'); s.add_argument('--role'); s.add_argument('--run', action='store_true')
    s.add_argument('--selftest', action='store_true'); s.add_argument('--provider', choices=('codex', 'claude'))
    s.add_argument('--diff', help='reviewer-only Git range, e.g. HEAD~1..HEAD')
    w = sub.add_parser('worker', help='prepare an isolated implementation checkout; no worker launch').add_subparsers(dest='action', required=True)
    s = w.add_parser('prepare'); s.add_argument('task'); s.add_argument('--scope', action='append', required=True)
    s.add_argument('--base', default='HEAD'); s.add_argument('--dry-run', action='store_true'); s.add_argument('--yes', action='store_true')
    s = w.add_parser('launch', help='not available yet (write workers are preparation-only)'); s.add_argument('id')
    s = w.add_parser('review', help='show diff/checks or record the current lead review'); s.add_argument('id')
    s.add_argument('--approve', action='store_true'); s.add_argument('--yes', action='store_true')
    for action in ('accept', 'discard'):
        s = w.add_parser(action); s.add_argument('id'); s.add_argument('--dry-run', action='store_true'); s.add_argument('--yes', action='store_true')
    sub.add_parser('validate', help='check task records, links and secrets')
    s = sub.add_parser('doctor', help='check which tools are installed'); s.add_argument('--mcp', action='store_true', help='run project MCP connection checks'); s.add_argument('--text', action='store_true', help='show a human-readable summary (default in a terminal)'); s.add_argument('--json', action='store_true', help='print JSON even in a terminal')
    s.add_argument('--support', action='store_true', help='preview a local counts-only support card as JSON')
    s = sub.add_parser('audit', help="score this repo's AI assistant setup and list the top fixes (read-only)"); s.add_argument('repo', nargs='?'); s.add_argument('--text', action='store_true', help='show a human-readable summary')
    s = sub.add_parser('guard', help='guards pack: PreToolUse check that denies destructive commands, secrets and muted tests'); s.add_argument('--hook', action='store_true'); s.add_argument('--client', default='claude')
    s = sub.add_parser('digest-hint', help='digest pack: advisory hint for large tool output'); s.add_argument('--hook', action='store_true'); s.add_argument('--client', default='claude')
    s = sub.add_parser('discipline', help='discipline pack: advisory nudge after the same command fails 3 times'); s.add_argument('--hook', action='store_true'); s.add_argument('--client', default='claude')
    s = sub.add_parser('map', help='write a compact codebase map'); s.add_argument('repo', nargs='?')
    s = sub.add_parser('connect', help='connect an assistant to this workspace')
    s.add_argument('client', choices=('claude', 'codex', 'cursor', 'copilot', 'vscode', 'gemini', 'antigravity'))
    s.add_argument('--write', action='store_true', help='append Codex global config with a backup')
    s.add_argument('--skills', action='store_true', help='also link the kit skills into your global ~/.claude/skills or ~/.agents/skills')
    s = sub.add_parser('start', help='connect this repo to private memory outside the checkout', formatter_class=argparse.RawDescriptionHelpFormatter,
                       description='Connect this repo to private task memory kept outside the checkout.\nShows a preview first; nothing is written until you confirm.',
                       epilog='Examples:\n  ws start --dry-run   preview only\n  ws start             preview, then confirm\n  ws start --undo      remove the repo wiring again')
    s.add_argument('--yes', action='store_true', help='apply the printed preview without prompting')
    s.add_argument('--dry-run', action='store_true', help='preview without writing anything')
    s.add_argument('--diff', action='store_true', help='print the full masked diff instead of a summary; still asks unless --yes')
    s.add_argument('--workspace', help='private workspace folder (default ~/.ai-dev-workspace/<repo-name>)')
    s.add_argument('--undo', action='store_true', help='remove unchanged repo wiring; keep memory unless --delete-memory is also set')
    s.add_argument('--delete-memory', action='store_true', help='with --undo, delete the recorded private workspace after confirmation')
    s.add_argument('--assistants', help='assistants to connect, separated by commas')
    s.add_argument('--memory-dir', help='Claude auto-memory directory to preview for import')
    s.add_argument('--no-import', action='store_true', help='skip existing memory import')
    s.add_argument('--no-capture', action='store_true', help='nothing is saved from your chats, only what is saved on purpose')
    s = sub.add_parser('scope', help='read or change local record sharing eligibility; never publishes')
    s.add_argument('item'); s.add_argument('value', nargs='?', choices=('private', 'team'))
    s.add_argument('--expected-sha', help='refuse if the record changed since inspection')
    for command in ('share', 'unshare'):
        s = sub.add_parser(command, help='preview a local team copy or its removal')
        s.add_argument('item'); s.add_argument('--author')
        s.add_argument('--as', dest='as_format', choices=('runbook',), default='')
        s.add_argument('--dry-run', action='store_true'); s.add_argument('--yes', action='store_true')
    s = sub.add_parser('sync', help='pull team updates and preview an approved-only push')
    s.add_argument('--dry-run', action='store_true', help='pull and preview; never commit or push')
    s.add_argument('--yes', action='store_true', help='approve the exact printed preview')
    mode = s.add_mutually_exclusive_group()
    mode.add_argument('--pull-only', action='store_true', help='read-only Git pull; never publish')
    mode.add_argument('--daily', metavar='HH:MM', help='preview a daily read-only scheduler')
    s.add_argument('--automatic', action='store_true', help=argparse.SUPPRESS)
    s = sub.add_parser('team', help='preview or link a private team Git repository')
    s.add_argument('action', choices=('init', 'link', 'unlink', 'status')); s.add_argument('remote', nargs='?', default='')
    s.add_argument('--folder', nargs='?', const=True, default=False, metavar='PATH', help='link an attested existing synced folder (read-only); PATH may also come first')
    s.add_argument('--dry-run', action='store_true'); s.add_argument('--yes', action='store_true')
    s.add_argument('--attest-private', action='store_true', help='I confirm this exact remote is private to my team')
    s.add_argument('--verify-with', choices=('gh', 'glab'), default='')
    s.add_argument('--author', default='local', help='portable alias for a status snapshot')
    status_mode = s.add_mutually_exclusive_group()
    status_mode.add_argument('--publish-status', action='store_true', help='opt in to previewed status saves')
    status_mode.add_argument('--disable-status', action='store_true', help='turn off status and preview removal of this alias')
    pulls = s.add_mutually_exclusive_group()
    pulls.add_argument('--auto-pull', dest='auto_pull', action='store_true', default=None)
    pulls.add_argument('--no-auto-pull', dest='auto_pull', action='store_false')
    s = sub.add_parser('setup', help='choose assistants and configure project connections',
                       description='Configure assistant routing and project connections for an existing workspace. '
                                   'Before setup, run `ws start` in a Git repo or `ws init <dir>`; '
                                   '`--detect` is read-only and needs no workspace.')
    s.add_argument('--assistants', help='comma-separated assistants; no client is launched')
    s.add_argument('--preset', help='routing preset name')
    s.add_argument('--detect', action='store_true', help='read-only CLI/app detection, no workspace needed')
    choice = s.add_mutually_exclusive_group()
    choice.add_argument('--dry-run', action='store_true', help='preview only (default)')
    choice.add_argument('--apply', action='store_true', help='apply the previewed preset and project connections')

    t = sub.add_parser('task', help='task records', formatter_class=argparse.RawDescriptionHelpFormatter,
                       epilog='Examples:\n  ws task new fix-login "Fix login redirect"\n  ws task list\n  ws task show fix-login').add_subparsers(dest='action', required=True)
    s = t.add_parser('new', help='create a task record', formatter_class=argparse.RawDescriptionHelpFormatter,
                     description='Create a record; this does not claim it. Claim it, then use its ID when saving.',
                     epilog='Examples:\n  ws task new RETRY-1 "Add retry coverage"\n  ws claim RETRY-1\n'
                            '  ws checkpoint RETRY-1 --status in_progress --next "<exact next step>"')
    s.add_argument('id', help='short ID such as JIRA-123 or fix-login'); s.add_argument('title')
    s.add_argument('--objective', default='', help='one-line goal'); s.add_argument('--branch', default='', help='Git branch the task belongs to'); s.add_argument('--repo', default='', help='repo path the task belongs to')
    s = t.add_parser('list', help='list tasks with status, claim and next action')
    s.add_argument('--unfinished', action='store_true', help='show up to 20 unfinished tasks, oldest saved first')
    s.add_argument('--sort', choices=('oldest', 'newest'), help='order by last recorded save (with --unfinished)')
    s = t.add_parser('next', help='select and claim the next eligible task',
                     description='Select and claim under the workspace lock. Claims do not expire automatically. '
                     'After confirming an owner has stopped, recover with ws release ID --worker OWNER --token OBSERVED_TOKEN; '
                     'a changed token refuses the release. A token left locally before the task write grants no claim.')
    s.add_argument('--worker', help='label for this session (default: $USER)')
    s = t.add_parser('find', help='find tasks by ID, branch or title'); s.add_argument('ref', help='ID, branch or title text')
    s = t.add_parser('fix-status', help='map imported statuses (complete, in-progress, queued...) to standard ones; preview unless --yes'); s.add_argument('--yes', action='store_true')
    s = t.add_parser('split-log', help='move old material out of a long task record into Tasks/logs/<ID>.log.md; --dry-run previews')
    s.add_argument('id'); s.add_argument('--dry-run', action='store_true'); s.add_argument('--worker'); s.add_argument('--token')
    s = t.add_parser('criteria', help='fixed acceptance checklist: add criteria, mark pass/fail with evidence')
    s.add_argument('id'); s.add_argument('step', nargs='?', default='list', choices=('list', 'add', 'pass', 'fail'))
    s.add_argument('value', nargs='?', default='', help='criterion text (add) or number (pass/fail)'); s.add_argument('--evidence', default='')
    s = t.add_parser('sha', help='print the task record\'s current sha (pass it as --expected-sha)'); s.add_argument('id')
    s = t.add_parser('tries', help='every measured try with its result, and whether it was kept or undone')
    s.add_argument('id', nargs='?', help='task ID (default: your only claimed task or the current branch task)')
    s = t.add_parser('show', help='print one task record'); s.add_argument('id'); s.add_argument('--section', action='append', help='print only this section; repeat for several')
    s.add_argument('--start-here', action='store_true', help='print a human start-here page built from the saved memory (Markdown)')
    s.add_argument('--item', type=int, help='print one numbered Handoff item')
    s = t.add_parser('depend', help='make a task wait for another'); s.add_argument('id'); s.add_argument('--on', required=True, metavar='OTHER')
    s = t.add_parser('import', help='create tasks from Task Master tasks.json or a Spec Kit tasks.md (preview unless --yes)')
    s.add_argument('file'); s.add_argument('--prefix', default='SPEC'); s.add_argument('--yes', action='store_true', help='write the tasks')
    s = sub.add_parser('next', help='open tasks whose dependencies are done', description='List open tasks that are ready to work on. This does not claim a task.'); s.add_argument('--json', action='store_true')

    s = sub.add_parser('claim', help='claim a task'); s.add_argument('id'); s.add_argument('--worker', help='label for this session (default: $USER)')
    s = sub.add_parser('release', help='release a task claim'); s.add_argument('id')
    s.add_argument('--worker', help='default: the worker that claimed it here'); s.add_argument('--token', help='default: the token saved by ws claim')
    valid_notes = ', '.join(core.NOTE_SECTIONS)
    check = sub.add_parser('check', help='run a check and save its result',
                           description='Run a test command and save its result. Long output is shortened: you see the start, the lines that may name a failure and the end, and a log keeps all of it. If a next step is saved or given with --next, save a checkpoint too; otherwise save just the result. No command? Use checkpoint options.')
    check.add_argument('--task', dest='id', help='task ID (default: your only claimed task)')
    check.add_argument('--next', default=None, help='exact next action (default: saved action); with none, save only the result')
    check.add_argument('--status', choices=core.STATUSES, help='required when no command is supplied')
    check.add_argument('--expected-sha'); check.add_argument('--worker'); check.add_argument('--token')
    length = check.add_mutually_exclusive_group()
    length.add_argument('--tail', type=int, default=None, metavar='N', help='last N lines only; full output in Tasks/logs/<ID>.check-<stamp>.txt')
    length.add_argument('--full', action='store_true', help='show up to 64 KiB, as a terminal does, not only the start and the end')
    check.add_argument('--note', action='append', default=[], metavar='SECTION=TEXT')
    check.add_argument('--try', dest='tried', metavar='TEXT', help='what this try changed: saves its result as one row of `ws task tries` instead of a check')
    check.add_argument('--result', metavar='TEXT', help='with --try: the result is the last line that has this text (default: the last line)')
    check.add_argument('command', nargs=argparse.REMAINDER, help='command after --')

    s = sub.add_parser('checkpoint', help='save task status and next action',
                       description='Save status, next action and optional notes. Aliases like complete/completed and wip/in-progress map to canonical statuses.', formatter_class=argparse.RawDescriptionHelpFormatter,
                       epilog='Examples:\n  ws checkpoint --status in_progress --next "Write the migration"\n'
                              '  ws checkpoint fix-login --status done --note "Do not redo=Session cookies break mobile"\n\n'
                              'Valid note sections: ' + valid_notes)
    s.add_argument('id', nargs='?', help='task ID (default: your only claimed task; see ws task list)'); s.add_argument('--status', required=True, help='canonical statuses: ' + ', '.join(core.STATUSES) + '; common aliases accepted')
    s.add_argument('--next', default='', help='exact next action; required unless status resolves to done')
    s.add_argument('--expected-sha', help='refuse if the task changed since you read it'); s.add_argument('--worker', help='default: the worker that claimed it here'); s.add_argument('--token', help='default: the token saved by ws claim')
    s.add_argument('--note', action='append', default=[], metavar='SECTION=TEXT', help='save text into a section, e.g. "Handoff=Decision: use Postgres"; repeatable')

    s = sub.add_parser('remember', help='save one decision in the current task for the next session')
    s.add_argument('text', help='the decision, e.g. "use Postgres, not SQLite"'); s.add_argument('--task', metavar='ID', help='task to save into (default: your only claimed task)')
    s.add_argument('--replaces', metavar='N|TEXT', help='identify one earlier decision by its brief number or matching text; if none matches, text can identify one Do not redo entry')
    s.add_argument('--team', action='store_true', help='also preview sharing it with the linked team'); s.add_argument('--yes', action='store_true', help='apply the team preview without asking'); s.add_argument('--author', help='name for the team copy')
    s = sub.add_parser('pr-notes', help="print the task's decisions and checks as a PR-description block")
    s.add_argument('id', nargs='?', help='task (default: your only claimed task or the current branch task)')
    s.add_argument('--no-link', action='store_true', help='omit the one-line ai-dev-workspace credit')
    s.add_argument('--recorded-check', action='store_true', help='include the last saved check and whether its compared files have changed')
    s.add_argument('--json', action='store_true', help='print JSON instead of Markdown')
    s = sub.add_parser('recap', help='tasks, decisions and team notes since a date (for standups and handoffs)')
    s.add_argument('--since', default='7d', help='days back or a date, for example 7d or 2026-12-01 (default: 7 days)')
    s.add_argument('--json', action='store_true', help='print JSON instead of Markdown')
    k = sub.add_parser('know', help='save or read categorized knowledge').add_subparsers(dest='action', required=True)
    s = k.add_parser('add', help='save one knowledge entry')
    s.add_argument('text'); s.add_argument('--team', action='store_true', help='also preview sharing it with the linked team'); s.add_argument('--yes', action='store_true', help='apply the team preview without asking'); s.add_argument('--author', help='name for the team copy')
    s.add_argument('--category', default='other', help='product, feature, domain, repo, runbook or other (default other)')
    s = k.add_parser('list', help='list knowledge entries'); s.add_argument('--category', default='', help='only this category'); s.add_argument('--layer', choices=('all', 'private', 'team'), default='all')
    s = k.add_parser('show', help='print one knowledge entry'); s.add_argument('id', help='ID from ws know list')

    s = sub.add_parser('search', help='ranked vault search (snippets, not whole files)'); s.add_argument('query', help='words to look for (3+ letters)'); s.add_argument('--category', default='', help='only knowledge in this category'); s.add_argument('--full', action='store_true', help='show all returned snippets in the terminal')
    sessions = sub.add_parser('sessions', help='search local assistant transcripts').add_subparsers(dest='action', required=True)
    s = sessions.add_parser('search', help='search transcripts of earlier assistant sessions'); s.add_argument('query')
    s.add_argument('--root', action='append', metavar='CLIENT=DIR', help='search explicit transcript directories instead of defaults')
    imports = sub.add_parser('import', help='preview read-only memory sources; save copies only on request').add_subparsers(dest='action', required=True)
    s = imports.add_parser('claude-mem', help='preview a checkpointed SQLite copy; source is never written')
    s.add_argument('--db', required=True); s.add_argument('--project', required=True)
    s.add_argument('--apply', action='store_true', help='show the preview and ask before saving private records')
    s = imports.add_parser('native')
    s.add_argument('--client', choices=(*native.CLIENTS, 'all'), default='all'); s.add_argument('--task'); s.add_argument('--yes', action='store_true')
    l = sub.add_parser('lesson', help='add or search reusable lessons', formatter_class=argparse.RawDescriptionHelpFormatter,
                       epilog='Examples:\n  ws lesson add "Mocked DB hid a bad migration; run migrations in tests" --tag testing\n  ws lesson search migration').add_subparsers(dest='action', required=True)
    s = l.add_parser('add', help='save a lesson: what happened -> rule'); s.add_argument('text'); s.add_argument('--tag', action='append', default=[], help='topic tag; repeatable')
    s.add_argument('--team', action='store_true', help='also preview sharing it with the linked team'); s.add_argument('--yes', action='store_true', help='apply the team preview without asking'); s.add_argument('--author', help='name for the team copy')
    s.add_argument('--path', action='append', default=[], help='relative repo glob; repeat for multiple paths'); s.add_argument('--area', default='')
    s.add_argument('--always', action='store_true', help='standing rule: shown in full in every brief (at most 8 rules, 40 words each, 60 words in total)')
    s.add_argument('--user', action='store_true', help='save the standing rule in user config, not the workspace')
    s = l.add_parser('list', help='list standing rules'); s.add_argument('--user', action='store_true', help='list only user rules')
    s = l.add_parser('remove', help='remove a numbered user standing rule'); s.add_argument('--user', required=True, action='store_true'); s.add_argument('number', type=int)
    s = l.add_parser('search', help='find saved lessons'); s.add_argument('query', nargs='?', default='', help='words to look for (default: all)')
    s = l.add_parser('promote', help='write an inactive draft from a repeated-lesson ID'); s.add_argument('id')
    s = l.add_parser('review', help='list old lesson date stamps for manual review; never delete')
    s.add_argument('--days', type=int, default=60, help='strictly older than this many days (default: 60)')
    s = l.add_parser('suggest', help='read-only lesson candidates from repeated dead ends, duplicates and stale paths; saves nothing')
    s.add_argument('--json', action='store_true', help='print JSON even in a terminal')
    f = sub.add_parser('feedback', help='record or submit product feedback').add_subparsers(dest='action', required=True)
    s = f.add_parser('add', help='record feedback locally'); s.add_argument('text'); s.add_argument('--kind', default='idea', help='idea, bug, praise or friction (default idea)'); s.add_argument('--source', default='user')
    s = f.add_parser('list', help='list feedback items'); s.add_argument('--all', action='store_true', help='include items already done')
    s = f.add_parser('submit', help='turn item N into a GitHub issue (preview first)'); s.add_argument('n', type=int); s.add_argument('--yes', action='store_true')
    s = f.add_parser('link', help='record the issue URL for item N'); s.add_argument('n', type=int); s.add_argument('url')
    _fs_help = 'refresh linked issues from GitHub (read-only GET; skipped with WS_OFFLINE=1): tick closed items, record closure evidence and release-note mentions in .ws/feedback-closures.json'
    f.add_parser('sync', help=_fs_help, description=_fs_help)
    s = sub.add_parser('update', help='check for or install a new kit release'); s.add_argument('--check', action='store_true')
    sub.add_parser('version', help='print the installed kit version')
    s = sub.add_parser('upgrade', help='preview or apply managed workspace updates'); s.add_argument('--dry-run', action='store_true', help='print the changes without writing them'); s.add_argument('--diff', action='store_true', help='show the full diff of every file, not the summary'); s.add_argument('--yes', action='store_true', help='apply without asking (needed in scripts: closed input is no answer and refuses)')
    s.add_argument('--json', action='store_true', help='print JSON instead of human-readable text')
    s = sub.add_parser('resume', help='one bounded read of task state, context and local notices'); s.add_argument('id', nargs='?', help='task ID (omit to read the current task)')
    s = sub.add_parser('export', help='export one task as a standalone handoff (experimental)'); s.add_argument('task', nargs='?', help='task ID; default current task')
    s.add_argument('--handoff', action='store_true', help='print a self-contained handoff (Markdown) to stdout; use -o FILE to write it to a new file'); s.add_argument('-o', '--output', metavar='FILE', help='write to FILE instead of stdout (never overwrites)')
    s.add_argument('--goal', help='with --handoff: put this goal and the branch\'s changed files at the top, for a fresh session')
    sub.add_parser('notices', help='updates, fixed issues and unshared feedback worth mentioning')
    s = sub.add_parser('assist', help='suggest improvements; apply only after explicit permission')
    s.add_argument('action', nargs='?', choices=('apply', 'decide', 'review')); s.add_argument('id', nargs='?')
    s.add_argument('decision', nargs='?', choices=('accepted', 'declined', 'snoozed', 'always')); s.add_argument('--until')
    for command in ('brief', 'nudge'):
        s = sub.add_parser(command, help='local task memory for assistant sessions')
        s.add_argument('--hook', action='store_true', help='consume assistant hook input on stdin')
        s.add_argument('--client', choices=('claude', 'codex', 'cursor', 'gemini', 'vscode', 'antigravity'), default='claude')
        if command == 'brief': s.add_argument('--refresh', action='store_true', help='also refresh the saved task summary in assistant instruction files')
        else:
            action = s.add_mutually_exclusive_group()
            action.add_argument('--pause', action='store_true', help='pause the checkpoint reminder for 24 hours in the session whose nudge hook runs next (within 10 minutes); with several sessions open, run it when only this one is active')
            action.add_argument('--resume', action='store_true', help='resume this hook session’s checkpoint reminder')
    s = sub.add_parser('digest', help='summarise a big log/JSON file deterministically'); s.add_argument('file')
    s.add_argument('--focus', help='show regex-matching line prefixes before the summary (bounded regex; 4096 chars/line)')
    s.add_argument('--local-summary', action='store_true', help='also use the configured local-llm pack')
    s = sub.add_parser('paste', help='save clipboard or stdin to the private inbox and show its digest')
    s.add_argument('--hook', action='store_true', help=argparse.SUPPRESS)
    s.add_argument('--client', choices=('claude', 'codex', 'cursor', 'gemini'), default='claude')
    r = sub.add_parser('run', help='orchestration step tracking').add_subparsers(dest='action', required=True)
    s = r.add_parser('log', help='record one delegated worker step (skip for solo work)', formatter_class=argparse.RawDescriptionHelpFormatter,
                     epilog='Example:\n  ws run log T-1 build --provider codex --result ok --check "pytest=0" --files 3')
    s.add_argument('task'); s.add_argument('step'); s.add_argument('--provider', required=True)
    s.add_argument('--model', default=''); s.add_argument('--tokens-in', type=int, default=0); s.add_argument('--tokens-out', type=int, default=0)
    s.add_argument('--seconds', type=float, default=0); s.add_argument('--result', default='ok'); s.add_argument('--note', default='')
    s.add_argument('--worker-role', default=''); s.add_argument('--effort', default='')
    s.add_argument('--check', action='append', default=[]); s.add_argument('--files', help='count, or a comma/space-separated path list (only the count is stored)')
    s.add_argument('--verdict', choices=('accepted', 'changes', 'rejected'), default=''); s.add_argument('--findings', help='count, or free text (stores a count; text goes into the note)')
    s = r.add_parser('report'); s.add_argument('task', nargs='?')
    s = r.add_parser('import'); s.add_argument('source', choices=('codeburn',)); s.add_argument('--since'); s.add_argument('--task')
    s = sub.add_parser('trace', help='read-only Markdown timeline of reported orchestration steps'); s.add_argument('task')

    args = sys.argv[1:] if argv is None else argv
    if args[:2] == ['help', 'all']:
        from .help_pages import full
        full(p, args[2:]).print_help()
        return 0
    if len(args) > 1 and args[0] == 'help':  # `ws help X` is `ws X --help`
        args = argv = [*args[1:], '--help']
    if args in (['--help'], ['-h'], ['help']):
        p.usage = '%(prog)s [options] {' + ','.join(DAILY_COMMANDS) + '}'
    if args == ['help']:
        p.print_help()
        return 0
    if len(args) == 1 and args[0].startswith('--'):
        option = args[0].partition('=')[0]
        if option != '--' and not any(name.startswith(option) for name in p._option_string_actions):
            p.error(f'unrecognized option: {option}. Run ws --help')
    a = p.parse_args(argv)
    if a.cmd == 'team' and isinstance(a.folder, str):  # `--folder PATH` supplies the remote
        if a.remote and a.remote != a.folder: p.error('give the folder path once: ws team link --folder PATH')
        a.remote, a.folder = a.folder, True
    try:
        for value in vars(a).values():  # a lone surrogate or invalid byte would crash every write path
            for text in (value if isinstance(value, list) else [value]):
                if isinstance(text, str):
                    try: text.encode('utf-8')
                    except UnicodeEncodeError: raise core.WsError('Text must be valid UTF-8; re-save it as UTF-8 and retry.')
        if a.cmd == 'demo':
            from . import demo
            if a.workspace_root: raise core.WsError('ws demo uses its own disposable workspace; omit --workspace-root.')
            out(demo.run()); return 0
        if a.cmd == 'start':
            from . import repo
            if a.workspace_root: raise core.WsError('ws start does not take --workspace-root; run it again without the flag, inside the code repo.')
            try: result = repo.start(a.yes, a.dry_run, a.workspace, a.undo, a.memory_dir, a.no_import, delete_memory=a.delete_memory, assistants=a.assistants, diff=a.diff, no_capture=a.no_capture)
            except core.WsError: raise  # already says what to do; the prefix below is for unexpected file errors
            except (OSError, ValueError) as exc:
                from . import start_line
                top = core.checkout_top(Path.cwd()) if isinstance(exc, ValueError) else None  # no JSON: mostly the setup record itself
                raise core.WsError(top and start_line.link_trouble(top) or f'Repo setup stopped; review local files before retrying: {exc}') from None
            if result and result.get('undone'):
                left = result.get('left')
                message = ('Kept edited repo wiring; ' if result.get('partial') else
                           'Removed repo wiring except from files Git tracks; ' if left else 'Removed repo wiring; ')
                if result.get('memory_gone'):
                    message += 'the private memory folder was already gone (deleted, or its disk is not connected): '
                else:
                    message += 'private memory deleted at ' if result.get('memory_deleted') else 'private memory kept at '
                if not (result.get('partial') or left or result.get('memory_deleted') or result.get('memory_gone')):
                    out(f"Removed the ws setup. Your saved notes stay in {result['root']}.")
                else: out(message + result['root'])
                if not result.get('memory_deleted') and not result.get('memory_gone'):
                    commands = result.get('reconnect', [])
                    if commands:
                        out(('After reviewing kept wiring, complete undo before reconnecting:' if result.get('partial')
                             else 'Reconnect this memory with:') + '\n' + '\n'.join('  ' + command for command in commands))
                    else:
                        out('Review the recorded workspace and assistant selection before reconnecting.')
                if left: out('Still in files Git tracks; take these out yourself, then commit: ' + '; '.join(left))
                return 2 if result.get('partial') else 0
            if result:
                changed = result.get('refreshed') or []
                pending = a.dry_run and changed
                terminal = human() and sys.stderr.isatty()
                out(('Partial setup: ' if result.get('partial') else f"Refresh pending (preview only, run ws start{' --no-capture' if a.no_capture else ''} to apply it): " if pending else 'Refreshed setup: ' if changed else 'Already set up: ' if result['already'] else 'Set up: ') + result['root'] + '; assistants: ' + (', '.join(result['assistants']) or 'none detected') + start_summary(result, terminal, preview=a.dry_run))
                if result.get('stale') and not result.get('partial'):
                    out(f"Not yet refreshed for this version: {', '.join(result['stale'])}. Run ws start without --assistants to refresh {'it' if len(result['stale']) == 1 else 'them'}.")
                if result.get('new_memory'): out(f"{result['root']} was empty, so this is a NEW memory. {repo.EMPTY_CHECK}")
                if result['already'] and a.assistants is None and not {'claude', 'codex'}.issubset(result['assistants']):
                    out('To add assistants, run ws start --assistants claude,codex (include the assistants you want).')
                # A finished branch record is not necessarily the task the brief selected.
                # Ask the existing brief formatter for its selected ID, without changing the selection or setup.
                brief_selected = False
                if result['already'] and not a.dry_run and not result.get('partial') and not result.get('unconfigured') and result['task']:
                    try:
                        root = Path(result['root'])
                        record = core.task_read(root, result['task'], ['Next action'])
                        if not record.get('conflicted') and record['meta'].get('status') == 'done':
                            core.brief_and_summary(root)
                            selected_task = core.brief_task()
                            if selected_task and selected_task != result['task']:
                                result = dict(result, task=selected_task, several=False, finished=False)
                                brief_selected = True
                    except (core.WsError, OSError, ValueError):
                        pass
                recover = f"; if a new session does not mention task {result['task']}, run ws brief here and paste only the lines the assistant needs" if result['task'] else ''
                failed = result.get('unconfigured') or {}
                ready = [c.split(' ')[0] for c in result['assistants'] if c.split(' ')[0] not in failed]
                missing_cli = [n for n in ('Claude', 'Codex') if terminal and n.lower() in ready and result.get('cli_found', {}).get(n.lower()) is False]
                chosen = [n for n in ('Claude', 'Codex') if n.lower() in ready and n not in missing_cli]
                opening = 'Open this repo in ' + ('Claude' if 'Claude' in chosen else 'your assistant') + ' as usual and trust local hooks/MCP when asked'
                if 'Codex' in chosen:  # Codex loads no hook before it is approved, and does not always ask
                    opening = (opening + '. In' if 'Claude' in chosen else 'Open this repo in') + ' Codex, trust the folder, type /hooks once, look at the entries and approve only the ones that start ws, then open a new session'
                opening += recover + '.'
                if missing_cli:
                    absent = ' and '.join(missing_cli)
                    notice = f'{absent}: CLI not found on PATH. You can use ws brief now without the assistant; make the needed CLI available, then run ws start here for the client steps.'
                    if chosen or any(c not in ('claude', 'codex') for c in ready):
                        opening += ' ' + notice
                    else:
                        opening = notice
                following = 'task ' + result['task'] if result['task'] else 'no saved task'
                following += ' (' + result['branch'] + '); work normally and save a checkpoint before stopping.'
                if result['task'] and core.save_needs_claim(result['root'], result['repo'], result['branch'], result['task']): following = f"task {result['task']} ({result['branch']}); run `ws claim {result['task']}` before you save."
                if terminal and not a.dry_run and not result.get('partial') and not failed and not result['task']:
                    following = f"no saved task ({result['branch']}); run ws brief here for the next save step."
                if terminal and not a.dry_run and not result.get('partial') and not failed and result['task']:
                    # The selected record is already known; only its display status is needed here.
                    # If it changed or cannot be read, keep the existing setup message.
                    try:
                        record = core.task_read(Path(result['root']), result['task'], ['Next action'])
                        if not record.get('conflicted') and record['meta'].get('status') == 'done':
                            following = core._done_branch_task_text(Path(result['root']), result['task'], result['branch'])
                    except (core.WsError, OSError, ValueError):
                        pass
                if brief_selected: following = f"task {result['task']} (selected by ws brief); name it when saving a checkpoint."
                if result.get('several'): following = f"several open tasks ({result['branch']}); `ws task list` shows them. Name one by its ID when you save."
                if result.get('finished'): following = f"all tasks found for branch {result['branch']} are done; `ws task list` shows every task. For new work: `ws task new <id> \"<title>\" --branch {shlex.quote(result['branch'])}`, then `ws claim <id>`."
                if failed:  # name what failed first, and offer only the assistants that are wired
                    names = {'claude': 'Claude', 'codex': 'Codex', 'cursor': 'Cursor', 'vscode': 'VS Code', 'gemini': 'Gemini', 'antigravity': 'Antigravity'}
                    broken = ', '.join(f'{names.get(c, c)} ({name})' for c, name in failed.items())
                    if not chosen and not missing_cli: opening = 'Until then, run ws brief here and give your assistant only the lines it needs.' if result['task'] else ''
                    opening = f'Not set up: {broken}; see the messages above. {opening}'.rstrip()
                    following = f'fix {broken}, then run ws start --yes; {following}'
                out(opening)
                out('Next: ' + following)
                if result.get('starter'): out(f"Looks like {repo.STARTERS[result['starter']]}: ws pack add {result['starter']} adds a few starter rules (optional).")
                if repo.plugin_duplicates(Path(result['root']), only=result.get('repo')):
                    print('Note: the ai-dev-workspace Claude Code plugin is also enabled, so Claude gets two briefs per session. Disable the plugin, or run ws start --undo here.', file=sys.stderr)
            return 2 if result and result.get('partial') else 0
        if a.cmd == 'setup' and a.detect:
            from . import setup
            if a.assistants is not None or a.preset: raise core.WsError('--detect cannot configure assistants; run ws setup --detect alone, then ws setup --assistants a,b.')
            out(setup.detect()); return 0
        # These write the path of this ws into settings or rules, as ws start does (it checks for itself).
        if (a.cmd in ('init', 'connect') or a.cmd == 'setup' and a.apply or a.cmd == 'upgrade' and not a.dry_run or a.cmd == 'pack' and a.action == 'add') and core.one_time_copy():
            raise core.WsError(core.ONE_TIME + ' Nothing was changed.')
        if a.cmd == 'init':
            cfg = core.init(a.dir, a.name or Path(a.dir).expanduser().resolve().name, a.pack, a.repo)
            collision_notices(cfg)
            for connection in cfg.get('connections', []):
                if connection['client'] == 'codex':
                    out('codex: not connected yet; run `ws connect codex` if you use Codex.')
                else:
                    out(f"{connection['client']}: {connection.get('note', 'already connected')}")
            out(f"Workspace '{cfg['name']}' created in {Path(a.dir).resolve()} (packs: {', '.join(cfg['packs']) or 'none'}).\n"
                f"Next: cd {core.command_line([str(Path(a.dir).resolve())])} && ws connect claude   (or codex, cursor, vscode, gemini)\n"
                f"Then: ws task new <ID> \"<title>\" && ws claim <ID>   — guide: docs/SETUP.md")
            return 0
        if a.cmd == 'packs':
            out({n: core.pack_manifest(n)['description'] for n in core.available_packs()}); return 0
        if a.cmd == 'tools':
            try:
                root = core.find_root(a.workspace_root)
            except core.WsError:
                root = None
            out(core.tool_costs(root) if a.cost else core.tools(root)); return 0
        if a.cmd == 'version':
            out(core.kit_meta()['version']); return 0
        if a.cmd == 'update':
            def installed(done):  # a real source update only; the package route just prints a command, and a pull can be a no-op
                if 'updated_to' in done and 'up to date' not in done.get('git', '').lower().replace('-', ' '): print(RELOAD_NOTE, file=sys.stderr)
                return 0
            if core.PACKAGED and not a.check:
                out(core.update_kit()); return 0
            res = core.check_update(force=True)
            if a.check:
                from .updates import kit_preflight
                res['preflight'] = kit_preflight()
            if a.check or not res.get('update_available'):
                out(res); return 0
            done = core.update_kit(); out(done); return installed(done)
        if a.cmd == 'doctor':
            if a.support:
                from . import support
                if a.mcp or a.text:
                    raise core.WsError('Use ws doctor --support without --mcp or --text for a local JSON card.')
                card, status = support.snapshot(a.workspace_root)
                print(core.redact(json.dumps(card, indent=2)))  # the card is an allowlist; redact anyway so a future free-text field cannot leak
                return status
            problem = ''
            try:
                root = core.find_root(a.workspace_root)
            except core.WsError as exc:
                root = None
                if not str(exc).startswith('No workspace found here'): problem = str(exc)  # a broken repo link, not just "no workspace here"
            try:
                report = core.doctor(root, a.mcp)
            except (OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
                failed = getattr(exc, 'filename', None) if isinstance(exc, OSError) else None
                if failed and Path(str(failed)).name != 'workspace.json':  # name the file that failed, not workspace.json
                    problem = f'{failed} is unreadable ({exc.strerror or exc}); fix its permissions or move it, then run ws doctor again.'
                else: problem = f'workspace.json is unreadable ({exc}); fix or restore it, or run ws start --undo in a started repo.'
                report = core.doctor(None, a.mcp)
            if problem: report['workspace_error'] = problem
            from . import claude_settings, rules_audit
            report['claude_settings'] = claude_settings.observe(Path.cwd())
            report['broad_allows'] = rules_audit.broad_allows()  # user-level allows apply to every project; advice only, the verdict stays
            # Keep the documented JSON fields for scripts; text_doctor leaves the catalog to ws tools.
            if a.json and not a.text: print(json.dumps(core.printable_tree(report), indent=2, ensure_ascii=False))
            elif a.text or human():
                if not report.get('workspace') and not report.get('workspace_error') and report.get('core', {}).get('git'):
                    try: report['in_git_worktree'] = core.git_read(Path.cwd(), 'rev-parse', '--is-inside-work-tree').strip() == 'true'
                    except (OSError, subprocess.SubprocessError): report['in_git_worktree'] = False
                out(text_doctor(report))
            else: out(report)
            return 0
        if a.cmd == 'trace-check':  # no workspace needed: it reads only the named transcript
            from . import trace_checks
            report = trace_checks.check_file(a.transcript, a.client, a.protect)
            out(trace_checks.text(report) if not a.json and (a.text or human()) else report)
            return 0 if report['passed'] else 1
        if a.cmd == 'stage-hunk':  # git only: no workspace needed
            from . import stage_hunk
            out(f'Staged hunk: {stage_hunk.stage_hunk(a.repo, a.file, a.match)}')
            return 0
        if a.cmd == 'audit':
            from . import audit
            report = audit.audit(a.repo)
            out(audit.text(report) if a.text or human() else report); return 0
        if a.cmd == 'guard':  # no workspace lookup: runs before every tool call, and any error must allow the call
            from . import guards
            try: payload = core.stdin_json()
            except ValueError: payload = {}
            print(json.dumps(guards.hook(payload if isinstance(payload, dict) else {}, client=getattr(a, 'client', 'claude')))); return 0
        if a.cmd == 'digest-hint':
            from . import digest_hint
            try:
                payload = core.json_loads(_read_limited_stdin())
                result = digest_hint.hook(core.find_root(a.workspace_root), payload)
            except InputTooLarge:  # the case the hint matters most: advise on size alone
                try: result = digest_hint.oversize(core.find_root(a.workspace_root), core.MAX_READ_BYTES)
                except (ValueError, OSError, core.WsError): result = {}
            except (ValueError, OSError, core.WsError, RecursionError): result = {}
            print(json.dumps(result)); return 0
        if a.cmd == 'discipline':  # advisory only: any error prints {} so the tool result reaches the model unchanged
            from . import discipline
            try:
                payload = core.stdin_json()
                result = discipline.hook(core.find_root(a.workspace_root), payload) if isinstance(payload, dict) and payload.get('hook_event_name') in ('PostToolUse', 'PostToolUseFailure') else {}
            except (ValueError, OSError, core.WsError): result = {}
            print(json.dumps(result)); return 0
        if a.cmd == 'sessions':
            roots = None
            if a.root:
                roots = {}
                for value in a.root:
                    client, separator, directory = value.partition('=')
                    if client not in ('claude', 'codex', 'cursor', 'gemini') or not separator or not directory:
                        raise core.WsError('Use ws sessions search <query> --root cursor=<dir> (or claude, codex, gemini).')
                    roots[client] = Path(directory).expanduser()
            out(core.session_search(a.query, roots, hide_private=True)); return 0
        if a.cmd == 'lesson' and getattr(a, 'user', False):
            from . import user_standing
            if a.action == 'add':
                if not a.always or a.team or a.tag or a.path or a.area or a.yes or a.author:
                    raise core.WsError('--user needs --always and cannot be combined with team or lesson metadata options; use ws lesson add --user --always "text".')
                out(user_standing.add(a.text))
            elif a.action == 'list':
                rules = user_standing.list_rules()
                out('\n'.join(f'{i}. {rule}' for i, rule in enumerate(rules, 1)) or 'No user standing rules.')
            else:
                out(user_standing.remove(a.number))
            return 0
        if a.cmd == 'status' and a.versions:
            from . import versions
            report = versions.observe(a.workspace_root, RELOAD_NOTE)
            if a.json: print(json.dumps(core.printable_tree(report), indent=2, ensure_ascii=False))
            else: out(versions.text(report) if a.text or human() else report)
            return 0
        try: root = core.find_root(a.workspace_root)
        except core.WsError as exc:
            if a.cmd != 'pack' or not str(exc).startswith('No workspace found here'): raise
            name = a.name or '<name>'  # a pack needs a workspace, which `ws start` creates
            raise core.WsError(f'No workspace.json found here or above. In a git repo run `ws start` first, then `ws pack {a.action} {name}` and `ws start` again to wire it; otherwise `ws init <dir>`, or set WS_ROOT.')
        explicit = (getattr(a, 'task', None) if a.cmd in ('remember', 'export') else
                    getattr(a, 'id', None) if a.cmd in ('checkpoint', 'check', 'resume', 'pr-notes', 'release', 'claim') or a.cmd == 'task' and getattr(a, 'action', None) == 'show' else None)
        if explicit and (note := core.other_repository_note(root, explicit)): print(note, file=sys.stderr)
        if not explicit and a.cmd in ('remember', 'checkpoint', 'check', 'pr-notes', 'resume', 'export'):  # the command picks the task
            from . import resume
            picked = '' if a.cmd in ('resume', 'export') else core.sole_local_claim(root)
            if not picked and a.cmd in ('pr-notes', 'resume', 'export'): picked = (resume._task(root, None) or {}).get('id')
            if not picked and a.cmd in ('pr-notes', 'resume', 'export') and (hint := core.unlisted_hint(root) or core.several_claims_hint(root) or core.unread_hint(root)): print(hint, file=sys.stderr)
            if note := core.foreign_task_note(root, picked): print(note, file=sys.stderr)
        def brief_with_commands(task_id):
            from . import resume
            message, summary = core.brief_and_summary(root, task_id, hint=True)
            return resume.brief_with_commands(root, message), summary
        def say_left_out(task_id, *saved, typed=None):
            from . import resume
            if said := resume.left_out(root, task_id, saved, typed): print(said, file=sys.stderr)
        @core.contextlib.contextmanager
        def saved_locally():  # the record is already saved; say so when sharing it cannot go ahead
            try: yield
            except (core.WsError, ValueError, OSError) as exc: raise core.WsError(f'Saved locally, not shared: {exc}; fix that, then share again.') from None
        def share_gate(item, remove=False):
            from . import sharing
            author = getattr(a, 'author', None)
            if author is None: author = sharing.default_author(root)
            from . import team_ui
            plan = sharing.preview(root, item, remove, author, as_format=getattr(a, 'as_format', '')); show(plan, team_ui.share)
            if getattr(a, 'dry_run', False) or plan['unchanged']: return
            if not a.yes:
                print('Apply this exact local team preview? [y/N]')
                if not ask(): return
            out(sharing.apply(root, plan))
        if a.cmd in ('share', 'unshare'):
            share_gate(a.item, a.cmd == 'unshare'); return 0
        if a.cmd == 'scope':
            from . import scope
            out(scope.record(root, a.item, a.value, a.expected_sha)); return 0
        if a.cmd == 'sync':
            from . import team_sync, team_auto
            if a.automatic and not a.pull_only: raise core.WsError('--automatic requires --pull-only; add --pull-only.')
            if a.pull_only:
                if a.dry_run: raise core.WsError('--pull-only cannot combine with --dry-run; omit --dry-run for a read-only pull.')
                out(team_auto.pull(root, a.automatic)); return 0
            if a.daily:
                plan = team_auto.schedule(root, a.daily); out(plan)
                if not a.dry_run and plan['supported'] and (a.yes or ask('Activate this exact daily read-only job? [y/N] ')):
                    out(team_auto.schedule(root, a.daily, True, plan))
                return 0
            from . import team_ui
            before = team_ui.entries(root)
            plan = team_sync.preview(root); show(plan, team_ui.sync); published = None
            if not (a.dry_run or not plan['files']) and (a.yes or ask('Publish this exact team sync preview? [y/N] ')):
                out(team_sync.apply(root, plan)); published = list(plan['files'])
            print(team_ui.sync_line(before, team_ui.entries(root), published, len(plan['files'])), file=sys.stderr)  # stderr: stdout stays JSON for scripts
            return 0
        if a.cmd == 'team':
            if a.action == 'status':
                from . import team_status
                if not a.remote and not a.disable_status:
                    rows = team_status.list_entries(root); out(rows)
                    if not rows['entries'] and not rows['warnings']:
                        print('No team status shared. Status sharing is off until someone opts in with ws team status --publish-status (previewed first).', file=sys.stderr)
                    return 0
                plan = team_status.preview(root, a.remote, a.author, a.publish_status, a.disable_status); out(plan)
                if not a.dry_run and (a.yes or ask('Save this exact local status preview? [y/N] ')):
                    out(team_status.apply(root, plan))
                return 0
            if a.action in ('init', 'link') and not a.remote:
                raise core.WsError(f'The remote is missing: run `ws team {a.action} <private-repo>`' + (' (or a folder path with --folder).' if a.folder else '.'))
            if a.folder:
                from . import team_folder
                if a.action not in ('init','link'): raise core.WsError('--folder supports init/link; unlink uses ws team unlink.')
                handler = team_folder.initialize if a.action=='init' else team_folder.link
                from . import team_ui
                plan = handler(root, a.remote, attest=a.attest_private, auto_pull=bool(a.auto_pull))
                if a.dry_run or plan.get('already') or not a.yes: show(plan, team_ui.team)  # with --yes only the result prints
                if not a.dry_run and not plan.get('already') and (a.yes or ask('Link this exact private folder snapshot? [y/N] ')):
                    pulls = a.auto_pull
                    if pulls is None and not a.yes:
                        pulls = ask('Keep team knowledge updated automatically (read-only pulls)? [y/N] ')
                        plan['auto_pull'] = bool(pulls)
                    show(handler(root, a.remote, True, a.attest_private, bool(pulls), plan), team_ui.team_done)
                return 0
            from . import team, team_ui
            plan = team.manage(root, a.action, a.remote, attest=a.attest_private,
                               auto_pull=bool(a.auto_pull), verifier=a.verify_with)
            if a.dry_run or plan.get('already') or not a.yes: show(plan, team_ui.team)  # with --yes only the result prints
            if a.dry_run or plan.get('already'): return 0
            if not a.yes:
                print('Apply this team preview? [y/N]')
                if not ask(): return 0
            pulls = a.auto_pull
            if pulls is None and not a.yes and a.action != 'unlink':
                print('Keep team knowledge updated automatically (pull at session start and daily)? [y/N]')
                pulls = ask()
            show(team.manage(root, a.action, a.remote, True, a.attest_private, bool(pulls), a.verify_with, plan['sha']), team_ui.team_done)
            return 0
        if a.cmd == 'setup':
            from . import setup
            if a.assistants is not None: selected = [name.strip().lower() for name in a.assistants.split(',')]
            elif a.preset:
                from . import orchestration
                selected = json.loads(orchestration.routing_template(a.preset))['assistants']
            elif sys.stdin.isatty():
                detected = [item['assistant'] for item in setup.detect() if item['cli_available'] or item['apps']]
                print('Detected: ' + (', '.join(detected) or 'none') + '. Login/model access is not checked.', file=sys.stderr)
                selected = [name.strip().lower() for name in input('Which assistants do you use? (comma-separated names): ').split(',')]
            else: raise core.WsError('Non-interactive setup needs --assistants a,b or --preset NAME; pass one of them.')
            result = setup.configure(root, selected, a.preset, dry_run=not a.apply)
            out(result); return 2 if result.get('partial') else 0
        if a.cmd == 'route':
            from . import orchestration
            result = orchestration.route(root, a.role)
            out(text_route(result) if a.text or human() else result); return 0 if result['available'] else 2
        if a.cmd == 'worker':
            from . import workers
            if a.action == 'launch': out(workers.launch(root, a.id)); return 0
            def confirm(plan):
                print(json.dumps(plan, indent=2), file=sys.stderr)
                print('Apply this worker ' + a.action + ' action? [y/N] ', end='', file=sys.stderr)
                return ask()
            approval = None if a.yes else confirm
            if a.action == 'review': out(workers.review(root, a.id, a.approve, approval))
            elif a.action in ('accept', 'discard'): out(getattr(workers, a.action)(root, a.id, apply=not a.dry_run, confirm=approval))
            else: out(workers.prepare(root, a.task, a.scope, a.base, apply=not a.dry_run, confirm=approval))
            return 0
        if a.cmd == 'delegate':
            from . import orchestration
            if a.selftest:
                if a.task or a.role or a.diff: raise core.WsError('Selftest takes no task, role or diff; run ws delegate --help.')
                binding = orchestration.route(root, 'explorer', a.provider)
                result = orchestration.selftest(root, a.provider, run=binding['provider'] != 'claude' or a.run)
                out(result); return result['exit_code']
            if not a.task or not a.role or a.provider: raise core.WsError('Delegate requires task and --role; pass both (--provider is selftest-only).')
            result = orchestration.delegate(root, a.task, a.role, a.run, a.diff); out(result); return 0 if result.get('exit_code', 0) == 0 else 2
        if a.cmd == 'upgrade':
            from . import upgrade
            if getattr(a, 'json', False) and not a.yes and not a.dry_run:
                raise core.WsError('ws upgrade --json requires --yes or --dry-run.')
            def show_upgrade(result):
                if getattr(a, 'json', False): return
                out(('\n'.join(c['diff'] for c in result['changes']) if a.diff else f'In the notes folder {root}:\n' + upgrade.summary(result['changes'])) if result['changes'] else 'No changes.')
            result = core.upgrade_workspace(root, True)  # preview first; applying re-plans under the lock
            show_upgrade(result)
            if not a.dry_run:
                if result['changes'] and not a.yes:
                    print('Apply this upgrade? [y/N] ', end='', file=sys.stderr)
                    try: go = input().strip().lower() in ('y', 'yes')
                    except EOFError: print(file=sys.stderr); raise core.WsError('No confirmation; use ws upgrade --yes or --dry-run.')
                    if not go: out('Not applied.'); return 0
                applied = bool(result['changes'])
                result = core.upgrade_workspace(root, False, result['changes'])  # refuses if the plan changed since the preview
                if applied and not getattr(a, 'json', False):
                    print(upgrade.migration_result(root, result), file=sys.stderr)
            if getattr(a, 'json', False) or os.environ.get('WS_JSON'): out({'pending_review': result['pending'], 'backups': result['backups']})
            else:  # people get short lines, and nothing for an empty list; the JSON block is for --json (or WS_JSON=1)
                if result['pending']: out(f"Pending review: {len(result['pending'])} file(s): {', '.join(result['pending'])}")
                if result['backups']: out(f"Backups: {len(result['backups'])} file(s) under {'/'.join(result['backups'][0].split('/')[:3])}")
            if not a.dry_run and result['changes']: print(RELOAD_NOTE, file=sys.stderr)  # only when files were written
            if not a.dry_run and not a.diff and not getattr(a, 'json', False) and human() and sys.stderr.isatty():
                from . import repo
                hints = repo.wiring_hints(repo.wiring_status(root))
                if hints and not result['changes']:
                    print('\n'.join(hints), file=sys.stderr)
                if result['pending']:
                    print('Next: review pending .ws-new files, then follow any repo wiring steps above before restarting sessions.', file=sys.stderr)
                elif hints:
                    print('Next: follow the repo wiring steps above, then start a new assistant session or reload MCP connections.', file=sys.stderr)
                elif result['changes']:
                    print('Next: start a new assistant session or reload MCP connections.', file=sys.stderr)
            return 0
        if a.cmd == 'assist':
            out(assist.apply(root, a.id) if a.action == 'apply' else
                assist.decide(root, a.id, a.decision, a.until) if a.action == 'decide' else
                assist.review(root, a.id) if a.action == 'review' else assist.present_suggestions(root)); return 0
        if a.cmd == 'stats':
            res = core.stats(root)
            if a.text or human():
                capture_warning = '; captured text may have lost spaces' if res['capture'].get('spaces_removed_warning') else ''
                lines = [f"Tasks: {res['tasks']}; capture: {res['capture']['outcome']} ({res['capture']['reason']}){capture_warning}; "
                         f"workspace {res['workspace_version'] or 'unknown'}, CLI {res['cli_version']}"]
                lines += [f"  {t['id']}: {t['status']}, {t['bytes']} bytes, {t['checkpoints']} checkpoints, Handoff {t['handoff_words']} words"
                          for t in res['largest']]
                lines += ['Warnings:'] + [f'  - {w}' for w in res['warnings']] if res['warnings'] else ['No warnings.']
                out('\n'.join(lines))
            else: out(res)
            return 0
        if a.cmd in PATIENT: core.PATIENCE.times = core.PATIENT_TIMES
        if a.cmd in ('status', 'brief') and not getattr(a, 'hook', False):
            from . import repo as wiring
            if gone := wiring.hooks_without_program(root): print(gone, file=sys.stderr)
        if a.cmd == 'status':
            result = core.status(root)
            out(text_status(result) if not a.json and (a.text or human()) else result)
        elif a.cmd == 'needs-you':
            from . import needs_you
            result = needs_you.items(root)
            out(needs_you.text(result) if not a.json and (a.text or human()) else result)
        elif a.cmd == 'map': out(core.codebase_map(root, a.repo, allow_external=bool(a.repo)))
        elif a.cmd == 'pack':
            from . import packs
            if a.action == 'add' and a.source and not a.name: result = packs.add(root, a.source)
            elif a.action == 'add' and a.name and not a.source: result = core.pack_add(root, a.name)
            elif a.action == 'remove' and a.name and not a.source: result = packs.remove(root, a.name)
            else: raise core.WsError('Use ws pack add <name>, ws pack add --from <dir>, or ws pack remove <name>.')
            collision_notices(result)
            out(result)
        elif a.cmd in ('brief', 'nudge'):
            from . import start_line
            if a.hook: core.memo_git(True)  # session_task, observe and the brief share one git state
            try: payload = core.stdin_json() if a.hook else {}
            except ValueError: raise core.WsError('Hook input must be a JSON object; stdin was empty or not JSON. Check the client hook config (ws connect).')
            branch_task, trouble = None, ''
            if not isinstance(payload, dict):
                raise core.WsError('Hook input must be a JSON object; check the client hook config (ws connect).')
            cwd = payload.get('cwd')  # a client may start the hook elsewhere: answer for the folder it names
            if isinstance(cwd, str) and os.path.isabs(cwd) or a.hook and cwd is None:
                try:
                    if cwd: os.chdir(cwd); core.drop_caller_git()
                    if folder := core.session_folder(root, cwd, bool(a.workspace_root)): os.chdir(folder); core.drop_caller_git(); payload['cwd'] = folder
                except OSError: pass
            if a.cmd == 'nudge' and (a.pause or a.resume):
                if a.hook and not payload.get('session_id'):
                    raise core.WsError('--pause/--resume --hook requires a non-empty session_id; check the client hook config (ws connect).')
                core.nudge_pause(root, payload.get('session_id') if a.hook else None, paused=a.pause)
                out({})
                return 0
            if a.client == 'antigravity':
                if 'transcriptPath' in payload and 'transcript_path' not in payload:
                    payload['transcript_path'] = payload.get('transcriptPath')
                if 'conversationId' in payload and 'session_id' not in payload:
                    payload['session_id'] = payload.get('conversationId')
                if 'workspacePaths' in payload and 'cwd' not in payload and isinstance(payload['workspacePaths'], list) and payload['workspacePaths']:
                    payload['cwd'] = payload['workspacePaths'][0]
                if 'hook_event_name' not in payload and 'hookEventName' in payload:
                    payload['hook_event_name'] = payload.get('hookEventName')
                if 'hook_event_name' not in payload and a.cmd == 'brief':
                    payload['hook_event_name'] = 'SessionStart'
            if a.hook and a.cmd == 'brief' and payload.get('hook_event_name') in ('SessionStart', 'sessionStart'):
                from . import team_auto
                update = team_auto.maybe_pull(root)
                if update and update.get('warning'): print(update['warning'], file=sys.stderr)
                try: branch_task = core.session_task(root, payload.get('cwd'), session_id=payload.get('session_id'), client=a.client)
                except core.MemoryTrouble as exc: trouble = str(exc)
                except core.WsError: branch_task = None  # a bad cwd must not hide the brief
            if a.hook:
                try: assist.observe(root, {**payload, 'client': a.client}, selected_task=branch_task)
                except OSError: pass  # Optional usage metadata must not block read-only memory.
            if a.hook and a.cmd == 'nudge' and payload.get('hook_event_name') in ('SessionEnd', 'sessionEnd'):
                core.nudge_pause(root, payload.get('session_id'), paused=False)
            elif a.hook and a.cmd == 'nudge':
                core.nudge_pause(root, payload.get('session_id'))
            def handed_over():
                from . import handover
                sys.stdout.flush()  # record only what really left the hook
                task = core.brief_task()
                handover.record(root, a.client, task, start_line.receipt(root, task, core.session_place()) if task and not trouble else None)
            def at_start():
                """The brief and the user's line; notes that were not loaded, or only partly, come first in both."""
                message, summary = brief_with_commands(branch_task)
                if not a.hook: return message, summary
                if core.UNPICKED in message: start_line.require_link(payload.get('cwd') or Path.cwd())
                task = core.brief_task()
                loud = trouble or task and start_line.cut_off(root, task)
                if loud: return '\n\n'.join(filter(None, (loud, message))), loud
                return message, start_line.with_check(root, task, summary)
            notice = ''
            def capture(client):
                nonlocal notice
                if core.unlisted_repository(root): return  # an unproven folder's session is not saved into a task
                reasons = []
                latest = (payload.get('last_assistant_message') if client == 'claude'
                          and payload.get('hook_event_name') == 'Stop' else None)
                core.capture_decisions(root, payload.get('transcript_path'), client,
                                       assist.session_task(root, payload.get('session_id')), payload.get('session_id'),
                                       _reasons=reasons, last_assistant_message=latest)
                # Only a Stop reply reaches the user; PreCompact stdout steers the compaction summary.
                if payload.get('hook_event_name') == 'Stop' and client in ('claude', 'codex') and reasons:
                    notice = core.capture_notice(root, reasons[0], payload.get('session_id') or payload.get('transcript_path'))
            if a.hook and a.client != 'claude':
                if a.client == 'codex' and a.cmd == 'brief' and payload.get('hook_event_name') == 'SessionStart' and not core.unlisted_repository(root):
                    core.codex_catchup(root, branch_task or assist.session_task(root, payload.get('session_id')),
                                       session_selected=bool(branch_task))
                if a.cmd == 'nudge' and payload.get('hook_event_name') in ('PreCompact', 'Stop', 'preCompact', 'stop', 'sessionEnd', 'PreCompress', 'AfterAgent', 'SessionEnd'):
                    capture(a.client)
                message, summary = at_start() if a.cmd == 'brief' else ('', '')
                delivered = bool(message)
                if a.client == 'antigravity':
                    out({'injectSteps': [{'systemMessage': {'systemMessage': message}}]} if message else {})
                    if delivered: handed_over()
                    return 0
                summary = summary if message and a.client == 'codex' else ''
                if a.client == 'codex' and a.cmd == 'brief' and payload.get('hook_event_name') == 'SessionStart':
                    from . import repo as repo_setup  # an instruction file would replace the project's AGENTS.md in Codex
                    message = (message + '\n\n' if message else '') + repo_setup.repo_instructions(root, at_start=False)  # the brief is right above
                out({'additional_context': message} if a.client == 'cursor' and message else
                    {'systemMessage': summary, 'hookSpecificOutput': {'hookEventName': 'SessionStart', 'additionalContext': message}} if summary else
                    {'hookSpecificOutput': {'hookEventName': 'SessionStart', 'additionalContext': message}} if message else
                    {'systemMessage': notice} if notice else {})
                if delivered: handed_over()
                return 0
            if a.hook and a.cmd == 'nudge' and payload.get('hook_event_name') in ('PreCompact', 'Stop', 'SessionEnd'):
                capture('claude')
            if a.cmd == 'brief' and a.refresh: core.refresh_native(root)
            message, summary = at_start() if a.cmd == 'brief' else (core.nudge(root, payload.get('session_id') if a.hook else None), '')
            if a.hook and a.cmd == 'nudge':
                if payload.get('hook_event_name') == 'Stop':
                    uses = claude_tool_uses(payload.get('transcript_path'))
                    idle = uses == []
                    if waiting_on_background(payload) and core.saved_recently(root, core.sole_local_claim(root)):
                        message = core.repeat_guard(root)  # not done yet and saved lately: ask at a later stop
                    else: message = message or unrecorded_work(root, uses or [])
                    reply = {'decision': 'block', 'reason': message} if message and not payload.get('stop_hook_active') and not idle else {}
                    out({**reply, 'systemMessage': notice} if notice else reply)
                elif payload.get('hook_event_name') == 'PreCompact' and message:
                    stale = re.fullmatch(r'Please checkpoint (' + core.ID_RE.pattern + r') with its current progress and exact next action before stopping\.', message)
                    suffix = (f' After compaction, run `ws checkpoint {stale.group(1)} --status in_progress --next "<exact next step>"`.'
                              if stale else '')
                    out(f'Keep in the summary: {message}{suffix}')
                elif message:
                    out({'systemMessage': message})
            elif message:
                summary = summary if a.hook and a.cmd == 'brief' and a.client == 'claude' else ''
                if a.hook and a.cmd == 'brief' and a.client == 'claude' and payload.get('hook_event_name') == 'SessionStart':
                    from . import repo as repo_setup
                    rules = repo_setup.claude_hook_rules(root, payload.get('cwd'))
                    if rules: message += '\n\n' + rules
                out({'systemMessage': summary, 'hookSpecificOutput': {'hookEventName': 'SessionStart', 'additionalContext': message}} if a.client == 'claude' and summary else message)
                if a.hook and a.cmd == 'brief': handed_over()
        elif a.cmd == 'connect':
            result = core.connect(root, a.client, a.write, skills=a.skills, verify=True)
            if a.client in ('claude', 'codex'):
                location = '.claude/skills' if a.client == 'claude' else '.agents/skills'
                if 'skills' in result:
                    linked = ', '.join(result['skills']['linked']) or 'none'
                    kept = ', '.join(result['skills']['kept']) or 'none'
                    skipped = ', '.join(result['skills']['skipped']) or 'none'
                    copied = f"; copied because links are not allowed here: {', '.join(result['skills']['copied'])} (rerun after a kit upgrade to refresh unedited copies)" if result['skills'].get('copied') else ''
                    copied += f"; refreshed unedited copies: {', '.join(result['skills']['refreshed'])}" if result['skills'].get('refreshed') else ''
                    copied += f"; kept your edited copies (delete them to refresh): {', '.join(result['skills']['edited'])}" if result['skills'].get('edited') else ''
                    print(f"Skills for {a.client}: linked {linked}{copied}; kept existing names {kept}; already available in workspace: {skipped}.", file=sys.stderr)
                else:
                    count = core.skills_to_link(a.client, root)
                    if count:
                        print(f"Optional: ws connect {a.client} --skills links {count} extra skill{'s' if count > 1 else ''} into ~/{location}", file=sys.stderr)
                project_skills = Path(root) / location
                if project_skills.is_dir() and any((p / 'SKILL.md').is_file() for p in project_skills.iterdir() if p.is_dir()):
                    print(f'Project skills: available in {location}.', file=sys.stderr)
                print('Restart or reopen the client; approve project MCP/hooks if prompted.', file=sys.stderr)
            if a.client == 'codex':
                if result['connected']:
                    print('Codex MCP config: already configured for this workspace.', file=sys.stderr)
                else:
                    print('Codex MCP config: preview only; not applied. To apply it, run `ws connect codex --write` (an existing config is backed up).', file=sys.stderr)
            out(result['config'] if a.client == 'codex' and not a.write else result)
        elif a.cmd == 'resume':
            from . import resume
            value = resume.build(root, a.id)
            out(resume_terminal_layout(value) if human() else value)
        elif a.cmd == 'export':
            from . import portable_export
            if not a.handoff: raise core.WsError('Nothing to export. Next: pass --handoff [TASK].')
            if a.output:
                portable_export.write_handoff(root, a.task, a.output, goal=a.goal); print(f'Wrote {a.output}', file=sys.stderr)
            else: sys.stdout.write(core.printable(portable_export.render_handoff(root, a.task, goal=a.goal)))
        elif a.cmd == 'notices':
            out('\n'.join(f"- {n['message']} → {n['suggest']}" for n in core.notices(root)) or 'Nothing to report.')
        elif a.cmd == 'validate':
            res = core.validate(root); out(res); return 0 if res['valid'] else 1
        elif a.cmd == 'task':
            if a.action == 'new':
                result = core.task_new(root, a.id, a.title, a.objective, a.branch, core.typed_repo(root, a.repo))
                result['note'] = 'Created, not claimed. Use this ID when saving; no-ID commands may use an existing branch task.'
                result['next'] = [f'ws claim {a.id}', f'ws checkpoint {a.id} --status in_progress --next "<exact next step>"']
                if human():
                    summary = readable({key: value for key, value in result.items() if key != 'next'})
                    out(summary + '\nnext:\n' + '\n'.join('  ' + command for command in result['next']))
                else: out(result)
            elif a.action == 'list':
                if a.sort and not a.unfinished: raise core.WsError('--sort requires --unfinished.')
                if a.unfinished:
                    rows, omitted, unknown = core.unfinished_tasks(root, a.sort or 'oldest')
                    notices = []
                    if omitted: notices.append(f"+{omitted} more unfinished task{'s' if omitted != 1 else ''}")
                    if unknown: notices.append(f"{unknown} task{'s' if unknown != 1 else ''} with unknown status")
                    notice = '; '.join(notices) + ': ws task list' if notices else ''
                    if human():
                        def flat(value): return ' '.join(value.split())
                        out('\n'.join(f"{r['id']} | {r['status']} | branch: {flat(r['branch']) or 'none'} | "
                                      f"last saved: {r['last_saved'] or 'not recorded'} | next: {flat(r['next']) or 'not recorded'}"
                                      for r in rows) or ('No known unfinished tasks.' if unknown else 'No unfinished tasks.'))
                        if notice: out(notice)
                    else:
                        out(rows)
                        if notice: print(notice, file=sys.stderr)
                else: out([core.shown_task(t, human()) for t in core.task_list(root)])
            elif a.action == 'next':
                worker = a.worker or os.environ.get('USER') or os.environ.get('USERNAME') or 'local'
                out(core.claim_next(root, worker))
            elif a.action == 'find':
                from .answers import read_result
                out(read_result([core.shown_task(t, human()) for t in core.task_find(root, a.ref)], 'ws task show <ID> --section "Next action"'))
            elif a.action == 'depend': out(core.task_depend(root, a.id, a.on))
            elif a.action == 'sha': out(core.task_read(root, a.id)['sha'])
            elif a.action == 'criteria':
                out(core.task_criteria(root, a.id, a.step, a.value, a.evidence))
                if a.step != 'list': say_left_out(a.id)
            elif a.action == 'tries':
                from . import resume, tries
                task = a.id or core.sole_local_claim(root) or (resume._task(root, None) or {}).get('id')
                if not task and (here := core._branch_task_target(root)) and core.task_path(root, here[2]).exists(): task = here[2]  # finished since: the list is read in the morning
                if not task: raise core.WsError('No task is selected here. See `ws task list`, then `ws task tries <ID>`.')
                core.existing_task_path(root, task)
                out(tries.table(root, task))
            elif a.action == 'split-log': out(core.task_split_log(root, a.id, a.dry_run, a.worker, a.token))
            elif a.action == 'fix-status': out(core.task_fix_status(root, a.yes))
            elif a.action == 'import':
                res = core.task_import(root, a.file, a.prefix, a.yes); out(res)
                if res['errors']: return 1
            elif getattr(a, 'item', None) is not None:
                if a.section or a.start_here: raise core.WsError('--item cannot be combined with --section or --start-here.')
                sys.stdout.buffer.write(core.printable(core.task_item(root, a.id, a.item)).encode('utf-8'))
            elif getattr(a, 'start_here', False):
                if a.section: raise core.WsError('--start-here prints the whole page; use it or --section, not both.')
                out(core.start_here(root, a.id).rstrip('\n'))
            else:
                for name in a.section or ():
                    if name not in core.NOTE_SECTIONS: raise core.WsError(f'Unknown section {name}. Valid sections: {", ".join(core.NOTE_SECTIONS)}.')
                res = core.task_read(root, a.id, a.section, shown=True)
                out(res['text'] if 'text' in res else res)
        elif a.cmd == 'next':
            res = core.task_next(root)
            if a.json: out({**res, 'ready': [{**r, 'title': core.shown(r['title'])} for r in res['ready']]})
            else:
                lines = [f"{t['id']} {t['status']} {core.shown(t['title'], 200)}" + (f" (unblocks: {', '.join(t['unblocks'])})" if t['unblocks'] else '')
                         for t in res['ready']] or ['No ready tasks.']
                if res['waiting']: lines.append(f"{res['waiting']} waiting on dependencies")
                out('\n'.join(lines))
        elif a.cmd == 'claim':
            worker = a.worker or os.environ.get('USER') or os.environ.get('USERNAME') or 'local'
            out(core.claim(root, a.id, worker))
        elif a.cmd == 'release': out(core.release(root, a.id, a.worker, a.token))
        elif a.cmd == 'check':
            command = list(a.command or [])
            if command[:1] == ['--']: command = command[1:]
            if (bad := [n for n in a.note if not _note_parts(n)]):
                raise core.WsError(f'--note needs SECTION=TEXT; got "{bad[0]}".')
            notes = _notes(a.note)
            if a.tried is not None or a.result is not None:
                if a.tried is None: raise core.WsError('--result needs --try "<what was tried>".')
                if not command or a.next is not None or a.tail is not None or a.full or notes or a.status or a.expected_sha or a.worker or a.token:
                    raise core.WsError('--try saves only the try. Example: ws check --try "bigger cache" --result seconds -- python measure.py')
                from . import tries
                return tries.run(root, a.id, command, a.tried, a.result)
            if command:
                if a.status is not None: raise core.WsError('With a command, status comes from its exit code; omit `--status`. Example: `ws check -- python -m unittest`.')
                from . import check as check_command
                if a.tail is not None and a.tail < 0: raise core.WsError('--tail needs a number of lines, 0 or more.')
                return check_command.run(root, a.id, command, a.next, a.expected_sha, a.worker, a.token, notes, a.tail, a.full)
            if a.status is None: raise core.WsError('No check command was provided. Run `ws check -- <your test command>`. To save your place instead: `ws checkpoint --status in_progress --next "<exact next step>"`.')
            result = core.checkpoint(root, a.id, a.status, a.next or '', a.expected_sha, a.worker, a.token, notes); out(result)
            say_left_out(result['task'], a.next, *notes.values())
        elif a.cmd == 'checkpoint':
            if (bad := [n for n in a.note if not _note_parts(n)]):
                raise core.WsError(f'Write a note as --note "Section=Text". Example: --note "Handoff=Decision: use Postgres". Got: "{bad[0]}".')
            notes = _notes(a.note)
            given = sys.argv[1:] if argv is None else argv  # in `--next write tests` the second word is taken for a task
            if a.id and a.next and {(a.next, a.id), ('--next=' + a.next, a.id)} & set(zip(given, given[1:])) and not core.task_path(root, a.id).exists():
                raise core.WsError(f'Task {a.id} was not found. If that word belongs to the next step, put the whole text in quotes: {_NEXT_STEP}. Your tasks: `ws task list`.')
            result = core.checkpoint(root, a.id, a.status, a.next, a.expected_sha, a.worker, a.token, notes)
            out(checkpoint_reply(root, result, a.id))  # `ws task sha` prints it for a person
            if not a.id and (note := core.other_task_note(root, result['task'], 'ws checkpoint {id} --status in_progress --next "<exact next step>"')): print(note, file=sys.stderr)
            if warning := checkpoint_warning.done_next_warning(result, a.next): print(warning, file=sys.stderr)
            if result['status'] == 'done' and (hint := native.goal_hint(root, a.id)): print(hint, file=sys.stderr)  # stderr keeps stdout JSON clean
            say_left_out(result['task'], *((a.next, *notes.values()) if result['status'] != 'done' else ()), typed=[a.next, *notes.values()])
        elif a.cmd == 'remember':
            result = core.remember(root, a.text, a.task, a.replaces); corrects = result.pop('if_it_corrects', '')
            said = ('Already saved in' if 'already_saved' in result else 'Remembered in') + f" {result['task']}: {result['remembered']}"
            said += f" (replaced: {result['replaced']})" if 'replaced' in result else ' (nothing changed)' if 'already_saved' in result else ''
            if human() and not a.team and set(result) == {'task', 'remembered'}:
                out(f"Saved to task: {result['task']}\nDecision: {save_line(result['remembered'])}\nSee saved notes: {see_notes(a.task)}")
            else:
                out(said if human() else result)
            if corrects: print(corrects.replace(' (MCP: replaces)', ''), file=sys.stderr)  # stderr keeps stdout JSON clean
            if not a.task and (note := core.other_task_note(root, result['task'], 'ws remember "<decision>" --task {id}')): print(note, file=sys.stderr)
            if 'already_saved' not in result: say_left_out(result['task'], result['remembered'], typed=[a.text])
            if a.team:
                from . import sharing
                with saved_locally(): share_gate(sharing.standalone(root, 'decision', a.text))
        elif a.cmd == 'pr-notes':
            result = core.pr_notes(root, a.id, link=not a.no_link, recorded_check=a.recorded_check)
            print(json.dumps(core.printable_tree(result), indent=2, ensure_ascii=False) if a.json else core.printable(result['markdown']), end='' if not a.json else '\n')
        elif a.cmd == 'recap':
            result = core.recap(root, a.since)
            print(json.dumps(core.printable_tree(result), indent=2, ensure_ascii=False) if a.json else core.printable(result['markdown']), end='' if not a.json else '\n')
        elif a.cmd == 'know':
            from . import knowledge
            if a.action == 'add':
                item = knowledge.add(root, a.text, a.category, a.team); out({'saved': item})
                if a.team:
                    with saved_locally(): share_gate(item)
            elif a.action == 'list': out(knowledge.list_entries(root, a.category, a.layer))
            else: out(knowledge.show(root, a.id))
        elif a.cmd == 'import':
            if a.action == 'claude-mem':
                from . import claude_mem
                out(claude_mem.import_store(root, a.db, a.project, a.apply))
            else: out(native.import_native(root, a.client, a.task, a.yes))
        elif a.cmd == 'search':
            hits = core.search(root, a.query, category=a.category)
            if (human() and not a.full and not a.category and hits
                    and all(set(hit) == {'path', 'score', 'lines'} for hit in hits)):
                selected = hits[:5]
                lines = [f'{len(selected)} of {len(hits)} returned hits (ranked):']
                for hit in selected:
                    lines.append(f"- {hit['path']}")
                    if hit['lines']: lines.append(f"  {hit['lines'][0]}")
                if len(hits) > len(selected):
                    lines.append(f'{len(hits) - len(selected)} more returned hits.')
                lines.append('Repeat ws search with --full to see all returned snippets (up to 20 hits).')
                out('\n'.join(lines))
            else: out(hits)
        elif a.cmd == 'lesson':
            if a.action == 'list':
                from . import user_standing
                user = user_standing.list_rules()
                repo_rules = core.standing_rules(root)
                lines = [f'User {i}. {core.shown(rule, 400)}' for i, rule in enumerate(user, 1)]
                lines += [f'Workspace {i}. {core.shown(rule, 400)}' for i, rule in enumerate(repo_rules, 1)]
                out('\n'.join(lines) or 'No standing rules.'); return 0
            if a.action == 'review':
                out(core.lesson_review(root, a.days)); return 0
            if a.action == 'suggest':
                from . import lesson_suggest
                result = lesson_suggest.collect(root)
                if a.json: print(json.dumps(core.printable_tree(result), indent=2, ensure_ascii=False))
                else: out(lesson_suggest.render(result))
                return 0
            if a.action == 'promote':
                from . import lesson_rules
                out(lesson_rules.promote(root, a.id)); return 0
            out(core.lesson_add(root, a.text, a.tag, a.path, a.area, a.always) if a.action == 'add' else '\n'.join(core.lesson_lines_shown(core.lesson_search(root, a.query))) or 'No lessons match.')
            if a.action == 'add' and a.team:
                from . import sharing
                with saved_locally(): share_gate(sharing.standalone(root, 'lesson', a.text))
        elif a.cmd == 'feedback':
            if a.action == 'add': out(core.feedback_add(root, a.text, a.kind, a.source))
            elif a.action == 'submit': out(core.feedback_submit(root, a.n, a.yes))
            elif a.action == 'link': out(core.feedback_link(root, a.n, a.url))
            elif a.action == 'sync':
                from . import support
                out(support.sync_feedback(root))
            else: out([f"{i['n']}. {'[x]' if i['done'] else '[ ]'} {i['kind']}: {i['text']}" + (f" ({i['issue']})" if i['issue'] else '')
                       for i in core.feedback_items(root) if a.all or not i['done']] or 'No open feedback.')
        elif a.cmd == 'digest':
            if a.local_summary and 'local-llm' not in core.config(root).get('packs', []):
                raise core.WsError('Local summary requires the local-llm pack; run `ws pack add local-llm` first.')
            if Path(a.file).parts[:1] == ('.ws',) and not Path(a.file).exists(): a.file = str(root / a.file)  # the hook for long prompts names a saved text from the private folder
            digest = core.digest_file(a.file, focus=a.focus)
            if a.local_summary:
                try:
                    result = subprocess.run([sys.executable, str(core.KIT / 'packs/local-llm/summarize.py'), a.file], env={**os.environ, 'PYTHONUTF8': '1'},  # the child prints UTF-8 too
                                            capture_output=True, encoding='utf-8', errors='replace', timeout=180)
                except (OSError, subprocess.TimeoutExpired) as exc: raise core.WsError(core.redact(f'Local summary failed: {exc}'))
                if result.returncode: raise core.WsError(core.redact(result.stderr.strip()) or 'Local summary failed.')
                digest['local_summary'] = core.redact(result.stdout)
            out(digest)
        elif a.cmd == 'paste':
            if not a.hook:
                if getattr(sys.stdin, 'isatty', lambda: False)():
                    text = core.clipboard_text()
                    if not text: raise core.WsError('Clipboard is empty; copy text before running `ws paste`.')
                else:
                    text = _read_limited_stdin()
                    if not text: raise core.WsError('No input on stdin; run `ws paste` in a terminal to read the clipboard.')
                if len(text.encode('utf-8')) > core.MAX_READ_BYTES:
                    raise core.WsError('Paste exceeds 50 MB; save it to a file and run `ws digest` instead.')
                out(core.paste_save(root, text)['digest'])
            else:
                try: payload = core.json_loads(_read_limited_stdin())
                except core.WsError as exc:
                    if '50 MB' not in str(exc): out({}); return 0  # unreadable input: allow the prompt rather than block every one
                    return _block_prompt(a.client, 'Prompt hook input exceeds 50 MB. Save the source as a file and run `ws digest <file> --focus "<pattern>"` instead.')
                except json.JSONDecodeError:
                    out({}); return 0
                if not isinstance(payload, dict) or not isinstance(payload.get('prompt'), str):
                    out({}); return 0
                prompt = payload.get('prompt', '')
                lines = prompt.splitlines() if isinstance(prompt, str) else []
                if not core.prompt_is_large(prompt) or lines and lines[0].strip() == '!raw' or a.client == 'claude' and harness_prompt(prompt):
                    out({}); return 0
                if core.chats_off(root): out({}); return 0  # a copy would be something saved from a chat
                try:
                    saved = core.paste_save(root, prompt); path = saved['path'].relative_to(root).as_posix()
                    reason = (f'Prompt saved, redacted, to {path}. Send a short question plus the relevant excerpt, '
                              f'or run `ws digest {path} --focus "<pattern>"`; put !raw alone on the first line to bypass. {saved["digest"].get("private", "")}').rstrip()
                except (core.WsError, OSError, UnicodeError):
                    reason = ('Prompt is too large to save in .ws/inbox/. Send a short question plus the relevant excerpt, '
                              'or save the source as a file and run `ws digest <file> --focus "<pattern>"`; '
                              'put !raw alone on the first line to bypass.')
                return _block_prompt(a.client, reason)
        elif a.cmd == 'trace': out(core.trace(root, a.task))
        elif a.cmd == 'run':
            if a.action == 'import': out(core.import_codeburn(root, a.since, a.task)); return 0
            if a.action == 'log':
                out(core.run_log(root, a.task, a.step, a.provider, a.model, a.tokens_in, a.tokens_out, a.seconds, a.result, a.note,
                                 a.worker_role, a.effort, a.check, a.files, a.verdict, a.findings))
            else: out(core.run_report(root, a.task))
        return 0
    except Exception as exc:
        if a.cmd in ('guard', 'discipline', 'digest-hint') or getattr(a, 'hook', False) and a.cmd in ('brief', 'nudge', 'paste'):
            print(f'ws: hook skipped ({type(exc).__name__}: {str(exc)[:200]})', file=sys.stderr)  # fail open: exit 2 would block the client
            from . import start_line
            print(json.dumps(start_line.failed(a.client, exc, a.workspace_root) if a.cmd == 'brief' else {})); return 0
        if isinstance(exc, OSError) and exc.filename is None:  # e.g. a failed launchd call: its own words say more than a file hint
            exc = core.WsError(str(exc))
        elif isinstance(exc, OSError):  # a file that cannot be read or written is a user-fixable state, not a ws bug
            exc = core.WsError(f'Cannot read or write {exc.filename or "a file"}: {exc.strerror or exc}. Next: check that path (permissions, or a directory where a file should be), then retry.')
        elif isinstance(exc, UnicodeDecodeError):
            exc = core.WsError(f'A file is not valid UTF-8 ({exc.reason}). Next: fix or remove the bad bytes in the file named by the command, then retry.')
        if not isinstance(exc, (core.WsError, json.JSONDecodeError)): raise
        message = command_error_message(exc, a.cmd)
        print(f'ws: {message}', file=sys.stderr)
        if not isinstance(exc, core.WsError):
            print('If this looks like a bug in ws, record it: ws feedback add "<what you ran and saw>" --kind bug', file=sys.stderr)
        return 2
    finally:
        core.memo_git(False)


if __name__ == '__main__':
    sys.exit(main())
