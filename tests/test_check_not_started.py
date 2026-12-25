import contextlib
import io
import sys
from unittest import mock

from test_ws import Base
from testutil import run_ws
from ws import check, cli, core


class CheckNotStartedTests(Base):
    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'synthetic')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Run the focused check.')

    def invoke(self, *command):
        return run_ws('--workspace-root', self.root, 'check', '--task', 'T-1', '--', *command)

    def test_quoted_command_is_not_split_and_saves_nothing(self):
        path = core.task_path(self.root, 'T-1')
        before = path.read_bytes()
        result = self.invoke('python3 should_not_run.py')
        self.assertEqual(result.returncode, 127)
        self.assertIn('nothing ran', result.stderr.lower())
        self.assertIn('nothing ran or was saved', result.stderr.lower())
        self.assertIn('pass the words unquoted after --', result.stderr.lower())
        self.assertEqual(path.read_bytes(), before)

    def test_missing_program_saves_nothing_without_quote_hint(self):
        path = core.task_path(self.root, 'T-1')
        before = path.read_bytes()
        result = self.invoke('no-such-program-check-quoted-fixture')
        self.assertEqual(result.returncode, 127)
        self.assertIn('nothing ran', result.stderr.lower())
        self.assertIn('nothing ran or was saved', result.stderr.lower())
        self.assertNotIn('unquoted after --', result.stderr.lower())
        self.assertEqual(path.read_bytes(), before)

    def test_ctrl_c_says_in_one_line_that_nothing_was_saved(self):
        path = core.task_path(self.root, 'T-1'); before = path.read_bytes()
        for more in ((), ('--tail', '5')):
            with self.subTest(more), mock.patch.object(check, '_stream_tail' if more else '_stream', side_effect=KeyboardInterrupt):
                err = io.StringIO()
                with contextlib.redirect_stderr(err): code = cli.main(['--workspace-root', str(self.root), 'check', '--task', 'T-1', *more, '--', sys.executable, '--version'])
                self.assertEqual(code, 130); self.assertEqual(err.getvalue().strip(), 'ws check: stopped with Ctrl-C; no result was saved.'); self.assertEqual(path.read_bytes(), before)
        with mock.patch.object(cli, '_main', side_effect=KeyboardInterrupt), contextlib.redirect_stderr(io.StringIO()) as err: self.assertEqual(cli.main(['brief']), 130)
        self.assertEqual(err.getvalue().strip(), 'ws: stopped with Ctrl-C.')

    def test_started_child_exit_127_keeps_failure_checkpoint(self):
        path = core.task_path(self.root, 'T-1')
        before = path.read_bytes()
        result = self.invoke(sys.executable, '-c', 'raise SystemExit(127)')
        self.assertEqual(result.returncode, 127)
        self.assertNotEqual(path.read_bytes(), before)
        saved = core.task_read(self.root, 'T-1', ['Failures'])
        self.assertEqual(saved['meta']['status'], 'in_progress')
        self.assertIn('exit code 127', saved['sections']['Failures'])
        self.assertNotIn('nothing ran or was saved', result.stderr.lower())
