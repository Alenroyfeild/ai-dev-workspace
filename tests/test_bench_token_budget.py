"""The default workspace instruction block is concise without dropping safety rules."""
import unittest
from ws import core


class WorkspaceInstructionBudgetTests(unittest.TestCase):
    def test_workspace_instructions_remain_compact_and_actionable(self):
        text = (core.KIT / 'template/AGENTS.md').read_text(encoding='utf-8')
        self.assertLessEqual(len(text), 1000)
        for required in ('capture:false', 'ws task find', 'Next action', 'Blockers', 'Handoff',
                         'ws task new', 'ws claim', 'foreign claim', 'stop and ask', '1 writer',
                         'ws notices', 'only after', 'go straight to work', 'ws resume ID',
                         'lesson/search only if',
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
        self.assertIn('Active task+exact Next action+evidence', start)
        self.assertIn('lesson/search only if', start)
        self.assertIn('No hooks', start)
        self.assertIn('once without hooks', start)
        self.assertIn("local claim: skip find/show/claim", start)
        self.assertIn('ws task find', start)
        self.assertIn('ws claim', start)
        self.assertIn('foreign claim: stop and ask', start)

    def test_handoff_and_pickup_use_existing_brief_and_one_checkpoint(self):
        handoff = (core.KIT / 'skills/handoff/SKILL.md').read_text(encoding='utf-8')
        pickup = (core.KIT / 'skills/pickup/SKILL.md').read_text(encoding='utf-8')
        self.assertIn('one checkpoint per stop point', handoff)
        self.assertIn('active task, exact next action and evidence', handoff)
        self.assertIn('go straight to work', handoff)
        self.assertIn('one scoped `ws resume [ID]`', handoff)
        self.assertIn('search lessons or the vault only if that read leaves a relevant gap', handoff)
        self.assertIn('Without an injected brief', handoff)
        self.assertIn('MCP `brief` is an alternative only when configured', handoff)
        self.assertIn('ask if the task is ambiguous', handoff)
        self.assertIn('active task, exact next action and evidence', pickup)
        self.assertIn('go straight to work', pickup)
        self.assertIn('one scoped `ws resume [ID]`', pickup)
        self.assertIn('search lessons or the vault only if that read leaves a relevant gap', pickup)
        self.assertIn('Without an injected brief', pickup)
        self.assertIn('MCP `brief` is an alternative only when configured', pickup)

    def test_complete_brief_goes_straight_to_work_before_lookup(self):
        template = (core.KIT / 'template/AGENTS.md').read_text(encoding='utf-8')
        pickup = (core.KIT / 'skills/pickup/SKILL.md').read_text(encoding='utf-8')
        handoff = (core.KIT / 'skills/handoff/SKILL.md').read_text(encoding='utf-8')
        for text in (pickup, handoff):
            with self.subTest(text=text[:20]):
                self.assertIn('active task, exact next action and evidence', text)
                self.assertIn('go straight to work', text)
                self.assertIn('a named field is missing or conflicting', text)
                self.assertIn('one scoped `ws resume [ID]`', text)
                self.assertIn('search lessons or the vault only if that read leaves a relevant gap', text)
        self.assertIn('Active task+exact Next action+evidence', template)
        self.assertIn('go straight to work', template)
        self.assertIn('Named gap/conflict', template)
        self.assertIn('one scoped `ws resume ID`', template)
        self.assertIn('lesson/search only if gap remains', template)

    def test_stop_rule_chains_one_checkpoint_only_after_changes(self):
        text = (core.KIT / 'template/AGENTS.md').read_text(encoding='utf-8')
        self.assertIn('nothing new: skip', text)
        self.assertIn('unless asked this turn', text)
        self.assertIn('install/apply only after yes', text)
        self.assertIn('ws check [--next "..."] -- <last>', text)
        self.assertIn('failure=wip', text)
        self.assertNotIn('&& ws checkpoint', text)
        self.assertIn('done: explicit `ws checkpoint --status done`', text)
