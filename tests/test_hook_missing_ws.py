"""A repo can keep its hooks after ws is uninstalled: Claude Code blocks on exit 2, so Claude's hooks must not give it then."""
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path, PurePosixPath, PureWindowsPath
from unittest import mock
from test_ws import Base
from ws import core, guards, repo as repo_setup, upgrade


NOT_LOADED = """ || echo '{"systemMessage":"ws did not start, so your notes were not loaded. Reinstall ws, then run `ws start` in this project."}'"""


def tail(client, sub):
    """What follows a notes hook of an assistant other than Claude Code on macOS and Linux: there exit 2 would stop the prompt or the turn."""
    return '' if sub in ('guard', 'discipline', 'digest-hint') else NOT_LOADED if (client, sub) == ('codex', 'brief') else ' || exit 1'


def commands(data):
    return [h['command'] for groups in data['hooks'].values() for g in groups for h in g.get('hooks', [g])]


class HookLauncherTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / 'mem'; self.root.mkdir()
        (self.root / 'workspace.json').write_text(json.dumps({'packs': ['guards', 'discipline', 'digest']}))

    def generated(self, client, kit):
        with mock.patch.object(core, 'KIT', kit):
            return commands(core.memory_hooks(self.root, client)) + commands({'hooks': core.pack_hooks(self.root, client)})

    @unittest.skipIf(os.name == 'nt', 'needs /bin/sh')
    def test_missing_ws_never_exits_2_and_an_installed_ws_keeps_its_exit_code(self):
        kit = self.base / "a kit's folder"; (kit / 'bin').mkdir(parents=True)
        hooks = self.generated('claude', kit)
        self.assertEqual(len(hooks), 7)
        run = lambda command: subprocess.run(['/bin/sh', '-c', command], input='payload', capture_output=True, text=True)
        for command in hooks:  # ws is gone: a warning (1), never a block (2)
            self.assertEqual(run(command).returncode, 1, command)
        for code in (0, 1, 2, 3):  # ws is there: its own answer, its stdin and its output pass through
            (kit / 'bin/ws').write_text(f'import sys\nprint(sys.stdin.read())\nsys.exit({code})\n')
            for command in hooks:
                result = run(command)
                self.assertEqual((result.returncode, result.stdout), (code, 'payload\n'), command)

    @unittest.skipIf(os.name == 'nt', 'needs /bin/sh')
    def test_the_script_starts_itself_only_where_its_first_line_finds_the_python_of_ws(self):
        """After `pip install --user` no script stands beside that Python, and the one of the package begins with `env python3`:
        in the PATH of an assistant that can be another Python, one too old for ws."""
        kit = self.base / 'site/ws'; (kit / 'bin').mkdir(parents=True); script = kit / 'bin/ws'
        script.write_text('#!/usr/bin/env python3\nprint("ws ran")\n'); script.chmod(0o755)
        (self.base / 'old').mkdir(); old = self.base / 'old/python3'; old.write_text('#!/bin/sh\nexit 1\n'); old.chmod(0o755)
        run = lambda command: subprocess.run(['/bin/sh', '-c', command], input='', capture_output=True, text=True, env={'PATH': f'{old.parent}:/usr/bin:/bin'})
        with mock.patch.dict(os.environ, SHELL='/bin/sh'), mock.patch.object(core, 'WINDOWS', False), mock.patch.object(core, 'KIT', kit):
            for client in ('codex', 'cursor', 'gemini'):
                with mock.patch.object(core, 'python_command', return_value=sys.executable): hooks = commands(core.memory_hooks(self.root, client))
                self.assertGreaterEqual(len(hooks), 4)
                for command in hooks:
                    result = run(command); self.assertEqual((result.returncode, result.stdout), (0, 'ws ran\n'), command)
                    self.assertIsNotNone(repo_setup._ws_hook_parts(command), command); self.assertTrue(upgrade.managed_command(command), command)
                script.rename(kit / 'gone')
                for command in hooks: self.assertIn(run(command).returncode, (0, 1), command)  # never 2, which stops a prompt
                (kit / 'gone').rename(script)
                for python in ('python3', str(kit / 'bin/python3')):  # a source checkout, and an environment: there the script finds the same Python
                    with mock.patch.object(core, 'python_command', return_value=python):
                        for command in commands(core.memory_hooks(self.root, client)): self.assertTrue(command.startswith(core.command_line([str(script)])), command)

    @unittest.skipIf(core.WINDOWS, 'needs tcsh')
    @unittest.skipUnless(shutil.which('tcsh'), 'needs tcsh')
    def test_in_a_c_shell_a_missing_ws_stops_nothing_either(self):
        with mock.patch.dict(os.environ, SHELL=shutil.which('tcsh')), mock.patch.object(core, 'KIT', self.base / 'gone'), mock.patch.object(core, 'python_command', return_value=sys.executable):
            for client in ('codex', 'cursor', 'gemini'):
                for command in commands(core.memory_hooks(self.root, client)):
                    self.assertEqual(subprocess.run([shutil.which('tcsh'), '-c', command], input='', capture_output=True, text=True).returncode, 1, command)

    def test_other_clients_get_their_own_ending_and_guards_none(self):
        with mock.patch.dict(os.environ, SHELL='/bin/zsh'), mock.patch.object(core, 'WINDOWS', False), mock.patch.object(core, 'python_command', return_value='python3'), \
                mock.patch.object(core, 'KIT', Path('/kit')):
            root = core.command_line([str(self.root)])
            for client in ('codex', 'cursor'):
                hooks = commands(core.memory_hooks(self.root, client)) + commands({'hooks': core.pack_hooks(self.root, client)})
                subs = ['brief --hook', 'nudge --hook', 'nudge --hook'] + (['nudge --hook'] if client == 'cursor' else []) + ['paste --hook']
                if client == 'codex': subs += ['guard --hook', 'discipline --hook', 'digest-hint --hook']
                # Byte for byte: Codex asks the user to trust a hook again when its definition changes.
                base = core.command_line([str(Path('/kit/bin/ws'))])  # backslashes on real Windows, so quoted there
                self.assertEqual(hooks, [f'python3 {base} --workspace-root {root} {sub} --client {client}{tail(client, sub.split()[0])}' for sub in subs])

    def test_every_client_but_claude_gets_exactly_these_commands(self):
        # A changed byte asks Codex users to trust their hooks again. `*name` marks a pack hook. On Windows, and for pack hooks, as in 0.4.1.
        wanted = {'codex': {'SessionStart': ['brief'], 'PreCompact': ['nudge'], 'Stop': ['nudge'], 'UserPromptSubmit': ['paste'],
                            'PreToolUse': ['*guard'], 'PostToolUse': ['*discipline', '*digest-hint']},
                  'cursor': {'sessionStart': ['brief'], 'preCompact': ['nudge'], 'stop': ['nudge'], 'sessionEnd': ['nudge'], 'beforeSubmitPrompt': ['paste']},
                  'gemini': {'SessionStart': ['brief'], 'PreCompress': ['nudge'], 'AfterAgent': ['nudge'], 'SessionEnd': ['nudge'], 'BeforeAgent': ['paste'],
                             'BeforeTool': ['*guard']},
                  'vscode': {'SessionStart': ['brief'], 'PreCompact': ['nudge'], 'Stop': ['nudge']},
                  'antigravity': {'SessionStart': ['brief'], 'PreToolUse': ['*guard']}}
        root = str(self.root)
        for windows in (True, False):
            python, kit = (r'C:\py\python.exe', PureWindowsPath(r'C:\kit')) if windows else ('python3', PurePosixPath('/kit'))
            with mock.patch.dict(os.environ, SHELL='/bin/zsh'), mock.patch.object(core, 'WINDOWS', windows), mock.patch.object(core, 'python_command', return_value=python), mock.patch.object(core, 'KIT', kit):
                for client, events in wanted.items():
                    data = core.memory_hooks(self.root, client)['hooks']
                    data.update(core.pack_hooks(self.root, client))
                    found = {event: [h['command'] for g in groups for h in g.get('hooks', [g])] for event, groups in data.items()}
                    expected = {}
                    for event, names in events.items():
                        expected[event] = []
                        for name in names:
                            sub, pack = name.lstrip('*'), name.startswith('*')
                            if not windows: text = f'python3 /kit/bin/ws --workspace-root {shlex.quote(root)} {sub} --hook --client {client}{tail(client, sub)}'
                            else:
                                text = f'"C:\\py\\python.exe" "C:\\kit\\bin\\ws" --workspace-root "{root}" '
                                text += f'"{sub}" --hook --client "{client}"' if pack else f'{sub} --hook --client {client}'
                            expected[event].append(text)
                    with self.subTest(client=client, windows=windows):
                        self.assertEqual(found, expected)

    def test_windows_hooks_have_no_posix_tail_and_are_not_reported_as_old(self):
        repo = self.base / 'app'; (repo / '.claude').mkdir(parents=True)
        settings = repo / '.claude/settings.local.json'
        (repo / repo_setup.LINK).write_text(json.dumps({'files': {'.claude/settings.local.json': {}}}))
        for windows in (True, False):
            with self.subTest(windows=windows), mock.patch.object(core, 'WINDOWS', windows):
                data = core.memory_hooks(self.root, 'claude')
                data['hooks'].update(core.pack_hooks(self.root, 'claude'))
                for command in commands(data):
                    self.assertEqual(bool(core.MISSING_WS_GUARD.search(command)), not windows, command)
                    self.assertEqual('||' in command, not windows, command)
                    self.assertFalse(windows and command.startswith('"'), command)
                    self.assertIsNotNone(repo_setup._ws_hook_parts(command), command)
                settings.write_text(json.dumps(data))
                self.assertFalse(repo_setup._outdated_here(repo))  # what ws writes now is never "old"

    def test_guarded_command_is_still_recognized_as_ws_own(self):
        with mock.patch.object(core, 'WINDOWS', False):
            hooks = self.generated('claude', core.KIT)
            self.check_recognized(hooks)

    def check_recognized(self, hooks):
        for command in hooks:
            self.assertIsNotNone(repo_setup._ws_hook_parts(command), command)
            if 'discipline' not in command and 'digest-hint' not in command and ' guard ' not in command:
                self.assertTrue(upgrade.managed_command(command), command)
        self.assertFalse(upgrade.managed_command(hooks[0] + ' && echo mine'))


class OldHookRefreshTests(Base):
    def start(self, repo):
        cwd = os.getcwd(); os.chdir(repo)
        try:
            with mock.patch('ws.setup.detect', return_value=[]), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                repo_setup.start(yes=True)
        finally: os.chdir(cwd)

    def test_ws_start_rewrites_old_hooks_once(self):
        repo = self.root.parent / 'app'; repo.mkdir()
        subprocess.run(['git', '-C', str(repo), 'init', '-q'], check=True)
        with mock.patch.object(core, 'hook_command', lambda arguments, suffix, client: ' '.join([core.command_line(arguments), *suffix])):
            self.start(repo)  # what 0.4.1 wrote (pack hooks arrive whole, so quoted on Windows), same kit version
        claude, codex = repo / '.claude/settings.local.json', repo / '.codex/hooks.json'
        self.assertNotIn('exit 1', claude.read_text())
        self.assertEqual({c.split()[0] for c in commands(json.loads(codex.read_text()))}, {core.command_line([core.python_command()])})
        self.start(repo)
        for command in commands(json.loads(claude.read_text())):
            if core.WINDOWS: self.assertFalse(command.startswith('"') or '||' in command, command)
            else: self.assertRegex(command, core.MISSING_WS_GUARD)
        self.assertEqual(len(commands(json.loads(claude.read_text()))), 4)  # replaced, not added beside the old ones
        # A changed line asks Codex users for their trust again, so it changes once: python in front exits 2 for a file that is gone.
        new = commands(json.loads(codex.read_text())); self.assertEqual(len(new), 4)
        if not core.WINDOWS: self.assertEqual({c.split()[0] for c in new}, {core.command_line([str(core.KIT / 'bin/ws')])})
        after = claude.read_bytes(), codex.read_bytes()
        self.start(repo)
        self.assertEqual((claude.read_bytes(), codex.read_bytes()), after)


class WindowsHookTextTests(unittest.TestCase):
    """What ws writes for Claude on Windows: a command that PowerShell and Git Bash both start."""
    PLAIN = (r'C:\Users\me\venv\Scripts\python.exe', r'C:\Users\ME~1\py\python.exe')
    OTHER = (r'C:\Program Files\Python312\python.exe', r'C:\100%\python.exe', r'~\py\python.exe', r'C:\Jürgen\python.exe',
             r'C:\py (x86)\python.exe')

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / 'mem'; self.root.mkdir()
        (self.root / 'workspace.json').write_text(json.dumps({'packs': ['guards']}), encoding='utf-8')

    def windows(self, python):
        for patch in (mock.patch.object(core, 'WINDOWS', True), mock.patch.object(core, 'python_command', return_value=python)):
            patch.start(); self.addCleanup(patch.stop)
        data = core.memory_hooks(self.root, 'claude')
        data['hooks'].update(core.pack_hooks(self.root, 'claude'))
        return data

    def recognized(self, data):
        for command in commands(data):
            self.assertIsNotNone(repo_setup._ws_hook_parts(command), command)
        for event in ('SessionStart', 'PreCompact', 'Stop', 'UserPromptSubmit'):  # upgrade replaces the memory hooks
            command = data['hooks'][event][0]['hooks'][0]['command']
            self.assertTrue(upgrade.managed_command(command), command)
        self.assertTrue(guards._is_guard_command(data['hooks']['PreToolUse'][0]['hooks'][0]['command']))
        self.assertEqual(repo_setup.stripped('.claude/settings.local.json', json.dumps(data)), {})  # undo takes them out
        repo = self.base / 'app'; (repo / '.claude').mkdir(parents=True, exist_ok=True)
        (repo / repo_setup.LINK).write_text(json.dumps({'files': {'.claude/settings.local.json': {}}}), encoding='utf-8')
        (repo / '.claude/settings.local.json').write_text(json.dumps(data), encoding='utf-8')
        self.assertFalse(repo_setup._outdated_here(repo))
        return repo

    def test_a_plain_program_path_is_written_bare_with_forward_slashes(self):
        for python in self.PLAIN:
            with self.subTest(python):
                data = self.windows(python)
                for command in commands(data):
                    self.assertTrue(command.startswith(python.replace('\\', '/') + ' "'), command)
                self.recognized(data)

    def test_any_other_program_path_uses_the_encoded_launcher(self):
        for python in self.OTHER:
            with self.subTest(python):
                data = self.windows(python)
                for command in commands(data):
                    self.assertTrue(command.startswith('powershell.exe -'), command)
                    self.assertEqual(core.encoded_hook_args(command.split())[0], python)
                self.recognized(data)

    def test_a_program_ws_runs_under_stays_recognized_with_forward_slashes(self):
        data = self.windows(r'C:\py\python3.13t.exe')
        for command in commands(data): self.assertIsNotNone(repo_setup._ws_hook_parts(command), command)

    def test_other_clients_keep_the_quoted_command(self):
        with mock.patch.object(core, 'WINDOWS', True), mock.patch.object(core, 'python_command', return_value=self.PLAIN[0]):
            for client in ('codex', 'cursor', 'gemini'):
                for command in commands(core.memory_hooks(self.root, client)):
                    self.assertTrue(command.startswith(f'"{self.PLAIN[0]}" "'), command)

    def test_the_old_quoted_claude_hook_is_old_and_a_users_own_hook_is_not_ours(self):
        data = self.windows(self.PLAIN[0])
        repo = self.recognized(data)
        old = core.command_line([self.PLAIN[0], str(core.KIT / 'bin/ws'), '--workspace-root', str(self.root)]) + ' brief --hook'
        data['hooks']['SessionStart'][0]['hooks'][0]['command'] = old
        (repo / '.claude/settings.local.json').write_text(json.dumps(data), encoding='utf-8')
        self.assertTrue(repo_setup._outdated_here(repo))
        for own in ('C:/py/python.exe "C:/mine/lint.py" --hook', 'powershell.exe -NoProfile -Command "echo hi"',
                    'powershell.exe -NoLogo -NoProfile -NonInteractive -EncodedCommand ZQBjAGgAbwA=', 'C:/py/python.exe C:/mine/bin/ws-lint --workspace-root C:/x brief'):
            self.assertIsNone(repo_setup._ws_hook_parts(own), own)
            self.assertFalse(upgrade.managed_command(own), own)


def git_bash():
    """bash.exe of Git for Windows, found next to git.exe (not the WSL launcher in System32), or None."""
    git = shutil.which('git')
    for folder in list(Path(git).resolve().parents)[:3] if git else []:
        if (folder / 'bin/bash.exe').is_file(): return str(folder / 'bin/bash.exe')


@unittest.skipUnless(os.name == 'nt', 'needs Windows PowerShell')
class WindowsShellHookTests(Base):
    """The SessionStart command exactly as generated, started by the two shells Claude Code uses on Windows."""

    def command(self, python=None):
        with mock.patch.object(core, 'python_command', return_value=python or core.python_command()):
            return core.memory_hooks(self.root, 'claude')['hooks']['SessionStart'][0]['hooks'][0]['command']

    def run_in(self, shell, command, root=None):
        start = [shell, '-NoProfile', '-NonInteractive', '-Command'] if Path(shell).stem.lower() in ('powershell', 'pwsh') else [shell, '-c']
        return subprocess.run([*start, command], input=json.dumps({'hook_event_name': 'SessionStart', 'cwd': str(root or self.root)}),
                              capture_output=True, encoding='utf-8', errors='replace', timeout=60)

    def check(self, shell, command, root=None):
        run = self.run_in(shell, command, root)
        self.assertEqual(run.returncode, 0, command + '\n' + run.stdout + run.stderr)
        self.assertIn('No in-progress task', run.stdout)

    def test_powershell_starts_it(self):
        self.check('powershell.exe', self.command())

    def test_powershell_7_starts_it(self):
        if not (pwsh := shutil.which('pwsh')): self.skipTest('PowerShell 7 not installed')
        self.check(pwsh, self.command())

    def test_git_bash_starts_it(self):
        if not (bash := git_bash()): self.skipTest('Git Bash not found')
        self.check(bash, self.command())

    def test_a_space_and_an_apostrophe_in_the_kit_and_workspace_folders(self):
        base = self.root.parent / "it's here"
        kit, root = base / 'kit', base / 'work'
        for name in ('bin', 'ws', 'template', 'packs', 'skills', 'rules'): shutil.copytree(core.KIT / name, kit / name, ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copy(core.KIT / 'kit.json', kit / 'kit.json')
        core.init(root, 'demo', [])
        with mock.patch.object(core, 'KIT', kit):
            command = core.memory_hooks(root, 'claude')['hooks']['SessionStart'][0]['hooks'][0]['command']
        for shell in ('powershell.exe', shutil.which('pwsh'), git_bash()):
            if shell:
                with self.subTest(shell): self.check(shell, command, root)

    def test_control_the_quoted_form_of_0_4_1_does_not_start_in_powershell(self):
        arguments = [core.python_command(), str(core.KIT / 'bin/ws'), '--workspace-root', str(self.root)]
        run = self.run_in('powershell.exe', core.command_line(arguments) + ' brief --hook')
        self.assertNotIn('No in-progress task', run.stdout)

    def test_a_program_path_with_a_space_starts(self):
        venv = self.root.parent / 'py with space'
        subprocess.run([sys.executable, '-m', 'venv', '--without-pip', str(venv)], check=True, capture_output=True, timeout=120)
        command = self.command(str(venv / 'Scripts' / 'python.exe'))
        self.assertTrue(command.startswith('powershell.exe '), command)
        self.check('powershell.exe', command)
        if bash := git_bash(): self.check(bash, command)
