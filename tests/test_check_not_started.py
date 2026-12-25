import sys

from test_ws import Base
from testutil import run_ws
from ws import core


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
