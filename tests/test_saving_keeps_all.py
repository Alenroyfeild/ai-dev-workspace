"""What a person said or saved stays until that person changes it, and "Saved in full" is said only when it is true."""
import json
import re
from unittest import mock

from test_ws import Base
from testutil import run_ws
from ws import core, portable_export, resume


EARLIER, LATER = '2026-01-05T10:00:00.123Z', '2099-01-05T10:00:00.123Z'
SAVES = {'dead end': ('checkpoint', 'T-1', '--status', 'in_progress', '--next', 'Go on.', '--note', 'Do not redo=Cron is late'),
         'failure': ('checkpoint', 'T-1', '--status', 'in_progress', '--next', 'Go on.', '--note', 'Failures=Cron is late'),
         'pass': ('check', '--task', 'T-1', '--next', 'Go on.', '--', 'git', '--version'), 'fail': ('check', '--task', 'T-1', '--next', 'Go on.', '--', 'git', 'no-such-command')}


class SavingKeepsAllTests(Base):
    def setUp(self):
        super().setUp(); core.claim(self.root, 'T-1', 'synthetic'); core.checkpoint(self.root, 'T-1', 'in_progress', 'Go on.'); self.count = 0

    def session(self, *said, answer='Changed one file.', saved=True, at=None):
        """`at`: when it was said, as Claude Code and Codex write it."""
        self.count += 1; path = self.root / f'session-{self.count}.jsonl'
        entries = [{'type': 'user', **({'timestamp': at} if at else {}), 'message': {'content': text}} for text in said]
        entries.append({'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'name': 'Edit'}, {'type': 'text', 'text': answer}]}})
        path.write_text('\n'.join(map(json.dumps, entries)), encoding='utf-8'); done = core.capture_decisions(self.root, str(path), 'claude')
        if saved: self.assertTrue(done)

    def section(self, name): return core.section(core.task_read(self.root, 'T-1')['text'], name)
    def ws(self, *args, code=0):
        result = run_ws('--workspace-root', self.root, *args, cwd=self.root); self.assertEqual(result.returncode, code, result.stderr); return result

    # ---- two notes for one section
    def test_two_notes_for_the_same_section_are_both_saved(self):
        for command in (('checkpoint', 'T-1', '--status', 'in_progress', '--next', 'Go on.'), ('check', '--task', 'T-1', '--next', 'Go on.')):
            with self.subTest(command[0]):
                notes = [part for name in ('Findings', 'Do not redo') for text in (f'one {command[0]}', f'two {command[0]}') for part in ('--note', f'{name}={text}')]
                self.ws(*command, *notes, *(('--', 'git', '--version') if command[0] == 'check' else ()))
                self.assertEqual(self.section('Findings'), f'one {command[0]}\ntwo {command[0]}')
                for text in ('one', 'two'): self.assertIn(f'- {text} {command[0]}', self.section('Do not redo'))

    def test_it_says_what_was_not_saved(self):
        private, secret = 'Saved, but a part was left out as private.', 'Saved, but a part was hidden as a possible secret.'
        both = 'Saved, but a part was left out as private and a part was hidden as a possible secret.'
        for step, kept, said in (('Rename Optional<Private> to Optional<Secret>, then run the date tests', 'Rename Optional', private),
                                 ('Set CACHE_KEY=tenant_id_of_the_shop in config.py', 'Set [REDACTED]', secret),
                                 ('Set CACHE_KEY=tenant_id_of_the_shop <private>for Ann</private> now', 'Set [REDACTED]', both)):
            for command in (('checkpoint', 'T-1', '--status', 'in_progress', '--next', step), ('checkpoint', 'T-1', '--status', 'in_progress', '--next', 'Go on.', '--note', 'Findings=' + step),
                            ('check', '--task', 'T-1', '--next', step, '--', 'git', '--version'), ('remember', step)):
                with self.subTest(step=step, command=command[0]):
                    err = self.ws(*command).stderr; self.assertNotIn('Saved in full', err); self.assertIn(said + (" Some details don't fit" if '--note' in command else ' Run `ws task show T-1` to see what is saved.'), err)
            self.assertIn(kept, self.section('Next action')); self.assertIn(kept, self.section('Handoff'))
        long = ' '.join(f'word{n}' for n in range(300)); err = self.ws('checkpoint', 'T-1', '--status', 'in_progress', '--next', 'Go on.', '--note', f'Findings={long} CACHE_KEY=tenant_id_of_the_shop').stderr
        self.assertIn(f"{secret} Some details don't fit in the current brief.", err)
        err = self.ws('checkpoint', 'T-1', '--status', 'in_progress', '--next', 'Go on.', '--note', f'Findings={long}\n  - below it <!-- mark').stderr; self.assertIn('Saved in full.', err)
        for step in ('Go on.', '**Decision:** compare a < b', '- first\n- second'): self.assertNotIn('Saved', self.ws('checkpoint', 'T-1', '--status', 'in_progress', '--next', step).stderr)
        self.assertNotIn('Saved', self.ws('remember', 'decision:  use   tabs').stderr)

    def test_a_check_names_the_way_back_for_a_step_it_replaces(self):
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Add the test. MySQL was too slow.'); err = self.ws('check', '--task', 'T-1', '--next', 'Go on.', '--', 'git', '--version').stderr
        self.assertIn('ws check: replaced the next step: Add the test. MySQL was too slow.', err); self.assertIn('ws check: That text is no longer in the record. Save again what still holds: `ws remember "<decision>"`', err)
        self.assertNotIn('Save again', self.ws('check', '--task', 'T-1', '--next', 'Go on now', '--', 'git', '--version').stderr)  # one short step: nothing else stood in it

    # ---- a note for the Handoff
    def note(self, text): core.checkpoint(self.root, 'T-1', 'in_progress', 'Go on.', notes={'Handoff': text})

    def test_a_note_for_the_handoff_keeps_what_was_said_in_sessions(self):
        self.session('Decision: amounts are stored as integer cents.'); self.session('We decided: refunds go through the queue.'); self.note('Export is half done.'); text = core.brief(self.root, 'T-1')
        for part in ('amounts are stored as integer cents', 'refunds go through the queue', 'Export is half done.'): self.assertIn(part, text); self.assertEqual(self.section('Handoff').count(part), 1)
        self.assertTrue(self.section('Handoff').startswith('Export is half done.')); core.remember(self.root, 'the export is CSV', 'T-1'); self.assertLess(self.section('Handoff').index('Decision: the export is CSV'), self.section('Handoff').index('ws:captured'))
        self.note(self.section('Handoff').replace('half', 'almost')); self.assertEqual(self.section('Handoff').count('ws:captured'), 4); self.assertNotIn('half done', self.section('Handoff'))  # the whole text sent back: nothing twice

    def test_a_note_for_the_handoff_keeps_a_decision_with_its_other_lines(self):
        whole = 'Decision: use Postgres\n  only for orders, never for logs\nReason: SQLite locks\n  under two writers'
        self.note(whole + '\nThe import runs.'); self.note('Export is half done.'); self.assertEqual(self.section('Handoff'), whole + '\nExport is half done.')
        core.remember(self.root, 'use MySQL', 'T-1', replaces='Postgres'); self.note('Export is done.'); body = self.section('Handoff')
        body = re.sub(r' \| at \d\d:\d\d:\d\dZ$', '', body, flags=re.M)
        for part in ('| was: use Postgres\n  only for orders, never for logs\nReason: SQLite locks\n  under two writers', 'Decision: use MySQL', 'Export is done.'): self.assertIn(part, body)
        self.assertNotIn('half done', body); self.assertNotIn('only for orders', core.brief(self.root, 'T-1'))

    def test_a_note_for_the_handoff_keeps_what_was_imported(self):
        block = '### Imported 2026-12-20 (unverified, from codex)\n- Totals are in cents.\n<!-- /ws:imported -->'
        self.note('The import runs.'); path = core.task_path(self.root, 'T-1'); path.write_text(core.set_section(path.read_text(encoding='utf-8'), 'Handoff', 'The import runs.\n\n' + block), encoding='utf-8')
        self.note('Export is half done.'); self.assertEqual(self.section('Handoff'), 'Export is half done.\n\n' + block); self.assertIn('Totals are in cents.', core.brief(self.root, 'T-1'))

    def test_many_sessions_do_not_push_out_what_was_saved_by_hand(self):
        core.remember(self.root, 'use Postgres for orders and never for logs', 'T-1')
        for n in range(20): self.note(f'The export writes half of the files (state {n}).'); self.session(f'Decision: rule number {n} of the export stays as it is.')
        for name, text in (('brief', core.brief(self.root, 'T-1')), ('resume', resume.build(self.root, 'T-1')), ('tools', resume.build(self.root, 'T-1', mcp=True))):
            with self.subTest(name):
                for part in ('use Postgres for orders and never for logs', '(state 19)'): self.assertIn(part, text)
        self.assertIn('rule number 19', core.brief(self.root, 'T-1')); self.assertIn('rule number 0 ', self.section('Handoff')); self.assertRegex(core.brief(self.root, 'T-1'), r'\(\+\d+ older items: ')

    def test_a_note_takes_the_place_of_a_session_in_which_the_person_said_nothing_to_keep(self):
        self.session('Please fix the parser.', answer='Done. Next step: write the export test.'); self.note('The export test is written.')
        self.assertEqual(self.section('Handoff'), 'The export test is written.'); self.assertNotIn('Captured', core.brief(self.root, 'T-1'))

    def test_a_decision_that_was_only_said_can_be_replaced(self):
        for way in ('MySQL', 'number'):
            with self.subTest(way):
                self.tearDown(); self.setUp(); self.note('The import runs.'); core.remember(self.root, 'the export is CSV', 'T-1')
                self.session('Decision: use MySQL for orders.'); self.session('We decided: refunds go through the queue.', 'Decision: the logo is blue.')
                if way == 'number': way = next(str(n) for n in range(1, 9) if 'use MySQL' in self.numbered().get(n, ''))
                done = core.remember(self.root, 'use Postgres for orders', 'T-1', replaces=way); self.assertIn('use MySQL for orders', done['replaced'])
                for more in (None, 'Please look at the page.', 'Decision: the header is green.'):
                    if more: self.session(more)
                    text = core.brief(self.root, 'T-1'); self.assertNotIn('MySQL', text)
                    for part in ('use Postgres for orders', 'refunds go through the queue', 'the logo is blue', 'the export is CSV'): self.assertIn(part, text)
                self.note('Export is done.'); self.assertNotIn('MySQL', core.brief(self.root, 'T-1')); self.assertIn('use MySQL for orders', self.section('Handoff'))  # the record keeps what was said
        with self.assertRaisesRegex(core.WsError, 'matches several decisions.*refunds go through the queue.*the logo is blue'): core.remember(self.root, 'x', 'T-1', replaces=next(str(n) for n, item in self.numbered().items() if 'the logo is blue' in item))
        with self.assertRaisesRegex(core.WsError, 'matches no decision'): core.remember(self.root, 'x', 'T-1', replaces='MySQL')

    def test_a_decision_that_was_said_in_two_sessions_is_one(self):
        self.session('Decision: use MySQL for orders.'); self.session('We decided: use MySQL for orders.'); self.note('The import runs.')
        core.remember(self.root, 'use Postgres for orders', 'T-1', replaces='MySQL'); self.assertNotIn('MySQL', core.brief(self.root, 'T-1'))

    def numbered(self): return dict(enumerate(core._handoff_items(core.task_read(self.root, 'T-1')['text']), 1))

    def test_a_decision_that_was_replaced_is_gone_in_the_same_session(self):
        self.session('Decision: use MySQL for orders.', 'Always run the linter.'); core.remember(self.root, 'use Postgres for orders', 'T-1', replaces='MySQL')
        text = core.brief(self.root, 'T-1'); self.assertNotIn('MySQL', text); self.assertIn('Always run the linter', text); self.assertIn(' 1 decision', core.memory_summary(self.root))

    def test_an_import_stays_after_the_whole_text_was_sent_back(self):
        block = '### Imported 2026-12-20 (unverified, from codex)\n- Totals are in cents.\n<!-- /ws:imported -->'
        path = core.task_path(self.root, 'T-1'); path.write_text(core.set_section(path.read_text(encoding='utf-8'), 'Handoff', '### Imported files\nThey lie in data.\nDecision: use Postgres\n\n' + block), encoding='utf-8')
        self.note(self.section('Handoff') + '\nThe export waits. <!-- /ws:imported -->'); self.assertEqual(self.section('Handoff').count('<!-- /ws:imported -->'), 1); self.assertIn(block, self.section('Handoff'))
        self.note('Export is done.'); body = self.section('Handoff')
        for part in (block, 'Decision: use Postgres', 'Export is done.'): self.assertEqual(body.count(part), 1, body)
        self.note('### Imported files\nThey lie in store.'); body = self.section('Handoff')
        for part in (block, 'Decision: use Postgres', 'They lie in store.'): self.assertEqual(body.count(part), 1, body)

    def test_a_decision_that_the_note_repeats_keeps_its_reason(self):
        whole = 'Decision: use Postgres\n  only for orders\nReason: SQLite locks'
        self.note(whole + '\nThe import runs.'); self.note('Decision: use Postgres\nExport is half done.'); self.assertEqual(self.section('Handoff'), whole + '\nExport is half done.')
        self.note('Decision: use Postgres\n  only for orders\nExport is done.'); self.assertEqual(self.section('Handoff'), whole + '\nExport is done.')
        self.note('Decision: use Postgres\nReason: the team knows it\nAll is done.'); self.assertEqual(self.section('Handoff'), whole.replace('SQLite locks', 'the team knows it') + '\nAll is done.')  # changed by the person

    def test_every_form_of_a_decision_stays_and_stands_there_once(self):
        listed = '- Decision: use Postgres\n- Decided: the export is CSV\nDecision: read CACHE_KEY=tenant_id_of_the_shop first\nDecision: write <!-- in the page'
        self.note(listed); before = self.section('Handoff'); self.note('Export is half done.'); self.assertEqual(self.section('Handoff'), before + '\nExport is half done.')
        self.note(listed + '\nExport is done.'); self.assertEqual(self.section('Handoff'), before + '\nExport is done.')

    def test_a_decision_that_the_note_repeats_in_another_form_stands_there_once(self):
        self.note('- Decision: use Postgres\n  only for orders\nReason: SQLite locks'); self.note('Decision: use Postgres\nExport is done.')
        self.assertEqual(self.section('Handoff'), 'Decision: use Postgres\n  only for orders\nReason: SQLite locks\nExport is done.')

    # ---- private parts of the Handoff
    def hand(self, text): path = core.task_path(self.root, 'T-1'); path.write_text(core.set_section(path.read_text(encoding='utf-8'), 'Handoff', text), encoding='utf-8')
    def shown(self): return core.brief(self.root, 'T-1') + resume.build(self.root, 'T-1') + self.ws('pr-notes', 'T-1').stdout

    def test_a_note_never_opens_a_private_part(self):
        for part in ('<private>\nDecision: the shop is for sale\n</private>', '<private>\n\n- Decided: the shop is for sale\n\nAnn knows it.\n</private>', '<private>Decision: the shop is for sale</private>',
                     'Decision: the export is CSV <private>until\nthe shop is for sale</private>', '<private>\nDecision: the shop is for sale'):
            for back in ('', 'the text from the file', 'the text that the command shows'):
                with self.subTest(part=part, back=back):
                    self.hand('Decision: use Postgres\n\nThe import runs.\n' + part)
                    sent = {'': '', 'the text from the file': self.section('Handoff') + '\n'}.get(back, json.loads(self.ws('task', 'show', 'T-1', '--section', 'Handoff').stdout)['sections']['Handoff'] + '\n') if back else ''
                    self.note('Export is done.' if not back else sent.replace('The import runs.', 'Export is done.')); self.assertNotIn('for sale', self.shown()); self.assertIn('for sale', self.section('Handoff')); self.assertIn('Export is done.', self.shown())
                    self.note('All is done.'); self.assertNotIn('for sale', self.shown()); self.assertEqual(self.section('Handoff').count('for sale'), 1); self.assertIn('All is done.', self.shown()); self.assertIn('use Postgres', self.shown())

    def test_private_words_in_a_decision_stay_where_they_are(self):
        whole = 'Decision: pay with <private>Ann</private> only in euro\nReason: <private>Ann</private> lives there'
        self.hand(whole + '\nThe import runs.'); self.note(self.section('Handoff').replace('The import runs.', 'Export is done.')); self.assertEqual(self.section('Handoff').split('\n')[0], whole.split('\n')[0]); self.assertEqual(self.section('Handoff').count('only in euro'), 1)

    def test_a_session_inside_a_private_part_stays_private(self):
        self.session('Decision: the shop is for sale.'); block = self.section('Handoff'); self.hand('Decision: use Postgres\n<private>\n' + block + '\n</private>')
        for text in ('Export is done.', 'All is done.'): self.note(text); self.assertNotIn('for sale', self.shown()); self.assertIn('for sale', self.section('Handoff')); self.assertIn(text, self.shown())

    def test_a_private_part_that_ends_or_begins_inside_a_session_stays_closed(self):
        for shape in ('ends', 'begins'):
            with self.subTest(shape):
                self.tearDown(); self.setUp(); hidden, seen = 'Decision: the shop is for sale.', 'Always run the linter.'; self.session(*((hidden, seen) if shape == 'ends' else (seen, hidden))); block = self.section('Handoff')
                self.hand('Decision: use Postgres\n' + ('<private>\nAnn knows it.\n' + block.replace('- Always', '</private>\n- Always') if shape == 'ends' else block.replace('- Decision', '<private>\n- Decision') + '\nAnn knows it.\n</private>') + '\nDecision: the export is CSV\nThe import runs.'); self.session('We decided: refunds go through the queue.')
                for text in ('Export is done.', 'All is done.'):
                    self.note(text); self.assertNotRegex(self.shown(), 'for sale|Ann'); self.assertEqual(self.section('Handoff').count('for sale'), 1)
                    for part in ('use Postgres', 'the export is CSV', 'run the linter', 'refunds go through the queue', text): self.assertIn(part, self.shown())

    def test_replaces_prints_and_copies_nothing_private_of_a_session(self):
        core.remember(self.root, 'the export is CSV', 'T-1'); self.session('Decision: use MySQL for Ann.', 'Decision: the key is under the mat.', 'Always run the linter.')
        self.hand(self.section('Handoff').replace('for Ann.\n- Decision: the key is under the mat.', '<private>for Ann.\n- Decision: the key is under the mat.</private>'))
        for way in ('nothing', 'mat', 'Ann'):
            with self.assertRaises(core.WsError) as refused: core.remember(self.root, 'x', 'T-1', replaces=way)
            self.assertNotRegex(str(refused.exception).split('nothing saved', 1)[1], 'Ann|mat')
        done = core.remember(self.root, 'use Postgres', 'T-1', replaces='use MySQL'); self.assertEqual(done['replaced'], 'Decision: use MySQL')
        text = self.shown(); self.assertNotRegex(text, r'\bAnn\b|the mat'); self.assertNotIn('MySQL', core.brief(self.root, 'T-1'))
        for part in ('use Postgres', 'the export is CSV', 'Always run the linter.'): self.assertIn(part, text)

    # ---- what is hidden because it was replaced
    def test_only_the_replaced_sentence_itself_is_hidden(self):
        for old, new, said in (('refunds go through the queue and the bank is asked twice', 'the bank is asked once', 'We decided: refunds go through the queue.'),
                               ('never delete the orders table without a backup', 'keep two backups', 'Never delete the orders table.')):
            with self.subTest(said):
                self.tearDown(); self.setUp(); core.remember(self.root, old, 'T-1'); self.session(said); core.remember(self.root, new, 'T-1', replaces=old); text = core.brief(self.root, 'T-1')
                for part in (said, new): self.assertIn(part, text)
                self.assertNotIn(old, text)

    def test_the_first_sentence_of_a_replaced_decision_is_hidden_too(self):
        self.session('Decision: use MySQL for orders. It is there already.'); core.remember(self.root, 'Use MySQL for orders. It is there already.', 'T-1'); core.remember(self.root, 'use Postgres for orders', 'T-1', replaces='MySQL'); self.assertNotIn('MySQL', core.brief(self.root, 'T-1'))

    def test_what_is_said_again_after_it_was_replaced_is_shown_on_the_same_day_too(self):
        for new_session in (True, False):
            with self.subTest(new_session=new_session):
                self.tearDown(); self.setUp(); core.remember(self.root, 'use MySQL for orders', 'T-1'); self.session('Always run the linter.'); core.remember(self.root, 'use Postgres for orders', 'T-1', replaces='MySQL'); self.assertNotIn('MySQL', core.brief(self.root, 'T-1'))
                if not new_session: self.count -= 1
                for _ in range(2):
                    self.session('Always run the linter.', 'We decided: use MySQL for orders.', saved=False, at=LATER); text = core.brief(self.root, 'T-1'); self.assertIn('use MySQL for orders', text); self.assertIn('use Postgres for orders', text); self.count -= 1
                self.assertEqual(self.section('Handoff').count('said again'), 1)
                core.remember(self.root, 'use Postgres and nothing else', 'T-1', replaces='MySQL'); self.assertNotIn('MySQL', core.brief(self.root, 'T-1'))

    def pages(self):
        """What an assistant gets: `ws brief`, `ws resume`, the tool `brief` and `ws export --handoff`."""
        return core.brief(self.root, 'T-1'), resume.build(self.root, 'T-1'), resume.build(self.root, 'T-1', mcp=True), portable_export.render_handoff(self.root, 'T-1')

    def test_no_page_shows_a_replaced_decision_from_a_session(self):
        for said in ('Decision: use MySQL for orders.', 'We decided to use MySQL for orders.', 'use MySQL for orders'):
            for saved_too in (True, False) if 'ecide' in said or 'ecision' in said else (True,):
                with self.subTest(said, saved_too=saved_too):
                    self.tearDown(); self.setUp()
                    if saved_too: core.remember(self.root, 'use MySQL for orders', 'T-1')
                    self.session(said, 'Always run the linter.', answer='Next step: add the price test.'); self.session('We decided: the header is blue.', said)
                    core.remember(self.root, 'use Postgres for orders', 'T-1', replaces='MySQL')
                    for text in self.pages():
                        self.assertNotIn('MySQL', text)
                        for part in ('use Postgres for orders', 'the header is blue'): self.assertIn(part, text)
                    for text in self.pages()[1:]: self.assertIn('Always run the linter.', text); self.assertIn('add the price test', text)
                    self.assertIn('MySQL', self.section('Handoff'))  # the record keeps it
                    self.session('We decided: use MySQL for orders.', at=LATER)
                    for text in self.pages(): self.assertIn('use MySQL for orders', text)

    def test_a_session_without_another_word_goes_with_its_replaced_decision(self):
        self.session('Decision: use MySQL for orders.', answer='All tests pass.'); core.remember(self.root, 'use Postgres for orders', 'T-1', replaces='MySQL')
        for text in self.pages()[1:3]: self.assertNotIn('unverified capture', text); self.assertIn('Handoff: Decision: use Postgres for orders', text)

    def test_a_block_of_an_older_version_loses_only_the_replaced_decision(self):
        core.remember(self.root, 'use MySQL for orders', 'T-1'); path = core.existing_task_path(self.root, 'T-1'); text = path.read_text(encoding='utf-8')
        old = '<!-- ws:captured:0123456789abcdef -->\n### Captured 2026-01-05 (unverified transcript)\nUser constraints:\n- We decided to use MySQL for orders.\n- Always run the linter.\nLast assistant summary / next step: Add the price test.\n<!-- /ws:captured -->\n'
        path.write_text(core.set_section(text, 'Handoff', core.section(text, 'Handoff') + '\n\n' + old), encoding='utf-8'); core.remember(self.root, 'use Postgres for orders', 'T-1', replaces='MySQL')
        for text in self.pages():
            self.assertNotIn('MySQL', text)
            for part in ('Always run the linter.', 'Add the price test.', 'use Postgres for orders'): self.assertIn(part, text)

    def test_every_way_to_save_says_what_was_left_out(self):
        note, said = ('--note', 'Findings=The key is <private>for Ann</private> here'), 'Saved, but a part was left out as private.'
        self.assertIn(said, self.ws('check', '--task', 'T-1', '--status', 'review', '--next', 'Go on.', *note).stderr); self.assertIn(said, self.ws('checkpoint', 'T-1', '--status', 'done', *note).stderr)

    def test_none_and_then_a_text_is_the_text(self):
        self.ws('checkpoint', 'T-1', '--status', 'in_progress', '--next', 'Go on.', '--note', 'Do not redo=None', '--note', 'Do not redo=Redis was too slow'); self.assertEqual(self.section('Do not redo'), '- Redis was too slow')

    # ---- what somebody wrote into <private> by hand
    def fill(self, **sections):
        path = core.existing_task_path(self.root, 'T-1'); text = path.read_text(encoding='utf-8')
        for name, body in sections.items(): text = core.set_section(text, name.replace('_', ' '), body)
        path.write_bytes(text.encode('utf-8'))

    def save(self, name):
        """One of SAVES, twice; nothing private in what it says or in a page."""
        for _ in range(2):
            done = run_ws('--workspace-root', self.root, *SAVES[name], cwd=self.root); self.assertEqual(done.returncode != 0, name == 'fail', done.stderr)
            for text in (done.stdout, done.stderr, *self.pages()): self.assertNotIn('hush', text)

    def test_a_save_keeps_the_private_entries_of_the_record(self):
        private = ['- <private>hush one</private>', '- Kafka <private>for hush two</private> lost messages', '- Redis was slow\n  <private>\n  hush three\n  </private>\n  with many keys', '<private>\n- hush four\n\n- hush five\n</private>']
        body = '\n'.join(['- plain one', *private, '- plain two'])
        for name, sections in (('dead end', ('Do not redo',)), ('failure', ('Failures',)), ('pass', ('Evidence',)), ('fail', ('Evidence', 'Failures'))):
            with self.subTest(name):
                self.tearDown(); self.setUp(); self.fill(Do_not_redo=body, Failures=body, Evidence=body); self.save(name)
                for section in ('Do not redo', 'Failures', 'Evidence'):
                    now = self.section(section); self.assertEqual([now.count(part) for part in ['- plain one', *private, '- plain two']], [1] * 6, now)
                    self.assertEqual(now == body, section not in sections, now); self.assertEqual(now.count('<private>'), 4)

    def test_an_entry_that_the_note_repeats_stays_once_with_its_private_words(self):
        self.fill(Do_not_redo='- Cron is late <private>says hush</private>\n- Kafka'); self.save('dead end')
        self.assertEqual(self.section('Do not redo'), '- Kafka\n- Cron is late <private>says hush</private>')

    def test_the_private_words_of_the_next_step_stay_until_the_step_changes(self):
        check, save = ('check', '--task', 'T-1', '--', 'git', '--version'), ('checkpoint', 'T-1', '--status', 'in_progress', '--next')
        for step, seen in (('Write the export <private>for hush</private> weekly', 'Write the export weekly'), ('Write it\n<private>\nask hush\n</private>\nthen test', 'Write it then test')):
            for command in (check, (*save, seen)):
                with self.subTest(step, command=command[0]):
                    self.fill(Next_action=step); self.ws(*command); self.assertEqual(self.section('Next action'), step)
            self.ws(*save, 'Another step'); self.assertEqual(self.section('Next action'), 'Another step' + '\n<private>\nask hush\n</private>' * ('\n' in step))  # a part on lines of its own is a note, not a word of the old step

    def test_every_page_says_that_a_private_step_is_there(self):
        self.fill(Next_action='<private>ask hush</private>')
        for text in self.pages(): self.assertNotIn('Not saved yet', text); self.assertNotIn('hush', text); self.assertRegex(text, 'hidden by private markers')

    def test_a_check_beside_a_wholly_private_step_is_saved(self):
        self.fill(Next_action='<private>ask hush</private>')
        for command in (('git', '--version'), ('git', 'no-such-command')):
            done = run_ws('--workspace-root', self.root, 'check', '--task', 'T-1', '--', *command, cwd=self.root); self.assertNotIn('hush', done.stdout + done.stderr); self.assertIn('Next step: private, it stays as it is.', done.stderr); self.assertNotIn('Save it with', done.stderr)
            self.assertIn(' '.join(command), self.section('Evidence')); self.assertEqual(self.section('Next action'), '<private>ask hush</private>')

    def test_a_private_part_over_two_sections_stays_private_in_the_second(self):
        names = [name for name in ('Evidence', 'Findings', 'Checks', 'Blockers', 'Next action', 'Handoff', 'Do not redo', 'Failures')]
        for first, second in zip(names, names[1:]):
            for command in (('checkpoint', 'T-1', '--status', 'in_progress', '--next', 'Go on.', '--note', f'{first}=a new line'), ('check', '--task', 'T-1', '--next', 'Go on.', '--', 'git', '--version')):
                if first not in core.NOTE_SECTIONS and '--note' in command: command = command[:-2]
                with self.subTest(first, command=command[0]):
                    self.tearDown(); self.setUp(); self.fill(**{first.replace(' ', '_'): '- plain\n<private>\n- hush one', second.replace(' ', '_'): '- hush two\n</private>\n- open'})
                    for _ in range(2): self.ws(*command)
                    text = core.read_exact(core.existing_task_path(self.root, 'T-1')); self.assertNotIn('hush', core.strip_private(text))
                    for words in ('hush one', 'hush two'): self.assertIn(words, text)
                    self.assertFalse(core._left_open(text))
                    if first != 'Next action': self.assertIn('Go on.', core.section(core.strip_private(text), 'Next action'))  # else a note takes its place
                    if second != 'Next action': self.assertIn('- open', core.strip_private(text))

    def test_a_note_brings_no_private_words_and_keeps_the_marks_of_a_session(self):
        block = '<!-- ws:captured:0123456789abcdef -->\n### Captured 2026-01-05 (unverified transcript)\nseen\n<!-- /ws:captured -->'
        for name in ('Do not redo', 'Failures', 'Evidence', 'Findings', 'Blockers', 'Handoff'):
            for own in ('- mine', '- <private>hush</private>'):
                with self.subTest(name, own=own):
                    self.tearDown(); self.setUp(); self.fill(**{name.replace(' ', '_'): own})
                    core.checkpoint(self.root, 'T-1', 'in_progress', 'Go on.', notes={name: f'- new <private>secret word</private> one <!-- x -->\n{block}'}); now = self.section(name)
                    self.assertNotIn('secret word', now); self.assertIn('&lt;!-- x', now); self.assertEqual('<!-- ws:captured:0' in now, name != 'Evidence', now)

    def test_private_words_beside_none_yet_stay(self):
        self.fill(Do_not_redo='None yet.\n<private>hush</private>'); self.save('dead end'); self.assertEqual(self.section('Do not redo'), '<private>hush</private>\n- Cron is late')

    def test_a_private_part_without_its_end_stays_below_what_is_saved(self):
        for name, sections in (('dead end', ('Do not redo',)), ('pass', ('Evidence',)), ('fail', ('Evidence', 'Failures'))):
            with self.subTest(name):
                self.tearDown(); self.setUp(); self.fill(**{section.replace(' ', '_'): '- plain one\n- hidden from <private> here\n- hush' for section in sections}); self.save(name)
                for section in sections:
                    now = self.section(section); self.assertTrue(now.endswith('- hidden from <private> here\n- hush'), now); self.assertIn('Cron is late' if name == 'dead end' else 'git', core.strip_private(now)); self.assertIn('- plain one', now)

    def test_a_private_check_stays_private_when_evidence_is_written_anew(self):
        failed = '- Check failed (exit 1): hush test at 1234567 on 2026-01-05T10:00:00Z'
        for command in (('checkpoint', 'T-1', '--status', 'in_progress', '--next', 'Go on.', '--note', 'Evidence=Seen by hand'), ('check', '--task', 'T-1', '--next', 'Go on.', '--note', 'Evidence=Seen by hand', '--', 'git', '--version')):
            for body in (f'<private>\n{failed}\n</private>', f'- <private>older</private>\n{failed.replace("hush test", "<private>hush test</private>")}'):
                with self.subTest(command[0], body=body):
                    self.tearDown(); self.setUp(); self.fill(Evidence=body); self.ws(*command); now = self.section('Evidence'); self.assertIn('Seen by hand', now); self.assertNotIn('hush', core.strip_private(now)); self.assertIn('hush test', now)

    # ---- what the hooks take from a session
    def test_a_message_with_a_private_line_is_not_kept(self):
        for mark in ('/private We', '- /private We', '  /private: We', 'We #private_ really', '> /private We'):
            with self.subTest(mark):
                self.session(f'Please fix the parser.\n{mark} decided to sell the shop in May.', 'Always run the linter.'); self.assertNotIn('sell the shop', core.task_read(self.root, 'T-1')['text']); self.assertIn('Always run the linter.', self.section('Handoff'))
        self.session('Please fix it.', answer='Done.\n/private Next step: sell the shop.', saved=False); self.assertNotIn('sell the shop', core.task_read(self.root, 'T-1')['text'])
        self.session('Please look here:\n/private/tmp/shop is only for tests.'); self.assertIn('is only for tests', self.section('Handoff'))  # a folder

    def test_a_line_that_begins_with_decision_may_hold_the_word_session(self):
        self.session('Decision: session cookies live 48 hours.', 'In this session only look at the tests.'); text = core.brief(self.root, 'T-1'); self.assertIn('session cookies live 48 hours', text); self.assertNotIn('only look at the tests', text)

    def test_a_question_is_no_decision(self):
        said = ('We have not decided yet whether refunds go through the queue.', "We haven't decided about the tax.", 'It is not yet decided who pays.', 'The logo has not been decided.', 'The colour is undecided.',
                'What was decided about the rounding?', 'Have we decided on the font?', 'Decision: move to MySQL? No, we keep Postgres.', 'Decision: Redis or not?')
        self.session(*said, 'We decided: the header is blue.', 'We decided not to use tabs.', 'Decision: the button says "Really?"')
        self.assertIn(' 3 decisions (3 unverified)', core.memory_summary(self.root)); self.assertNotIn('move to MySQL', self.section('Handoff')); self.assertNotIn('Redis or not', self.section('Handoff'))
        self.session('Please look at the page.'); text = core.brief(self.root, 'T-1')  # now an older session
        for part in ('the header is blue', 'not to use tabs', 'the button says'): self.assertIn(part, text)
        for part in ('not decided yet', 'about the rounding', 'on the font'): self.assertNotIn(part, text)

    def test_what_was_said_before_it_was_replaced_is_not_said_again_when_it_is_captured_late(self):
        """A turn without work is not captured, and a second window or a copy of a session can be captured after the replacement."""
        def replaced(): self.tearDown(); self.setUp(); core.remember(self.root, 'use MySQL for orders', 'T-1'); core.remember(self.root, 'use Postgres for orders', 'T-1', replaces='MySQL')
        replaced(); self.session('Decision: use MySQL for orders.', at=EARLIER); self.assertNotIn('MySQL', core.brief(self.root, 'T-1')); self.assertNotIn('said again', self.section('Handoff'))
        self.count -= 1; self.session('Decision: use MySQL for orders.', 'Always run the linter.', at=EARLIER); self.assertNotIn('MySQL', core.brief(self.root, 'T-1'))
        replaced(); self.session('Decision: use MySQL for orders.'); self.assertNotIn('MySQL', core.brief(self.root, 'T-1'))  # no time: nobody can say that it was meant again
        self.count -= 1; self.session('Decision: use MySQL for orders.', at=LATER, saved=False); self.assertIn('use MySQL for orders', core.brief(self.root, 'T-1'))  # the same words once more, after it
        replaced(); self.session('Always run the linter.'); self.count -= 1; self.session('Always run the linter.', 'Decision: use MySQL for orders.'); self.assertIn('use MySQL for orders', core.brief(self.root, 'T-1'))  # no time, but new in this session

    def test_another_decision_saved_in_the_same_turn_does_not_hide_what_was_said_again(self):
        with mock.patch.object(core, 'now', side_effect=lambda: clock):
            clock = '2026-01-05T10:00:00+00:00'; core.remember(self.root, 'use MySQL for orders', 'T-1'); core.remember(self.root, 'use Postgres for orders', 'T-1', replaces='MySQL')
            clock = '2026-01-05T10:06:00+00:00'; core.remember(self.root, 'the export is CSV', 'T-1')
            clock = '2026-01-05T10:07:00+00:00'; self.session('Decision: use MySQL for orders.', at='2026-01-05T10:05:00.123Z'); text = core.brief(self.root, 'T-1')
        for part in ('use MySQL for orders', 'the export is CSV'): self.assertIn(part, text)

    def test_another_decision_replaced_in_the_same_turn_does_not_hide_it_either(self):
        clock = {}
        for known in (False, True):  # whether the session was captured before
            for old in (False, True):  # a line of 0.4.2 names only the day of the replacement
                with self.subTest(known=known, old=old), mock.patch.object(core, 'now', side_effect=lambda: clock['now']):
                    self.tearDown(); clock['now'] = '2026-01-05T10:00:00+00:00'; self.setUp()
                    for text in ('use MySQL for orders', 'the export is XML'): core.remember(self.root, text, 'T-1')
                    core.remember(self.root, 'use Postgres for orders', 'T-1', replaces='MySQL'); path = core.task_path(self.root, 'T-1')
                    if old: path.write_text(re.sub(r'(?m)^Replaced \S+ by(.*) \| at \S+$', r'Replaced 2026-01-04 by\1', path.read_text(encoding='utf-8')), encoding='utf-8')
                    if known: self.session('Always run the linter.', at='2026-01-05T10:01:00.123Z'); self.count -= 1
                    clock['now'] = '2026-01-05T10:06:00+00:00'; core.remember(self.root, 'the export is CSV', 'T-1', replaces='XML'); clock['now'] = '2026-01-05T10:07:00+00:00'
                    self.session('Always run the linter.', 'We decided: use MySQL for orders.', 'Decision: the export is XML.', at='2026-01-05T10:05:00.123Z'); text = core.brief(self.root, 'T-1')
                    for part in ('use MySQL for orders', 'the export is CSV'): self.assertIn(part, text)
                    self.assertNotIn('XML', text)  # said before it was replaced

    def replaced_on(self, day, hour='10'):
        """A task in which 0.4.2 replaced MySQL on that day: its line names only the day."""
        self.tearDown(); self.setUp(); at = f'{day}T{hour}:00:00+00:00'
        with mock.patch.object(core, 'now', return_value=at): core.remember(self.root, 'use MySQL for orders', 'T-1'); core.remember(self.root, 'use Postgres for orders', 'T-1', replaces='MySQL')
        path = core.task_path(self.root, 'T-1'); path.write_text(re.sub(r'(?m)^(Replaced .*) \| at \S+$', r'\1', path.read_text(encoding='utf-8')), encoding='utf-8'); self.assertIn('| was: use MySQL for orders\n', self.section('Handoff'))

    def test_a_line_of_0_4_2_counts_with_its_day(self):
        said = 'Decision: use MySQL for orders.'
        with self.subTest('said the day before, captured the day after'), mock.patch.object(core, 'now', return_value='2026-01-07T10:00:00+00:00'):
            self.replaced_on('2026-01-06'); self.session(said, at='2026-01-05T10:00:00.123Z'); self.assertNotIn('MySQL', core.brief(self.root, 'T-1'))
        with self.subTest('said later on that day in a known session, and something else saved in the same turn'):
            self.replaced_on('2026-01-06')
            with mock.patch.object(core, 'now', return_value='2026-01-06T10:09:00+00:00'):
                self.session('Always run the linter.', at='2026-01-06T10:01:00.123Z'); core.remember(self.root, 'the export is CSV', 'T-1'); self.count -= 1
                self.session('Always run the linter.', said, at='2026-01-06T10:05:00.123Z'); self.assertIn('use MySQL for orders', core.brief(self.root, 'T-1'))

    def test_a_decision_that_was_replaced_twice_goes_by_the_last_time(self):
        with mock.patch.object(core, 'now', side_effect=lambda: clock):
            for clock, text, old in (('2026-01-05T10:00:00+00:00', 'use MySQL for orders', None), ('2026-01-05T10:01:00+00:00', 'use Postgres for orders', 'MySQL'), ('2026-01-05T10:02:00+00:00', 'use MySQL for orders', 'Postgres'), ('2026-01-05T10:09:00+00:00', 'use SQLite for orders', 'MySQL')):
                core.remember(self.root, text, 'T-1', replaces=old)
            clock = '2026-01-05T10:10:00+00:00'; self.session('Decision: use MySQL for orders.', at='2026-01-05T10:05:00.123Z'); self.assertNotIn('MySQL', core.brief(self.root, 'T-1')); self.count -= 1
            self.session('Decision: use MySQL for orders.', at='2026-01-05T10:11:00.123Z', saved=False); self.assertIn('use MySQL for orders', core.brief(self.root, 'T-1'))

    def test_a_replacement_keeps_its_time_and_0_4_2_reads_the_line(self):
        """0.4.2 asks only whether a line begins with `Replaced `; it skips such a line in the brief and keeps it when a note replaces the Handoff."""
        with mock.patch.object(core, 'now', return_value='2026-01-05T10:00:00+00:00'): core.remember(self.root, 'use MySQL for orders', 'T-1'); core.remember(self.root, 'use Postgres for orders', 'T-1', replaces='MySQL')
        line = 'Replaced 2026-01-05 by: use Postgres for orders | was: use MySQL for orders | at 10:00:00Z'
        core.remember(self.root, 'the export is CSV', 'T-1'); self.note('Import is done.'); self.session('Always run the linter.')
        path = core.task_path(self.root, 'T-1'); path.write_text(path.read_text(encoding='utf-8') + ''.join(f'\n### Checkpoint {day} December\nstep {day}\n' for day in range(10, 20)), encoding='utf-8')
        self.ws('task', 'split-log', 'T-1'); self.assertNotIn('step 10', path.read_text(encoding='utf-8')); self.assertIn(line, self.section('Handoff').split('\n')); self.assertNotIn('MySQL', self.shown())

    def test_the_times_of_codex_and_vs_code_count_too(self):
        def codex(at): return [{'timestamp': at, 'type': 'response_item', 'payload': {'type': 'message', 'role': 'user', 'content': [{'type': 'input_text', 'text': 'Decision: use MySQL for orders.'}]}},
                               {'timestamp': at, 'type': 'response_item', 'payload': {'type': 'function_call', 'name': 'shell'}}]
        def vscode(at): return [{'type': 'session.start', 'data': {'version': 1, 'producer': 'copilot-agent'}}, {'type': 'user.message', 'timestamp': at, 'data': {'content': 'Decision: use MySQL for orders.'}}, {'type': 'tool.execution_start', 'data': {'toolName': 'edit'}}]
        for client, entries in (('codex', codex), ('vscode', vscode)):
            for at, shown in ((EARLIER, False), (LATER, True)):
                with self.subTest(client=client, shown=shown):
                    self.tearDown(); self.setUp(); core.remember(self.root, 'use MySQL for orders', 'T-1'); core.remember(self.root, 'use Postgres for orders', 'T-1', replaces='MySQL'); path = self.root / 'other.jsonl'
                    path.write_text('\n'.join(map(json.dumps, entries(at))), encoding='utf-8'); self.assertTrue(core.capture_decisions(self.root, str(path), client)); self.assertEqual('use MySQL for orders' in core.brief(self.root, 'T-1'), shown)

    def test_what_was_said_yesterday_and_is_captured_today_stays_replaced(self):
        core.remember(self.root, 'use MySQL for orders', 'T-1'); core.remember(self.root, 'use Postgres for orders', 'T-1', replaces='MySQL'); path = core.task_path(self.root, 'T-1')
        path.write_text(re.sub(r'(?m)^Replaced \d{4}-\d\d-\d\d by', 'Replaced 2026-01-06 by', path.read_text(encoding='utf-8')), encoding='utf-8')
        self.session('Decision: use MySQL for orders.', at=EARLIER); self.assertNotIn('MySQL', core.brief(self.root, 'T-1'))
        self.count -= 1; self.session('Decision: use MySQL for orders.', 'Always run the linter.', at=EARLIER); text = core.brief(self.root, 'T-1'); self.assertNotIn('MySQL', text); self.assertIn('Always run the linter', text)
        self.session('Decision: use MySQL for orders.'); self.assertIn('use MySQL for orders', core.brief(self.root, 'T-1'))  # no time: a later day counts, as before

    def test_a_new_decision_never_lands_in_a_private_part(self):
        for shape in ('around a session', 'without an end', 'without an end, above a session'):
            for replaces in (None, 'MySQL'):
                with self.subTest(shape=shape, replaces=replaces):
                    self.tearDown(); self.setUp(); self.session('Decision: the shop is for sale.'); block = self.section('Handoff')
                    self.hand('Decision: use MySQL\n\nThe import runs. <private>\n' + {'around a session': block + '\n</private>', 'without an end': 'the shop is for sale', 'without an end, above a session': block}[shape])
                    core.remember(self.root, 'use Postgres', 'T-1', replaces=replaces); core.remember(self.root, 'the export is CSV', 'T-1'); text = self.shown(); self.assertNotIn('for sale', text)
                    for part in ('use Postgres', 'the export is CSV', 'The import runs.'): self.assertIn(part, text)
                    self.assertEqual(self.section('Handoff').count('for sale'), 1); self.note('Export is done.'); text = self.shown(); self.assertNotIn('for sale', text)
                    for part in ('use Postgres', 'the export is CSV', 'Export is done.'): self.assertIn(part, text)
