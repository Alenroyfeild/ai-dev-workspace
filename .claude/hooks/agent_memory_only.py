"""PreToolUse hook: read-only subagents with memory may write only inside their own memory folder.

Wired in .claude/settings.json for Write, Edit and NotebookEdit. Claude Code adds `agent_type` to the hook
input when a subagent makes the call. Calls from the main session or from other agents pass unchanged.
Exit 0 allows the tool call. Exit 2 blocks it and shows stderr to the agent. Bad input blocks.
(Hooks in agent front matter would be simpler, but some setups then skip loading the agent.)
"""
import json
import os
import sys
from pathlib import Path

MEMORY_DIR = Path('.claude') / 'agent-memory-local'
READ_ONLY_AGENTS = ('ws-explorer', 'ws-reviewer')


def allowed(project, agent, target):
    home = (Path(project) / MEMORY_DIR / agent).resolve()
    path = Path(target)
    if not path.is_absolute():
        path = Path(project) / path
    path = path.resolve()  # follows symlinks and removes '..', so neither can escape
    return path == home or home in path.parents


def main(stdin, environ):
    agent = ''
    try:
        event = json.loads(stdin.read())
        agent = event.get('agent_type') or ''
        if agent not in READ_ONLY_AGENTS:
            return 0
        tool_input = event.get('tool_input') or {}
        target = tool_input.get('file_path') or tool_input.get('notebook_path')
        project = environ.get('CLAUDE_PROJECT_DIR') or event.get('cwd')
        if not (isinstance(target, str) and target and isinstance(project, str) and project):
            raise ValueError('no target path')
        if allowed(project, agent, target):
            return 0
    except Exception:  # fail closed: a hook that cannot decide must not let a read-only agent write
        pass
    print(f'{agent or "this agent"} is read-only. It may write only inside {MEMORY_DIR.as_posix()}/{agent or "<agent>"}/.', file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.stdin, os.environ))
