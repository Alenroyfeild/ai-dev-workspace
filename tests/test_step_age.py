"""The brief states when the next step was saved before the newest decision or the last passed check. A fact, no judgement: the step can still be right."""
import datetime
import sys
from unittest import mock
from test_ws import Base
from ws import answers, check, core

START = datetime.datetime(2026, 12, 24, 9, tzinfo=datetime.timezone.utc)
LINE = 'Next action saved '


class StepAgeTests(Base):
    def at(self, minutes): return mock.patch.object(core, 'now', return_value=(START + datetime.timedelta(minutes=minutes)).isoformat())

    def setUp(self):
        super().setUp()
        with self.at(0):
            core.claim(self.root, 'T-1', 'fixture')
            core.checkpoint(self.root, 'T-1', 'in_progress', 'Add zero quantity test')

    def decide(self, minutes, text='Store amounts as integer cents'):
        with self.at(minutes): core.remember(self.root, text, 'T-1')

    def passed(self, minutes, kind='passed (exit 0)'):
        at = (START + datetime.timedelta(minutes=minutes)).strftime('%Y-%m-%dT%H:%M:%SZ')
        path = core.task_path(self.root, 'T-1'); raw = path.read_text(encoding='utf-8')
        old = core.section(raw, 'Evidence'); path.write_text(core.set_section(raw, 'Evidence', f'{old}\n- Check {kind}: make test at no repo on {at}'), encoding='utf-8')

    def meta(self): return core.parse_meta(core.task_path(self.root, 'T-1').read_text(encoding='utf-8'))

    def brief(self):
        text = core.brief(self.root, 'T-1')
        self.assertLessEqual(len(text.split()), core.BRIEF_TOTAL_WORDS)
        return text.splitlines()

    def line(self): return next((l for l in self.brief() if l.startswith(LINE)), '')

    def test_a_newer_decision(self):
        self.decide(130)
        lines = self.brief(); at = lines.index('Next action saved 2 h before the newest decision; check that it still fits.')
        self.assertEqual(lines[at - 1], 'Next action: Add zero quantity test')

    def test_a_newer_passed_check(self):
        self.passed(59)
        self.assertEqual(self.line(), '')
        self.passed(60)
        self.assertEqual(self.line(), 'Next action saved 1 h before the last passed check.')

    def test_decision_boundary_is_one_hour(self):
        self.decide(59)
        self.assertEqual(self.line(), '')
        self.decide(60, 'Keep labels stable')
        self.assertEqual(self.line(), 'Next action saved 1 h before the newest decision; check that it still fits.')

    def test_the_last_of_several_passed_checks_counts(self):
        self.passed(45); self.passed(180)
        self.assertEqual(self.line(), 'Next action saved 3 h before the last passed check.')

    def test_the_newer_of_both_is_named(self):
        self.decide(60); self.passed(180)
        self.assertEqual(self.line(), 'Next action saved 3 h before the last passed check.')
        self.decide(60 * 24 * 3)  # the same decision again saves nothing
        self.assertEqual(self.line(), 'Next action saved 3 h before the last passed check.')
        self.decide(60 * 24 * 3, 'Keep rounded labels')
        self.assertEqual(self.line(), 'Next action saved 3 days before the newest decision; check that it still fits.')

    def test_silent_when_there_is_nothing_to_say(self):
        self.assertEqual(self.line(), '')
        self.decide(9); self.assertEqual(self.line(), '')  # the same stretch of work
        self.passed(300, 'failed (exit 1)'); self.assertEqual(self.line(), '')

    def test_a_new_step_ends_it(self):
        self.decide(130); self.assertTrue(self.line())
        with self.at(140): core.checkpoint(self.root, 'T-1', 'in_progress', 'Add negative quantity test')
        self.assertEqual(self.line(), '')

    def test_the_same_step_saved_again_counts_as_new(self):
        self.decide(130)
        with self.at(140): core.checkpoint(self.root, 'T-1', 'in_progress', 'Add zero quantity test')
        self.assertEqual(self.line(), '')

    def test_a_check_keeps_the_time_of_the_step_unless_it_names_one(self):
        before = self.meta()['next_at']
        with self.at(80): check.run(self.root, 'T-1', [sys.executable, '-c', 'pass'])
        self.assertEqual((self.meta()['next_at'], self.meta()['checkpoint_at'] == before), (before, False))
        self.assertEqual(self.line(), 'Next action saved 1 h before the last passed check.')
        with self.at(90): check.run(self.root, 'T-1', [sys.executable, '-c', 'pass'], next_action='Add negative quantity test')
        self.assertNotEqual(self.meta()['next_at'], before)
        self.assertEqual(self.line(), '')

    def test_a_record_without_the_time_or_with_a_damaged_one_says_nothing(self):
        self.decide(130); path = core.task_path(self.root, 'T-1'); raw = path.read_text(encoding='utf-8')
        saved = f"next_at: {self.meta()['next_at']}"; self.assertIn(saved, raw)
        for other in ('', 'next_at: soon\n', 'next_at: 2026-12-24\n'):
            with self.subTest(other=other):
                path.write_text(raw.replace(saved + '\n', other), encoding='utf-8')
                self.assertEqual(self.line(), '')

    def test_a_step_that_ws_0_4_or_a_person_wrote_later_has_no_time(self):
        """An older version saves its own step and keeps the unknown fields: the old time must not be told about the new step."""
        path = core.task_path(self.root, 'T-1'); raw = path.read_text(encoding='utf-8')
        path.write_text(core.set_section(raw, 'Next action', 'Add negative quantity test'), encoding='utf-8')
        self.decide(130)
        self.assertIn('Next action: Add negative quantity test', self.brief()); self.assertEqual(self.line(), '')

    def test_a_private_part_of_the_step_leaves_no_trace(self):
        marks = []
        for secret in ('one', 'two'):
            with self.at(5): core.checkpoint(self.root, 'T-1', 'in_progress', f'Call the client <private>{secret}</private>')
            marks.append(self.meta()['next_mark'])
        self.assertEqual(marks[0], marks[1])
        self.decide(130); self.assertEqual(self.line(), 'Next action saved 2 h before the newest decision; check that it still fits.')

    def test_a_finished_task_without_a_step_says_nothing(self):
        with self.at(100): core.checkpoint(self.root, 'T-1', 'done')
        self.decide(300)
        self.assertEqual(self.line(), '')

    def test_a_full_brief_goes_without_it(self):
        """Every length of a long decision, so that the brief is full to the last word in some of them."""
        path = core.task_path(self.root, 'T-1'); self.decide(130, 'Rule'); raw = path.read_text(encoding='utf-8'); seen = set()
        for words in range(1, 420, 3):
            text = core.set_section(core.set_section(raw, 'Handoff', 'Decision: ' + 'a ' * words), 'Blockers', 'b ' * 60)
            path.write_text(core.set_section(text, 'Do not redo', '\n'.join(f'- c{n} ' + 'c ' * 12 for n in range(8))), encoding='utf-8')
            shown = self.brief(); seen.add(any(l.startswith(LINE) for l in shown))
        self.assertEqual(seen, {True, False})

    def test_the_limit_in_characters_holds_too(self):
        line = 'Next action saved 2 h before the newest decision; check that it still fits.'; step = 'Next action: Add zero quantity test\n'
        for left, there in ((len(line) + 2, True), (len(line) + 1, False)):
            text = step + 'x' * (answers.LIMIT - left - len(step))
            with self.subTest(left=left):
                shown = core._place_step_behind(text, line, 500)
                self.assertEqual((line in shown, len(shown) < answers.LIMIT), (there, True))

    def test_it_never_costs_another_line(self):
        for n in range(14):
            self.decide(200 + n, f'Rule {n}: ' + ' '.join(['keep the expected receipt amount'] * (n % 5 + 1)))
            path = core.task_path(self.root, 'T-1'); raw = path.read_text(encoding='utf-8')
            with self.subTest(decisions=n + 1):
                shown = self.brief()
                path.write_text(raw.replace(f"next_at: {self.meta()['next_at']}\n", ''), encoding='utf-8')
                self.assertEqual([l for l in shown if not l.startswith(LINE)], self.brief())
            path.write_text(raw, encoding='utf-8')
