import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ws import core
from testutil import isolate_home, rmtree_owned


class StandingRuleTests(unittest.TestCase):
    """STANDING-RULES: short user instructions that every brief shows in full, separate from one task's log."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(rmtree_owned, self.tmp.name, self.tmp.name)
        isolate_home(self, self.tmp.name)
        self.root = Path(self.tmp.name) / 'workspace'
        core.init(self.root, 'fixture')
        core.task_new(self.root, 'T1', 'Unrelated title words')
        core.claim(self.root, 'T1', 'w1')

    def test_rule_shows_in_every_brief_even_with_a_long_handoff(self):
        core.lesson_add(self.root, 'Never sell existing holdings without asking first', always=True)
        core.lesson_add(self.root, 'Ordinary topical lesson about migrations in tests')
        long = ' '.join(f'Old fact {i} recorded.' for i in range(400))
        core.checkpoint(self.root, 'T1', 'in_progress', 'Continue.', notes={'Handoff': long})
        brief = core.brief(self.root)
        self.assertIn('Standing rule: Never sell existing holdings without asking first', brief)
        self.assertNotIn('migrations in tests', brief)  # topical lessons still need a match
        self.assertLess(brief.index('Standing rule:'), brief.index('Next action:'))

    def test_limits(self):
        with self.assertRaisesRegex(core.WsError, 'fit in 40 words'):
            core.lesson_add(self.root, ' '.join(['word'] * 41), always=True)
        for i in range(core.STANDING_MAX_RULES):
            core.lesson_add(self.root, f'Standing rule number {i} for this workspace', always=True)
        with self.assertRaisesRegex(core.WsError, 'At most 8 standing rules'):
            core.lesson_add(self.root, 'One rule too many for the brief', always=True)
        self.assertEqual(len(core.standing_rules(self.root)), core.STANDING_MAX_RULES)

    def test_ordinary_lessons_are_not_standing(self):
        core.lesson_add(self.root, 'A plain lesson with an area', area='testing')
        self.assertEqual(core.standing_rules(self.root), [])
        self.assertNotIn('Standing rule:', core.brief(self.root))


if __name__ == '__main__':
    unittest.main()
