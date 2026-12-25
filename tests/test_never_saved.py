"""Somebody who never saves anything: the step that the last session named stays in the brief, however many sessions there were."""
import json

from test_ws import Base
from ws import core

DAYS = (('Use integer cents for totals.', 'add a totals test'), ('Decision: refunds use positive cents.', 'add a refund test'),
        ('Do not use floats anywhere.', 'add a tax example'), ('Why is the invoice label empty?', 'inspect the invoice label'),
        ('Always show the invoice ID first.', 'add an invoice label test'))


class NeverSavedTests(Base):
    def session(self, number, said, step):
        path = self.root / f'day{number}.jsonl'
        rows = [{'type': 'user', 'message': {'content': said}},
                {'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'name': 'Read'}, {'type': 'text', 'text': f'Done. Next step: {step}.'}]}}]
        path.write_text('\n'.join(map(json.dumps, rows)), encoding='utf-8')
        core.capture_decisions(self.root, str(path), session_id=f'day{number}')
        return core.brief(self.root)

    def test_the_last_named_step_stays_and_nothing_is_called_saved(self):
        core.claim(self.root, 'T-1', 'synthetic')
        for number, (said, step) in enumerate(DAYS, 1):
            with self.subTest(day=number):
                brief = self.session(number, said, step)
                self.assertIn(f'Captured next step (unverified): Next step: {step}', brief)
                self.assertIn('Next action: Not saved yet.', brief)
                self.assertNotIn(core.PLAN_WARNING, brief)
                self.assertEqual(brief.count(step), 1); self.assertLess(len(brief.split()), core.BRIEF_WORDS)
        self.assertIn('Always show the invoice ID first', brief); self.assertIn('Do not use floats', brief); self.assertIn('refunds use positive cents', brief)

    def test_a_saved_step_keeps_the_brief_as_it_was(self):
        core.claim(self.root, 'T-1', 'synthetic'); core.checkpoint(self.root, 'T-1', 'in_progress', 'Write the docs.')
        for number, (said, step) in enumerate(DAYS, 1): brief = self.session(number, said, step)
        self.assertIn('Next action: Write the docs.', brief); self.assertIn(core.PLAN_WARNING, brief)
        self.assertNotIn('Captured next step (unverified):', brief)  # it stands with its session

    def test_what_somebody_saved_comes_first(self):
        core.claim(self.root, 'T-1', 'synthetic')
        words = lambda name, count: ' '.join(f'{name}{n}' for n in range(count))
        saved = [f'Use {words(name, 34)}' for name in ('a', 'b', 'c', 'd')]
        for text in saved: core.remember(self.root, text, 'T-1')
        path = core.existing_task_path(self.root, 'T-1')
        path.write_text(core.set_section(path.read_text(encoding='utf-8'), 'Do not redo', f'- Tried {words("r", 20)}'), encoding='utf-8')
        brief = self.session(1, 'Always show the invoice ID first.', words('step', 36))
        self.assertIn(saved[-1], brief); self.assertIn('Do not redo: Tried r0 r1', brief); self.assertLess(len(brief.split()), core.BRIEF_TOTAL_WORDS)
        without = core.brief(self.root) if 'Captured next step' not in brief else ''
        for text in saved: self.assertIn(' '.join(text.split()[:5]), without or brief)

    def test_the_step_takes_no_room_that_a_saved_decision_needs(self):
        words = lambda name, count: ' '.join(f'{name}{n}' for n in range(count))
        for sizes, tried, step, there in (((47, 24, 55, 30), (), 34, True), ((36, 43, 37, 36), (10,), 33, False)):  # with 15 words of the step, and without it
            with self.subTest(sizes=sizes):
                self.tearDown(); self.setUp(); core.claim(self.root, 'T-1', 'synthetic'); saved = [f'Use {words(name, count)}' for name, count in zip('abcd', sizes)]
                for text in saved: core.remember(self.root, text, 'T-1')
                path = core.existing_task_path(self.root, 'T-1')
                if tried: path.write_text(core.set_section(path.read_text(encoding='utf-8'), 'Do not redo', f'- Tried {words("r", tried[0])}'), encoding='utf-8')
                brief = ' '.join(self.session(1, 'Always show the invoice ID first.', words('step', step)).split()); self.assertEqual('Captured next step (unverified):' in brief, there)
                for text in saved: self.assertIn(text, brief)
