"""A disposable, offline demonstration of a remembered decision."""
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from . import core

PYTHON = 'python' if core.WINDOWS else 'python3'  # as people type it


@contextmanager
def isolated_environment(values):
    previous = {key: os.environ.get(key) for key in values}
    for key, value in values.items():
        if value is None: os.environ.pop(key, None)
        else: os.environ[key] = value
    try:
        yield
    finally:
        for key, value in previous.items():
            if value is None: os.environ.pop(key, None)
            else: os.environ[key] = value


def _own_python(folder):
    """A `python3` that is the Python of ws itself. The one on the path can be missing, or open a window that offers to install it."""
    folder.mkdir()
    if not core.WINDOWS:
        (folder / PYTHON).write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} "$@"\n', encoding='utf-8')
        (folder / PYTHON).chmod(0o755)
    return str(folder) + os.pathsep + os.environ.get('PATH', '')


def _repository(folder):
    """A small Git repository with one function and its test; None where Git is missing, or on Windows a Python on the path."""
    folder.mkdir(parents=True)
    (folder / 'totals.py').write_text('def total():\n    return 120 - 110\n', encoding='utf-8')
    (folder / 'test_totals.py').write_text('from totals import total\nassert total() == 10\n', encoding='utf-8')
    if not shutil.which('git') or not shutil.which(PYTHON): return None
    for args in (('init', '-q'), ('add', '.'), ('-c', 'user.name=demo', '-c', 'user.email=demo@example.invalid', 'commit', '-q', '-m', 'Start')):
        try: done = subprocess.run(['git', *args], cwd=folder, capture_output=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired): return None
        if done.returncode: return None
    return folder


def _ws(root, *args):
    return [sys.executable, '-B', str(core.KIT / 'bin/ws'), '--workspace-root', str(root), *args]


def _session_start(root, folder):
    """The fresh process that an assistant's session start runs in this folder. Its folder counts: ws looks for a Git repository
    there and above, and the temporary folder of a computer can lie below one."""
    return subprocess.run(_ws(root, 'brief', '--hook', '--client', 'codex'), input=json.dumps({'hook_event_name': 'SessionStart'}),
                          cwd=folder, env=dict(os.environ), capture_output=True, encoding='utf-8', errors='replace', timeout=20)


def _outdated_check(root, repo):
    """What a new session is told after a test passed and the code changed; '' when this computer cannot show it."""
    try:
        passed = subprocess.run(_ws(root, 'check', '--', PYTHON, 'test_totals.py'), cwd=repo, capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
        if passed.returncode: return ''
        (repo / 'totals.py').write_text('def total():\n    return int((1.20 - 1.10) * 100)\n', encoding='utf-8')
        brief = json.loads(_session_start(root, repo).stdout)['hookSpecificOutput']['additionalContext']
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError): return ''
    return next((line for line in brief.splitlines() if line.startswith((core.CHECK_AGAIN, core.CHECK_INFO))), '')


def run():
    decision = 'Store totals as integer cents.'
    with tempfile.TemporaryDirectory(prefix='ws-demo-') as directory:
        base = Path(directory)
        root, home = base / 'workspace', base / 'home'
        home.mkdir()
        env = dict(HOME=str(home), USERPROFILE=str(home),
                   CODEX_HOME=str(home / '.codex'), CLAUDE_CONFIG_DIR=str(home / '.claude'),
                   WS_ROOT=str(root), WS_OFFLINE='1', PYTHONDONTWRITEBYTECODE='1')
        # Neither the caller's repository nor the settings of their Git: a commit hook or a signature could stop the demo.
        env.update({key: None for key in os.environ if key.startswith('GIT_')}, GIT_CONFIG_NOSYSTEM='1')
        env.update(GIT_CONFIG_GLOBAL=os.devnull, PATH=_own_python(base / 'bin'))
        with isolated_environment(env):
            repo = _repository(base / 'shop')
            core.init(root, 'demo', repos=[str(repo)] if repo else [], clients=[])
            core.task_new(root, 'DEMO', 'Store payment totals', repo=str(repo) if repo else '')
            core.claim(root, 'DEMO', 'demo')
            core.checkpoint(root, 'DEMO', 'in_progress', 'Write the storage tests.')
            core.remember(root, decision, 'DEMO')  # by name: the caller may stand in a repository of their own
            try:
                result = _session_start(root, repo or base)
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise core.WsError('Demo brief process could not finish; retry ws demo.') from exc
            try:
                hook = json.loads(result.stdout)
                brief = hook['hookSpecificOutput']['additionalContext']
                summary = hook['systemMessage']
                if result.returncode or decision not in brief or not summary.startswith('Remembered:'):
                    raise ValueError('Missing remembered decision')
            except (ValueError, KeyError, TypeError, AttributeError):
                raise core.WsError('Demo could not read the saved decision in a fresh process.') from None
            outdated = _outdated_check(root, repo) if repo else ''
    return (f'Saved with ws remember: "{decision}"\n\nFresh process — read saved notes (no live assistant):\n{summary}\nDecision: {decision}\n\n'
            + (f'A test passed through ws check. Then one line of code changed. The old result may no longer match the files; only a rerun shows whether it passes. The brief says:\n{outdated}\n\n' if outdated else '') +
            'This was only an example; its project is removed. No assistant was started.\n'
            'Try this in your own disposable repo, using tutorial step 1:\n'
            'https://github.com/Alenroyfeild/ai-dev-workspace/blob/main/docs/TUTORIAL.md#1-install-and-make-a-demo-repo\n'
            'In that throwaway repo, review: ws start --dry-run --assistants codex --no-import\n'
            'Use claude instead of codex if needed. Apply only after reviewing the preview.')
