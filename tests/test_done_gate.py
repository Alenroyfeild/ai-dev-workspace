import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mcp import server
from ws import core
from test_ws import Base
from testutil import run_ws


class DoneGateTests(Base):
    """Done with unmet acceptance criteria warns, never refuses."""

    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'w1')

    def add(self, *texts):
        for t in texts: core.task_criteria(self.root, 'T-1', 'add', t)

    def done(self):
        return core.checkpoint(self.root, 'T-1', 'done')

    def test_two_of_three_unmet_gives_exact_warning_and_still_closes(self):
        self.add('alpha works', 'beta works', 'gamma works')
        core.task_criteria(self.root, 'T-1', 'pass', '2', 'ran it')
        res = self.done()
        self.assertEqual(res['warning'], 'Done with unmet acceptance criteria (1/3 met): 1. alpha works; 3. gamma works. '
                         'Record them with ws task criteria T-1 pass|fail N --evidence "<proof>".')
        self.assertEqual(res['status'], 'done')
        self.assertEqual(core.parse_meta(core.task_path(self.root, 'T-1').read_text())['status'], 'done')

    def test_more_than_three_unmet_says_and_n_more(self):
        self.add('item aaa', 'item bbb', 'item ccc', 'item ddd', 'item eee')
        self.assertIn('(0/5 met): 1. item aaa; 2. item bbb; 3. item ccc; and 2 more. Record', self.done()['warning'])

    def test_all_met_no_criteria_and_other_status_give_no_warning(self):
        self.assertNotIn('warning', self.done())
        self.add('only one')
        self.assertNotIn('warning', core.checkpoint(self.root, 'T-1', 'in_progress', 'keep going'))
        core.task_criteria(self.root, 'T-1', 'pass', '1', 'proof')
        self.assertNotIn('warning', self.done())

    def test_cli_shows_the_warning(self):
        self.add('alpha works')
        proc = run_ws('checkpoint', 'T-1', '--status', 'done', cwd=self.root)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn('Done with unmet acceptance criteria (0/1 met): 1. alpha works', json.loads(proc.stdout)['warning'])

    def test_mcp_result_contains_it_alongside_the_next_action_warning(self):
        self.add('alpha works')
        reply = server.handle(self.root, {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {
            'name': 'checkpoint', 'arguments': {'id': 'T-1', 'status': 'done', 'next': 'Ship the release'}}})
        warning = json.loads(reply['result']['content'][0]['text'])['warning']
        self.assertIn('Done with unmet acceptance criteria (0/1 met)', warning)
        self.assertIn('still has a next action', warning)


if __name__ == '__main__':
    unittest.main()
