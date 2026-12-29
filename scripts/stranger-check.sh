#!/bin/sh
# Run the README handoff steps with the published package and a public sample repo.
exec python3 -I - "$@" <<'PY'
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import time


PUBLIC_REPO = 'https://github.com/octocat/Hello-World.git'
DECISION = 'Use the retry wrapper, not raw requests'
NEXT_STEP = 'Add the retry test in tests/test_api.py'
DEAD_END = 'Raw requests were tried; they duplicate writes'
TASK = BRANCH = 'my-first-task'
MANUAL = """# Record a live handoff

Use a fresh disposable demo repository created by the tutorial.
Use your normal signed-in Claude Code or Codex client for both sessions.

1. Start a stopwatch when you open the project README. Follow tutorial steps 1 and 2: make the demo repo and
   run `ws start --assistants <client> --no-import`
   (replace <client> with claude or codex). Read the preview and decline first;
   rerun and approve only in this disposable demo repository. Open your assistant there and trust
   the project hooks/MCP when the client asks.
2. Session 1. Ask the assistant: "Remember that the demo greeting is 'Hello,
   pilot'. Save a checkpoint with the next action 'Add a greeting example to
   README', and record 'Do not redo: change the greeting without checking the test',
   then stop." Confirm it saved all three and quit the assistant.
3. Session 2. Start a new assistant session on the same repo and branch. Ask:
   "Which task ID, repo and branch, decision, next action and rejected approach
   were saved? Report them without editing." Stop the timer when it answers.
   Check the identity against the demo repository and task created in step 1, and all three values
   without your repeating them in session 2. Record any recovery steps.

- Outcome (write exactly one of the four words below):
  - `automatic`: the second session reported the right identity and all three saved values
    without you repeating them or running anything.
  - `manual recovery`: the values came back only after you ran `ws brief`, pasted
    it, or re-asked.
  - `wrong task`: the second session reported another task's values.
  - `abandoned`: you stopped before a second answer.
- Client and version:
- Live elapsed (README to second answer):
- Second-session response (reviewed excerpt):
- Expected local repo (use a unique temporary label, not a private absolute path):
- Reported local repo (same label only if it identifies this checkout):
- Reported task ID:
- Reported branch:
- All three saved values recovered, and within 5 minutes:
- Errors or extra steps:

The automated timing only covers the CLI, and a CLI PASS is not activation. Only
`automatic` with equal repository identity, task and branch, and all three values inside 5 minutes passes: run
`sh scripts/stranger-check.sh --score manual-sessions.md`. Review these files and remove any
private details before attaching them to an issue.
"""


def fingerprint(root, excluded):
    """Compare names, types and bytes, including Git wiring and memory, not access times."""
    result = {}
    for folder, dirs, files in os.walk(root, followlinks=False):
        parent = Path(folder)
        for name in sorted(dirs + files):
            path = parent / name
            if path == excluded:
                dirs.remove(name)
                continue
            if path.is_symlink():
                value = ('link', os.readlink(path))
            elif path.is_dir():
                value = ('dir',)
            else:
                value = ('file', hashlib.sha256(path.read_bytes()).hexdigest())
            result[str(path.relative_to(root))] = value
    return result


def branch_record(output):
    try:
        tasks = json.loads(output)
        return (isinstance(tasks, list) and len(tasks) == 1
                and tasks[0]['id'] == TASK and tasks[0]['branch'] == BRANCH)
    except (ValueError, TypeError, KeyError):
        return False


def correct_brief(output, repo):
    lines = output.splitlines()
    headers = [line for line in lines if re.match(r'^Task [^:]+:', line)]
    repos = [line for line in lines if line.startswith('Repo:')]
    return (len(headers) == 1 and headers[0].startswith(f'Task {TASK}: ')
            and repos == ['Repo: ' + str(repo)]
            and any(label + ' Decision: ' + DECISION in lines for label in ('Handoff (explicitly saved):', 'Explicit Handoff (saved task record):'))
            and 'Next action: ' + NEXT_STEP in lines
            and 'Do not redo: ' + DEAD_END in lines)


def walkthrough(sandbox, transcript, rows, client='codex'):
    home = sandbox / 'home'
    repo = (home / 'code' / 'myapp').resolve()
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
        'PYTHONPYCACHEPREFIX': str(sandbox / 'pycache'),  # Apple's Python otherwise caches in the compared home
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

    def step(label, command, cwd=sandbox, *, check=None, answer=None, exits=(0,), wrong='saved handoff missing or different'):
        save('$ ' + shlex.join(map(str, command)))
        started = time.monotonic()
        try:
            result = subprocess.run(command, cwd=cwd, env=env,
                                    **({"stdin": subprocess.DEVNULL} if answer is None else {"input": answer}),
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
        passed = result.returncode in exits and (check is None or check(result.stdout))
        outcome = 'OK' if passed else f'exit {result.returncode}' if result.returncode else wrong
        save('Result: ' + outcome)
        rows.append((label, elapsed, outcome))
        return passed

    if not step('Create install environment', ['python3', '-m', 'venv', venv]):
        return False
    if not step('Install from PyPI', [venv / 'bin/pip', 'install', 'ai-dev-workspace']):
        return False
    env['PATH'] = str(venv / 'bin') + os.pathsep + env['PATH']
    if not (step('Clone public sample', ['git', 'clone', '--depth=1', PUBLIC_REPO, repo])
            and step('Create task branch', ['git', 'switch', '-c', BRANCH], repo)):
        return False
    before = fingerprint(home, venv)
    setup = ['ws', 'start', '--assistants', client, '--no-import']
    if not step('Decline setup preview', setup, repo, answer='n\n', exits=(0, 1), wrong='no preview, or files changed after declining',
                check=lambda output: 'Preview:' in output and 'Apply this setup?' in output
                and fingerprint(home, venv) == before):
        return False
    return (
        step('Connect repo', setup + ['--yes'], repo)
        and step('First session decision', ['ws', 'remember', DECISION], repo)
        and step('First session checkpoint', ['ws', 'checkpoint', '--status', 'in_progress', '--next', NEXT_STEP, '--note', 'Do not redo=' + DEAD_END], repo)
        and step('Verify current Git branch', ['git', 'branch', '--show-current'], repo,
                 check=lambda output: output.strip() == BRANCH)
        and step('Verify saved task branch', ['ws', 'task', 'list'], repo, check=branch_record)
        and step('Second session brief', ['ws', 'brief'], repo,
                 check=lambda output: correct_brief(output, repo))
    )


OUTCOMES = ('automatic', 'manual recovery', 'wrong task', 'abandoned')


def field(text, name):
    found = re.search(r'^- ' + name + r'[^:\n]*:[ \t]*(.*)$', text, re.MULTILINE)
    return found.group(1).strip() if found else ''


def minutes(text):
    text = text.strip().lower()
    clock = re.fullmatch(r'(\d+):(\d{2})(?::(\d{2}))?', text)
    if clock:
        first, second, third = clock.groups()
        if third is None:
            return int(first) + int(second) / 60
        return int(first) * 60 + int(second) + int(third) / 60
    hours = re.fullmatch(r'(\d+)\s*(?:hours?|hrs?|h)(?:\s*(?:and\s*)?(\d+)\s*(?:minutes?|mins?|m))?', text)
    if hours:
        return int(hours.group(1)) * 60 + int(hours.group(2) or 0)
    found = re.fullmatch(r'(\d+(?:\.\d+)?)\s*(?:minutes?|mins?|m)', text)
    return float(found.group(1)) if found else None


def score(path):
    try:
        text = Path(path).read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError) as exc:
        print(f'Cannot read worksheet: {exc}')
        return 2
    outcome = field(text, 'Outcome').strip('` .').lower()
    if outcome not in OUTCOMES:
        print('Incomplete worksheet: Outcome must be one of ' + ', '.join(OUTCOMES) + '.')
        return 2
    print('outcome: ' + outcome)
    if outcome != 'automatic':
        print('activation: fail (' + outcome + ', not an automatic answer)')
        return 1
    elapsed = minutes(field(text, 'Live elapsed'))
    recovered = field(text, 'All three saved values recovered').strip().lower()
    expected_repo = field(text, 'Expected local repo')
    reported_repo = field(text, 'Reported local repo')
    task = field(text, 'Reported task ID')
    branch = field(text, 'Reported branch')
    if elapsed is None or recovered not in ('yes', 'no') or not all(
            (field(text, 'Second-session response'), expected_repo, reported_repo, task, branch)):
        print('Incomplete worksheet: fill in Live elapsed (for example 4 minutes or 0:04:30), '
              'Second-session response, both repo labels, reported task ID and branch, and All three saved values recovered (yes or no).')
        return 2
    if reported_repo != expected_repo or task != TASK or branch != BRANCH:
        print('activation: fail (wrong repo, task or branch)')
        return 1
    if recovered != 'yes':
        print('activation: fail (not all three values recovered)')
        return 1
    if elapsed > 5:
        print(f'activation: fail (took {elapsed:g} minutes, limit 5)')
        return 1
    print('activation: pass')
    return 0


def main():
    parser = argparse.ArgumentParser(description='Time the README handoff without launching an assistant.')
    parser.add_argument('report_parent', nargs='?', help='existing folder in which to keep the report (default: system temp)')
    parser.add_argument('--score', metavar='WORKSHEET', help='score a filled manual-sessions.md; no network')
    parser.add_argument('--client', choices=('codex', 'claude'), default='codex', help='one assistant to configure in the disposable CLI trial')
    args = parser.parse_args()
    if args.score:
        return score(args.score)
    report = Path(tempfile.mkdtemp(prefix='stranger-report-', dir=args.report_parent)).resolve()
    (report / 'manual-sessions.md').write_text(MANUAL, encoding='utf-8')
    print(f'Report folder: {report}', flush=True)
    rows = []
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix='stranger-run-') as temporary:
        with (report / 'transcript.txt').open('w', encoding='utf-8') as transcript:
            passed = walkthrough(Path(temporary), transcript, rows, args.client)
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
