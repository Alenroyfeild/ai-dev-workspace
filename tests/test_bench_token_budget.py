"""The default workspace instruction block is concise without dropping safety rules."""
import unittest
from ws import core


class WorkspaceInstructionBudgetTests(unittest.TestCase):
    def test_workspace_instructions_remain_compact_and_actionable(self):
        text = (core.KIT / 'template/AGENTS.md').read_text(encoding='utf-8')
        self.assertLessEqual(len(text), 2150)
        for required in ('capture:false', 'ws task find', 'Next action', 'Blockers', 'Handoff',
                         'ws task new', 'ws claim', 'another', 'stop and ask', 'One writer',
                         'ws notices', 'only after', 'ws search', 'ws lesson search',
                         'ws remember', 'ws digest', 'ws run log', 'ws checkpoint',
                         'ws lesson add', 'ws feedback add', 'never include company',
                         'Never commit or push', 'Never discard', '/thinkbeforeact'):
            with self.subTest(required=required):
                self.assertIn(required, text)

    def test_hooked_start_uses_brief_without_unconditional_commands(self):
        text = (core.KIT / 'template/AGENTS.md').read_text(encoding='utf-8')
        start = text.split('## Start of a session', 1)[1].split('## While working', 1)[0]
        self.assertIn('If the session-start brief was injected', start)
        self.assertIn('claimed in this workspace', start)
        self.assertIn('do not repeat task find, task show or claim', start)
        self.assertNotIn('Claim before changes: `ws claim <ID>`.', start)
        self.assertNotIn('Offer `ws notices` once;', start)
        self.assertNotIn('Before redoing, use `ws search', start)
        self.assertIn('only if the brief says notices exist', start)
        self.assertIn('before redoing work or when the brief lacks needed context', start)
        self.assertIn('Without hooks', start)
        self.assertIn('Without hooks, search before redoing work.', start)
        self.assertIn('without hooks offer once', start)
        self.assertIn("unless the brief confirms this task's local claim", start)
        self.assertIn('ws task find', start)
        self.assertIn('ws claim', start)
        self.assertIn('another machine/person: stop and ask', start)

    def test_handoff_and_pickup_use_existing_brief_and_one_checkpoint(self):
        handoff = (core.KIT / 'skills/handoff/SKILL.md').read_text(encoding='utf-8')
        pickup = (core.KIT / 'skills/pickup/SKILL.md').read_text(encoding='utf-8')
        self.assertIn('one checkpoint per stop point', handoff)
        self.assertIn('only sections needed and missing from the brief', handoff)
        self.assertIn('Without an injected brief', handoff)
        self.assertIn('ask if the task is ambiguous', handoff)
        self.assertIn('only sections needed and missing from the brief', pickup)
        self.assertIn('Without an injected brief', pickup)
