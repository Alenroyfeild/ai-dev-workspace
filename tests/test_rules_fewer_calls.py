"""Rules and the claim note must not prompt extra tool calls, and the safety pins must stay."""
from test_ws import Base
from ws import core, resume


class RulesFewerCallsTests(Base):
    def rules(self):
        return (core.KIT / 'template/AGENTS.md').read_text(encoding='utf-8')

    def test_local_claim_brief_line_names_no_command(self):
        core.claim(self.root, 'T-1', 'fixture')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Inspect fixture')
        brief = core.brief(self.root)
        self.assertIn('Claim: claimed in this workspace: continue without claiming again\n', brief + '\n')
        self.assertNotIn('ws claim', brief.split('Claim:', 1)[1].splitlines()[0])
        for mcp in (False, True):
            with self.subTest(mcp=mcp):
                text = resume.build(self.root, 'T-1', mcp=mcp)
                line = [l for l in text.splitlines() if 'claimed in this workspace' in l][0]
                self.assertTrue(line.endswith('claimed in this workspace: continue without claiming again'), line)
        self.assertEqual(core.claim_note(self.root, 'T-1', core.parse_meta(core.task_read(self.root, 'T-1')['text'])),
                         'claimed in this workspace: continue without claiming again')

    def test_template_keeps_all_safety_pins(self):
        text = self.rules()
        for pin in ('unless asked this turn', 'install/apply only after yes', 'foreign claim: stop and ask',
                    '1 writer/checkout', 'ws claim before edits unless local claim', '/thinkbeforeact'):
            with self.subTest(pin=pin):
                self.assertIn(pin, text)

    def test_first_line_has_no_workspace_json(self):
        self.assertEqual(self.rules().splitlines()[0], 'Read narrow')
        self.assertNotIn('workspace.json', self.rules())

    def test_code_gate_is_scoped_and_stop_has_a_full_example(self):
        text = self.rules()
        self.assertIn('Nontrivial code: need/reuse/risk gate', text)
        self.assertIn('ws check [--next "..."] -- <test>', text)
        self.assertIn('[<test> &&] ws checkpoint --status done', text)
        self.assertLessEqual(len(text), 1051)  # 959 chars of rules + the 92-char 'Plain words: <URL>' pointer line
