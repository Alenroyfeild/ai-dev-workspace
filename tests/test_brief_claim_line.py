"""Local claim proof must survive optional brief content."""
from test_ws import Base
from ws import core


class BriefClaimLineTests(Base):
    def test_long_brief_keeps_complete_local_claim_immediately_after_status(self):
        core.claim(self.root, 'T-1', 'fixture')
        for name in ('amber', 'violet'):
            core.lesson_add(self.root, ' '.join([name, 'preserve', 'local', 'caller', 'behavior'] * 6), always=True)
        for indexed in (False, True):
            with self.subTest(indexed=indexed):
                handoff = ('old context stays local ' * 100 if not indexed else
                           'Decision: ' + 'keep old api ' * 30 + '\nDecision: ' + 'keep new api ' * 30)
                core.checkpoint(self.root, 'T-1', 'in_progress', 'test small input then report ' * 8,
                                notes={'Handoff': handoff, 'Blockers': 'review the last small change before release',
                                       'Do not redo': 'Never repeat the rejected preparation step or add a dependency.'})
                before = core.task_path(self.root, 'T-1').read_bytes()
                brief = core.brief(self.root)
                expected = 'Claim: claimed in this workspace: continue without claiming again'
                self.assertIn(expected, brief)
                lines = brief.splitlines()
                self.assertEqual(lines[lines.index('Status: in_progress') + 1], expected)
                self.assertLess(len(brief.split()), core.BRIEF_TOTAL_WORDS)
                self.assertLessEqual(len(brief), 1999)
                self.assertEqual(core.task_path(self.root, 'T-1').read_bytes(), before)
