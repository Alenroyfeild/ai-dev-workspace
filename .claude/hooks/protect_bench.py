"""PreToolUse hook: stop agents from editing the benchmark's cases, graders and recorded results.

An agent tuning a skill, AGENTS.md or a prompt must not be able to change how it is scored.
Protected: bench/checks/, bench/scenarios/, bench/results/.
A maintainer who needs to change them starts Claude Code with WS_BENCH_EDIT=1.
Exit 0 allows the tool call. Exit 2 blocks it and shows stderr to the agent. Bad input blocks.
Bash commands are checked by pattern and are best-effort; file tools are checked by resolved path.
"""
import json
import os
import re
import sys
from pathlib import Path

PROTECTED = ('bench/checks', 'bench/scenarios', 'bench/results')
# Commands that only read; anything else that names a protected path is blocked.
READ_ONLY = re.compile(r'^\s*(cat|head|tail|less|grep|rg|ls|wc|diff|file|stat|python3? -m (unittest|json\.tool)|'
                       r'git (diff|log|show|status|blame|ls-files))\b')
WRITE_SIGNS = re.compile(r'(?<![0-9&])>(?!&|\s*/dev/null)|\btee\b|\bsed\s+-i|\bperl\s+-i|\brm\b|\bmv\b|\bcp\b|\btruncate\b|\btouch\b|'
                         r'\bgit\s+(checkout|restore|reset|rm|mv|apply|am|stash)\b|\bpython3?\b|\bchmod\b|\bln\b|\binstall\b')


def protected_path(project, target):
    path = Path(target)
    if not path.is_absolute():
        path = Path(project) / path
    path = path.resolve()
    for name in PROTECTED:
        root = (Path(project) / name).resolve()
        if path == root or root in path.parents:
            return name
    return None


def protected_command(command):
    named = [name for name in PROTECTED if name in command.replace('\\', '/')]
    if not named:
        return None
    parts = re.split(r'&&|\|\||;|\|', command)
    for part in parts:
        if any(name in part.replace('\\', '/') for name in named) and (WRITE_SIGNS.search(part) or not READ_ONLY.match(part)):
            return named[0]
    if WRITE_SIGNS.search(command) and not all(READ_ONLY.match(p) for p in parts if p.strip()):
        return named[0]  # e.g. `cd bench/checks && sed -i ...`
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
