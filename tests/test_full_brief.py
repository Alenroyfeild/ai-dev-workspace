"""One limit for the whole start text: what repeats goes first, then details; what not to try again keeps its reason."""
import re
import shlex
from unittest import mock

from test_ws import Base, run_ws
from ws import closed_followup, core, resume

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

    def test_the_way_to_the_older_decisions_has_its_characters(self):
        long = lambda count, name: ' '.join([name.capitalize()] + [name.ljust(13, 'x')] * (count - 1)) + '.'
        for size in range(40, 62, 2):  # the lines above leave fewer characters than the way needs
            for more in ('', 'yyyyyyy'):
                with self.subTest(size=size, more=len(more)):
                    self.tearDown(); self.setUp()
                    text = self.save(step=long(20, 'step'), decisions=3, size=30, mark='decisionword', Do_not_redo=long(size, 'tried')[:-1] + more + '.', Evidence='- ' + long(20, 'proof'))
                    self.assertNotIn('[truncated; more:', text)
                    self.assertIn(words(30, 'decisionword2x'), text)
                    if words(30, 'decisionword0x') not in text: self.assertIn(' older items: ws task show T-1 --item N)', text)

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
                     'Retry with approx. ' + long, 'Retry in `a. B` ' + long, 'Wait... Then ' + long,
                     'Never write `total = 1. Rest = 2` ' + long, 'The tool prints 3 lines. and then stops ' + long):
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
                command = 'To save your place: ws checkpoint T-1 --status in_progress --next '; ready = (f"{command}'{step}'\n", f'{command}"{step}"\n')  # Windows has double quotes
                self.assertTrue(any(line in text for line in (ready if size == 8 else [command + '"<exact next step>"\n'])), text)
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

    def test_the_brief_names_the_output_of_the_failed_run(self):
        run = lambda kind, command, second: f'- Check {kind} (exit {int(kind == "failed")}): {command} at 0000000 on 2026-12-23T20:31:{second}Z (full output: vault/Tasks/logs/T-1.check-{second}.txt)'
        for lines, named, other in (([run('failed', 'pytest', 11)], '11', ''), ([run('passed', 'ruff check', 11), run('failed', 'pytest', 12)], '12', ''), ([run('failed', 'pytest', 11), run('passed', 'pytest', 12)], '', '11'),
                                    ([run('failed', 'ruff check', 11), run('passed', 'pytest', 12)], '11', '12')):
            with self.subTest(lines=len(lines), named=named):
                state = 'Last passing check: pytest at 0000000, still current.' if other else 'Last recorded check failed: pytest; no passing check is recorded.'
                with mock.patch.object(core, '_check_freshness', return_value=state): self.tearDown(); self.setUp(); text = self.save(Evidence='\n'.join(lines))
                self.assertEqual(text.count('Output of the failed check: '), int(bool(named)), text)
                if named: self.assertIn(f'\nOutput of the failed check: vault/Tasks/logs/T-1.check-{named}.txt\n', text)
                if other: self.assertNotIn(f'check-{other}.txt', text); self.assertNotIn('Check failed', text)  # settled by the newer pass, so it is not the last evidence
        with mock.patch.object(core, '_check_freshness', return_value=''): self.tearDown(); self.setUp(); self.assertNotIn('Output of the failed check', self.save(Evidence=run('passed', 'pytest', 14)))

    def test_the_path_of_an_output_costs_no_decision(self):
        state = 'Last recorded check failed: pytest; no passing check is recorded.'
        for decisions, size in ((5, 34), (6, 28), (8, 32), (10, 16), (10, 20), (3, 20)):
            whole = []
            for path in ('', ' (full output: vault/Tasks/logs/T-1.check-11.txt)'):
                with mock.patch.object(core, '_check_freshness', return_value=state):
                    self.tearDown(); self.setUp(); text = self.save(decisions=decisions, size=size, step=words(20, 'step'), Evidence='- Check failed (exit 1): pytest at 0000000 on 2026-12-23T20:31:11Z' + path)
                self.assertIn(state, text); whole.append(sum(words(size, f'c{n}x') in text for n in range(decisions)))
            with self.subTest(decisions=decisions, size=size): self.assertEqual(*whole)

    def test_a_standing_rule_is_whole_or_it_can_say_the_opposite(self):
        rules = ('Never push on a Friday except for a repair that support asked for in writing', 'Tests only use the standard library and never the network, except the two in the folder live which are started by hand before a release')
        go = lambda n, word: 'Go' + f' {word}' * (n - 1) + '.'
        for name, step, decisions, size in (('short', go(20, 'on'), 0, 20), ('more than 400 characters', go(80, 'ahead'), 9, 20), ('more than 400 characters', go(75, 'ahead'), 12, 35), ('no room at all', go(130, 'on'), 9, 20)):
            with self.subTest(name=name, decisions=decisions):
                self.tearDown(); self.setUp()
                for rule in rules: core.lesson_add(self.root, rule, always=True)
                text = self.save(decisions=decisions, size=size, step=step, Blockers=words(30, 'blocker'), Do_not_redo=words(8, 'rejected'))
                shown = [l.removeprefix('Standing rule: ') for l in text.splitlines() if l.startswith('Standing rule: ')]
                whole = [l for l in shown if l in rules]; self.assertEqual((len(whole), shown.count(core.RULE_ELSEWHERE)), (1, 1) if 'no room' in name else (2, 0), text)
                self.assertIn('Next action: Go ', text); self.assertIn('Blockers: ' + words(30, 'blocker'), text)

    def test_a_next_step_holds_no_more_room_than_it_is_shown_with(self):
        rules = ('Never push on a Friday', 'Ask before a new package', 'Never touch the folder live', 'Amounts are cents', 'Tests first', 'No network in tests', 'Say it in simple words', 'Keep the old names')
        plan = ' we write the refund test for two items and then ask support about the rounding of the last cent before the page goes out'
        for count, decisions, size in ((100, 2, 60), (100, 12, 35), (160, 9, 20)):  # of 100 words about 80 are shown: 413 characters
            with self.subTest(count=count, decisions=decisions):
                self.tearDown(); self.setUp()
                for rule in rules: core.lesson_add(self.root, rule, always=True)
                text = self.save(decisions=decisions, size=size, step='Go ' + ' '.join((plan * 8).split()[:count - 1]) + '.', Blockers=words(40, 'b'), Do_not_redo=words(8, 'r'),
                                 Evidence='- Check failed (exit 1): ' + words(12, 'long') + ' at 0000000 on 2026-12-23T20:31:11Z')
                for rule in rules: self.assertIn('\nStanding rule: ' + rule + '\n', text)

    def test_a_long_rejected_approach_gives_way_before_the_newest_decision(self):
        for decisions, size, first in ((12, 60, 110), (6, 70, 98), (8, 30, 140), (3, 40, 128)):
            for rejected in range(first, first + 20, 2):  # the band in which it just fitted beside everything except the list of older items
                with self.subTest(decisions=decisions, size=size, rejected=rejected):
                    self.tearDown(); self.setUp()
                    text = self.save(decisions=decisions, size=size, step=words(14, 'step'), Do_not_redo=words(rejected, 'r'), Evidence='- Check failed (exit 1): pytest at 0000000 on 2026-12-23T20:31:11Z')
                    self.assertIn(words(size, f'c{decisions - 1}x'), text); self.assertIn('Do not redo: ', text); self.assertLess(len(text.split()), core.BRIEF_TOTAL_WORDS)

    def test_the_newest_decision_is_whole_whatever_else_is_long(self):
        proof, passed = '- ' + words(24, 'proof'), FAILED.replace('failed (exit 1)', 'passed (exit 0)').replace('totals', 'other')
        for decisions, size, step, wait, evidence, first in (  # each band of 24 words: the rejected approach fits, but not beside everything that stands before the decisions
                (1, 15, 4, 0, f'{FAILED}\n{proof}\n{passed}', 152), (1, 70, 44, 0, f'{FAILED}\n{proof}', 56), (1, 70, 20, 5, f'{proof}\n{FAILED}', 72), (1, 40, 12, 0, passed, 124),
                (2, 15, 4, 0, f'{proof}\n{passed}', 164), (2, 15, 20, 20, f'{proof}\n{FAILED}', 110), (2, 15, 44, 39, passed, 80), (4, 20, 110, 39, f'{passed}\n{FAILED}\n{proof}', 74)):
            for rejected in range(first, first + 24, 6):
                with self.subTest(decisions=decisions, size=size, step=step, wait=wait, rejected=rejected):
                    self.tearDown(); self.setUp()
                    text = self.save(step=words(step, 's'), decisions=decisions, size=size, Do_not_redo=words(rejected, 't'), Evidence=evidence, **({'Blockers': words(wait, 'w')} if wait else {}))
                    self.assertIn(words(size, f'c{decisions - 1}x'), text)
                    self.assertRegex(text, r'\nDo not redo: (T |1 saved; read before retrying: )')  # it gives way, but never without a word
                    if any(words(size, f'c{n}x') not in text for n in range(decisions)): self.assertIn('older items: ws task show T-1 --item N)', text)

    def test_what_gives_way_and_what_does_not(self):
        passed, mixed = '- Check passed (exit 0): pytest at 0000000 on 2026-12-23T20:31:17Z', '- ' + words(20, 'proof') + '\n' + FAILED
        whole, begins, named = words, lambda n, name: 'Raw requests failed. (more: ' + READ + ')', lambda n, name: '1 saved; read before retrying: ' + READ
        for sizes, mark, step, (count, name, shown), evidence, there in (
                ((40, 40, 40), 'reconciliation', 12, (90, 't', whole), mixed, []),  # the newest is longer than its line: nothing gives way, and it stands there once
                ((8, 8, 8, 8), 'c', 12, (120, 't', whole), mixed, [1, 2, 3]),  # the list would show one only
                ((8, 8, 40), 'c', 70, (90, 't', whole), '', [1, 2]),  # without the empty blocker placeholder, one more older decision fits whole
                ((40, 40, 40), 'c', 70, (90, 't', begins), '', [0, 1, 2]),
                ((20, 20, 20, 20), 'c', 110, (102, 't', begins), '', [0, 1, 2, 3]),  # the next step is shown with more than 45 words
                ((40, 40, 40), 'c', 70, (60, 'infrastructure', named), mixed, [1, 2]),
                ((8, 8, 8, 8), 'c', 12, (93, 'infrastructure', named), passed, [0, 1, 2, 3])):
            with self.subTest(sizes=sizes, mark=mark, step=step, rejected=count):
                self.tearDown(); self.setUp()
                for n, size in enumerate(sizes): core.remember(self.root, words(size, f'{mark}{n}x'), 'T-1')
                note = ('Raw requests failed. ' if shown is begins else '') + words(count, name)
                text = self.save(step=words(step, 's'), Do_not_redo=note, Evidence=evidence)
                self.assertEqual(self.rejected(text), 'Do not redo: ' + shown(count, name))
                self.assertEqual([n for n, size in enumerate(sizes) if words(size, f'{mark}{n}x') in text], there)
                if sizes == (8, 8, 40):
                    self.assertIn('Next action: ' + words(step, 's') + '\n', text)
                if name == 'infrastructure':
                    self.assertIn('Last evidence (saved):', text)
                self.assertEqual(text.count(f'{mark}{len(sizes) - 1}x1 '), 1)

    def test_little_room_shows_the_first_words_of_one_more_decision(self):
        text = self.save(decisions=4, size=40, step=words(4, 'step'), Do_not_redo=words(150, 't'))
        self.assertRegex(text, r'\n\[3\] Decision: C2x c2x1( c2x\d+)*…\n\(\+2 older items: ws task show T-1 --item N\)\n')

    def test_nothing_gives_way_to_a_decision_that_is_too_long_anyway(self):
        text = self.save(decisions=1, size=70, mark='reconciliation-of-', step=words(44, 'configuration'), Do_not_redo=words(20, 'infrastructure'), Evidence='- ' + words(35, 'acknowledgement'))
        self.assertIn('Do not redo: ' + words(20, 'infrastructure') + '\n', text)
        self.assertIn('Reconciliation-of-0x reconciliation-of-0x1 ', text)  # its beginning, and the way to the rest
        self.assertIn('\n[truncated: ws task show T-1]\n', text)

    def test_decisions_that_are_left_out_always_have_a_command(self):
        for decisions, size, step, rejected, wait, evidence in ((7, 8, 20, 90, 39, '- Check passed (exit 0): pytest at 0000000 on 2026-12-23T20:31:17Z'), (7, 8, 110, 90, 0, '- ' + words(20, 'proof') + '\n' + FAILED)):
            with self.subTest(decisions=decisions, step=step):
                self.tearDown(); self.setUp()
                text = self.save(step=words(step, 's'), decisions=decisions, size=size, Do_not_redo=words(rejected, 't'), Evidence=evidence, **({'Blockers': words(wait, 'w')} if wait else {}))
                self.assertNotIn(words(size, 'c0x'), text)
                self.assertIn(words(size, f'c{decisions - 1}x'), text)
                self.assertRegex(text, r'\n(\[truncated: ws task show T-1\]|\(\+\d+ older items: ws task show T-1 --item N\))\n')

    def test_a_closed_task_says_which_of_two_runs_failed(self):
        good = 'npx jest --runInBand -t "a refund of two items" src/cart src/tax --coverage false'; bad = 'npx tsc --noEmit -p . --strict true --skipLibCheck true --target es2022 --module node16'
        tag = f" [files-v1 {'a' * 64} checkout {'b' * 12}]"
        for kinds in (('passed', 'failed'), ('failed', 'passed'), ('failed', 'failed'), ('failed',)):
            with self.subTest(kinds=kinds):
                evidence = '\n'.join(f'- Check {kind} (exit {int(kind == "failed")}): {bad if kind == "failed" else good} at 0000000 on 2026-12-23T20:31:1{n}Z{tag}' for n, kind in enumerate(kinds))
                text = closed_followup.render(({'id': 'T-9', 'title': 'Pay'}, {'meta': {'claim_token': ''}, 'sections': {closed_followup.SECTION: 'Decided: cents.', 'Evidence': evidence}}))
                self.assertEqual(re.findall(r'Check (passed|failed)', text), list(kinds), text); self.assertNotIn('files-v1', text)
                if len(kinds) == 1: self.assertIn('--skipLibCheck true --target es2022', text)  # one run alone has all the room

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
        state = 'Last passing check (possibly outdated): python3 -m pytest tests/test_totals.py at 0000000, 1 commit and 1 file changed since; not verified now.'
        for decisions, size, line, shown in ((2, 20, state, False), (9, 20, state, False), (9, 20, '', True), (1, 70, state, False)):
            with self.subTest(decisions=decisions, state=bool(line)), mock.patch.object(core, '_check_freshness', return_value=line):
                self.tearDown(); self.setUp()
                text = self.save(decisions=decisions, size=size, Evidence=passed, step=words(20, 'step'))
                self.assertEqual('Last evidence (saved): - Check passed' in text, shown, text)  # without a state line it is all that names the check
                self.assertIn(line, text)
        proof = 'The bank answers in two seconds'  # evidence that is no check is no detail of one
        self.tearDown(); self.setUp()
        self.assertIn(proof, self.save(decisions=9, size=20, Evidence=proof))

    def test_a_receipt_of_an_old_check_says_that_it_is_an_earlier_one(self):
        command = 'python3 -m pytest ' + ' '.join(f'tests/test_{n}_totals_of_invoices.py' for n in range(12))  # too long for the state line, so its receipt stays
        shown = core._clean_command(command); self.assertTrue(shown.endswith('…'))
        for state, words_ in ((f'Last passing check (possibly outdated): {shown} at 1234567, 1 commit and 1 file changed since; not verified now.', 'Earlier check passed (exit 0)'),
                              ("Last passing check's commit is not in this repo; not verified.", 'Earlier check passed (exit 0)'),
                              (f'Last passing check: {shown} at 1234567, still current.', '- Check passed (exit 0)'), ('', '- Check passed (exit 0)')):
            with self.subTest(state=state[:40]), mock.patch.object(core, '_check_freshness', return_value=state):
                self.tearDown(); self.setUp()
                self.assertIn(f'Last evidence (saved): {"" if words_[0] == "-" else "- "}{words_}', self.save(Evidence=f'- Check passed (exit 0): {command} at 1234567 on 2026-12-23T20:31:17Z'))

    def test_a_newer_failure_beside_an_old_pass_keeps_its_own_words(self):
        state = 'Last passing check (possibly outdated): pytest at 1234567, the files now differ from the ones it tested; not verified now; the last recorded check failed: ruff check.'
        with mock.patch.object(core, '_check_freshness', return_value=state):
            text = self.save(decisions=2, Evidence='- Check passed (exit 0): pytest at 1234567 on 2026-12-23T20:31:17Z\n- Check failed (exit 1): ruff check at 1234567 on 2026-12-23T20:41:17Z')
        self.assertIn(state, text); self.assertNotIn('- Check passed (exit 0): pytest', text)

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
