"""The default workspace instruction block is concise without dropping safety rules."""
import unittest
from ws import core


class WorkspaceInstructionBudgetTests(unittest.TestCase):
    def test_workspace_instructions_remain_compact_and_actionable(self):
        text = (core.KIT / 'template/AGENTS.md').read_text(encoding='utf-8')
        self.assertLessEqual(len(text), 1000)
        self.assertIn('Offer `ws feedback add`', text)
        for required in ('capture:false', 'ws task find', 'Next action', 'Blockers', 'Handoff',
                         'ws task new', 'ws claim', 'foreign claim', 'stop and ask', 'one writer per checkout',
                         'ws notices', 'only after yes', 'go straight to work', 'ws resume',
                         'search only if the gap remains',
                         'ws remember', 'ws digest', 'ws run log', 'ws checkpoint',
                         'ws lesson add', 'ws feedback add', 'company/client details',
                         'Never commit or push', 'Preserve edits', '/thinkbeforeact'):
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
        self.assertIn('when the brief asks', start)
        self.assertIn('task, exact Next action and evidence', start)
        self.assertIn('search only if the gap remains', start)
        self.assertIn('Without hooks', start)
        self.assertIn('check once', start)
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
        self.assertIn('Task+exact Next action+evidence', template)
        self.assertIn('go straight to work', template)
        self.assertIn('Gap/conflict', template)
        self.assertIn('one scoped `ws resume ID`', template)
        self.assertIn('search only if gap stays', template)

    def test_hookless_sessions_get_lessons_and_brief_claim_skips_lookups(self):
        template = (core.KIT / 'template/AGENTS.md').read_text(encoding='utf-8')
        self.assertIn('Brief/local claim: skip find/show/claim', template)
        self.assertIn('else ws task new;then ws resume ID', template)
        for name in ('pickup', 'handoff'):
            text = (core.KIT / f'skills/{name}/SKILL.md').read_text(encoding='utf-8')
            self.assertNotIn('to read that section', text)
            self.assertIn('use one scoped `ws resume [ID]`;', text)

    def test_stop_rule_chains_one_checkpoint_only_after_changes(self):
        text = (core.KIT / 'template/AGENTS.md').read_text(encoding='utf-8')
        self.assertIn('nothing changed', text)
        self.assertIn('unless asked this turn', text)
        self.assertIn('Install or apply only after yes', text)
        self.assertIn('ws check [--next "..."] -- <test>', text)
        self.assertIn('`--` separates ws options from the test command', text)
        self.assertIn('safe to repeat', text)
        self.assertIn('failure saves `in_progress`', text)
        self.assertIn('`[<test> &&] ws checkpoint --status done`', text)
        self.assertIn('mistakes with `ws lesson add`', text)
