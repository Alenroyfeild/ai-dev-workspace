import contextlib
import io
import json
import unittest

import test_sharing
from test_ws import Base
from mcp import server
from ws import cli, core


class RememberDuplicateTests(Base):
    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'synthetic')

    def record(self, task='T-1'):
        return core.task_path(self.root, task).read_bytes()

    def decisions(self, task='T-1'):
        return [l for l in core.section(core.task_path(self.root, task).read_text(encoding='utf-8'), 'Handoff').splitlines() if l.startswith('Decision:')]

    def handoff(self, body, name='Handoff'):
        path = core.task_path(self.root, 'T-1')
        core.atomic_write(path, core.set_meta(core.set_section(path.read_text(encoding='utf-8'), name, body), {'updated': '2020-01-01'}))

    def cli_out(self, *args):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            self.assertEqual(cli.main(['--workspace-root', str(self.root), *args]), 0)
        return stream.getvalue()

    def assert_unchanged(self, text, task='T-1', **kwargs):
        before = self.record(task)
        result = core.remember(self.root, text, task, **kwargs)
        self.assertTrue(result.get('already_saved'), result)
        self.assertNotIn('replaced', result)
        self.assertEqual(self.record(task), before)
        return result

    def assert_saved(self, text, **kwargs):
        before = self.record()
        result = core.remember(self.root, text, 'T-1', **kwargs)
        self.assertNotIn('already_saved', result)
        self.assertNotEqual(self.record(), before)
        return result

    def test_equal_stored_text_is_saved_once(self):
        first = core.remember(self.root, 'use Postgres token=syntheticsecretvalue', 'T-1')
        self.assertNotIn('already_saved', first)
        self.handoff(core.section(core.task_path(self.root, 'T-1').read_text(encoding='utf-8'), 'Handoff'))  # an old `updated:` would show a rewrite
        for text in ('use Postgres token=syntheticsecretvalue', 'Decision:  use   Postgres\ntoken=othersyntheticvalue', 'use Postgres token=syntheticsecretvalue <private>x</private>'):
            with self.subTest(text=text):
                self.assertEqual(self.assert_unchanged(text)['remembered'], first['remembered'])
        self.assertEqual(len(self.decisions()), 1)

    def test_time_stamps_are_written_only_when_something_changes(self):
        for text in ('use Postgres', 'use SQLite'): core.remember(self.root, text, 'T-1')
        path = core.task_path(self.root, 'T-1')
        old = {'updated': '2020-01-01', 'remembered_at': '2020-01-01T00:00:00+00:00'}
        core.atomic_write(path, core.set_meta(path.read_text(encoding='utf-8'), old))
        self.assert_unchanged('use SQLite')
        for text in ('use Postgres', 'use MySQL'):  # an older one moves, then a new one is added
            with self.subTest(text=text):
                core.atomic_write(path, core.set_meta(path.read_text(encoding='utf-8'), old))
                self.assert_saved(text)
                meta = core.parse_meta(path.read_text(encoding='utf-8'))
                for key, value in old.items(): self.assertNotEqual(meta[key], value, key)

    def test_the_newest_decision_is_not_moved_past_later_notes(self):
        self.handoff('Decision: use MySQL\nDecision: use Postgres\nAsk the team about replicas.')
        self.assert_unchanged('use Postgres')

    def test_going_back_works_for_decisions_written_after_a_captured_block(self):
        block = '<!-- ws:captured:x -->\nunverified\n<!-- /ws:captured -->'
        for name, body in (('both after', block + '\nDecision: use Postgres\nDecision: use MySQL'),
                           ('one before', 'Decision: use Postgres\n' + block + '\nDecision: use MySQL')):
            with self.subTest(name):
                self.handoff(body)
                self.assert_saved('use Postgres')
                self.assertEqual(self.decisions(), ['Decision: use MySQL', 'Decision: use Postgres'])
                self.assertIn(block, self.record().decode())
                self.assert_unchanged('use Postgres')

    def test_case_and_punctuation_differ(self):
        core.remember(self.root, 'use Postgres', 'T-1')
        for text in ('Use Postgres', 'use Postgres.', 'use Postgre'):
            with self.subTest(text=text): self.assert_saved(text)

    def test_only_explicit_handoff_lines_count(self):
        for name, section, body in (('captured', 'Handoff', '<!-- ws:captured:x -->\nDecision: keep captured\n<!-- /ws:captured -->'),
                                    ('private', 'Handoff', '<private>\nDecision: keep private\n</private>'),
                                    ('other', 'Failures', 'Decision: keep other')):
            with self.subTest(name=name):
                self.handoff(body, section)
                self.assert_saved('keep ' + name)
                self.assert_unchanged('keep ' + name)

    def test_explicit_line_after_a_captured_block_counts(self):
        self.handoff('<!-- ws:captured:x -->\nunverified\n<!-- /ws:captured -->\nDecision: keep tail')
        self.assert_unchanged('keep tail')

    def test_reason_is_not_part_of_the_decision_but_a_continuation_is(self):
        self.handoff('Decision: use Postgres\nReason: joins\n  across tables\nDecision: deploy Friday\n\n  only after QA')
        self.assert_unchanged('deploy Friday only after QA')
        core.remember(self.root, 'use Postgres', 'T-1')  # moves with its reason, and is not doubled
        body = core.section(core.task_path(self.root, 'T-1').read_text(encoding='utf-8'), 'Handoff')
        self.assertEqual(body.strip(), 'Decision: deploy Friday\n\n  only after QA\nDecision: use Postgres\nReason: joins\n  across tables')
        self.assert_saved('deploy Friday')

    def test_three_old_equal_lines_stay(self):
        self.handoff('\n'.join(['Decision: use Postgres'] * 3))
        self.assert_unchanged('use Postgres')
        self.assertEqual(len(self.decisions()), 3)

    def test_replacing_with_another_existing_decision_leaves_one(self):
        for text in ('use SQLite', 'use Postgres'): core.remember(self.root, text, 'T-1')
        result = self.assert_saved('use Postgres', replaces='SQLite')
        self.assertEqual(result['replaced'], 'use SQLite')
        self.assertEqual(self.decisions(), ['Decision: use Postgres'])
        self.assertIn('| was: use SQLite', self.record().decode())

    def test_replacing_the_newest_decision_with_itself_changes_nothing(self):
        for text in ('use Postgres', 'use SQLite'): core.remember(self.root, text, 'T-1')
        for key in ('2', 'sqlite'):
            with self.subTest(key=key): self.assert_unchanged('use SQLite', replaces=key)
        self.assertEqual(self.decisions(), ['Decision: use Postgres', 'Decision: use SQLite'])
        core.remember(self.root, 'use Postgres', 'T-1', replaces='1')  # an older one becomes the newest and is not marked replaced
        self.assertEqual(self.decisions(), ['Decision: use SQLite', 'Decision: use Postgres']); self.assertNotIn('Replaced', self.record().decode())

    def test_replacing_a_continued_decision_with_its_first_line_replaces_it(self):
        self.handoff('Decision: deploy Friday\n  only after QA')
        self.assertEqual(self.assert_saved('deploy Friday', replaces='1')['replaced'], 'deploy Friday')
        self.assertEqual(self.decisions(), ['Decision: deploy Friday'])

    def test_replaces_that_matches_nothing_still_errors(self):
        core.remember(self.root, 'use Postgres', 'T-1')
        with self.assertRaises(core.WsError): core.remember(self.root, 'use Postgres', 'T-1', replaces='nothing like it')

    def test_going_back_to_an_older_decision_makes_it_the_newest_again(self):
        self.handoff('Decision: use Postgres\n  with one replica\nReason: known by the team\nDecision: use MySQL')
        result = core.remember(self.root, 'use Postgres with one replica', 'T-1')
        self.assertNotIn('already_saved', result)
        body = core.section(core.task_path(self.root, 'T-1').read_text(encoding='utf-8'), 'Handoff')
        self.assertEqual(body.strip(), 'Decision: use MySQL\nDecision: use Postgres\n  with one replica\nReason: known by the team')
        self.assert_unchanged('use Postgres with one replica')

    def test_saving_the_same_list_again_keeps_one_line_each_in_order(self):
        for text in ('one', 'two', 'three') * 2: core.remember(self.root, text, 'T-1')
        self.assertEqual(self.decisions(), ['Decision: one', 'Decision: two', 'Decision: three'])

    def test_a_private_line_with_the_same_words_is_not_moved(self):
        self.handoff('Decision: use Postgres\n<private>\nDecision: use Postgres\n</private>\nDecision: use MySQL')
        core.remember(self.root, 'use Postgres', 'T-1')
        body = core.section(core.task_path(self.root, 'T-1').read_text(encoding='utf-8'), 'Handoff')
        self.assertEqual(body.strip(), '<private>\nDecision: use Postgres\n</private>\nDecision: use MySQL\nDecision: use Postgres')

    def test_two_tasks_may_hold_the_same_text(self):
        core.task_new(self.root, 'T-2', 'Other', 'Other')
        core.remember(self.root, 'use Postgres', 'T-1')
        self.assertNotIn('already_saved', core.remember(self.root, 'use Postgres', 'T-2'))
        self.assertEqual(self.decisions('T-2'), ['Decision: use Postgres'])

    def test_claim_held_by_someone_else_is_still_refused(self):
        core.remember(self.root, 'use Postgres', 'T-1')
        path = core.task_path(self.root, 'T-1')
        core.atomic_write(path, core.set_meta(path.read_text(encoding='utf-8'), {'claimed_by': 'other', 'claim_token': 'other'}))
        before = self.record()
        with self.assertRaisesRegex(core.WsError, 'is claimed by other'): core.remember(self.root, 'use Postgres', 'T-1')
        self.assertEqual(self.record(), before)

    def test_repeat_still_refreshes_a_stale_client_file(self):
        core.remember(self.root, 'use Postgres', 'T-1')
        agents = self.root / '.github/copilot-instructions.md'; agents.parent.mkdir(exist_ok=True)
        agents.write_text('mine\n', encoding='utf-8')
        self.assert_unchanged('use Postgres')
        self.assertIn('use Postgres', agents.read_text(encoding='utf-8'))

    def test_cli_and_mcp_say_it_is_already_saved(self):
        self.cli_out('remember', 'use Postgres', '--task', 'T-1')
        before = self.record()
        self.assertTrue(json.loads(self.cli_out('remember', 'use Postgres', '--task', 'T-1'))['already_saved'])
        with unittest.mock.patch.object(cli, 'human', return_value=True):
            self.assertIn('Already saved in T-1: use Postgres (nothing changed)', self.cli_out('remember', 'use Postgres', '--task', 'T-1'))
        reply = server.handle(self.root, {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': 'remember', 'arguments': {'text': 'use Postgres', 'task': 'T-1'}}})
        self.assertEqual(json.loads(reply['result']['content'][0]['text']), {'task': 'T-1', 'remembered': 'use Postgres', 'already_saved': True})
        self.assertEqual(self.record(), before)


class RememberDuplicateTeamTests(unittest.TestCase):
    setUp = test_sharing.SharingTests.setUp

    def test_saved_but_unshared_decision_is_still_shared(self):
        core.remember(self.root, 'Keep stable receipts.', 'T1')
        before = core.task_path(self.root, 'T1').read_bytes()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(['--workspace-root', str(self.root), 'remember', 'Keep stable receipts.', '--team', '--author', 'fixture', '--yes']), 0)
        shared = [p for p in (self.clone / 'entries').glob('*.md') if not p.name.endswith('.index.md')]
        self.assertEqual(len(shared), 1)
        self.assertIn('Keep stable receipts.', shared[0].read_text(encoding='utf-8'))
        self.assertEqual(core.task_path(self.root, 'T1').read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
