from test_ws import Base
from ws import cli, core, resume


class EverydayMessageTests(Base):
    def test_codex_normal_setup_message_does_not_claim_delivery(self):
        status = {'assistants': ['codex'], 'cli_found': {'codex': True}}
        self.assertEqual(cli.start_summary(status), '; Codex: setup saved; verify in a fresh Codex session.')
        self.assertNotIn('setup saved', cli.start_summary(status, preview=True))
        self.assertNotIn('setup saved', cli.start_summary({**status, 'partial': True}))
        status['cli_found']['codex'] = False
        self.assertIn('CLI not found', cli.start_summary(status))
        status['cli_found']['codex'] = True
        status['codex_status'] = 'manual step pending'
        self.assertEqual(cli.start_summary(status), '; Codex: manual step pending')

    def test_claim_and_handoff_display_without_changing_machine_claim(self):
        core.claim(self.root, 'T-1', 'fixture')
        core.remember(self.root, 'Use integer cents', 'T-1')
        brief = core.brief(self.root, 'T-1')
        self.assertIn('Claim: yours in this workspace; continue.', brief)
        self.assertIn('Handoff (explicitly saved): Decision: Use integer cents', brief)
        self.assertIn('yours in this workspace; continue.', resume.build(self.root, 'T-1'))
        record = core.task_read(self.root, 'T-1', ['Next action'])
        self.assertEqual(record['claim'], 'claimed in this workspace: continue')
