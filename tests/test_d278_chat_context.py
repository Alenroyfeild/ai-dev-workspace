import json

from test_ws import Base
from ws import core, resume


class ChatContextTests(Base):
    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'synthetic')

    def capture(self, said='Add a subtotal.', answer='Next step: write totals test.', n=1):
        path = self.root / f'chat-{n}.jsonl'
        path.write_text('\n'.join(map(json.dumps, [
            {'type': 'user', 'message': {'content': said}},
            {'type': 'assistant', 'message': {'content': [
                {'type': 'tool_use', 'name': 'Read'},
                {'type': 'text', 'text': answer}]}}])))
        self.assertTrue(core.capture_decisions(self.root, str(path)))

    def brief(self):
        before = core.task_path(self.root, 'T-1').read_bytes()
        text = core.brief(self.root, 'T-1')
        self.assertLessEqual(len(resume.brief_with_commands(self.root, text).split()), 280)
        self.assertEqual(core.task_path(self.root, 'T-1').read_bytes(), before)
        return text

    def test_only_chat_is_named_without_extra_check_line(self):
        self.capture()
        text = self.brief()
        self.assertIn('Chat context only (unverified)', text)
        self.assertNotIn('No check result recorded.', text)
        self.assertNotIn('See the task Handoff for captured constraint details.', text)
        self.assertIn('write totals test', text)

    def test_actual_constraints_remain_visible(self):
        self.capture('We decided: refunds use integer cents.')
        text = self.brief()
        self.assertIn('refunds use integer cents', text)
        self.assertIn('Chat context only (unverified)', text)
        self.assertNotIn('No check result recorded.', text)

    def test_explicit_next_decision_and_evidence_do_not_say_chat_only(self):
        self.capture()
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Write totals test.',
                        notes={'Evidence': 'Reviewed three invoices.'})
        core.remember(self.root, 'Keep integer cents.', 'T-1')
        text = self.brief()
        for fact in ('Write totals test.', 'Reviewed three invoices.', 'Keep integer cents.'):
            self.assertIn(fact, text)
        self.assertNotIn('Chat context only (unverified)', text)
        self.assertNotIn('No check result recorded.', text)

    def test_a_standing_rule_that_the_person_saved_is_not_chat(self):
        self.capture(); core.lesson_add(self.root, 'Totals are integer cents.', always=True)
        text = self.brief()
        self.assertIn('Standing rule: Totals are integer cents.', text)
        self.assertNotIn('Chat context only (unverified)', text)

    def test_real_recorded_failure_remains_visible_and_not_chat_only(self):
        self.capture()
        path = core.task_path(self.root, 'T-1')
        path.write_text(core.set_section(path.read_text(), 'Evidence',
                        '- Check failed (exit 1): python -m unittest at 1234567 on 2026-12-24T00:00:00Z'))
        text = self.brief()
        self.assertIn('python -m unittest', text)
        self.assertNotIn('No check result recorded.', text)
        self.assertNotIn('Chat context only (unverified)', text)

    def test_index_stays_with_multiple_chat_sessions(self):
        for n in range(1, 6):
            self.capture(f'We decided: line {n} uses integer cents.', n=n)
        text = self.brief()
        self.assertIn('Chat context only (unverified)', text)
        self.assertNotIn('No check result recorded.', text)
        self.assertIn('line 5 uses integer cents', text)
        self.assertIn('From chat (unverified)', text)

    def test_no_capture_keeps_existing_view(self):
        text = self.brief()
        self.assertNotIn('Chat context only (unverified)', text)
        self.assertNotIn('No check result recorded.', text)
