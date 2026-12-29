import json
import unittest
from unittest import mock
from test_ws import Base
from testutil import run_ws
from ws import cli, core


class FirstSaveCopyTests(Base):
    def test_first_save_terminal_labels_and_script_shape(self):
        core.claim(self.root, 'T-1', 'synthetic')
        def call(*args, terminal=False):
            with mock.patch.object(cli, 'human', return_value=terminal):
                return run_ws('--workspace-root', self.root, *args)
        first = call('remember', 'Use cents', terminal=True)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stdout.splitlines(), [
            'Saved to task: T-1', 'Decision: Use cents', 'See saved notes: ws brief'])
        step = call('checkpoint', '--status', 'in_progress', '--next', 'Add refund test', terminal=True)
        self.assertEqual(step.returncode, 0, step.stderr)
        self.assertEqual(step.stdout.splitlines(), [
            'Saved to task: T-1', 'Status: in_progress', 'Next: Add refund test', 'See saved notes: ws brief'])
        again = call('remember', 'Use cents', terminal=True)
        self.assertIn('Already saved in T-1', again.stdout)
        saved = call('remember', 'Use a mock refund source')
        self.assertEqual(saved.stdout, json.dumps({'task': 'T-1', 'remembered': 'Use a mock refund source'}, indent=2, ensure_ascii=False)+'\n')
        pipe = call('checkpoint', '--status', 'in_progress', '--next', 'Add refund test')
        reply = json.loads(pipe.stdout)
        self.assertEqual(set(reply), {'task', 'status', 'sha'})
        self.assertEqual(pipe.stdout, json.dumps(reply, indent=2, ensure_ascii=False)+'\n')
        self.assertEqual(core.task_read(self.root, 'T-1', ['Next action'])['sections']['Next action'], 'Add refund test')


if __name__ == '__main__':
    unittest.main()
