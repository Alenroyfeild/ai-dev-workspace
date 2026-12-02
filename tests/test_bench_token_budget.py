"""The default workspace instruction block is concise without dropping safety rules."""
import unittest
from ws import core


class WorkspaceInstructionBudgetTests(unittest.TestCase):
    def test_workspace_instructions_remain_compact_and_actionable(self):
        text = (core.KIT / 'template/AGENTS.md').read_text(encoding='utf-8')
        self.assertLessEqual(len(text), 1060)
        for required in ('capture:false', 'ws task find', 'Next action', 'Blockers', 'Handoff',
                         'ws task new', 'ws claim', 'foreign claim', 'stop and ask', '1 writer',
                         'ws notices', 'only after', 'ws search', 'ws lesson search',
                         'ws remember', 'ws digest', 'ws run log', 'ws checkpoint',
                         'ws lesson add', 'ws feedback add', 'no company/client',
                         'Never commit or push', 'preserve edits', '/thinkbeforeact'):
            with self.subTest(required=required):
                self.assertIn(required, text)

    def test_hooked_start_uses_brief_without_unconditional_commands(self):
        text = (core.KIT / 'template/AGENTS.md').read_text(encoding='utf-8')
        start = text.split('Nontrivial code:', 1)[0]
        self.assertIn('local claim', start)
        self.assertIn('skip find/show/claim', start)
        self.assertNotIn('Claim before changes: `ws claim <ID>`.', start)
        self.assertNotIn('Offer `ws notices` once;', start)
        self.assertNotIn('Before redoing, use `ws search', start)
        self.assertIn('if brief flags', start)
        self.assertIn('Redo/context gaps', start)
        self.assertIn("no hooks", start)
        self.assertIn('required without hooks.', start)
        self.assertIn('once without hooks', start)
        self.assertIn("local claim: skip find/show/claim", start)
        self.assertIn('ws task find', start)
        self.assertIn('ws claim', start)
        self.assertIn('foreign claim: stop and ask', start)

    def test_handoff_and_pickup_use_existing_brief_and_one_checkpoint(self):
        handoff = (core.KIT / 'skills/handoff/SKILL.md').read_text(encoding='utf-8')
        pickup = (core.KIT / 'skills/pickup/SKILL.md').read_text(encoding='utf-8')
        self.assertIn('one checkpoint per stop point', handoff)
        self.assertIn('only sections needed and missing from the brief', handoff)
        self.assertIn('Without an injected brief', handoff)
        self.assertIn('ask if the task is ambiguous', handoff)
        self.assertIn('only sections needed and missing from the brief', pickup)
        self.assertIn('Without an injected brief', pickup)

    def test_stop_rule_chains_one_checkpoint_only_after_changes(self):
        text = (core.KIT / 'template/AGENTS.md').read_text(encoding='utf-8')
        self.assertIn('nothing new: skip', text)
        self.assertIn('unless asked this turn', text)
        self.assertIn('install/apply only after yes', text)
        self.assertIn('<last>; ws checkpoint --status wip --next "..."', text)
        self.assertIn('if none ran, run once alone before stop', text)
        self.assertIn('append one checkpoint to last run/test', text)
        self.assertNotIn('never its own step', text)
        self.assertNotIn('&& ws checkpoint', text)
        self.assertIn('; not &&; also if failed/decisions only);done:', text)
        self.assertIn('done: --status done, no --next', text)
        self.assertIn('only logs >20 KB', text)
