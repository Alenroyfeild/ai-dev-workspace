"""The default workspace instruction block is concise without dropping safety rules."""
import unittest
from ws import core


class WorkspaceInstructionBudgetTests(unittest.TestCase):
    def test_workspace_instructions_remain_compact_and_actionable(self):
        text = (core.KIT / 'template/AGENTS.md').read_text(encoding='utf-8')
        self.assertLessEqual(len(text), 1051)  # 959 chars of rules + the 92-char 'Plain words: <URL>' pointer line
        self.assertIn('offer ws feedback add', text)
        for required in ('capture:false', 'ws task find', 'Next action', 'Blockers', 'Handoff',
                         'ws task new', 'ws claim', 'foreign claim', 'stop and ask', '1 writer',
                         'ws notices', 'only after', 'go straight to work', 'ws resume ID',
                         'search only if',
                         'ws remember', 'ws digest', 'ws run log', 'ws checkpoint',
                         'ws lesson add', 'ws feedback add', 'no company/client',
                         'Never commit or push', 'preserve edits', '/thinkbeforeact'):
            with self.subTest(required=required):
                self.assertIn(required, text)

    def test_block_points_to_the_readable_rules_page(self):
        text = (core.KIT / 'template/AGENTS.md').read_text(encoding='utf-8')
        self.assertIn('https://github.com/Alenroyfeild/ai-dev-workspace/blob/main/docs/AGENT-RULES.md', text)
        page = (core.KIT / 'docs/AGENT-RULES.md').read_text(encoding='utf-8')
        for line in text.splitlines()[:-1]:  # every shorthand line is spelled out on the page
            self.assertIn(line.split(':')[0].split(' ')[0].split('/')[0], page)
        for command in ('ws task find', 'ws task new', 'ws resume ID', 'ws claim', 'ws remember', 'ws digest', 'ws run log',
                        'ws check', 'ws checkpoint --status done', 'ws lesson add', 'ws feedback add', 'capture: false',
                        '/thinkbeforeact', 'stop and ask'):
            with self.subTest(command=command):
                self.assertIn(command, page)

    def test_hooked_start_uses_brief_without_unconditional_commands(self):
        text = (core.KIT / 'template/AGENTS.md').read_text(encoding='utf-8')
        start = text.split('Nontrivial code:', 1)[0]
        self.assertIn('local claim', start)
        self.assertIn('skip find/show/claim', start)
        self.assertNotIn('Claim before changes: `ws claim <ID>`.', start)
        self.assertNotIn('Offer `ws notices` once;', start)
        self.assertNotIn('Before redoing, use `ws search', start)
        self.assertIn('if brief flags', start)
        self.assertIn('Task+exact Next action+evidence', start)
        self.assertIn('search only if', start)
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
        self.assertIn('active task, exact next action and evidence', pickup)
        self.assertIn('go straight to work', pickup)
        self.assertIn('one scoped `ws resume [ID]`', pickup)
        self.assertIn('search lessons or the vault only if that read leaves a relevant gap', pickup)
        self.assertIn('Without an injected brief', pickup)
        self.assertIn('MCP `brief` is an alternative only when configured', pickup)
        self.assertIn("Save this session's verified state", handoff)
        self.assertIn('If the task ID is unknown, run one `ws resume` first.', handoff)
        self.assertNotIn('go straight to work', handoff)
        self.assertNotIn('MCP `brief`', handoff)

    def test_complete_brief_goes_straight_to_work_before_lookup(self):
        template = (core.KIT / 'template/AGENTS.md').read_text(encoding='utf-8')
        pickup = (core.KIT / 'skills/pickup/SKILL.md').read_text(encoding='utf-8')
        handoff = (core.KIT / 'skills/handoff/SKILL.md').read_text(encoding='utf-8')
        for phrase in ('active task, exact next action and evidence', 'go straight to work',
                       'a named field is missing or conflicting', 'one scoped `ws resume [ID]`',
                       'search lessons or the vault only if that read leaves a relevant gap'):
            self.assertIn(phrase, pickup)
        self.assertIn("Save this session's verified state", handoff)
        self.assertNotIn('active task, exact next action and evidence', handoff)
        self.assertNotIn('go straight to work', handoff)
        self.assertIn('If the task ID is unknown, run one `ws resume` first.', handoff)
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
        self.assertIn('use one scoped `ws resume [ID]`;',
                      (core.KIT / 'skills/pickup/SKILL.md').read_text(encoding='utf-8'))
        handoff = (core.KIT / 'skills/handoff/SKILL.md').read_text(encoding='utf-8')
        self.assertIn('If the task ID is unknown, run one `ws resume` first.', handoff)
        self.assertNotIn('one scoped `ws resume [ID]`', handoff)

    def test_stop_rule_chains_one_checkpoint_only_after_changes(self):
        text = (core.KIT / 'template/AGENTS.md').read_text(encoding='utf-8')
        self.assertIn('nothing new: skip', text)
        self.assertIn('unless asked this turn', text)
        self.assertIn('install/apply only after yes', text)
        self.assertIn('ws check [--next "..."] -- <test>', text)
        self.assertIn('failure=wip', text)
        self.assertNotIn('&& ws checkpoint', text)
        self.assertIn('objective met: `[<test> &&] ws checkpoint --status done`', text)
