"""One limit for the whole start text: what repeats goes first, then details; what not to try again keeps its reason."""
import shlex
from unittest import mock

from test_ws import Base, run_ws
from ws import core, resume

READ = 'ws task show T-1 --section "Do not redo"'
FAILED = '- Check failed (exit 1): python3 -m pytest tests/test_totals.py at 0000000 on 2026-12-23T20:31:17Z'


def words(count, name): return ' '.join([name.capitalize()] + [f'{name}{i}' for i in range(1, count)]) + '.'


class FullBriefTests(Base):
    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'synthetic')

    def save(self, step='Fix the total.', decisions=0, size=20, mark='c', **notes):
        for n in range(decisions): core.remember(self.root, words(size, f'{mark}{n}x'), 'T-1')
        core.checkpoint(self.root, 'T-1', 'in_progress', step, notes={k.replace('_', ' '): v for k, v in notes.items()})
        return self.start_text()

    def start_text(self):
        text = resume.brief_with_commands(self.root, core.brief(self.root, 'T-1'))
        self.assertLess(len(text.split()), core.BRIEF_TOTAL_WORDS, text)
        return text

    def rejected(self, text): return next((l for l in text.splitlines() if l.startswith('Do not redo: ')), '')

    # --- what not to try again ---

    def test_a_rejected_approach_is_whole_while_there_is_room(self):
        for size, most in ((23, 4), (24, 4), (25, 4), (26, 4), (40, 4), (60, 4), (100, 4), (150, 1), (184, 0)):
            for decisions in {0, 1, most} - set(range(most + 1, 5)):
                with self.subTest(size=size, decisions=decisions):
                    self.tearDown(); self.setUp()
                    note = words(size, 't')
                    text = self.save(decisions=decisions, Do_not_redo=note, Evidence=FAILED)
                    self.assertEqual(self.rejected(text), 'Do not redo: ' + note)
                    for n in range(decisions): self.assertIn(words(20, f'c{n}x'), text)

    def test_several_are_all_there_while_there_is_room(self):
        notes = [words(30, name) for name in ('first', 'second', 'third')]
        for note in notes: text = self.save(Do_not_redo=note)
        for note in notes: self.assertIn(note, text)
        self.assertNotIn('more in the task', text)

    def test_the_reason_of_a_rejected_approach_goes_before_older_decisions(self):
        note = words(60, 't')
        text = self.save(decisions=10, size=40, Do_not_redo=note, Blockers='Wait for the bank.', step=words(40, 'step'))
        self.assertIn(note, text)
        self.assertIn('Blockers: Wait for the bank.', text)
        self.assertIn(words(40, 'step'), text)
        self.assertIn(words(40, 'c9x'), text)  # the newest decision keeps its place
        self.assertIn('older items: ws task show T-1 --item N)', text)

    def test_the_newest_decision_never_goes_for_a_rejected_approach(self):
        for size, decisions, dsize, step in ((60, 2, 35, 70), (150, 8, 60, 12), (150, 8, 8, 70), (90, 1, 70, 45), (240, 3, 60, 30)):
            with self.subTest(size=size, decisions=decisions, step=step):
                self.tearDown(); self.setUp()
                note = '. '.join(words(12, f'T{n}x')[:-1] for n in range(size // 12)) + '.'
                text = self.save(decisions=decisions, size=dsize, step=words(step, 'go'), Do_not_redo=note, Evidence=FAILED)
                self.assertIn(words(dsize, f'c{decisions - 1}x'), text)
                self.assertIn(words(step, 'go'), text)
                if note not in text: self.assertLess(len(self.rejected(text).split()), 56, text)  # a part of it does not take the room of decisions

    def test_long_words_never_cut_the_way_to_the_older_decisions(self):
        for size in (20, 100):
            with self.subTest(size=size):
                self.tearDown(); self.setUp()
                text = self.save(decisions=14, size=30, mark='reconciliation', Do_not_redo=words(size, 'reconciliation'), Evidence=FAILED)
                self.assertNotIn('[truncated; more:', text)
                self.assertRegex(text, r'\n\(\+\d+ older items: ws task show T-1 --item N\)\n')
                self.assertRegex(text, r'\nLast recorded check failed')
                self.assertLessEqual(len(core.brief(self.root, 'T-1')), 1999)

    def test_a_text_of_long_words_ends_with_a_whole_line(self):
        for size in (20, 40, 60):
            with self.subTest(size=size):
                self.tearDown(); self.setUp()
                long = lambda count, name: words(count, name + '-in-the-reconciliation-service')
                text = self.save(step=long(9, 'step'), decisions=1, size=size, mark='choice-of-the-reconciliation-service',
                                 Blockers=long(20, 'wait'), Do_not_redo=long(size, 'tried'), Evidence='- ' + long(20, 'proof') + '\n' + FAILED)
                self.assertNotIn('[truncated; more:', text)
                self.assertIn('\nLast recorded check failed: python3 -m pytest tests/test_totals.py; no passing check is recorded.\n', text)
                self.assertIn('Next action: ' + long(9, 'step') + '\n', text)
                self.assertIn('\nDo not redo: ', text)

    def test_one_that_does_not_fit_shows_whole_sentences_and_where_the_rest_is(self):
        first, second = 'Do not send raw requests to the bank, e.g. with curl.', 'They were booked twice.'
        text = self.save(decisions=10, size=40, Do_not_redo=f'{first} {second} ' + words(260, 'rest'))
        self.assertEqual(self.rejected(text), f'Do not redo: {first} {second} (more: {READ})')

    def test_the_named_command_has_the_rest(self):
        for name, notes in (('Do not redo', 1), ('Do not redo', 3), ('Failures', 1)):
            with self.subTest(name=name, notes=notes):
                self.tearDown(); self.setUp()
                rest = [words(130, f'rest{n}x') for n in range(notes)]
                for text in rest: self.save(**{name.replace(' ', '_'): 'Raw requests to the bank failed. ' + text})
                with mock.patch.object(core, 'BRIEF_TOTAL_WORDS', 130): line, page = self.rejected(self.start_text()), self.rejected(resume.build(self.root, 'T-1'))
                self.assertTrue(line.startswith('Do not redo: Raw requests to the bank failed. (more' + (f' of it and {notes - 1} others: ' if notes > 1 else ': ')), line)
                for text in (line, page) if notes > 1 else (line,):
                    command = shlex.split(text.rpartition(': ')[2].rstrip(')'))
                    run = run_ws('--workspace-root', self.root, *command[1:])
                    self.assertEqual(run.returncode, 0, run.stderr)
                    for whole in rest: self.assertIn(whole, run.stdout)

    def test_resume_shows_it_whole_or_says_where_it_is(self):
        for size in (60, 90, 130, 400):
            with self.subTest(size=size):
                self.tearDown(); self.setUp()
                self.save(Do_not_redo=words(size, 't'))
                line = self.rejected(resume.build(self.root, 'T-1'))
                self.assertEqual(line, 'Do not redo: ' + (words(size, 't') if size < 400 else f'1 saved; read before retrying: {READ}'))
                line = self.rejected(resume.build(self.root, 'T-1', mcp=True))
                if size == 400: self.assertEqual(line, 'Do not redo: 1 saved; read before retrying: read_task tool, section Do not redo')

    def test_never_a_piece_of_a_sentence_and_never_the_opposite(self):
        long = words(260, 'rest')
        for note in ('Rewriting the client ' + long,  # one sentence, too long
                     'Use the old client for reads. But never for payments, because ' + long,  # its exception would be lost
                     'Use the old client for reads. Not for payments ' + long,
                     'Retry with approx. ' + long, 'Retry in `a. B` ' + long, 'Wait... Then ' + long):
            with self.subTest(note[:30]):
                self.tearDown(); self.setUp()
                self.assertEqual(self.rejected(self.save(Do_not_redo=note)), f'Do not redo: 1 saved; read before retrying: {READ}')

    def test_resume_shows_whole_what_the_brief_shows_whole(self):
        for decisions, size, step, rejected in ((9, 7, 7, 8), (4, 20, 45, 40), (2, 60, 60, 60), (12, 12, 12, 0), (6, 25, 30, 90)):
            with self.subTest(decisions=decisions, size=size):
                self.tearDown(); self.setUp()
                parts = [words(size, f'c{n}x') for n in range(decisions)] + [words(step, 'go'), words(30, 'wait')] + ([words(rejected, 't')] if rejected else [])
                text = self.save(decisions=decisions, size=size, step=words(step, 'go'), Blockers=words(30, 'wait'), Evidence=FAILED, **({'Do_not_redo': words(rejected, 't')} if rejected else {}))
                page = resume.build(self.root, 'T-1')
                self.assertLessEqual(len(page), resume.MAX_CHARS)
                for part in parts:
                    if part in text: self.assertIn(part, page)

    # --- what repeats ---

    def test_a_long_next_step_stands_there_once(self):
        for size in (8, 13, 40, 60):
            with self.subTest(size=size):
                self.tearDown(); self.setUp()
                step = words(size, 'go')
                text = self.save(step=step)
                self.assertIn('Next action: ' + step, text)  # whole, also when the command no longer repeats it
                self.assertEqual(text.count(step), 2 if size == 8 else 1)
                self.assertIn('To save your place: ws checkpoint T-1 --status in_progress --next ' + (f"'{step}'" if size == 8 else '"<exact next step>"'), text)
                self.assertIn(step, resume.build(self.root, 'T-1').split('To save your place: ')[1])  # `ws resume` keeps the ready command

    def test_a_failed_check_stands_there_once_and_other_evidence_stays(self):
        text = self.save(Evidence='- The bank answers in two seconds\n' + FAILED)
        self.assertEqual(text.count('tests/test_totals.py'), 1, text)
        self.assertIn('Last recorded check failed: python3 -m pytest tests/test_totals.py; no passing check is recorded.', text)
        self.assertIn('The bank answers in two seconds', text)
        self.assertNotIn('Last evidence (saved): \n', text)
        self.assertNotIn('Last evidence (saved):', self.save(Evidence=FAILED))

    def test_long_commands_never_cut_out_that_the_last_check_failed(self):
        good = 'npx jest --runInBand -t "a refund of two items" src/cart src/tax --coverage false'; bad = 'npx tsc --noEmit -p . --strict true --skipLibCheck true --target es2022 --module node16'
        line = lambda kind, command, second: f'- Check {kind} (exit {int(kind == "failed")}): {command} at 0000000 on 2026-12-23T20:31:{second}Z'
        state = f'{core.CHECK_INFO} {core._clean_command(good)} at 0000000, the files now differ from the ones it tested; not verified now; the {core.CHECK_FAILED.lower()}: {core._clean_command(bad)}.'
        for decisions, size in ((1, 8), (2, 60), (9, 20), (12, 35)):
            with self.subTest(decisions=decisions, size=size), mock.patch.object(core, '_check_freshness', return_value=state):
                self.tearDown(); self.setUp()
                text = self.save(decisions=decisions, size=size, Evidence=line('failed', bad + ' src/api', '10') + '\n' + line('failed', bad + ' src/mail', '11') + '\n' + line('passed', good, '12') + '\n' + line('failed', bad, '13'), step=words(20, 'step'))
                self.assertIn(state, text); self.assertIn('not run again since: ' + core._clean_command(bad + ' src/mail') + ', ' + core._clean_command(bad + ' src/api') + '.', text)
                self.assertLess(len(text.split()), core.BRIEF_TOTAL_WORDS); self.assertIn('Next action:', text)

    def test_newest_passing_check_is_named_once_with_whole_command(self):
        command = 'python3 -m unittest discover -s tests -p test_invoice_totals.py'
        evidence = f'- Check passed (exit 0): {command} at 1234567 on 2026-12-23T20:31:17Z'
        state = f'Last passing check: {core._clean_command(command)} at 1234567, still current.'
        with mock.patch.object(core, '_check_freshness', return_value=state):
            text = self.save(Evidence='- The bank answers in two seconds\n' + evidence)
        self.assertEqual(text.count(command), 1, text)
        self.assertIn(f'Last passing check: {command} at 1234567, still current.', text)
        self.assertNotIn('Check passed (exit 0)', text)
        self.assertIn('The bank answers in two seconds', text)

    def test_newer_person_written_evidence_is_not_removed(self):
        evidence = '- Check passed (exit 0): python3 -m unittest at 1234567 on 2026-12-23T20:31:17Z'
        with mock.patch.object(core, '_check_freshness', return_value='Last passing check: python3 -m unittest at 1234567, still current.'):
            text = self.save(Evidence=evidence + '\n- The bank answers in two seconds')
        self.assertIn('The bank answers in two seconds', text)
        self.assertIn('Check passed (exit 0)', text)

    def test_unnamed_or_overlong_pass_keeps_the_evidence_line(self):
        command = 'python3 -m unittest ' + 'x' * 330
        evidence = f'- Check passed (exit 0): {command} at 1234567 on 2026-12-23T20:31:17Z'
        for state in ('', f'Last passing check: {core._clean_command(command)} at 1234567, still current.'):
            with self.subTest(state=state), mock.patch.object(core, '_check_freshness', return_value=state):
                self.tearDown(); self.setUp()
                text = self.save(Evidence=evidence)
                self.assertIn('Last evidence (saved): - Check passed', text)
                self.assertIn(state, text)

    def test_newest_pass_does_not_promote_an_older_pass_to_last_evidence(self):
        older = '- Check passed (exit 0): ls tests at 1234567 on 2026-12-23T20:30:00Z'
        latest = '- Check passed (exit 0): python3 -m unittest at 1234567 on 2026-12-23T20:31:17Z'
        with mock.patch.object(core, '_check_freshness', return_value='Last passing check: python3 -m unittest at 1234567, still current.'):
            text = self.save(Evidence=older + '\n- The bank answers in two seconds\n' + latest)
        self.assertNotIn('ls tests', text)
        self.assertIn('The bank answers in two seconds', text)
        self.assertIn('Last passing check: python3 -m unittest', text)

    def test_fingerprint_is_not_in_evidence_display_but_is_kept_in_record(self):
        tag = f"[files-v1 {'a' * 40} checkout {'b' * 12}]"
        record = '- Check passed (exit 0): python3 -m unittest at 1234567 on 2026-12-23T20:31:17Z ' + tag
        with mock.patch.object(core, '_check_freshness', return_value=''):
            text = self.save(Evidence=record)
        self.assertIn('Last evidence (saved): - Check passed (exit 0): python3 -m unittest', text)
        self.assertNotIn(tag, text)
        self.assertNotIn('[files-v1', resume.build(self.root, 'T-1'))
        self.assertIn(tag, core.task_read(self.root, 'T-1')['text'])

    def test_details_of_the_check_go_before_a_decision_does(self):
        passed = '- Check passed (exit 0): python3 -m pytest tests/test_totals.py at 0000000 on 2026-12-23T20:31:17Z'
        state = 'Last passing check (information only): python3 -m pytest tests/test_totals.py at 0000000, 1 commit and 1 file changed since; not verified now.'
        for decisions, size, line, shown in ((2, 20, state, False), (9, 20, state, False), (9, 20, '', True), (1, 70, state, False)):
            with self.subTest(decisions=decisions, state=bool(line)), mock.patch.object(core, '_check_freshness', return_value=line):
                self.tearDown(); self.setUp()
                text = self.save(decisions=decisions, size=size, Evidence=passed, step=words(20, 'step'))
                self.assertEqual('Last evidence (saved): - Check passed' in text, shown, text)  # without a state line it is all that names the check
                self.assertIn(line, text)
        proof = 'The bank answers in two seconds'  # evidence that is no check is no detail of one
        self.tearDown(); self.setUp()
        self.assertIn(proof, self.save(decisions=9, size=20, Evidence=proof))

    # --- always there ---

    def test_the_state_of_the_check_is_there_however_full_it_is(self):
        for decisions in (0, 1, 10):
            for size in (20, 60, 200):
                with self.subTest(decisions=decisions, size=size):
                    self.tearDown(); self.setUp()
                    for n in range(3): core.lesson_add(self.root, words(18, f'rule{n}x'), always=True)
                    text = self.save(decisions=decisions, size=40, step=words(45, 'step'), Blockers=words(20, 'block'),
                                     Do_not_redo=words(size, 't'), Evidence=words(30, 'proof') + '\n' + FAILED)
                    self.assertRegex(text, r'(?m)^Last recorded check failed')
                    for part in (words(45, 'step'), words(20, 'block')): self.assertIn(part, text)
                    self.assertTrue(self.rejected(text), text)
