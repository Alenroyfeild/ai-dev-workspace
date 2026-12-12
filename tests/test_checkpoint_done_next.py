"""Warn after saving a done task that still names a next action."""
import json

from mcp import server
from test_ws import Base
from testutil import run_ws
from ws import core


class CheckpointDoneNextTests(Base):
    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'synthetic')

    def test_cli_warns_after_saving_done_with_next(self):
        action = 'Verify the remaining synthetic change.'
        result = run_ws('--workspace-root', self.root, 'checkpoint', 'T-1', '--status', 'done', '--next', action)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['status'], 'done')
        saved = core.task_read(self.root, 'T-1', ['Next action'])
        self.assertEqual(saved['meta']['status'], 'done')
        self.assertEqual(saved['sections']['Next action'], action)
        self.assertEqual(len(result.stderr.strip().splitlines()), 1)
        self.assertIn('next action', result.stderr.lower())
        self.assertIn('ws checkpoint T-1 --status in_progress --next', result.stderr)

    def test_mcp_warns_in_result_after_saving(self):
        action = 'Verify the remaining synthetic change.'
        reply = server.handle(self.root, {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
            'params': {'name': 'checkpoint', 'arguments': {'id': 'T-1', 'status': 'done', 'next': action}}})
        result = reply['result']
        self.assertFalse(result['isError'])
        self.assertIn('next action', result['content'][0]['text'].lower())
        self.assertIn('ws checkpoint T-1 --status in_progress --next', result['content'][0]['text'])
        saved = core.task_read(self.root, 'T-1', ['Next action'])
        self.assertEqual(saved['meta']['status'], 'done')
        self.assertEqual(saved['sections']['Next action'], action)

    def test_other_status_has_no_warning(self):
        result = run_ws('--workspace-root', self.root, 'checkpoint', 'T-1', '--status', 'in_progress', '--next', 'Continue.')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('next action', result.stderr.lower())

    def test_cli_resolves_implicit_task_in_warning(self):
        result = run_ws('--workspace-root', self.root, 'checkpoint', '--status', 'done', '--next', 'Continue later.')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('ws checkpoint T-1 --status in_progress --next', result.stderr)
        self.assertNotIn('next action', result.stdout.lower())

    def test_mcp_other_status_has_no_warning(self):
        reply = server.handle(self.root, {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
            'params': {'name': 'checkpoint', 'arguments': {'id': 'T-1', 'status': 'in_progress', 'next': 'Continue.'}}})
        result = reply['result']
        self.assertFalse(result['isError'])
        self.assertNotIn('warning', json.loads(result['content'][0]['text']))

    def test_mcp_non_done_empty_next_still_fails_without_warning(self):
        reply = server.handle(self.root, {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
            'params': {'name': 'checkpoint', 'arguments': {'id': 'T-1', 'status': 'in_progress', 'next': ''}}})
        result = reply['result']
        self.assertTrue(result['isError'])
        self.assertNotIn('ws checkpoint T-1 --status in_progress', result['content'][0]['text'])
        self.assertNotEqual(core.task_read(self.root, 'T-1', ['Next action'])['meta']['status'], 'done')

    def test_non_done_omitted_next_keeps_existing_validation(self):
        result = run_ws('--workspace-root', self.root, 'checkpoint', 'T-1', '--status', 'in_progress')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('--next', result.stderr)
        self.assertNotEqual(core.task_read(self.root, 'T-1', ['Next action'])['meta']['status'], 'done')
