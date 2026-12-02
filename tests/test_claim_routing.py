"""A no-ID save says which task took it and how to target another one."""
import json
import unittest

import test_start
from testutil import run_ws


class ClaimRoutingTests(unittest.TestCase):
    setUp = test_start.StartTests.setUp
    start = test_start.StartTests.start

    def test_no_id_saves_name_task_used_and_explicit_form_after_claiming_another(self):
        self.assertEqual(self.start('--yes')[0], 0)
        first = json.loads(run_ws('checkpoint', '--status', 'in_progress', '--next', 'Keep original work').stdout)['task']
        self.assertEqual(run_ws('task', 'new', 'RETRY-1', 'Add retry coverage').returncode, 0)
        self.assertEqual(run_ws('claim', 'RETRY-1').returncode, 0)
        remembered = run_ws('remember', 'use backoff')
        self.assertEqual(remembered.returncode, 0, remembered.stderr)
        self.assertEqual(json.loads(remembered.stdout)['task'], first)
        self.assertIn(f'Saved to {first}', remembered.stderr)
        self.assertIn('ws remember "<decision>" --task RETRY-1', remembered.stderr)
        saved = run_ws('checkpoint', '--status', 'in_progress', '--next', 'Next')
        self.assertEqual(json.loads(saved.stdout)['task'], first)
        self.assertIn(f'Saved to {first}', saved.stderr)
        self.assertIn('ws checkpoint RETRY-1 --status in_progress --next', saved.stderr)
        explicit = run_ws('checkpoint', 'RETRY-1', '--status', 'in_progress', '--next', 'Go')
        self.assertNotIn('Saved to', explicit.stderr)
        self.assertEqual(json.loads(explicit.stdout)['task'], 'RETRY-1')

    def test_single_task_prints_no_extra_note(self):
        self.assertEqual(self.start('--yes')[0], 0)
        saved = run_ws('checkpoint', '--status', 'in_progress', '--next', 'Next')
        self.assertNotIn('Saved to', saved.stderr)
