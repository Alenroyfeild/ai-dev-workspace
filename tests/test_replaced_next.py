"""A save that replaces the next step names the old one in its reply, so that nothing in it is lost without a word."""
import json

from mcp import server
from test_ws import Base
from testutil import run_ws
from ws import core

PACKED = 'Decision: keep SQLite. Ruled out: Redis, it needs a server. Next: add tests/test_store.py'


class ReplacedNextTests(Base):
    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'synthetic')

    def save(self, *args, said=''):
        result = run_ws('--workspace-root', self.root, 'checkpoint', 'T-1', *args)
        self.assertEqual((result.returncode, result.stderr), (0, said))
        return json.loads(result.stdout)

    def step(self, text, *more): return self.save('--status', 'in_progress', '--next', text, *more)

    def test_the_first_save_replaces_only_our_own_placeholder(self):
        self.assertNotIn('replaced_next', self.step('Write the form.'))

    def test_the_replaced_step_is_named(self):
        self.step('Write the form.')
        reply = self.step('Write the test.')
        self.assertEqual(reply['replaced_next'], 'Write the form.')
        self.assertNotIn('replaced_hint', reply)  # one sentence: ordinary progress

    def test_facts_packed_into_the_step_come_with_the_way_to_keep_them(self):
        self.step(PACKED)
        reply = self.step('Add tests/test_cache.py')
        self.assertEqual(reply['replaced_next'], PACKED)
        for text in ('no longer in the record', 'ws remember "', '--note "Do not redo='): self.assertIn(text, reply['replaced_hint'])

    def test_nothing_is_named_when_nothing_is_lost(self):
        self.step(PACKED)
        self.assertNotIn('replaced_next', self.step(PACKED))
        self.assertNotIn('replaced_next', self.step(PACKED.replace(' Next:', '\nNext:') + ' and run it'))
        self.assertNotIn('replaced_next', self.step('Go on.', '--note', 'Handoff=' + PACKED + ' and run it'))

    def test_done_names_the_step_it_clears(self):
        self.step('Write the form.')
        self.assertEqual(self.save('--status', 'done')['replaced_next'], 'Write the form.')

    def test_the_later_of_two_saves_names_the_earlier_one(self):
        self.step('Start.')
        first = core.checkpoint(self.root, 'T-1', 'in_progress', 'From window one.')
        second = core.checkpoint(self.root, 'T-1', 'in_progress', 'From window two.')
        self.assertEqual((first['replaced_next'], second['replaced_next']), ('Start.', 'From window one.'))

    def test_private_and_captured_text_and_secrets_are_not_repeated(self):
        path = core.task_path(self.root, 'T-1')
        self.step('Start.')
        body = ('Call <private>the client</private> with token=abcdefghijklmnop1234.\n<!-- ws:captured:x -->\nguessed\n<!-- /ws:captured -->')
        path.write_bytes(core.set_section(path.read_text(encoding='utf-8'), 'Next action', body).encode())
        named = self.step('Go on.')['replaced_next']
        self.assertTrue(named.startswith('Call '), named)
        for text in ('the client', 'abcdefghijklmnop1234', 'guessed', 'ws:captured'): self.assertNotIn(text, named)

    def test_a_private_part_that_begins_above_the_step_is_not_repeated(self):
        before = '---\ncheckpoint_count: 2\n---\n<private>\n## Next action\nCall the client about the price\n</private>\n## Blockers\nNone.\n'
        self.assertEqual(core._replaced_next(before, '## Next action\nSend the draft\n'), {})

    def test_a_long_step_is_cut(self):
        said = "Saved in full. Some details don't fit in the current brief. Run `ws task show T-1` to review them.\n"
        self.save('--status', 'in_progress', '--next', 'word ' * 400, said=said)
        named = self.step('Go on.')['replaced_next']
        self.assertEqual((len(named), named[-1]), (600, '…'))

    def test_mcp_and_check_name_it_too(self):
        self.step('Write the form.')
        reply = server.handle(self.root, {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
            'params': {'name': 'checkpoint', 'arguments': {'id': 'T-1', 'status': 'in_progress', 'next': 'Write the test.'}}})
        self.assertIn('Write the form.', reply['result']['content'][0]['text'])
        result = run_ws('--workspace-root', self.root, 'check', '--task', 'T-1', '--next', 'Ship it.', '--', 'git', '--version')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('ws check: replaced the next step: Write the test.', result.stderr)
        again = run_ws('--workspace-root', self.root, 'check', '--task', 'T-1', '--', 'git', '--version')  # keeps the saved step
        self.assertNotIn('replaced the next step', again.stderr)
