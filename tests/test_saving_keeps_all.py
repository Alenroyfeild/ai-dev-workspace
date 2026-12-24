"""What a person said or saved stays until that person changes it, and "Saved in full" is said only when it is true."""
import json

from test_ws import Base
from testutil import run_ws
from ws import core


class SavingKeepsAllTests(Base):
    def setUp(self):
        super().setUp(); core.claim(self.root, 'T-1', 'synthetic'); core.checkpoint(self.root, 'T-1', 'in_progress', 'Go on.'); self.count = 0

    def session(self, *said, answer='Changed one file.', saved=True):
        self.count += 1; path = self.root / f'session-{self.count}.jsonl'
        entries = [{'type': 'user', 'message': {'content': text}} for text in said]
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
        for part in ('| was: use Postgres\n  only for orders, never for logs\nReason: SQLite locks\n  under two writers', 'Decision: use MySQL', 'Export is done.'): self.assertIn(part, body)
        self.assertNotIn('half done', body); self.assertNotIn('only for orders', core.brief(self.root, 'T-1'))

    def test_a_note_for_the_handoff_keeps_what_was_imported(self):
        block = '### Imported 2026-12-20 (unverified, from codex)\n- Totals are in cents.\n<!-- /ws:imported -->'
        self.note('The import runs.'); path = core.task_path(self.root, 'T-1'); path.write_text(core.set_section(path.read_text(encoding='utf-8'), 'Handoff', 'The import runs.\n\n' + block), encoding='utf-8')
        self.note('Export is half done.'); self.assertEqual(self.section('Handoff'), 'Export is half done.\n\n' + block); self.assertIn('Totals are in cents.', core.brief(self.root, 'T-1'))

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
