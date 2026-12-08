"""PreToolUse hook for read-only subagents that have memory: allow writes only inside their own memory folder.

Usage, from an agent's front matter: python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/agent_memory_only.py" <agent-name>
Exit 0 allows the tool call. Exit 2 blocks it and shows stderr to the agent. Anything unexpected blocks.
"""
import json
import os
import re
import sys
from pathlib import Path

MEMORY_DIR = Path('.claude') / 'agent-memory-local'


def allowed(project, agent, target):
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]*', agent or ''):
        return False
    home = (Path(project) / MEMORY_DIR / agent).resolve()
    path = Path(target)
    if not path.is_absolute():
        path = Path(project) / path
    path = path.resolve()  # follows symlinks and removes '..', so neither can escape
    return path == home or home in path.parents


def main(argv, stdin, environ):
    agent = argv[1] if len(argv) > 1 else ''
    try:
        event = json.loads(stdin.read())
        tool_input = event.get('tool_input') or {}
        target = tool_input.get('file_path') or tool_input.get('notebook_path')
        project = environ.get('CLAUDE_PROJECT_DIR') or event.get('cwd')
        if not (isinstance(target, str) and target and isinstance(project, str) and project):
            raise ValueError('no target path')
        if allowed(project, agent, target):
            return 0
    except Exception:  # fail closed: a hook that cannot decide must not let a read-only agent write
        pass
    print(f'{agent or "this agent"} is read-only. It may write only inside {MEMORY_DIR.as_posix()}/{agent}/.', file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv, sys.stdin, os.environ))
