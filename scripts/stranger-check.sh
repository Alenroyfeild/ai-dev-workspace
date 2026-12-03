#!/bin/sh
# Run the README handoff steps with the published package and a public sample repo.
exec python3 -I - "$@" <<'PY'
import argparse
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import time


PUBLIC_REPO = 'https://github.com/octocat/Hello-World.git'
DECISION = 'Use the retry wrapper, not raw requests'
NEXT_STEP = 'Add the retry test in tests/test_api.py'
MANUAL = """# Record a live handoff

Use a fresh disposable clone of https://github.com/octocat/Hello-World.git.
Use your normal signed-in Claude Code or Codex client for both sessions.

1. Start a stopwatch when you open the project README. Follow Quick start through
   `ws start --yes` in the disposable clone. Open your assistant there and trust
   the project hooks/MCP when the client asks.
2. Session 1. Ask the assistant: "Remember that the demo greeting is 'Hello,
   pilot'. Save a checkpoint with the next action 'Add a greeting example to
   README', then stop." Confirm it saved both and quit the assistant.
3. Session 2. Start a new assistant session on the same repo and branch. Ask:
   "What decision and next action were saved for this task? Report them without
   editing." Stop the timer when it answers. Check that it reports both values
   without your repeating them in session 2. Record any recovery steps.

- Client and version:
- Live elapsed (README to second answer):
- Second-session response (reviewed excerpt):
- Both values recovered, and within 5 minutes:
- Errors or extra steps:

The automated timing only covers the CLI. Review these files and remove any
private details before attaching them to an issue.
"""


def walkthrough(sandbox, transcript, rows):
    home = sandbox / 'home'
    repo = home / 'code' / 'myapp'
    venv = home / '.ws'
    repo.parent.mkdir(parents=True)
    temp = sandbox / 'tmp'
    temp.mkdir()
    env = {
        'PATH': os.environ.get('PATH', os.defpath),
        'HOME': str(home),
        'USERPROFILE': str(home),
        'USER': 'pilot',
        'XDG_CONFIG_HOME': str(home / '.config'),
        'XDG_DATA_HOME': str(home / '.local' / 'share'),
        'XDG_STATE_HOME': str(home / '.local' / 'state'),
        'XDG_CACHE_HOME': str(home / '.cache'),
        'CLAUDE_CONFIG_DIR': str(home / '.claude'),
        'CODEX_HOME': str(home / '.codex'),
        'TMPDIR': str(temp),
        'WS_OFFLINE': '1',
        'GIT_CONFIG_NOSYSTEM': '1',
        'GIT_CONFIG_GLOBAL': os.devnull,
        'GIT_TERMINAL_PROMPT': '0',
        'PIP_CONFIG_FILE': os.devnull,
        'PIP_NO_INPUT': '1',
        'PIP_DISABLE_PIP_VERSION_CHECK': '1',
    }
    caller_home = str(Path.home())

    def save(text):
        text = text.replace(str(sandbox), '<sandbox>')
        if caller_home not in ('', '/'):
            text = text.replace(caller_home, '<home>')
        transcript.write(text + '\n')
        transcript.flush()

    def step(label, command, cwd=sandbox, *, check=None):
        save('$ ' + shlex.join(map(str, command)))
        started = time.monotonic()
        try:
            result = subprocess.run(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, encoding='utf-8', errors='replace', timeout=120)
        except (OSError, subprocess.TimeoutExpired) as exc:
            if isinstance(exc, subprocess.TimeoutExpired) and exc.stdout:
                save(exc.stdout.decode('utf-8', errors='replace'))
            save(str(exc))
            rows.append((label, time.monotonic() - started, 'error'))
            return False
        elapsed = time.monotonic() - started
        save(result.stdout.rstrip())
        passed = result.returncode == 0 and (check is None or check(result.stdout))
        outcome = 'OK' if passed else f'exit {result.returncode}' if result.returncode else 'saved handoff missing or different'
        save('Result: ' + outcome)
        rows.append((label, elapsed, outcome))
        return passed

    if not step('Create install environment', ['python3', '-m', 'venv', venv]):
        return False
    if not step('Install from PyPI', [venv / 'bin/pip', 'install', 'ai-dev-workspace']):
        return False
    env['PATH'] = str(venv / 'bin') + os.pathsep + env['PATH']
    return (
        step('Clone public sample', ['git', 'clone', '--depth=1', PUBLIC_REPO, repo])
        and step('Create task branch', ['git', 'switch', '-c', 'my-first-task'], repo)
        and step('Connect repo', ['ws', 'start', '--yes'], repo)
        and step('First session decision', ['ws', 'remember', DECISION], repo)
        and step('First session checkpoint', ['ws', 'checkpoint', '--status', 'in_progress', '--next', NEXT_STEP], repo)
        and step('Second session brief', ['ws', 'brief'], repo,
                 check=lambda output: DECISION in output and 'Next action: ' + NEXT_STEP in output.splitlines())
    )


def main():
    parser = argparse.ArgumentParser(description='Time the README handoff without launching an assistant.')
    parser.add_argument('report_parent', nargs='?', help='existing folder in which to keep the report (default: system temp)')
    args = parser.parse_args()
    report = Path(tempfile.mkdtemp(prefix='stranger-report-', dir=args.report_parent)).resolve()
    (report / 'manual-sessions.md').write_text(MANUAL, encoding='utf-8')
    print(f'Report folder: {report}', flush=True)
    rows = []
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix='stranger-run-') as temporary:
        with (report / 'transcript.txt').open('w', encoding='utf-8') as transcript:
            passed = walkthrough(Path(temporary), transcript, rows)
    elapsed = time.monotonic() - started
    result = 'PASS' if passed else 'FAIL'
    timing = ['# README handoff CLI timing', '', '| Step | Seconds | Result |', '|---|---:|---|']
    timing += [f'| {label} | {seconds:.3f} | {outcome} |' for label, seconds, outcome in rows]
    timing += [f'| Total elapsed | {elapsed:.3f} | {result} |', '',
               'CLI only. Live timing and correctness go in manual-sessions.md.']
    (report / 'timing.md').write_text('\n'.join(timing) + '\n', encoding='utf-8')
    print(f'CLI {result} in {elapsed:.3f}s. See timing.md and transcript.txt.')
    print(MANUAL)
    return 0 if passed else 1


sys.exit(main())
PY
