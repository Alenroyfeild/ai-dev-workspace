import json
import sys

from test_ws import Base
from testutil import run_ws
from ws import core


class CheckFuseTests(Base):
    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'synthetic')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Run the focused check.')

    def test_passing_check_saves_review_and_preserves_output(self):
        result = run_ws('--workspace-root', self.root, 'check', '--task', 'T-1', '--', sys.executable,
                        '-c', 'print("check passed")', '--next', 'Ask for review.')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('check passed', result.stdout)
        saved = core.task_read(self.root, 'T-1', ['Next action'])
        self.assertEqual(saved['meta']['status'], 'review')
        self.assertEqual(saved['sections']['Next action'], 'Ask for review.')

    def test_failing_check_saves_wip_and_records_failure(self):
        result = run_ws('--workspace-root', self.root, 'check', '--task', 'T-1', '--', sys.executable,
                        '-c', 'print("check failed"); raise SystemExit(7)')
        self.assertEqual(result.returncode, 7)
        saved = core.task_read(self.root, 'T-1', ['Failures', 'Next action'])
        self.assertEqual(saved['meta']['status'], 'in_progress')
        self.assertIn('exit code 7', saved['sections']['Failures'])
        self.assertEqual(saved['sections']['Next action'], 'Run the focused check.')

    def test_no_command_behaves_like_plain_checkpoint(self):
        result = run_ws('--workspace-root', self.root, 'check', '--task', 'T-1', '--status', 'done')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['status'], 'done')
        self.assertEqual(core.task_read(self.root, 'T-1', ['Next action'])['meta']['status'], 'done')

    def test_large_output_is_bounded_and_child_exit_code_is_unchanged(self):
        result = run_ws('--workspace-root', self.root, 'check', '--task', 'T-1', '--', sys.executable,
                        '-c', 'import sys; sys.stdout.write("x" * 200000); raise SystemExit(23)')
        self.assertEqual(result.returncode, 23)
        self.assertLessEqual(len(result.stdout.encode()), 66 * 1024)
        self.assertIn('output truncated', result.stdout)
        self.assertEqual(core.task_read(self.root, 'T-1', ['Next action'])['meta']['status'], 'in_progress')
