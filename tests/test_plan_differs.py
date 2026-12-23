import json

from test_ws import Base
from ws import core


class PlanDiffersTests(Base):
    """The step the assistant said last against the saved next action: the brief warns only when they are two plans."""

    def brief(self, saved, said):
        core.claim(self.root, 'T-1', 'synthetic')
        core.checkpoint(self.root, 'T-1', 'in_progress', saved)
        path = self.root / 'said.jsonl'
        path.write_text(json.dumps({'type': 'assistant', 'message': {'content': [
            {'type': 'tool_use', 'name': 'Read'}, {'type': 'text', 'text': said}]}}))
        core.capture_decisions(self.root, str(path))
        return core.brief(self.root)

    def test_the_same_step_is_no_second_plan(self):
        said = 'Done so far.\n\n**Next step:** add the test `tests/test_a_1.py`.'
        for saved in ('Add the test tests/test_a_1.py', 'Add the test `tests/test_a_1.py`.',
                      'Add the test tests/test_a_1.py. Decided: amounts are stored in cents. Ruled out: plan B, it writes twice.',
                      'Add the test tests/test_a_1.py\nDecided: amounts are stored in cents.'):
            with self.subTest(saved=saved):
                brief = self.brief(saved, said)
                self.assertNotIn(core.PLAN_WARNING, brief)
                self.assertIn('Captured next step (unverified): Next step: add the test', brief)

    def test_another_step_still_warns(self):
        for saved, said in (('Do not deploy the api.', 'Next step: deploy the api.'),
                            ('Write the docs. Add the test tests/test_a.py.', 'Next step: add the test tests/test_a.py.'),
                            ('Delete the cache. Wait, do not: it holds user data.', 'Next step: delete the cache.'),
                            ('Merge the PR.\nBlocked: do not merge until CI passes.', 'Next step: merge the PR.'),
                            ('Deploy the api. Only after Bob approves.', 'Next step: deploy the api.'),
                            ('Ship it to e.g. staging only.', 'Next step: ship it to e.g. production.'),
                            ('Remove *.pyc files.', 'Next step: remove .pyc files.'),
                            ('Write the docs. Add the test. Decided: cents.', 'Next step: write the docs.'),
                            ('Add the test tests/test_a.py.', 'Next step: add the test tests/test_a.py with limit 5.'),
                            ('Add the test tests/test_a.py with limit 5. Decided: cents.', 'Next step: add the test `tests/test_a.py`.')):
            with self.subTest(saved=saved):
                self.assertIn(core.PLAN_WARNING, self.brief(saved, said))
