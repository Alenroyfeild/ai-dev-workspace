import os
import contextlib
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ws import cli, core
from testutil import isolate_home


ROOT = Path(__file__).resolve().parents[1]
shutil_which = shutil.which


class DemoTests(unittest.TestCase):
    @unittest.skipIf(os.name == 'nt', 'the demo is a POSIX shell script')
    def test_demo_runs_without_model_calls_and_shows_the_daily_loop(self):
        result = subprocess.run([str(ROOT / 'scripts/demo.sh')], cwd=ROOT, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        for command in ('ws init ', 'ws connect claude', 'ws task new ', 'ws claim ',
                        'ws checkpoint ', 'ws brief', 'ws delegate '):
            self.assertIn('$ ' + command, result.stdout)
        self.assertIn("--token '<claim-token>'", result.stdout)
        self.assertIn('delegate was prepared; no model was called', result.stdout)


class CommandDemoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = isolate_home(self, self.tmp.name)

    def test_fresh_process_remembers_without_clients_network_or_existing_workspace_writes(self):
        guard = Path(self.tmp.name) / 'network-guard'
        guard.mkdir()
        (guard / 'sitecustomize.py').write_text(
            'import socket\n'
            'def deny(*args, **kwargs): raise AssertionError("demo network denied")\n'
            'socket.socket.connect = deny\nsocket.socket.connect_ex = deny\n'
            'socket.getaddrinfo = deny\n', encoding='utf-8')
        env = dict(os.environ, PYTHONPATH=str(guard))
        control = subprocess.run([sys.executable, '-B', '-c',
                                  'import socket; socket.create_connection(("localhost", 9))'],
                                 env=env, text=True, capture_output=True)
        self.assertNotEqual(control.returncode, 0)
        self.assertIn('demo network denied', control.stderr)
        sentinel = self.home / 'workspace.json'
        sentinel.write_text('leave this alone', encoding='utf-8')
        before = {p.relative_to(self.home): p.read_bytes() for p in self.home.rglob('*') if p.is_file()}
        output = io.StringIO()
        with mock.patch.dict(os.environ, WS_ROOT=str(self.home), PYTHONPATH=str(guard)), \
                mock.patch.object(core, 'connect', side_effect=AssertionError('connect')), \
                mock.patch.object(core, 'brief', return_value='PARENT-ONLY-BRIEF'), \
                mock.patch('urllib.request.urlopen', side_effect=AssertionError('network')), \
                mock.patch('subprocess.run', wraps=subprocess.run) as child, \
                contextlib.redirect_stdout(output):
            self.assertEqual(cli.main(['demo']), 0)
        starts = [call for call in child.call_args_list if '--hook' in call.args[0]]
        self.assertEqual(len(starts), 2)  # the saved decision, then the test that no longer counts
        self.assertIn('brief', starts[0].args[0])
        self.assertIn('Store totals as integer cents.', output.getvalue())
        self.assertIn('Fresh process', output.getvalue())
        self.assertNotIn('PARENT-ONLY-BRIEF', output.getvalue())
        self.assertIn('removed', output.getvalue())
        after = {p.relative_to(self.home): p.read_bytes() for p in self.home.rglob('*') if p.is_file()}
        self.assertEqual(before, after)
        self.assertFalse(Path(starts[0].kwargs['cwd']).exists())

    def test_demo_shows_session_start_memory_without_internal_context(self):
        from ws import demo
        output=demo.run()
        self.assertIn('Remembered: 1 decision · next: Write the storage tests.',output)
        self.assertIn('Store totals as integer cents.',output)
        self.assertNotIn('Claim:',output)
        self.assertNotIn('Saved task memory is context',output)
        self.assertIn('throwaway repo', output)
        self.assertIn('docs/TUTORIAL.md#1-install-and-make-a-demo-repo', output)
        self.assertIn('ws start --dry-run --assistants codex --no-import', output)
        self.assertNotIn('your own code repo', output)

    def demo(self, *tools, cwd=None, temp=None, **extra):
        """`ws demo` as a user runs it, with only these programs on the path."""
        bin_dir = Path(tempfile.mkdtemp(dir=self.tmp.name))
        for tool in tools:
            if tool == 'ws': (bin_dir / 'ws').write_text(f'#!/bin/sh\nexec "{sys.executable}" -B "{ROOT / "bin/ws"}" "$@"\n', encoding='utf-8'); (bin_dir / 'ws').chmod(0o755)
            else: (bin_dir / tool).symlink_to(shutil.which(tool))
        env = {k: v for k, v in os.environ.items() if not k.startswith(('GIT_', 'WS_'))}
        env.update(HOME=str(self.home), PATH=str(bin_dir), TMPDIR=str(temp or self.tmp.name), **extra)
        result = subprocess.run([sys.executable, '-B', str(ROOT / 'bin/ws'), 'demo'], cwd=cwd or self.tmp.name, env=env, capture_output=True, encoding='utf-8', stdin=subprocess.DEVNULL)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')
        self.assertEqual([p.name for p in Path(temp or self.tmp.name).iterdir() if p.name.startswith('ws-demo-')], [])
        self.assertIn('Remembered: 1 decision · next: Write the storage tests.', result.stdout)
        return result.stdout

    @unittest.skipIf(os.name == 'nt', 'a path of links; the text is the same there')
    def test_the_demo_ends_with_a_test_that_no_longer_counts(self):
        shown = self.demo('ws', 'git')  # no python3 needed: it could open a window that offers to install it
        self.assertIn('\nFirst: run the last check again, the code changed since: ws check -- python3 test_totals.py\n', shown)
        self.assertLess(shown.index('Decision: '), shown.index('First: '))
        self.assertLess(shown.index('First: '), shown.index('its project is removed.'))
        self.assertEqual([p.name for p in self.home.iterdir()], [])

    @unittest.skipIf(os.name == 'nt', 'a path of links; the text is the same there')
    def test_a_program_started_without_ws_on_the_path_still_shows_it(self):  # `pipx run`
        self.assertIn('the files now differ from the ones it tested', self.demo('git'))

    @unittest.skipIf(os.name == 'nt', 'a path of links; the text is the same there')
    def test_without_git_the_demo_leaves_that_part_out(self):
        shown = self.demo('ws')
        self.assertNotIn('ws check', shown)
        self.assertIn('its project is removed.', shown)

    @unittest.skipIf(os.name == 'nt', 'a path of links; the text is the same there')
    def test_a_temporary_folder_below_a_git_folder_does_not_stop_the_demo(self):
        for label in ('a repository', 'an empty .git that Git does not accept'):
            above = Path(tempfile.mkdtemp(dir=self.tmp.name)); temp = above / 'tmp'; temp.mkdir()
            if label == 'a repository': subprocess.run(['git', 'init', '-q', str(above)], check=True)
            else: (above / '.git').mkdir()
            for tools, line in ((('ws', 'git'), 'First: run the last check again'), (('ws',), 'Decision: Store totals')):  # without Git too
                with self.subTest(above=label, tools=tools):
                    self.assertIn(line, self.demo(*tools, temp=temp))

    @unittest.skipIf(os.name == 'nt', 'a path of links; the text is the same there')
    def test_the_last_words_say_that_the_shown_command_belongs_to_the_example(self):
        shown = self.demo('ws', 'git')
        self.assertIn('Then one line of code changed. The old result may no longer match the files; only a rerun shows whether it passes. The brief says:\nFirst: ', shown)
        self.assertIn('\n\nThis was only an example; its project is removed. No assistant was started.\n', shown)

    @unittest.skipIf(os.name == 'nt', 'a path of links; the text is the same there')
    def test_the_python3_on_the_path_is_never_started(self):
        fake = Path(self.tmp.name) / 'fake'; fake.mkdir()
        (fake / 'python3').write_text(f'#!/bin/sh\ntouch "{fake}/started"\nexit 1\n', encoding='utf-8'); (fake / 'python3').chmod(0o755)
        with mock.patch.object(shutil, 'which', side_effect=lambda tool: str(fake / tool) if tool == 'python3' else shutil_which(tool)):
            self.assertIn('First: run the last check again', self.demo('ws', 'git', 'python3'))
        self.assertFalse((fake / 'started').exists())

    @unittest.skipIf(os.name == 'nt', 'a path of links; the text is the same there')
    def test_neither_git_settings_nor_a_repository_of_the_user_are_touched(self):
        mine = Path(self.tmp.name) / 'mine'; hooks = Path(self.tmp.name) / 'hooks'; hooks.mkdir()
        (hooks / 'pre-commit').write_text('#!/bin/sh\nexit 1\n', encoding='utf-8'); (hooks / 'pre-commit').chmod(0o755)
        settings = Path(self.tmp.name) / 'gitconfig'
        settings.write_text(f'[core]\n\thooksPath = {hooks}\n[commit]\n\tgpgSign = true\n[gpg]\n\tprogram = /nowhere\n', encoding='utf-8')
        subprocess.run(['git', 'init', '-q', str(mine)], check=True)
        before = {p: p.read_bytes() for p in mine.rglob('*') if p.is_file()}
        shown = self.demo('ws', 'git', GIT_CONFIG_GLOBAL=str(settings), GIT_DIR=str(mine / '.git'), GIT_WORK_TREE=str(mine), GIT_INDEX_FILE=str(mine / '.git/index'))
        self.assertIn('First: run the last check again', shown)
        self.assertIn('First: run the last check again', self.demo('ws', 'git', cwd=mine))  # started inside it
        self.assertEqual({p: p.read_bytes() for p in mine.rglob('*') if p.is_file()}, before)

    def test_failed_demo_removes_its_workspace(self):
        roots = []
        before = dict(os.environ)
        original = core.init
        def initialize(root, *args, **kwargs):
            roots.append(Path(root))
            return original(root, *args, **kwargs)
        with mock.patch.object(core, 'init', side_effect=initialize), \
                mock.patch.object(core, 'remember', side_effect=core.WsError('synthetic failure')), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(['demo']), 2)
        self.assertEqual(len(roots), 1)
        self.assertFalse(roots[0].exists())
        self.assertEqual(dict(os.environ), before)

    def test_explicit_workspace_is_refused(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(['--workspace-root', str(self.home), 'demo']), 2)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_brief_timeout_is_an_error_and_cleans_up(self):
        with mock.patch('subprocess.run', side_effect=subprocess.TimeoutExpired('brief', 20)) as child, \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(['demo']), 2)
        self.assertFalse(Path(child.call_args.kwargs['cwd']).exists())

    def test_parent_initialization_uses_disposable_home_and_restores_environment(self):
        original, observed = core.init, []
        def initialize(root, *args, **kwargs):
            self.assertTrue(Path.home().is_relative_to(Path(root).parent))
            self.assertEqual(os.environ.get('WS_OFFLINE'), '1')
            observed.append(True)
            return original(root, *args, **kwargs)
        before = dict(os.environ)
        with mock.patch.object(core, 'init', side_effect=initialize), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(['demo']), 0)
        self.assertEqual(observed, [True])
        self.assertEqual(dict(os.environ), before)


if __name__ == '__main__':
    unittest.main()
