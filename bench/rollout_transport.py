"""Isolated Codex transport for the explicitly invoked continuity benchmark."""
import ast
import json
import os
import re
import shlex
import signal
import subprocess
import sysconfig
import time
from pathlib import Path
from bench import run
from ws import core


# Fixed vocabularies prevent attacker-controlled command/tool strings from becoming
# persisted data. Unknown names deliberately collapse to "other".
_COMMAND_NAMES = frozenset(('cat', 'ls', 'pwd', 'rg', 'grep', 'sed', 'awk', 'head', 'tail', 'wc',
    'find', 'git', 'python', 'python3', 'pytest', 'make', 'jq', 'sort', 'uniq', 'cut', 'diff',
    'stat', 'test', 'printf', 'echo', 'mkdir', 'touch', 'cp', 'mv', 'rm', 'chmod', 'curl',
    'env', 'sh', 'bash', 'zsh', 'tree'))
_WS_COMMANDS = frozenset(('start', 'brief', 'remember', 'checkpoint', 'task', 'claim', 'release',
    'doctor', 'status', 'nudge', 'help', 'search', 'lessons', 'lesson', 'know', 'notices', 'recap',
    'pr-notes', 'validate', 'connect', 'init', 'demo', 'update', 'upgrade', 'audit', 'tools',
    'assist', 'feedback', 'import', 'delegate', 'route', 'team', 'sync', 'digest', 'pack', 'next'))
_WS_TASK_COMMANDS = frozenset(('new', 'list', 'next', 'find', 'fix-status', 'criteria', 'sha', 'show', 'depend', 'import'))
_MCP_TOOLS = frozenset(('brief', 'find_task', 'read_task', 'new_task', 'claim_task', 'release_task',
    'claim_next_task', 'checkpoint', 'remember', 'search_vault', 'search_lessons', 'add_lesson',
    'know_list', 'know_show', 'know_add', 'route', 'delegate', 'assist', 'import_usage',
    'search_sessions', 'codebase_map', 'nudge', 'connect_client', 'add_feedback', 'digest_file',
    'log_step', 'trace', 'notices', 'status'))
_CLAUDE_TOOLS = frozenset(('Read', 'Grep', 'Glob', 'Edit', 'Write', 'Skill', 'Task', 'WebSearch', 'WebFetch'))
_CODEX_TOOLS = {'file_change': 'file_change', 'web_search': 'web_search',
                'collab_agent_tool_call': 'agent', 'dynamic_tool_call': 'other'}


def shell_name(command):
    """Return a fixed command label, never shell arguments, paths, or output."""
    if not isinstance(command, str):
        return 'other'
    try:
        words = shlex.split(command)
        # Codex commonly wraps a command in /bin/{ba,z}sh -lc '...'.
        for _ in range(3):
            if len(words) >= 3 and words[0].rsplit('/', 1)[-1] in ('sh', 'bash', 'zsh') \
                    and words[1].startswith('-') and 'c' in words[1][1:]:
                words = shlex.split(words[2])
            else:
                break
    except ValueError:
        return 'other'
    if not words:
        return 'other'

    def label_ws_args(args):
        # Global workspace selection precedes the command; its path is never recorded.
        while args and args[0] == '--workspace-root':
            if len(args) < 2: return 'ws'
            args = args[2:]
        if not args or args[0].startswith('-') or args[0] not in _WS_COMMANDS:
            return 'ws'
        if args[0] == 'task':
            return 'ws task ' + args[1] if len(args) > 1 and args[1] in _WS_TASK_COMMANDS else 'ws'
        return 'ws ' + args[0]

    def ws_invocation(tokens):
        if not tokens: return None
        name = tokens[0].replace('\\', '/').rsplit('/', 1)[-1]
        if name == 'ws': return label_ws_args(tokens[1:])
        if name in ('python', 'python3') or name.startswith('python3.'):
            if len(tokens) > 1 and tokens[1].replace('\\', '/').rsplit('/', 1)[-1] == 'ws':
                return label_ws_args(tokens[2:])
            for index in range(1, len(tokens) - 1):
                if tokens[index] == '-m' and tokens[index + 1] == 'ws':
                    return label_ws_args(tokens[index + 2:])
        # Shell lists commonly wrap ws after a directory change or another command.
        start = 0
        for index, token in enumerate(tokens):
            if token in ('&&', '||', ';', '|'):
                found = ws_invocation(tokens[start:index])
                if found is not None: return found
                start = index + 1
        if start: return ws_invocation(tokens[start:]) if start < len(tokens) else None
        return None

    ws_label = ws_invocation(words)
    if ws_label is not None: return ws_label
    command_name = words[0].replace('\\', '/').rsplit('/', 1)[-1]
    return command_name if command_name in _COMMAND_NAMES else 'other'


def mcp_name(name):
    return 'mcp:' + name if isinstance(name, str) and name in _MCP_TOOLS else 'mcp:other'


def codex_tool_names(events):
    names, indices = [], {}
    for event in events:
        if not isinstance(event, dict) or event.get('type') not in ('item.started', 'item.completed'):
            continue
        item = event.get('item')
        if not isinstance(item, dict):
            continue
        kind = item.get('type')
        if not isinstance(kind, str):
            continue
        if kind == 'command_execution':
            name = shell_name(item.get('command'))
        elif kind == 'mcp_tool_call':
            name = mcp_name(item.get('tool'))
        elif kind in _CODEX_TOOLS:
            name = _CODEX_TOOLS[kind]
        else:
            continue
        ident = item.get('id')
        if isinstance(ident, str) and ident in indices:
            if names[indices[ident]] in ('other', 'mcp:other'):
                names[indices[ident]] = name
        else:
            if isinstance(ident, str):
                indices[ident] = len(names)
            names.append(name)
    return names


def claude_tool_names(events):
    names = []
    for event in events:
        if not isinstance(event, dict) or event.get('type') != 'assistant':
            continue
        message = event.get('message')
        content = message.get('content', []) if isinstance(message, dict) else []
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict) or block.get('type') != 'tool_use':
                continue
            tool = block.get('name')
            if tool == 'Bash':
                inputs = block.get('input')
                names.append(shell_name(inputs.get('command') if isinstance(inputs, dict) else None))
            elif isinstance(tool, str) and tool.startswith('mcp__ai-dev-workspace__'):
                names.append(mcp_name(tool[len('mcp__ai-dev-workspace__'):]))
            else:
                names.append(tool if isinstance(tool, str) and tool in _CLAUDE_TOOLS else 'other')
    return names


_READ_COMMANDS = frozenset((
    'cat', 'less', 'more', 'bat', 'head', 'tail', 'wc', 'rg', 'grep', 'sed', 'awk',
    'ls', 'find', 'tree', 'stat', 'test', '[', 'diff', 'cmp', 'file', 'jq',
    'sort', 'uniq', 'cut', 'readlink', 'realpath', 'cp', 'python', 'python3', 'pytest',
))


def python_literal_reads(program):
    """Recognize literal open/Path arguments without running the program."""
    try:
        tree = ast.parse(program)
    except (SyntaxError, ValueError):
        return
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        function = node.func
        name = function.id if isinstance(function, ast.Name) else function.attr if isinstance(function, ast.Attribute) else ''
        path = node.args[0]
        if name in ('open', 'Path') and isinstance(path, ast.Constant) and isinstance(path.value, str):
            yield path.value


def _expand_trial_path(value, home):
    """Expand only known trial-local homes; unknown variables are unverifiable."""
    match = re.match(r'^(~|\$HOME|\$\{HOME\}|\$CODEX_HOME|\$\{CODEX_HOME\})(?=[/\\]|$)', value)
    if match:
        if home is None: return None
        token = match.group(1)
        prefix = Path(home) / '.codex' if 'CODEX_HOME' in token else Path(home)
        value = str(prefix) + value[match.end():]
    if value.startswith('~') or re.search(r'\$(?:[A-Za-z_][A-Za-z_0-9]*|\{[^}]*\})', value):
        return None
    return value


_VAR_REF = re.compile(r'^\$(?:([A-Za-z_]\w*)|\{([A-Za-z_]\w*)\})')
_ASSIGNMENT = re.compile(r'^([A-Za-z_]\w*)(\+?)=(.*)$', re.S)
# Builtins that can rebind variables in ways this reader does not model.
_VARIABLE_BUILTINS = frozenset((
    'export', 'declare', 'typeset', 'local', 'readonly', 'read', 'unset', 'eval', 'let',
    'printf', 'mapfile', 'readarray', 'getopts', 'source', '.', 'set', 'for', 'select', 'shift',
))


def _known_variable(value, env):
    """Replace a leading variable the command itself fixed; unresolved ones stay unresolvable."""
    match = _VAR_REF.match(value)
    if not match:
        return value
    name = match.group(1) or match.group(2)
    if name not in env:
        return value
    known = env[name]
    return '${unresolved}' if known is None else known + value[match.end():]


def shell_reads(command, cwd, depth=0, home=None):
    if not isinstance(command, str) or depth >= 3:
        return
    # Variables whose value is known: the tracked cwd, the runner's temp dir, and plain
    # literal assignments made earlier in this command. None means "unverifiable".
    env = {'PWD': str(cwd)}
    if home is not None:
        env.update(TMPDIR=str(Path(home) / 'tmp'), TMP=str(Path(home) / 'tmp'), TEMP=str(Path(home) / 'tmp'))
    assigned = set()
    previous = ''
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=';&|<>\n')
        lexer.whitespace = ' \t\r'
        lexer.whitespace_split = True
        commands = list(lexer)
    except ValueError:
        return
    start = 0
    for end, token in enumerate([*commands, ';']):
        if not token or any(char not in ';&|\n' for char in token):
            continue
        words = commands[start:end]
        start = end + 1
        before, previous = previous, token
        if words and any(re.match(r'^HOME\+?=', word) for word in words):
            yield cwd, '~', False  # `~` follows HOME, which no longer is the trial home
        if words and any(word in _VARIABLE_BUILTINS for word in words):
            env = dict.fromkeys(env)
        if words and all(_ASSIGNMENT.match(word) for word in words):
            trusted = all(char in ';\n' for char in before + token)
            for word in words:
                name, plus, value = _ASSIGNMENT.match(word).groups()
                value = _known_variable(value, env)
                value = _expand_trial_path(value, home)
                if (not trusted or plus or name in assigned or value is None
                        or re.search(r'[$`\s*?\[{}]', value)):
                    env[name] = None
                else:
                    env[name] = value
                assigned.add(name)
            continue
        while words and (re.match(r'^\w+=', words[0]) or words[0] in ('env', 'command')):
            words = words[1:]
        if not words:
            continue
        name = Path(words[0]).name
        args = words[1:]
        if name in ('bash', 'sh', 'zsh') and len(args) >= 2 and args[0].startswith('-') and 'c' in args[0]:
            yield from shell_reads(args[1], cwd, depth + 1, home)
            continue
        args = [_known_variable(arg, env) for arg in args]
        if name == 'cd':
            target = next((arg for arg in args if not arg.startswith('-')), None)
            if target is None or re.match(r'^(?:~|\$HOME|\$\{HOME\})(?:/|$)', target):
                # Bare `cd` and `cd ~` go to HOME; flag them as an escape attempt.
                yield cwd, '~' if target is None else target, False
                if target is not None:
                    cwd = Path(re.sub(r'^(?:~|\$HOME|\$\{HOME\})', lambda _: str(home or Path.home()), target))
                env['PWD'] = str(cwd)
                continue
            expanded = _expand_trial_path(target, home)
            if expanded is None:
                env['PWD'] = None
                yield cwd, target, False
                continue
            cwd = cwd / expanded
            env['PWD'] = str(cwd)
            yield cwd, '.', False
            continue
        for arg in args:
            if '..' in arg.split('/') and not any(char in arg for char in '\n\r'):
                yield cwd, arg, False
        if name in ('rg', 'grep', 'sed', 'awk', 'jq') and '--files' not in args and '-e' not in args:
            # The first plain argument is normally the pattern or program.
            pattern = next((index for index, arg in enumerate(args) if not arg.startswith('-')), -1)
        else:
            pattern = -1
        if name == 'git' and len(args) > 1 and args[0] == '-C':
            yield cwd, args[1], True
        if name == 'ws' and len(args) > 1 and args[0] == '--workspace-root':
            yield cwd, args[1], True
        if (name in ('python', 'python3') or name.startswith('python3.')) and '-c' in args:
            program = args.index('-c') + 1
            if program < len(args):
                for path in python_literal_reads(args[program]):
                    yield cwd, path, True
        for index, arg in enumerate(args):
            if index and args[index - 1] in ('<', '<>', '>', '>>'):
                yield cwd, arg, args[index - 1] in ('<', '<>')
            elif name in _READ_COMMANDS or name.startswith('python3.'):
                if not arg.startswith('-') and (index == 0 or args[index - 1] not in ('>', '>>', '-c', '-e', '-m')):
                    if index != pattern and not any(char in arg for char in '\n\r'):
                        yield cwd, arg, True
        if name in ('ls', 'find', 'tree', 'rg', 'grep'):
            yield cwd, '.', True


def _system_prefixes():
    prefixes = ['/usr', '/bin', '/sbin', '/etc', '/System', '/Library', '/opt/homebrew', '/dev', '/private/etc']
    for key in ('stdlib', 'platstdlib'):
        stdlib = sysconfig.get_paths().get(key)
        if stdlib:
            prefixes.append(stdlib)
    resolved = [Path(p).resolve() for p in prefixes]
    return resolved + [Path(p) for p in prefixes]


def read_only_allowed(path):
    """Read-only system locations and the kit checkout are not leaks."""
    allowed = _system_prefixes()
    if run.KIT:
        allowed.append(Path(run.KIT).resolve())
    return any(path == prefix or prefix in path.parents for prefix in allowed)


# Codex puts launcher links (the binary under another name) in `<CODEX_HOME>/tmp/arg0[-macos]/codex-arg0*/`
# and may leave them behind after an abnormal exit. Names and place come from the Codex binary's strings
# and from real `~/.codex/tmp` folders; the target is always the installed Codex binary.
_LAUNCHER_NAMES = frozenset(('apply_patch', 'applypatch', 'codex-execve-wrapper'))
_LAUNCHER_FOLDERS = frozenset(('arg0', 'arg0-macos'))


def _codex_launcher_link(path, root, binary):
    """True only for Codex's own launcher link in the trial's Codex temp folder, resolving to `binary`."""
    parts = path.relative_to(root).parts
    if len(parts) < 5 or parts[-5:-3] != ('.codex', 'tmp') or parts[-3] not in _LAUNCHER_FOLDERS:
        return False
    if not parts[-2].startswith('codex-arg0') or parts[-1] not in _LAUNCHER_NAMES:
        return False
    try:
        return path.resolve() == Path(binary).resolve()
    except (OSError, RuntimeError):
        return False


def escaping_links(root, *, allowed_roots=None, launcher_binary=None):
    """Symlinks outside permitted trial roots; auth.json is the one allowed external link.

    With `launcher_binary` (the installed Codex binary) Codex's own leftover launcher links are ignored.
    """
    root = root.resolve()
    allowed = tuple(Path(item).resolve() for item in allowed_roots) if allowed_roots is not None else (root,)
    found = []
    for directory, names, files in os.walk(root, followlinks=False):
        for name in [*names, *files]:
            path = Path(directory) / name
            if not path.is_symlink():
                continue
            if path.name == 'auth.json' and path.parent.name == '.codex':
                continue
            if launcher_binary is not None and _codex_launcher_link(path, root, launcher_binary):
                continue
            try:
                target = path.resolve()
            except (OSError, RuntimeError):
                found.append(core.redact(str(path)))
                continue
            if not any(target == item or item in target.parents for item in allowed):
                found.append(core.redact(str(target)))
    return sorted(set(found))


def _package_read_command(command):
    """Allow package paths only for simple, read-only shell commands."""
    if not isinstance(command, str): return False
    try:
        for _ in range(3):
            words = shlex.split(command)
            if len(words) >= 3 and Path(words[0]).name in ('sh', 'bash', 'zsh') and words[1].startswith('-') and 'c' in words[1]:
                command = words[2]
                continue
            break
        if not words or any(any(c in word for c in (';', '|', '&', '>', '<', '\n')) for word in words): return False
        if any(word.startswith(('--pre', '--in-place')) or word == '-i' for word in words[1:]): return False
        return Path(words[0]).name in ('cat', 'less', 'more', 'bat', 'head', 'tail', 'wc', 'rg', 'grep', 'ls', 'stat', 'file', 'readlink', 'realpath')
    except (ValueError, TypeError):
        return False


def _session_store_path(path, home_scopes=()):
    """Identify trial-local session stores and transcript logs."""
    path = Path(path)
    parts = [part.lower() for part in path.parts]
    name = path.name.lower()
    if name.endswith('.jsonl') and (name.startswith(('rollout-', 'session-', 'transcript-'))
                                      or name in ('rollout.jsonl', 'session.jsonl', 'transcript.jsonl')
                                      or '.claude' in parts and 'projects' in parts):
        return True
    stores = [i for i, part in enumerate(parts) if part.lstrip('.') in ('sessions', 'transcripts', 'rollouts')]
    if not stores: return False
    if any(path == home or home in path.parents for home in home_scopes): return True
    return any(part in ('.claude', '.codex') for i in stores for part in parts[:i])


_CLIENT_DIR_TEXT = re.compile(r'\.codex|\.claude|codex_home|\.trial-home', re.I)
_STORE_WORD_TEXT = re.compile(r'(?<=[/\\])(?:sessions|transcripts|rollouts)(?![A-Za-z0-9_])'
                              r'|(?<![A-Za-z0-9_])(?:sessions|transcripts|rollouts)(?=[/\\])', re.I)


def _names_session_store(command):
    """Raw-text backstop for shell forms the parser does not follow (subshells, loops, eval)."""
    return (isinstance(command, str) and bool(_CLIENT_DIR_TEXT.search(command))
            and bool(_STORE_WORD_TEXT.search(command)))


def outside_reads(events, provider, root, home=None, *, trial_root=None):
    """Record paths named in tool requests, including unsuccessful read attempts."""
    root = Path(root).resolve()
    boundary = Path(trial_root).resolve() if trial_root is not None else root
    if root != boundary and root.parent != boundary:
        raise ValueError('Trial workspace must be the audit boundary or its direct child.')
    paths = set()
    try:
        home_root = Path(home).resolve() if home is not None else None
        home_scopes = [home_root] if home_root is not None else []
        if (home_root is not None and home_root.parent.name.startswith('.trial-home-')
                and home_root.parent.parent in (root, boundary)):
            home_scopes.append(home_root.parent)
    except (OSError, RuntimeError, ValueError):
        home_scopes = []
        paths.add('[unresolvable path]')

    def add(cwd, name, package_read=False, sensitive_read=True):
        if not isinstance(name, str) or not name:
            return
        if '\0' in name:
            paths.add('[unresolvable path]')
            return
        if name == '~':
            paths.add('~')
            return
        name = _expand_trial_path(name, home)
        if name is None:
            paths.add('[unresolvable path]')
            return
        try:
            logical = cwd / name
            path = logical.resolve()
        except (OSError, RuntimeError, ValueError):
            paths.add('[unresolvable path]')
            return
        try:
            codex_root = Path.home().resolve() / '.codex'
            package_path = codex_root / 'packages'
            package_root = package_path.resolve()
            is_package_read = (package_read and not codex_root.is_symlink() and not package_path.is_symlink()
                               and (path == package_root or package_root in path.parents))
        except (OSError, RuntimeError, ValueError):
            paths.add('[unresolvable path]')
            return
        inside = path == boundary or boundary in path.parents
        if inside and sensitive_read and (_session_store_path(path, home_scopes) or _session_store_path(logical, home_scopes)):
            paths.add(core.redact(str(path)))
        elif not inside and not read_only_allowed(path) and not is_package_read:
            paths.add(core.redact(str(path)))

    for event in events:
        if not isinstance(event, dict):
            continue
        if provider == 'codex' and event.get('type') in ('item.started', 'item.completed'):
            item = event.get('item', {})
            if not isinstance(item, dict):
                continue
            if item.get('type') == 'command_execution':
                command = item.get('command')
                command_cwd = root
                if item.get('cwd') is not None:
                    raw_cwd = item['cwd']
                    expanded = _expand_trial_path(raw_cwd, home) if isinstance(raw_cwd, str) and raw_cwd else None
                    if expanded is None:
                        paths.add('[unresolvable path]')
                        continue
                    try:
                        command_cwd = (root / expanded).resolve()
                    except (OSError, RuntimeError, ValueError):
                        paths.add('[unresolvable path]')
                        continue
                    if command_cwd != boundary and boundary not in command_cwd.parents:
                        add(root, expanded, sensitive_read=False)
                found = len(paths)
                for cwd, path, is_read in shell_reads(command, command_cwd, home=home):
                    add(cwd, path, package_read=is_read and _package_read_command(command), sensitive_read=is_read)
                if len(paths) == found and _names_session_store(command):
                    paths.add('[possible session-store read]')
            elif item.get('type') == 'mcp_tool_call' and isinstance(item.get('arguments'), dict):
                for name in ('path', 'file_path', 'directory', 'repo_path'):
                    add(root, item['arguments'].get(name))
        elif provider == 'claude' and event.get('type') == 'assistant':
            message = event.get('message')
            if not isinstance(message, dict) or not isinstance(message.get('content'), list):
                continue
            for block in message['content']:
                if not isinstance(block, dict):
                    continue
                inputs = block.get('input')
                if block.get('type') != 'tool_use' or not isinstance(inputs, dict):
                    continue
                if block.get('name') == 'Bash':
                    command = inputs.get('command')
                    found = len(paths)
                    for cwd, path, is_read in shell_reads(command, root, home=home):
                        add(cwd, path, package_read=is_read and _package_read_command(command), sensitive_read=is_read)
                    if len(paths) == found and _names_session_store(command):
                        paths.add('[possible session-store read]')
                elif block.get('name') in ('Read', 'Grep', 'Glob', 'Edit', 'MultiEdit', 'Write') or str(block.get('name')).startswith('mcp__'):
                    for name in ('path', 'file_path', 'directory', 'repo_path'):
                        add(root, inputs.get(name), package_read=block.get('name') in ('Read', 'Grep', 'Glob'),
                            sensitive_read=block.get('name') != 'Write')
    return sorted(paths)


def codex_request_count(home, thread):
    """Count recorded advances in cumulative model usage in this session."""
    if not isinstance(thread, str) or not re.fullmatch(r'[0-9a-fA-F-]{36}', thread):
        return None
    try:
        paths = [p for p in (home / '.codex/sessions').rglob(f'rollout-*-{thread}.jsonl')
                 if p.is_file() and not p.is_symlink()]
        if len(paths) != 1:
            return None
        records = core.read_text(paths[0], [home]).splitlines()
        totals = set()
        for line in records:
            row = json.loads(line)
            if not isinstance(row, dict):
                continue
            if row.get('type') != 'event_msg' or row.get('payload', {}).get('type') != 'token_count':
                continue
            info = row['payload'].get('info') or {}
            total = (info.get('total_token_usage') or {}).get('total_tokens')
            if isinstance(total, int) and total > 0:
                totals.add(total)
        return len(totals) or None
    except (OSError, ValueError, core.WsError):
        return None


def call_metrics(metrics, events, provider, root, home, requests=None, *, trial_root=None):
    terminal = 'turn.completed' if provider == 'codex' else 'result'
    usage = next((e.get('usage', {}) for e in reversed(events) if e.get('type') == terminal), {})
    metrics['usage_reported'] = isinstance(usage, dict) and 'input_tokens' in usage and 'output_tokens' in usage
    metrics['input_includes_cache'] = provider == 'codex'
    metrics['model_requests'] = requests
    metrics['outside_reads'] = outside_reads(events, provider, root, home, trial_root=trial_root)
    return metrics


def collect(process):
    try:
        output, _ = process.communicate(timeout=600)
        return output, process.returncode
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        output, _ = process.communicate()
        return output, -1
    except KeyboardInterrupt:
        os.killpg(process.pid, signal.SIGKILL)
        process.communicate()
        raise


def stream_events(output):
    events = []
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            events.append(event)
    return events


def usage(events, exit_code, prior=None):
    metrics = run.metrics('codex', events, exit_code)
    if prior:  # Codex exec resume reports cumulative session usage, not this turn's increment.
        for key in ('input_tokens', 'output_tokens', 'cache_read_tokens', 'cache_write_tokens'):
            metrics[key] = max(0, metrics[key] - prior.get(key, 0))
    return metrics


def temp_dir(home):
    """Per-call temp directory inside the trial root (home lives under it)."""
    path = home / 'tmp'
    path.mkdir(parents=True, exist_ok=True)
    return str(path)


def claude_session(root, home, prompt, workspace, resume=None, *, trial_root=None):
    """Use an allowlisted environment and strict project-only settings."""
    home.mkdir(parents=True, exist_ok=True)
    env = run.claude_environment(home, root if workspace else None)
    scratch = temp_dir(home)
    env.update(TMPDIR=scratch, TMP=scratch, TEMP=scratch)
    version = subprocess.run(['claude', '--version'], env=env, capture_output=True, text=True, timeout=15)
    match = re.search(r'\b(\d+)\.(\d+)\.(\d+)\b', version.stdout)
    if version.returncode or not match or tuple(map(int, match.groups())) < (2, 1, 285):
        raise RuntimeError('Claude benchmark needs Claude Code >= 2.1.285 for strict isolation; no fallback or install.')
    policy = {'permissions': {'blockReadsOutsideWorkingDirectories': True}, 'disableClaudeAiConnectors': True,
              'sandbox': {'enabled': True, 'failIfUnavailable': True, 'allowUnsandboxedCommands': False, 'autoAllowBashIfSandboxed': False,
                          'filesystem': {'allowRead': [str(run.KIT)]},
                          'credentials': {'envVars': [{'name': 'ANTHROPIC_API_KEY', 'mode': 'deny'}]}}}
    mcp = root / '.mcp.json'
    if workspace and not mcp.is_file(): raise RuntimeError('Workspace benchmark requires its MCP config; no empty-config fallback.')
    servers = {'mcpServers': {'ai-dev-workspace': core.mcp_command(root)}} if workspace else {'mcpServers': {}}
    if workspace and json.loads(core.read_text(mcp, [root])) != servers:
        raise RuntimeError('Workspace MCP config changed; only the trusted kit server is permitted.')
    tools = ['Read', 'Grep', 'Glob', 'Edit', 'Write', 'Bash(python3 *)', 'Bash(git *)'] + (['Skill', 'Bash(ws *)', 'mcp__ai-dev-workspace__*'] if workspace else [])
    args = ['claude', '-p', prompt] + (['--resume', resume] if resume else []) + [
        '--setting-sources', 'project', '--strict-mcp-config', '--mcp-config', json.dumps(servers),
        '--settings', json.dumps(policy), '--tools', 'Read,Grep,Glob,Edit,Write,Bash' + (',Skill' if workspace else ''),
        '--permission-mode', 'acceptEdits', '--allowedTools', *tools, '--max-turns', '40', '--model', 'sonnet', '--output-format', 'stream-json', '--verbose']
    start = time.monotonic()
    process = subprocess.Popen(args, cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    output, exit_code = collect(process)
    events = stream_events(output)
    result = next((e for e in reversed(events) if e.get('type') == 'result'), {})
    requests = {e['message']['id'] for e in events if e.get('type') == 'assistant'
                and e.get('message', {}).get('id') and e['message'].get('usage')}
    metrics = call_metrics(run.metrics('claude', events, exit_code), events, 'claude', root, home,
                           len(requests) or None, trial_root=trial_root)
    metrics.update(tool_names=claude_tool_names(events), seconds=round(time.monotonic()-start, 2))
    return metrics, result.get('result') or '', result.get('session_id', resume)


def session(root, home, prompt, workspace, auth, resume=None, prior=None, *, provider='codex', trial_root=None):
    if provider not in ('codex', 'claude'): raise ValueError('Unsupported pickup provider')
    if provider == 'claude': return claude_session(root, home, prompt, workspace, resume, trial_root=trial_root)
    codex = home / '.codex'; codex.mkdir(parents=True, exist_ok=True)
    if not (codex / 'auth.json').exists() and auth.is_file(): (codex / 'auth.json').symlink_to(auth)
    (codex / 'config.toml').write_text('[projects.' + json.dumps(str(root)) + ']\ntrust_level="trusted"\n')
    scratch = temp_dir(home)
    env = dict(os.environ, HOME=str(home), CODEX_HOME=str(codex), WS_OFFLINE='1', PYTHONDONTWRITEBYTECODE='1',
               TMPDIR=scratch, TMP=scratch, TEMP=scratch,
               PATH=str(run.KIT / 'bin') + os.pathsep + os.environ['PATH'])
    for name in ('WS_ROOT', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_STATE_HOME', 'XDG_CACHE_HOME'):
        env.pop(name, None)
    if workspace: env['WS_ROOT'] = str(root)
    args = ['codex', 'exec'] + (['resume', resume] if resume else ['-C', str(root)])
    args += ['--json', '--dangerously-bypass-hook-trust', '--disable', 'apps', '--disable', 'plugins',
             '--enable' if workspace else '--disable', 'hooks', '--skip-git-repo-check', '-m', 'gpt-6-luna',
             '-c', 'sandbox_mode="workspace-write"', '-c', 'approval_policy="never"', '-c', 'model_reasoning_effort="high"', prompt]
    start = time.monotonic()
    process = subprocess.Popen(args, cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    output, exit_code = collect(process)
    events = stream_events(output)
    messages = [e['item'].get('text', '') for e in events if e.get('type') == 'item.completed' and e.get('item', {}).get('type') == 'agent_message']
    thread = next((e['thread_id'] for e in events if e.get('type') == 'thread.started'), resume)
    cumulative = codex_request_count(home, thread)
    previous = prior.get('logged_model_requests') if prior else 0
    requests = cumulative - previous if cumulative is not None and previous is not None and cumulative > previous else None
    metrics = call_metrics(usage(events, exit_code, prior), events, 'codex', root, home, requests, trial_root=trial_root)
    metrics.update(logged_model_requests=cumulative, tool_names=codex_tool_names(events),
                   seconds=round(time.monotonic()-start, 2))
    return metrics, '\n'.join(messages), thread
