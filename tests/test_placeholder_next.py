"""The hint text `<exact next step>` is not a next action: checkpoint and check refuse it and save nothing."""
import sys

from test_mcp_inputs import Base
from testutil import run_ws
from ws import core


class PlaceholderNextTests(Base):
    def setUp(self):
        super().setUp()
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Run the focused check.', worker='w1', token=self.token)
        self.before = self.task_text()

    def test_cli_checkpoint_refuses_and_saves_nothing(self):
        for text in ('<exact next step>', '  <EXACT Next Action>\n'):
            for status in ('in_progress', 'done'):
                run = run_ws('--workspace-root', self.root, 'checkpoint', 'T-1', '--status', status, '--next', text,
                             '--worker', 'w1', '--token', self.token)
                self.assertNotEqual(run.returncode, 0, run.stdout)
                self.assertIn('placeholder', run.stderr)
                self.assertEqual(self.task_text(), self.before)

    def test_mcp_checkpoint_refuses_and_saves_nothing(self):
        self.fails('checkpoint', dict(id='T-1', status='in_progress', next=' <Exact Next Step> ', worker='w1', token=self.token), 'placeholder')
        self.assertEqual(self.task_text(), self.before)

    def test_check_refuses_before_running_the_command(self):
        marker = self.root / 'ran.txt'
        code = 'open(%r, "w").write("x")' % str(marker)
        run = run_ws('--workspace-root', self.root, 'check', '--task', 'T-1', '--next', '<exact next action>',
                     '--worker', 'w1', '--token', self.token, '--', sys.executable, '-c', code)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn('placeholder', run.stderr)
        self.assertFalse(marker.exists())
        self.assertEqual(self.task_text(), self.before)

    def test_saved_placeholder_is_refused_by_check_too(self):
        path = core.task_path(self.root, 'T-1')
        path.write_text(core.set_section(path.read_text(), 'Next action', '<exact next step>'))
        before = self.task_text()
        marker = self.root / 'ran.txt'
        run = run_ws('--workspace-root', self.root, 'check', '--task', 'T-1', '--', sys.executable, '-c',
                     'open(%r, "w").write("x")' % str(marker))
        self.assertNotEqual(run.returncode, 0)
        self.assertFalse(marker.exists())
        self.assertEqual(self.task_text(), before)

    def test_text_that_only_contains_the_phrase_is_allowed(self):
        for text in ('Replace <exact next step> in the docs', 'Write the <exact next step> text'):
            self.checkpoint(next=text)
            self.assertIn(text, self.task_text())
