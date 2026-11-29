"""The default workspace instruction block is concise without dropping safety rules."""
import unittest
from ws import core


class WorkspaceInstructionBudgetTests(unittest.TestCase):
    def test_workspace_instructions_remain_compact_and_actionable(self):
        text = (core.KIT / 'template/AGENTS.md').read_text(encoding='utf-8')
        self.assertLessEqual(len(text), 1700)
        for required in ('capture:false', 'ws task find', 'Next action', 'Blockers', 'Handoff',
                         'ws task new', 'ws claim', 'another', 'stop and ask', 'One writer',
                         'ws notices', 'only after', 'ws search', 'ws lesson search',
                         'ws remember', 'ws digest', 'ws run log', 'ws checkpoint',
                         'ws lesson add', 'ws feedback add', 'never include company',
                         'Never commit or push', 'Never discard', '/thinkbeforeact'):
            with self.subTest(required=required):
                self.assertIn(required, text)
