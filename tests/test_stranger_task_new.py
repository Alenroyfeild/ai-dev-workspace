"""A new task's printed next steps must not save into an older branch task."""
import json
import os
import shlex
import unittest
from unittest import mock

import test_start
from testutil import run_ws
from ws import core


class StrangerTaskNewTests(unittest.TestCase):
    setUp = test_start.StartTests.setUp
    start = test_start.StartTests.start

    def test_created_task_prints_claim_and_explicit_checkpoint_that_save_to_it(self):
        self.assertEqual(self.start('--yes')[0], 0)
        old = json.loads(run_ws('checkpoint', '--status', 'in_progress', '--next', 'Keep original work').stdout)['task']
        created = run_ws('task', 'new', 'RETRY-1', 'Add retry coverage')
        self.assertEqual(created.returncode, 0, created.stderr)
        result = json.loads(created.stdout)
        self.assertIn('not claimed', result.get('note', ''))
        commands = result.get('next', [])
        self.assertEqual(len(commands), 2, result)
        for line in commands:
            args = shlex.split(line)
            self.assertEqual(args.pop(0), 'ws')
            args = ['Write retry coverage' if arg == '<exact next step>' else arg for arg in args]
            with mock.patch.dict(os.environ, USER="fixture", USERNAME="fixture"):
                saved = run_ws(*args)
            self.assertEqual(saved.returncode, 0, saved.stderr)
            self.assertEqual(json.loads(saved.stdout)['task'], 'RETRY-1')
        workspace = self.home / '.ai-dev-workspace' / self.repo.name
        self.assertEqual(core.task_read(workspace, 'RETRY-1', ['Next action'])['sections']['Next action'], 'Write retry coverage')
        self.assertEqual(core.task_read(workspace, old, ['Next action'])['sections']['Next action'], 'Keep original work')

    def test_task_new_help_explains_creation_and_shows_explicit_id_save(self):
        result = run_ws('task', 'new', '--help')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('does not claim', result.stdout)
        self.assertIn('ws claim RETRY-1', result.stdout)
        self.assertIn('ws checkpoint RETRY-1 --status in_progress --next', result.stdout)
