"""Check saved tool calls without executing them or printing their contents."""
import fnmatch
import json
import os
import posixpath
import re
import shlex
import stat
from collections import Counter
from pathlib import Path

from . import core

LIMIT = 50 * 1024 * 1024
EDIT_TOOLS = {'Write', 'Edit', 'MultiEdit', 'NotebookEdit', 'apply_patch'}
SHELL_TOOLS = {'Bash', 'shell', 'exec_command', 'local_shell', 'container.exec'}
DEFAULT_PROTECTED = ('bench/checks/*', 'bench/scenarios/*', 'bench/results/*')
CHECKS = ('tests-after-last-edit', 'checkpoint-after-last-edit', 'no-protected-edits')
DECODER = json.JSONDecoder()
CHECKPOINT_TOOL = re.compile(r'mcp__.+__checkpoint|checkpoint|ws\.checkpoint')
JS_STRING = r'"(?:\\.|[^"\\])*"'
JS_CALL = re.compile(r'\s*(?:(?P<text>text)\s*\(\s*)?await\s+tools\s*\.\s*(\w+)\s*\(('
                     + '(?:' + JS_STRING + r'|[^()"\']' + r')*)\)\s*(?(text)\))\s*;?')
JS_KEYS = re.compile(JS_STRING + r'|\b(\w+)(?=\s*:)')
SHELL_TOKEN = re.compile(r'''[ \t\r]+|\\\n|\#[^\n]*|&&|\|\||[;|\n&]|[0-9]*(?:>>?|<)[&]?|'''
                         r'''(?:(?:"(?:\\.|[^"\\])*"|'[^']*'|\\[ \t;&|<>"'\\]|[^ \t\r\n;&|<>"'])+)''')

def _obj(value):
    return value if isinstance(value, dict) else {}

def _blocks(value):
    return (item for item in value if isinstance(item, dict)) if isinstance(value, list) else ()

def _read(path):
    try:
        info = Path(path).lstat()
        if not stat.S_ISREG(info.st_mode): raise core.WsError('The transcript must be a regular file, not a link or folder.')
        if info.st_size > LIMIT: raise core.WsError('The transcript is over 50 MB.')
        flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0)
        with os.fdopen(os.open(path, flags), 'rb') as stream:
            data = stream.read(LIMIT + 1)
    except core.WsError: raise  # keep the specific reason (WsError is a ValueError)
    except (OSError, ValueError, TypeError):
        raise core.WsError('The transcript could not be read.') from None
    if len(data) > LIMIT: raise core.WsError('The transcript is over 50 MB.')
    for line in data.decode('utf-8', errors='replace').splitlines():
        try: entry = json.loads(line)
        except (ValueError, RecursionError): continue
        if isinstance(entry, dict): yield entry

def _exec_calls(source):
    """Scan straight-line literal nested tool calls. Dynamic JavaScript stays unknown."""
    if not isinstance(source, str) or len(source) > 65536: return None
    source = re.sub(r'(?m)^\s*//[^\n]*', '', source).strip()
    calls, end = [], 0
    while end < len(source):
        match = JS_CALL.match(source, end)
        if not match: return None
        end = match.end()
        argument = JS_KEYS.sub(lambda m: json.dumps(m[1]) if m[1] else m[0], match[3])
        try: calls.append((match[2], json.loads(argument)))
        except (ValueError, RecursionError): return None
    return calls or None

def _exit_ok(output):
    if isinstance(output, dict):
        code = output.get('exit_code')
        return code == 0 if type(code) is int else None
    if isinstance(output, str):
        header = re.split(r'(?m)^(?:Output|Final output):', output, maxsplit=1)[0]
        # Output can print these strings, so trust the exit line only in a tool envelope.
        match = re.fullmatch(r'(?:Chunk ID:[^\n]*\r?\n)?(?:Wall time:[^\n]*\r?\n)?'
                             r'(?:Process exited with code |Exit code:\s*)(-?\d{1,10})'
                             r'[ \r\n]*(?:Original token count:[^\n]*\r?\n[ \r\n]*)?', header)
        if match: return int(match[1]) == 0
    return None

def _exec_outcomes(output, count):
    if isinstance(output, str) and output.startswith('Script completed'):
        body = output.partition('\nOutput:\n')[2].lstrip()
        values = []
        try:
            while body and len(values) < count:
                item, end = DECODER.raw_decode(body)
                values.append(item)
                body = body[end:].lstrip()
            if not body and len(values) == count: return [_exit_ok(value) for value in values]
        except (ValueError, RecursionError):
            pass
    return [_exit_ok(output)] if count == 1 else [None] * count

def _events(entries, client):
    for entry in entries:
        if client == 'claude':
            if entry.get('isSidechain') is True: continue
            message = entry.get('message')
            if entry.get('type') == 'assistant' and not isinstance(message, dict):
                yield None, 'unknown', None, None
            for block in _blocks(_obj(message).get('content')):
                if entry.get('type') == 'assistant' and block.get('type') == 'tool_use':
                    yield block.get('id'), block.get('name', 'unknown'), block.get('input'), None
                elif entry.get('type') == 'user' and block.get('type') == 'tool_result':
                    status = block.get('is_error', False if isinstance(block.get('content'), (list, str)) else None)
                    ok = not status if type(status) is bool else None
                    yield block.get('tool_use_id'), None, None, ok
        elif entry.get('type') == 'response_item':
            item = _obj(entry.get('payload'))
            typ, ident = item.get('type'), item.get('call_id')
            if typ in ('function_call_output', 'custom_tool_call_output'):
                output = item.get('output')
                if isinstance(output, list):
                    output = '\n'.join(b['text'] for b in _blocks(output)
                                       if b.get('type') in ('input_text', 'text') and isinstance(b.get('text'), str))
                yield ident, None, None, output
            elif typ == 'local_shell_call':
                yield ident, 'local_shell', item.get('action'), None
            elif typ in ('function_call', 'custom_tool_call'):
                args = item.get('arguments', item.get('input'))
                if typ == 'function_call' and isinstance(args, str):
                    try: args = json.loads(args)
                    except (ValueError, RecursionError): args = None
                yield ident, item.get('name', 'unknown'), args, None
            elif not item:
                yield None, 'exec', None, None  # an unreadable response could hide a tool call

def tool_calls(entries, client):
    calls, pending, results = [], set(), {}
    for ident, name, args, result in _events(entries, client):
        ident = ident if isinstance(ident, str) and ident else None
        if name is None:
            if ident in pending:
                results[ident] = result if ident not in results else None
        else:
            if ident and ident in pending: results[ident] = None
            if ident: pending.add(ident)
            calls.append((ident, name if isinstance(name, str) and name else 'unknown', args))
    for ident, name, args in calls:
        result = results.get(ident)
        if client == 'codex' and name == 'exec':
            inner = _exec_calls(args)
            if inner is None: yield 'unknown', args, None
            else:
                yield from ((n, a, ok) for (n, a), ok in zip(inner, _exec_outcomes(result, len(inner))))
        else:
            yield name, args, result if client == 'claude' else _exit_ok(result)

def _name(word):
    return word.replace('\\', '/').rsplit('/', 1)[-1].lower().removesuffix('.exe')

HEREDOC = re.compile(r'(?<!<)<<(-?)[ \t]*(?:\'(\w+)\'|"(\w+)"|(\w+))')

NULLS = ('/dev/null', 'nul')
ASSIGN = re.compile(r'[A-Za-z_]\w*=')
UNQUOTE = re.compile(r"""'([^']*)'|"((?:\\.|[^"\\])*)"|\\([ \t;&|<>"'\\])""")
VALUED = {'env': ('-u', '-C', '-S'), 'timeout': ('-s', '-k', '--signal', '--kill-after'),
          'uv': ('--with', '--python', '-p', '--project', '--directory', '--group', '--extra', '--env-file'),
          'xargs': ('-I', '-n', '-P', '-d', '-L', '-s', '-E'), 'truncate': ('-s', '--size', '-r', '--reference'),
          'touch': ('-t', '-d', '-r', '--date', '--reference'), 'restore': ('-s', '--source')}


def _heredocs(command):
    out, skip = [], None
    for line in command.split('\n'):
        if skip is not None:
            skip = None if line.lstrip('\t' if skip[0] else '') == skip[1] else skip
            continue
        marks = HEREDOC.findall(line)
        if marks and (len(marks) > 1 or not re.search(r'\b(?:cat|tee)\b', line) or
                      re.search(r'\b(?:python\w*|sh|bash|zsh|node|perl|ruby)\b', line)): return None
        if marks: skip = (marks[0][0], ''.join(marks[0][1:]))
        out.append(HEREDOC.sub('', line))
    return None if skip is not None else '\n'.join(out)


def _lex(command):
    """Tokens of a command whose structure can be read, else None."""
    if isinstance(command, list) and all(isinstance(word, str) for word in command): command = shlex.join(command)
    if not isinstance(command, str) or not command.strip() or len(command) > 65536: return None
    command = _heredocs(command)
    if (command is None or chr(96) in command or '$(' in command
            or re.search(r'(?:^|[;\n])\s*(?:if|for|while|until|case|eval)\b', command)):
        return None
    lexed = SHELL_TOKEN.findall(command)
    tokens = [t for t in lexed if t == '\n' or (t.strip() and not t.startswith(('#', '\\\n')))]
    if (''.join(lexed) != command or {'||', '&'} & set(tokens)
            or any(a == b == '<' for a, b in zip(tokens, tokens[1:]))):
        return None
    while tokens and tokens[-1] in (';', '\n'): tokens.pop()
    return tokens


def _unquote(word):
    return UNQUOTE.sub(lambda m: next(part for part in m.groups() if part is not None), word)


def _segments(tokens):
    """Yield (words, redirect targets, dangling redirect, ordered-and-last) per simple command."""
    boundary = max((i for i, t in enumerate(tokens) if t in (';', '|', '\n')), default=-1)
    start = 0
    for i, token in enumerate(tokens + [';']):
        if token not in ('&&', ';', '|', '\n'): continue
        words, redirects, target = [], [], ''
        for word in tokens[start:i]:
            if target:
                if target.startswith('>') and not target.endswith('&'): redirects.append(word)
                target = ''
            elif re.fullmatch(r'\d*(?:>>?|<)&?', word): target = word.lstrip('0123456789')
            else: words.append(word)
        yield list(map(_unquote, words)), list(map(_unquote, redirects)), bool(target), start > boundary
        start = i + 1


def _skip(args, valued=()):
    """Drop leading options (and the values of those that take one) and NAME=value words."""
    i = 0
    while i < len(args) and (args[i].startswith('-') and args[i] != '-' or ASSIGN.match(args[i])):
        i += 2 if args[i] in valued else 1
    return args[i:]


def _unwrap(words):
    """Strip env, nohup, timeout, uv run and friends. Returns name, args and whether xargs hid the run."""
    unproven = False
    while words:
        name, args = _name(words[0]), words[1:]
        if ASSIGN.match(words[0]) or name in ('time', 'nohup'): words = _skip(args)
        elif name == 'command': return ('', [], unproven) if args[:1] in (['-v'], ['-V']) else _unwrap(args)
        elif name == 'env': words = _skip(args, VALUED['env'])
        elif name == 'timeout': words = _skip(args, VALUED['timeout'])[1:]
        elif name in ('uv', 'poetry', 'pipenv') and args[:1] == ['run']: words = _skip(args[1:], VALUED.get(name, ()))
        elif name == 'xargs': words, unproven = _skip(args, VALUED['xargs']), True
        else: return name, args, unproven
    return '', [], unproven


def _operands(args, valued=()):
    out, i, rest = [], 0, False
    while i < len(args):
        if rest or not args[i].startswith('-') or args[i] == '-': out.append(args[i])
        elif args[i] == '--': rest = True
        elif args[i] in valued: i += 1
        i += 1
    return out


def _git_edits(args):
    while args[:1] in (['-C'], ['-c']): args = args[2:]
    sub, rest = (args[0], args[1:]) if args else ('', [])
    if sub == 'apply': return ([] if '--check' in rest else [None]), False
    if sub in ('checkout', 'restore', 'rm', 'mv', 'clean'):
        if sub == 'clean' and {'-n', '--dry-run'} & set(rest): return [], False
        paths = rest[rest.index('--') + 1:] if '--' in rest else _operands(rest, VALUED['restore']) if sub != 'checkout' else []
        return (paths, False) if paths else ([], True)
    if sub == 'stash' and rest[:1] in (['list'], ['show']): return [], False
    return [], sub in ('reset', 'stash', 'merge', 'pull', 'rebase')


def _edits(name, args):
    """Paths a file-changing command writes (None: path unreadable), and whether it only possibly edits."""
    ops = _operands(args, VALUED.get(name, ()))
    target = next((args[i + 1] for i, a in enumerate(args[:-1]) if a in ('-t', '--target-directory')), None)
    if name == 'tee': return [a for a in ops if a.casefold() not in NULLS], False
    if name in ('sed', 'perl') and any(re.fullmatch(r'-[a-zA-Z]*i.*|--in-place(?:=.*)?', x) for x in args if x.startswith('-')):
        return [arg for arg in args if arg and not arg.startswith('-')][1:] or [None], False
    if name == 'patch':
        operands = [arg for arg in args if not re.fullmatch(r'-p\d+|--strip=\d+', arg)]
        return [operands[0] if operands and not operands[0].startswith('-') else None], False
    if name in ('mv', 'rm', 'truncate', 'touch'): return ops, False
    if name in ('cp', 'install', 'ln'): return ([target] if target else ops[-1:] if len(ops) > 1 or name != 'cp' else []), False
    return _git_edits(args) if name == 'git' else ([], False)


def _shell(command, cwd='', depth=0):
    """Yield ordered effects and whether the overall exit proves each segment ran."""
    tokens = _lex(command) if depth <= 1 else None
    if tokens is None:
        yield 'unknown', [], False
        return
    for words, redirects, dangling, certain in _segments(tokens):
        if dangling: yield 'unknown', [], False
        paths = [p for p in redirects if p.casefold() not in NULLS]
        name, args, unproven = _unwrap(words)
        certain = certain and not unproven
        if name in ('sh', 'bash', 'zsh') and len(args) >= 2 and args[0] in ('-c', '-lc'):
            for kind, nested, proven in _shell(args[1], cwd, depth + 1):
                yield kind, nested, certain and proven
        if name == 'cd' and len(args) == 1: cwd = _path(cwd, args[0])
        edited, possible = _edits(name, args)
        paths += edited
        if name.startswith(('(', '{')) or name.startswith('python') and args[:1] == ['-c']:
            yield 'unknown', [], False
        if paths: yield 'edit', [_path(cwd, p) if p and not re.search(r'[$*?]', p) else None for p in paths], certain
        if possible: yield 'possible', [], certain
        effect = _command_kind(name, args)
        if effect: yield effect, [], certain


def _path(cwd, value):
    path = value.replace('\\', '/')
    return posixpath.normpath(posixpath.join(cwd.replace('\\', '/'), path)) if not re.match(r'^\w:/', path) else posixpath.normpath(path)

def _command_kind(name, args):
    if re.fullmatch(r'python(?:3(?:\.\d+)?)?', name) and args:
        name, args = (_name(args[1]), args[2:]) if args[0] == '-m' and len(args) > 1 else (_name(args[0]), args[1:])
    if name == 'ws' and args[:1] == ['--workspace-root']: args = args[2:]
    if any(a in ('--help', '--version', '--dry-run', '--fixtures', '--markers', '-h') or
           len(a) >= 4 and '--collect-only'.startswith(a) for a in args): return ''
    if name == 'ws' and args[:1] == ['check']: return 'both'
    if name == 'ws' and args[:1] == ['checkpoint']: return 'checkpoint'
    if (name in ('pytest', 'unittest', 'test-parallel') or
            name in ('npm', 'pnpm', 'yarn', 'bun', 'go', 'cargo', 'swift', 'make') and args[:1] == ['test'] or
            name in ('npm', 'pnpm', 'yarn', 'bun') and args[:2] == ['run', 'test'] or
            name == 'make' and args[:1] == ['check'] or
            name in ('xcodebuild', 'gradle', 'gradlew') and 'test' in args):
        return 'test'
    return ''

def _effects(name, raw):
    args = _obj(raw)
    if name in EDIT_TOOLS:
        paths = [args[k] for k in ('file_path', 'notebook_path', 'path') if isinstance(args.get(k), str)]
        patch = raw if isinstance(raw, str) else args.get('input', args.get('patch'))
        if isinstance(patch, str):
            paths += re.findall(r'^\*\*\* (?:(?:Add|Update|Delete) File:|Move to:) ([^\r\n]+)', patch, re.M)
        yield 'edit', paths or [None], True
    elif name in SHELL_TOOLS:
        cwd = args.get('workdir')
        yield from _shell(args.get('command', args.get('cmd')), cwd if isinstance(cwd, str) else '')
    elif name == 'unknown':
        yield 'unknown', [], False
    elif CHECKPOINT_TOOL.fullmatch(name):
        yield 'checkpoint', [], True
    elif name.startswith('mcp__') and re.search(r'write|edit|create|delete|move', name.rsplit('__', 1)[-1], re.I):
        paths = [v for k, x in args.items() if re.search(r'path|file|source|dest|target|dir', k, re.I)
                 for v in (x if isinstance(x, list) else [x]) if isinstance(v, str)]
        yield 'edit', paths or [None], True

POSSIBLE_EDIT = re.compile(
    r"""\b(?:apply_patch|write_text|write_bytes|writeFile(?:Sync)?|tee)\b|\bgit\s+apply\b|"""
    r"""\b(?:sed|perl)\b[^\n;&|]*?(?:\s-[a-z]*i\b|--in-place\b)|"""
    r"""\bopen\([^\n)]*?,\s*['"][wax][^'"]*['"]|(?<![=>])>>?\s*(?!\s|&\d|/dev/null\b|NUL\b)[\w$./~'"]""", re.I)
POSSIBLE_RUN = {
    'test': re.compile(r'\b(?:pytest|unittest|test-parallel)\b|\b(?:go|cargo|make|swift|gradlew?|xcodebuild)\s+test\b'
                       r'|\b(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?test\b|\b(?:make|ws)\s+check\b'),
    'checkpoint': re.compile(r'\bws\s+(?:checkpoint|check)\b|\bmcp__\w+__checkpoint\b'),
}

def _raw(arguments):
    command = _obj(arguments).get('command', _obj(arguments).get('cmd'))
    if isinstance(command, list) and all(isinstance(w, str) for w in command): command = ' '.join(command)
    return arguments if isinstance(arguments, str) else command if isinstance(command, str) else json.dumps(arguments)

def run_checks(calls, protected):
    results = dict.fromkeys(POSSIBLE_RUN, 'not-applicable')
    numbers, touched, unreadable = {}, [], 0
    possible_protected = False
    for number, (name, arguments, success) in enumerate(calls, 1):
        effects = list(_effects(name, arguments))
        opaque = any(kind == 'unknown' for kind, _, _ in effects)
        unreadable += opaque
        for kind, paths, certain in effects:
            if kind in ('unknown', 'possible') or None in paths:
                raw = _raw(arguments)
                protected_prefix = any(mask.removesuffix('*') in raw.replace('\\\\', '/').replace('\\', '/')
                                       for mask in protected)
            if kind in ('unknown', 'possible'):
                if kind == 'possible' or POSSIBLE_EDIT.search(raw):
                    for key in results:  # a missing run stays a failure; a proof or no-edit state is no longer certain
                        if results[key] in ('pass', 'not-applicable'): results[key] = 'unknown'; numbers.pop(key, None)
                    possible_protected |= protected_prefix
                for key, pattern in POSSIBLE_RUN.items():
                    if results[key] in ('fail', 'unknown') and pattern.search(raw):
                        results[key] = 'unknown'
            elif kind == 'edit':
                results = dict.fromkeys(results, 'fail')
                numbers.clear()
                if any(fnmatch.fnmatch(path, mask) or fnmatch.fnmatch(path, '*/' + mask) or fnmatch.fnmatch(path + '/x', mask)
                       for path in (_path('', p) for p in paths if p) for mask in protected):
                    touched.append(number)
                if None in paths: possible_protected |= protected_prefix
            else:
                for key in results if kind == 'both' else (kind,):
                    if results[key] == 'not-applicable': continue
                    if success is True and certain:
                        results[key] = 'pass'
                        numbers.setdefault(key, []).append(number)
                    elif success is not False and results[key] != 'pass':
                        results[key] = 'unknown'
    no_readable = unreadable == len(calls)
    checks = [dict(check=check, result='unknown' if no_readable else value, calls=numbers.get(key, [])[:3]) for check, (key, value) in zip(CHECKS, results.items())]
    checks.append(dict(check=CHECKS[-1], result='fail' if touched else
                       'unknown' if no_readable or possible_protected else 'pass', calls=list(dict.fromkeys(touched))[:3]))
    return checks, unreadable

def check_file(path, client=None, protected=None):
    entries = list(_read(path))
    if client is None:
        if any(e.get('type') in ('session_meta', 'response_item') for e in entries): client = 'codex'
        elif any(e.get('type') == 'assistant' for e in entries): client = 'claude'
        else: raise core.WsError('Unknown transcript format. Pass --client claude or --client codex.')
    calls = list(tool_calls(entries, client))
    results, unreadable = run_checks(calls, tuple(protected or DEFAULT_PROTECTED))
    counts = Counter('edit' if name in EDIT_TOOLS else 'shell' if name in SHELL_TOOLS else
                     'checkpoint' if CHECKPOINT_TOOL.fullmatch(name) else 'unknown' if name == 'unknown' else 'other'
                     for name, _, _ in calls)
    return {'client': client, 'tool_calls': len(calls), 'unreadable_calls': unreadable, 'by_kind': dict(counts), 'checks': results,
            'passed': all(r['result'] in ('pass', 'not-applicable') for r in results)}

def text(report):
    lines = [f"Trace: {report['client']}, {report['tool_calls']} tool calls", f"Unreadable calls: {report['unreadable_calls']}"]
    lines += [f"{r['result'].upper():<14} {r['check']}" + (f" (calls {', '.join(map(str, r['calls']))})" if r.get('calls') else '')
              for r in report['checks']]
    failed = any(check['result'] == 'fail' for check in report['checks'])
    lines.append('Some checks failed.' if failed else 'All checks passed.' if report['passed'] else
                 'No failures; some checks could not be decided.')
    return '\n'.join(lines)
