"""Ordinary brief wording without removing deliberately saved blockers."""
from test_ws import Base
from ws import core, resume


class BriefSmallCutsTests(Base):
    def test_same_title_once_and_no_default_blocker(self):
        core.task_new(self.root, 'same', 'same')
        core.claim(self.root, 'same', 'local')
        core.checkpoint(self.root, 'same', 'in_progress', 'Review the sample.')
        brief = core.brief(self.root, 'same')
        self.assertIn('Task same\n', brief)
        self.assertNotIn('Task same: same', brief)
        self.assertNotIn('Blockers:', brief)
        self.assertIn('Next action: Review the sample.', brief)
        self.assertIn('ws checkpoint same --status', resume.brief_with_commands(self.root, brief))

    def test_deliberate_none_and_distinct_title_remain(self):
        core.task_new(self.root, 'different', 'Readable title')
        core.claim(self.root, 'different', 'local')
        core.checkpoint(self.root, 'different', 'in_progress', 'Review another sample.',
                        notes={'Blockers': 'None yet.'})
        brief = core.brief(self.root, 'different')
        self.assertIn('Task different: Readable title', brief)
        self.assertIn('Blockers: None yet.', brief)
        core.checkpoint(self.root, 'different', 'in_progress', 'Review another sample.',
                        notes={'Blockers': 'Awaiting an example.'})
        self.assertIn('Blockers: Awaiting an example.', core.brief(self.root, 'different'))
