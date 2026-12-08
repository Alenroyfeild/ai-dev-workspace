"""PreToolUse hook: stop agents from editing the benchmark's cases, graders and recorded results.

An agent tuning a skill, AGENTS.md or a prompt must not be able to change how it is scored.
Protected: bench/checks/, bench/scenarios/, bench/results/.
A maintainer who needs to change them starts Claude Code with WS_BENCH_EDIT=1.
Exit 0 allows the tool call. Exit 2 blocks it and shows stderr to the agent. Bad input blocks.
Bash commands are checked by pattern and are best-effort; file tools are checked by resolved path.
"""
import json
import os
import posixpath
import re
import sys
from pathlib import Path

PROTECTED = ('bench/checks', 'bench/scenarios', 'bench/results')
# Bash is best effort: it blocks recognised write commands aimed at a protected path, not everything
# outside an allowlist. Quoted message text and heredoc bodies are not targets; a quoted path argument is.
WRITERS = {'rm', 'rmdir', 'mv', 'cp', 'truncate', 'touch', 'tee', 'chmod', 'chown', 'ln', 'install', 'dd', 'mkdir'}
GIT_WRITES = {'checkout', 'restore', 'reset', 'rm', 'mv', 'apply', 'am', 'stash', 'clean'}
SHELLS = {'sh', 'bash', 'zsh', 'dash', 'eval'}
HEREDOC = re.compile(r"(<<-?\s*(['\"]?)(\w+)\2[^\n]*\n).*?(\n[ \t]*\3[ \t]*(?:\n|$))", re.S)


def repo_root(path):
    """The checkout holding path (nearest .git), only if it is this repo; else None."""
    for parent in (path, *path.parents):
        if (parent / '.git').exists():
            return parent if (parent / 'bench').is_dir() and (parent / 'ws' / 'core.py').is_file() else None
    return None


def protected_path(project, target):
    path = Path(target)
    if not path.is_absolute():
        path = Path(project) / path
    path = path.resolve()
    roots = [Path(project).resolve()]
    other = repo_root(path)
    if other is not None:
        roots.append(other)
    for root in roots:
        try:
            parts = [p.lower() for p in path.relative_to(root).parts]
        except ValueError:
            try:  # case differs only on a case-insensitive file system
                parts = [p.lower() for p in Path(str(path).lower()).relative_to(str(root).lower()).parts]
            except ValueError:
                continue
        for name in PROTECTED:
            want = name.split('/')
            if parts[:len(want)] == want:
                return name
    return None


def split_command(command):
    """Quote-aware split into segments of (word, was_quoted); '>' becomes its own '>' word."""
    command = HEREDOC.sub(lambda m: m.group(1) + m.group(4).lstrip('\n'), command)
    segments, words, cur, quote, has = [], [], [], None, False

    def end_word():
        nonlocal cur, has
        if has:
            words.append((''.join(cur), quoted[0]))
        cur, has = [], False
        quoted[0] = False

    def end_segment(kind):
        nonlocal words
        end_word()
        if words:
            segments.append((words, kind))
        words = []

    quoted = [False]
    i = 0
    while i < len(command):
        c = command[i]
        if quote:
            if c == quote:
                quote = None
            elif c == '\\' and quote == '"' and i + 1 < len(command) and command[i + 1] in '"$`':
                i += 1
                cur.append(command[i])
            else:
                cur.append(c)
        elif c in '"\'':
            quote, has, quoted[0] = c, True, True
        elif c in ' \t\r':
            end_word()
        elif c in ';\n':
            end_segment('seq')
        elif c in '&|' and command[i:i + 2] in ('&&', '||'):
            end_segment('seq'); i += 1
        elif c == '|':
            end_segment('pipe')
        elif c == '>':
            end_word()
            while i + 1 < len(command) and command[i + 1] in '>|':
                i += 1
            words.append(('>', False))
        elif c == '&' and (i + 1 >= len(command) or command[i + 1] != '>'):
            end_segment('seq')
        else:
            cur.append(c); has = True
        i += 1
    end_segment('seq')
    return segments


def path_hit(word):
    """Protected folder this word names as a path (whole word, not text that merely mentions one)."""
    text = word.replace('\\', '/').lower()
    for candidate in {text, text.split('=', 1)[-1]}:
        norm = posixpath.normpath(candidate) if candidate else ''
        for name in PROTECTED:
            if (norm == name or norm.startswith(name + '/') or norm.endswith('/' + name) or ('/' + name + '/') in norm):
                return name
    return None


def writer_kind(words):
    """Is this one command a write? Returns True/False plus the index where its arguments start."""
    i = 0
    while i < len(words) and (re.match(r'^[A-Za-z_]\w*=', words[i]) or words[i] in ('sudo', 'command', 'nohup', 'time', 'env')):
        i += 1
    if i >= len(words):
        return False, i
    verb = posixpath.basename(words[i].replace('\\', '/')).lower()
    args = [w.lower() for w in words[i + 1:]]
    if verb in WRITERS:
        return True, i + 1
    if verb == 'sed':
        return any(a == '--in-place' or a.startswith('--in-place=') or re.match(r'^-[a-z]*i', a) for a in args), i + 1
    if verb == 'perl':
        return any(re.match(r'^-[a-z]*i', a) for a in args), i + 1
    if verb == 'git':
        rest = [a for a in args if not a.startswith('-')]
        return bool(rest) and rest[0] in GIT_WRITES, i + 1
    if verb == 'find':
        return any(a in ('-delete', '-exec', '-execdir', '-ok', '-okdir', '-fprint', '-fprintf') for a in args), i + 1
    return False, i + 1


def protected_command(command, _depth=0):
    in_protected, previous = False, None
    for segment, kind in split_command(command):
        words = [w for w, _ in segment]
        hit = None
        for n, (w, _) in enumerate(segment):  # redirects: `> target`
            if w == '>' and n + 1 < len(segment) and segment[n + 1][0] != '/dev/null':
                hit = hit or path_hit(segment[n + 1][0])
        plain = [w for w in words if w != '>']
        first = posixpath.basename(plain[0].replace('\\', '/')).lower() if plain else ''
        if first in ('cd', 'pushd') and len(plain) > 1 and path_hit(plain[1]):
            in_protected = True
        if first in SHELLS and _depth < 3:
            for n, w in enumerate(plain[:-1]):
                if w == '-c' or first == 'eval':
                    inner = ' '.join(plain[n + 1:]) if first == 'eval' else plain[n + 1]
                    hit = hit or protected_command(inner, _depth + 1)
        if first == 'xargs' and previous and len(plain) > 1:
            plain = plain[1:]
        writes, start = writer_kind(plain)
        if writes:
            for w in plain[start:]:
                hit = hit or path_hit(w)
            if in_protected and not hit:
                hit = PROTECTED[0]
            if first == 'xargs' and previous and not hit:
                hit = previous  # `find bench/checks | xargs rm`
        elif re.match(r'^python[\d.]*(\.exe)?$', first):
            for n, w in enumerate(plain[:-1]):  # `python3 -c 'open("bench/results/a","w")'`
                if w == '-c' and any(name in plain[n + 1].replace('\\', '/').lower() for name in PROTECTED):
                    hit = hit or PROTECTED[0]
        if hit:
            return hit if hit in PROTECTED else PROTECTED[0]
        previous = None
        if kind == 'pipe' and any(path_hit(w) for w in plain[1:]):
            previous = next(path_hit(w) for w in plain[1:] if path_hit(w))
    return None


def main(stdin, environ):
    if environ.get('WS_BENCH_EDIT') == '1':
        return 0
    try:
        event = json.loads(stdin.read())
        tool_input = event.get('tool_input') or {}
        project = environ.get('CLAUDE_PROJECT_DIR') or event.get('cwd')
        if not (isinstance(project, str) and project):
            raise ValueError('no project')
        if isinstance(tool_input.get('command'), str):
            hit = protected_command(tool_input['command'])
        else:
            target = tool_input.get('file_path') or tool_input.get('notebook_path')
            if not (isinstance(target, str) and target):
                raise ValueError('no target')
            hit = protected_path(project, target)
        if hit is None:
            return 0
        print(f'{hit}/ holds benchmark cases, graders or results; agents may not change them. '
              'A maintainer can start Claude Code with WS_BENCH_EDIT=1 to edit them.', file=sys.stderr)
    except Exception:  # fail closed
        print('protect_bench: could not read the tool call; blocked.', file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.stdin, os.environ))
