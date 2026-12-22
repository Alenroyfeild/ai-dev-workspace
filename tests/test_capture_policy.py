"""Conservative recognition and unverified failure context, not a new user authority."""
import json
from ws import core, capture_policy
from test_ws import Base


class CapturePolicyTests(Base):
    def test_shape_not_a_keyword(self):
        cases = {
            'We must preserve public API compatibility.': True,
            'The schema field has to stay stable.': True,
            'Also: always log rejections.': True,
            'Also: what if we always log rejections?': False,
            'Also: maybe use another service.': False,
            'Use the existing decoder instead of a new one.': True,
            "Let's go with independent queues.": True,
            'The documentation says we must replace our parser.': False,
            'What happens if we always retry writes?': False,
            'I only have five minutes before lunch.': False,
            'We have not decided to change the parser.': False,
            'Actually, my coffee is cold.': False,
            'Please show me the next question.': False,
        }
        for phrase, expected in cases.items():
            with self.subTest(phrase=phrase):
                self.assertEqual(capture_policy.selected(phrase), expected)

    def test_rejected_requires_reported_outcome_and_not_hypothetical(self):
        cases = {
            'The raw request approach wrote each record twice.': True,
            'I tried a resource lock; it deadlocked in tests.': True,
            'The old callback approach produced duplicate events.': True,
            'The raw request approach might fail on retries.': False,
            'The example describes a failed request approach.': False,
            'The old loop failed, but I did not try it.': False,
            'The lock approach has never failed.': False,
            'The guide says the old callback approach failed.': False,
        }
        for phrase, expected in cases.items():
            with self.subTest(phrase=phrase):
                self.assertEqual(bool(capture_policy.rejected(phrase)), expected)

    def test_failure_retained_separately_after_next_user_turn(self):
        self.assertTrue(core.claim(self.root, 'T-1', 'fixture'))
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Keep the saved next step.')
        text = self.root / 'synthetic.jsonl'
        decisions = [
            {'type': 'user', 'message': {'content': 'Use the existing decoder instead of a new one.'}},
            {'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'name': 'Edit'}]}},
            {'type': 'assistant', 'message': {'content': 'The old callback approach produced duplicate events.'}},
            {'type': 'user', 'message': {'content': 'Thanks for the update.'}},
            {'type': 'assistant', 'message': {'content': 'Next step: check the fixture.'}},
        ]
        text.write_text('\n'.join(json.dumps(r) for r in decisions))
        self.assertTrue(core.capture_decisions(self.root, str(text), task_id='T-1'))
        record = core.task_read(self.root, 'T-1', ['Next action', 'Handoff'])['sections']
        brief = core.brief(self.root, 'T-1')
        self.assertIn('existing decoder', record['Handoff'])
        self.assertIn('Reported failed approach (unverified): The old callback approach produced duplicate events.', brief)
        self.assertEqual(record['Next action'], 'Keep the saved next step.')
        self.assertNotIn('Thanks for the update', record['Handoff'])
        self.assertIn('Captured next step (unverified):', brief)
