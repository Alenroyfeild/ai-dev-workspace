"""A session in which nobody named a constraint does not point to constraint details that do not exist."""
import json

from test_ws import Base
from ws import core

POINTER = 'captured constraint details'


class NothingSaidTests(Base):
    def setUp(self):
        super().setUp(); core.claim(self.root, 'T-1', 'synthetic'); core.checkpoint(self.root, 'T-1', 'in_progress', 'Go on.')

    def session(self, *said):
        path = self.root / 'session.jsonl'; entries = [{'type': 'user', 'message': {'content': text}} for text in said]
        entries.append({'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'name': 'Edit'}, {'type': 'text', 'text': 'Changed one file.'}]}})
        path.write_text('\n'.join(map(json.dumps, entries)), encoding='utf-8'); self.assertTrue(core.capture_decisions(self.root, str(path), 'claude'))
        return core.brief(self.root, 'T-1')

    def test_an_ordinary_request_gives_no_pointer_to_details(self):
        for said in ('Add a login form.', 'Fix the typo in the title.\nThanks'):
            with self.subTest(said):  # a new workspace each time: the same trace is saved only once
                self.tearDown(); self.setUp(); text = self.session(said); self.assertNotIn(POINTER, text); self.assertNotIn('User constraints', text)
                self.assertIn('Captured next step (unverified): Changed one file.', text); self.assertIn('Next action: Go on.', text)

    def test_a_named_constraint_is_still_shown(self):
        text = self.session('Add a login form.', 'Do not use Redis here.')
        self.assertIn('Do not use Redis here.', text); self.assertNotIn(POINTER, text)

    def test_a_constraint_that_has_no_room_still_points_to_the_record(self):
        text = self.session('Do not use ' + ' '.join(f'package{n}' for n in range(140)) + '.')
        self.assertTrue(POINTER in text or 'package0' in text, text)
