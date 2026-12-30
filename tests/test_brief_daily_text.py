"""Ordinary brief text on unchanged saved decisions."""
import datetime
from unittest import mock

from test_ws import Base
from ws import core

DAY = datetime.datetime(2026, 12, 24, 9, tzinfo=datetime.timezone.utc)


class BriefDailyTextTests(Base):
    def at(self, hours):
        return mock.patch.object(core, 'now', return_value=(DAY + datetime.timedelta(hours=hours)).isoformat())

    def brief_at(self, hours):
        with self.at(hours):
            return core.brief(self.root, 'T-1')

    def test_unchanged_day_and_explicit_save(self):
        with self.at(0):
            core.claim(self.root, 'T-1', 'fixture')
            core.remember(self.root, 'Store prices in integer cents.', 'T-1')
            core.checkpoint(self.root, 'T-1', 'in_progress', 'Add the totals test.')
        before = self.brief_at(1)
        self.assertEqual(before, self.brief_at(5))
        with self.at(6):
            core.remember(self.root, 'Round only when displaying totals.', 'T-1')
        changed = self.brief_at(7)
        self.assertNotEqual(changed, before)
        self.assertIn('Round only when displaying totals.', changed)
        self.assertEqual(changed, self.brief_at(9))

    def test_old_save_age_is_intentional(self):
        with self.at(0):
            core.claim(self.root, 'T-1', 'fixture')
            core.remember(self.root, 'Store prices in integer cents.', 'T-1')
            core.checkpoint(self.root, 'T-1', 'in_progress', 'Add the totals test.')
        day14 = self.brief_at(14 * 24 + 1)
        day15 = self.brief_at(15 * 24 + 1)
        self.assertNotIn('last saved', day14)
        self.assertIn('last saved 15 days ago', day15)
        self.assertNotEqual(day14, day15)
        self.assertEqual(day15, self.brief_at(15 * 24 + 5))
