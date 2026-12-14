"""A claim made elsewhere shows how long it has been idle, without ever changing the claim."""
import datetime

from test_ws import Base
from ws import core


def ago(**delta):
    stamp = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(**delta)
    return stamp.isoformat(timespec='seconds')


class ClaimIdleAgeTests(Base):
    def elsewhere(self, task, worker='alice', **meta):
        core.task_new(self.root, task, 'Inspect fixture')
        core.claim(self.root, task, 'fixture')
        core.checkpoint(self.root, task, 'in_progress', 'Inspect fixture')
        path = core.task_path(self.root, task)
        values = {'claimed_by': worker, 'claimed_at': '', 'checkpoint_at': ''}
        values.update(meta)
        path.write_text(core.set_meta(path.read_text(), values))
        (self.root / '.ws/claims' / (task + '.json')).unlink()
        before = path.read_bytes()
        brief = core.brief(self.root, task)
        line = next(line for line in brief.splitlines() if line.startswith('Claim:'))
        self.assertEqual(path.read_bytes(), before)
        return line

    def test_old_claim_shows_idle_days(self):
        line = self.elsewhere('IDLE-1', claimed_at=ago(days=3, hours=1))
        self.assertIn('claimed elsewhere by alice, idle 3d: ', line)
        self.assertTrue(line.endswith('ask before taking over'), line)

    def test_recent_checkpoint_makes_claim_fresh(self):
        line = self.elsewhere('IDLE-2', claimed_at=ago(days=3), checkpoint_at=ago(hours=2))
        self.assertNotIn('idle', line)
        self.assertTrue(line.endswith('ask before taking over'), line)

    def test_newest_timestamp_wins_and_days_floor(self):
        line = self.elsewhere('IDLE-3', claimed_at=ago(days=9), checkpoint_at=ago(days=2, hours=23))
        self.assertIn('idle 2d:', line)

    def test_under_one_day_and_future_show_nothing(self):
        for index, stamp in enumerate((ago(hours=23), ago(hours=-48))):
            with self.subTest(stamp=stamp):
                line = self.elsewhere('IDLE-4' + str(index), claimed_at=stamp)
                self.assertEqual(line, 'Claim: claimed elsewhere by alice: ask before taking over')

    def test_long_worker_with_idle_stays_within_twelve_words(self):
        for index, worker in enumerate(('team ' * 11 + 'agent', 'w' * 60)):
            with self.subTest(worker=worker):
                line = self.elsewhere('IDLE-5' + str(index), worker=worker.strip(), claimed_at=ago(days=5))
                self.assertTrue(line.endswith('ask before taking over'), line)
                self.assertIn('…', line)
                self.assertIn('idle 5d:', line)
                self.assertLessEqual(len(line.split()) - 1, 12)

    def test_naive_or_garbage_timestamp_shows_no_idle(self):
        old_naive = (datetime.datetime.now() - datetime.timedelta(days=4)).isoformat(timespec='seconds')
        for index, stamp in enumerate((old_naive, 'not a date', '2020-13-45')):
            with self.subTest(stamp=stamp):
                line = self.elsewhere('IDLE-6' + str(index), claimed_at=stamp)
                self.assertNotIn('idle', line)
                self.assertTrue(line.endswith('ask before taking over'), line)

    def test_idle_age_does_not_release_the_claim(self):
        line = self.elsewhere('IDLE-7', claimed_at=ago(days=30))
        self.assertIn('idle 30d:', line)
        self.assertEqual(core.task_read(self.root, 'IDLE-7', ['Next action'])['meta']['claimed_by'], 'alice')
