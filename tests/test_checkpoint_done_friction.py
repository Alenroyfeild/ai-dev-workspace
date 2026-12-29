import json
from mcp import server
from test_ws import Base
from testutil import run_ws
from ws import core, checkpoint_warning


class DoneFrictionTests(Base):
    def setUp(self):
        super().setUp()
        core.task_new(self.root, 'BENCH-1', 'Finish interrupted rollout')
        core.claim(self.root, 'BENCH-1', 'fixture')

    def test_exact_completion_commands_are_quiet(self):
        for status in ('complete', 'done'):
            with self.subTest(status=status):
                result = run_ws('--workspace-root', self.root, 'checkpoint', 'BENCH-1', '--status', status,
                                '--next', 'No further action; ...')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)['status'], 'done')
                self.assertNotIn('still has a next action', result.stderr)
                self.assertEqual(core.task_read(self.root, 'BENCH-1', ['Next action'])['meta']['status'], 'done')

    def test_cli_done_without_next_and_non_done_validation(self):
        result = run_ws('--workspace-root', self.root, 'checkpoint', 'BENCH-1', '--status', 'completed')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(core.task_read(self.root, 'BENCH-1', ['Next action'])['sections']['Next action'], '')
        before = core.task_path(self.root, 'BENCH-1').read_bytes()
        for status in ('wip', 'started', 'unknown-state'):
            result = run_ws('--workspace-root', self.root, 'checkpoint', 'BENCH-1', '--status', status)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(core.task_path(self.root, 'BENCH-1').read_bytes(), before)
            self.assertIn('Choose a status' if status == 'unknown-state' else 'Save the next action', result.stderr)

    def test_mcp_aliases_save_canonical_status_and_optional_done_next(self):
        for alias, expected in {**core.STATUS_ALIASES, 'wip':'in_progress', 'started':'in_progress'}.items():
            with self.subTest(alias=alias):
                args = {'id':'BENCH-1','status':alias}
                if expected != 'done': args['next'] = 'Inspect remaining fixture'
                result = server.handle(self.root, {'jsonrpc':'2.0','id':1,'method':'tools/call',
                    'params':{'name':'checkpoint','arguments':args}})['result']
                self.assertFalse(result['isError'], result)
                data = json.loads(result['content'][0]['text'])
                self.assertEqual(data['status'], expected)
                self.assertNotIn('warning', data)
                self.assertEqual(core.task_read(self.root, 'BENCH-1', ['Next action'])['meta']['status'], expected)

    def test_mcp_missing_non_done_next_and_unknown_status_fail_without_write(self):
        before = core.task_path(self.root, 'BENCH-1').read_bytes()
        for status in ('in_progress', 'started', 'unknown-state'):
            with self.subTest(status=status):
                result = server.handle(self.root, {'jsonrpc':'2.0','id':1,'method':'tools/call',
                    'params':{'name':'checkpoint','arguments':{'id':'BENCH-1','status':status}}})['result']
                self.assertTrue(result['isError'])
                self.assertIn('Choose a status' if status == 'unknown-state' else 'Save the next action', result['content'][0]['text'])
                self.assertEqual(core.task_path(self.root, 'BENCH-1').read_bytes(), before)

    def test_warning_distinguishes_completion_from_work(self):
        for text in ('', 'No further action; all checks passed.', 'NONE', 'Nothing', 'n/a', 'Done.', 'complete'):
            with self.subTest(text=text):
                self.assertEqual(checkpoint_warning.done_next_warning({'task':'BENCH-1','status':'done'}, text), '')
        for text in ('Verify remaining change', 'Complete the deployment', 'Nothing works; fix the failing test'):
            with self.subTest(text=text):
                self.assertIn('still has a next action', checkpoint_warning.done_next_warning({'task':'BENCH-1','status':'done'}, text))
