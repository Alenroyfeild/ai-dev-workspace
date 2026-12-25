"""What a person decided in an earlier session stays readable in the brief, although nobody saved it by hand."""
import json
import re
from unittest import mock

from test_ws import Base
from ws import core, resume

CENTS = 'We decided: amounts are stored as integer cents.'
QUEUE = 'We decided: refunds go through the queue and are not sent inside the web request.'
KEYS = 'Decided: idempotency keys live for 48 hours.'


class CapturedSessionsShownTests(Base):
    def setUp(self):
        super().setUp(); core.claim(self.root, 'T-1', 'synthetic'); core.checkpoint(self.root, 'T-1', 'in_progress', 'Add the totals line.'); self.count = 0

    def session(self, *said, answer='Changed one file.'):
        """One session as Claude Code records it: the person speaks, the assistant uses a tool and answers."""
        self.count += 1; path = self.root / f'session-{self.count}.jsonl'
        entries = [{'type': 'user', 'message': {'content': text}} for text in said]
        entries.append({'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'name': 'Edit'}, {'type': 'text', 'text': answer}]}})
        path.write_text('\n'.join(map(json.dumps, entries)), encoding='utf-8'); self.assertTrue(core.capture_decisions(self.root, str(path), 'claude'))

    def brief(self):
        text = core.brief(self.root, 'T-1'); self.assertNotIn('### Captured', text); self.assertNotIn('unverified transcript', text); return text

    def long_handoff(self): core.remember(self.root, 'The export keeps ' + ' '.join(f'column{n}' for n in range(70)) + '.', 'T-1')

    def test_a_short_record_shows_the_decisions_of_every_session(self):
        self.session(CENTS); self.assertIn(CENTS, self.brief())
        self.session(KEYS); text = self.brief(); self.assertIn(CENTS, text); self.assertIn(KEYS, text)
        self.assertRegex(text, r'(?m)^Captured in earlier sessions \(unverified\): .*integer cents\.$')
        self.assertEqual(text.count(CENTS), 1)

    def test_a_rule_that_was_only_said_stays_in_a_short_brief(self):
        core.remember(self.root, 'Orders live in Postgres', 'T-1'); money, importer = 'Do not use Decimal for money.', 'Do not touch the legacy importer.'
        self.session(money); self.assertIn(money, self.brief()); self.session(importer); text = self.brief()
        self.assertRegex(text, r'(?m)^Captured in earlier sessions \(unverified\): Do not use Decimal for money\.$'); self.assertIn(importer, text)
        self.assertEqual(text.count(money), 1)

    def test_a_rule_that_somebody_marked_private_in_the_file_is_not_in_the_brief(self):
        for sessions in (1, 2, 4):  # the newest one, the line of the earlier ones, the list
            with self.subTest(sessions=sessions):
                self.tearDown(); self.setUp(); core.remember(self.root, 'Orders live in Postgres', 'T-1'); secret = 'Never mail the draft to Acme.'
                for said in (secret, 'Do not touch the importer.', 'Never call the bank twice.', 'Always round down.')[:sessions]: self.session(said)
                self.assertIn('Acme', self.brief()); path = core.task_path(self.root, 'T-1'); path.write_text(path.read_text(encoding='utf-8').replace(secret, secret + ' #private'), encoding='utf-8')
                text = self.brief(); self.assertNotIn('Acme', text); self.assertIn('Orders live in Postgres', text)
                if sessions > 1: self.assertIn('Do not touch the importer.', text)

    def test_each_form_of_the_private_mark_hides_the_whole_line(self):
        rule, late = 'Never mail the draft to Acme.', 'Mail the draft to Acme but never the numbers.'  # the second one is read as two sentences: the mark holds for both
        for marked in (f'- /private {rule}', f'/private - {rule}', f'- {rule} #private', f'- /private {late}', f'- {late} #private'):
            for sessions in (1, 2, 4):
                with self.subTest(marked, sessions=sessions):
                    self.tearDown(); self.setUp(); core.remember(self.root, 'Orders live in Postgres', 'T-1')
                    for words in (rule, 'Do not touch the importer.', 'Never call the bank twice.', 'Always round down.')[:sessions]: self.session(words)
                    path = core.task_path(self.root, 'T-1'); text = path.read_text(encoding='utf-8'); self.assertEqual(text.count(f'- {rule}'), 1); path.write_text(text.replace(f'- {rule}', marked), encoding='utf-8')
                    text = self.brief(); self.assertNotIn('Acme', text); self.assertNotIn('the numbers', text); self.assertIn('Orders live in Postgres', text)
                    if sessions > 1: self.assertIn('Do not touch the importer.', text)

    def test_a_last_step_that_somebody_marked_private_in_the_file_is_not_in_the_brief(self):
        self.session('Do not touch the importer.', answer='Next step: mail the draft to Acme.'); self.assertIn('Acme', self.brief()); path = core.task_path(self.root, 'T-1')
        path.write_text(path.read_text(encoding='utf-8').replace('to Acme.', 'to Acme. #private'), encoding='utf-8'); text = self.brief()
        self.assertNotIn('Acme', text); self.assertIn('Do not touch the importer.', text)

    def test_a_rule_that_is_said_twice_stands_there_once(self):
        for _ in range(2): self.session('Never send the mails from this script.')
        self.assertEqual(self.brief().count('Never send the mails'), 1)

    def test_a_rule_that_was_saved_by_hand_and_a_question_do_not_come_back(self):
        for said, saved in (('Always sort by town.', 'Always sort by town'), ('Should we never sort by name?', '')):
            with self.subTest(said):
                self.tearDown(); self.setUp(); self.session(said)
                if saved: core.remember(self.root, saved, 'T-1')
                self.session('Never mail it.'); text = self.brief(); self.assertNotIn('[2]', text)  # the short form, without the list
                self.assertEqual(text.count(said[:-1]), 1 if saved else 0); self.assertNotIn('Captured in earlier sessions', text)

    def test_a_decision_that_is_written_as_ws_writes_it_is_kept(self):
        for said, name in (('Decision: the queue is called {}.', 'billing'), ('decision : the queue is called {}.', 'ledger'), ('Please add the totals line.\nDecision: the queue is called {}.', 'invoices')):
            with self.subTest(said): self.session(said.format(name)); self.assertIn(f'the queue is called {name}.', self.brief())
        self.session('The decision about the queue is still open.'); self.assertNotIn('still open', self.brief())

    def test_a_long_record_shows_the_decision_and_not_the_heading_of_the_block(self):
        self.session(CENTS); self.session(QUEUE); self.long_handoff(); text = self.brief()
        self.assertRegex(text, r'(?m)^\[\d\] \d{4}-\d\d-\d\d From chat \(unverified\): ' + re.escape(CENTS) + '$'); self.assertRegex(text, r'(?m)^\[\d\] \d{4}-\d\d-\d\d From chat \(unverified\): ' + re.escape(QUEUE) + '$')
        self.assertLess(len(resume.brief_with_commands(self.root, text).split()), core.BRIEF_TOTAL_WORDS)

    def test_after_one_saved_decision_the_spoken_ones_are_still_there(self):
        self.session(CENTS); self.session(QUEUE); core.remember(self.root, 'Tax is rounded per line', 'T-1'); text = self.brief()
        for part in ('Tax is rounded per line', CENTS, QUEUE): self.assertIn(part, text)

    def test_the_decision_is_named_also_when_other_wishes_came_first(self):
        self.session('You must read the readme first.', CENTS); self.long_handoff(); self.session('Only look at the tests.', KEYS); text = self.brief()
        self.assertIn(CENTS, text); self.assertIn(KEYS, text); self.assertNotIn('read the readme', text)

    def test_every_sentence_of_a_session_says_unverified_in_the_list(self):
        for said in ('Somebody counts as late only after 30 days.', 'Only members from Bonn are in the list.', 'Never send the mails from this script.'):
            with self.subTest(said):  # the first one was replaced by the saved decision, the others are harmless
                self.tearDown(); self.setUp(); self.session(said); self.session(KEYS); core.remember(self.root, 'Somebody counts as late only after 45 days without payment', 'T-1'); self.long_handoff(); text = self.brief()
                shown = said if len(said.split()) < 8 else ' '.join(said.split()[:7]) + '…'
                self.assertEqual([line[4:] for line in text.splitlines() if said[:20] in line and 'Decision:' not in line], [f'{core.now()[:10]} From chat (unverified): ' + shown])
                self.assertRegex(text, r'(?m)^\[\d\] (\d{4}-\d\d-\d\d )?Decision: Somebody counts as late only after 45 days without payment$')

    def test_a_sentence_that_is_no_decision_stays_short_in_the_list(self):  # seven words behind the label: the room belongs to what somebody saved
        self.session('Only look at ' + ' '.join(f'file{n}' for n in range(30)) + '.'); self.long_handoff()
        self.assertRegex(self.brief(), r'(?m)^\[\d\] \d{4}-\d\d-\d\d From chat \(unverified\): Only look at file0 file1 file2 file3…$')

    def test_numbered_chat_rows_keep_the_complete_readable_label(self):
        for n in range(4): self.session(f'We decided: export group {n} keeps its own subtotal.')
        for n in range(5): core.remember(self.root, f'Keep export field {n} ' + ' '.join(f'column{i}' for i in range(20)) + '.', 'T-1')
        text = self.brief()
        rows = [line for line in text.splitlines() if re.match(r'^\[\d+\]', line) and 'export group' in line]
        self.assertTrue(rows)
        for line in rows: self.assertRegex(line, r'\] \d{4}-\d{2}-\d{2} From chat \(unverified\): \S')
        self.assertLess(len(resume.brief_with_commands(self.root, text).split()), core.BRIEF_TOTAL_WORDS)

    def test_a_session_without_a_sentence_of_the_person_has_no_line_in_the_list(self):
        self.session('Go on.'); self.long_handoff(); self.assertNotIn('From chat (unverified):', self.brief())

    def test_wishes_of_an_earlier_session_do_not_fill_the_brief(self):
        self.session('You must read the readme first.'); self.session(KEYS); text = self.brief()
        self.assertNotIn('read the readme', text); self.assertNotIn('Captured in earlier sessions', text)

    def test_a_decision_said_again_or_saved_by_hand_stands_there_once(self):
        self.session(CENTS); self.session(CENTS); self.assertEqual(self.brief().count('integer cents'), 1)
        core.remember(self.root, 'amounts are stored as integer cents.', 'T-1'); self.session(KEYS); self.assertEqual(self.brief().count('integer cents'), 1)

    def test_the_same_words_in_two_sessions_of_a_long_record_stand_there_once(self):
        self.session(CENTS); self.session(CENTS); self.long_handoff(); text = self.brief(); self.assertEqual(text.count(CENTS), 1); self.assertRegex(text, r'(?m)^\[3\] .*integer cents')

    def test_a_correction_of_a_later_session_is_marked_as_the_later_one(self):
        self.session(CENTS); self.session('Correction: amounts are stored as decimal strings.'); text = self.brief()
        self.assertRegex(text, r'(?m)^Latest user correction .*decimal strings'); self.assertRegex(text, r'(?m)^Captured in earlier sessions .*integer cents')
        self.session(KEYS); text = self.brief(); number = lambda words: int(re.search(r'(?m)^\[(\d)\].*' + words, text)[1]); self.assertLess(number('integer cents'), number('decimal strings'))

    def test_saved_decisions_are_finished_before_spoken_ones_and_the_limit_holds(self):
        for n in range(6): self.session(f'We decided: part {n} ' + ' '.join(f's{n}x{i}' for i in range(30)) + '.')
        for n in range(3): core.remember(self.root, f'Keep piece {n} ' + ' '.join(f'k{n}x{i}' for i in range(15)) + '.', 'T-1')
        text = self.brief(); self.assertLess(len(resume.brief_with_commands(self.root, text).split()), core.BRIEF_TOTAL_WORDS)
        for n in range(3): self.assertIn(f'k{n}x14.', text)

    def test_without_room_for_the_commands_the_earlier_sessions_go_before_the_newest_one(self):
        core.remember(self.root, 'Tax is rounded per line', 'T-1'); self.session(CENTS); text = self.brief(); lines = text.splitlines()
        at = next(i for i, line in enumerate(lines) if line.startswith('Captured last session')); lines.insert(at + 1, f'{core.CAPTURE_EARLIER_PREFIX} {KEYS}'); text = '\n'.join(lines)
        whole = resume.brief_with_commands(self.root, text); self.assertIn(KEYS, whole)
        with mock.patch.object(core, 'BRIEF_TOTAL_WORDS', len(whole.split())): less = resume.brief_with_commands(self.root, text)
        self.assertNotIn(KEYS, less); self.assertIn(CENTS, less); self.assertIn('Tax is rounded per line', less); self.assertIn('[truncated: see task record]', less)

    def test_the_start_line_counts_the_spoken_decisions_of_all_sessions(self):
        self.session(CENTS); self.session(KEYS); self.assertIn('2 decisions (2 unverified)', core._brief(self.root, 'T-1')[1])
