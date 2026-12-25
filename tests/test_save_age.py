"""Ordinary display age: fixed clock per fixture; no system-clock changes."""
import datetime
from unittest import mock
from test_ws import Base
from ws import core, resume, start_line

FIXED = datetime.datetime(2026, 12, 24, tzinfo=datetime.timezone.utc)


class SaveAgeTests(Base):
    def save(self, days):
        at = (FIXED - datetime.timedelta(days=days)).isoformat()
        with mock.patch.object(core, 'now', return_value=at):
            core.claim(self.root, 'T-1', 'fixture')
            core.remember(self.root, 'Store amounts as integer cents', 'T-1')
            core.checkpoint(self.root, 'T-1', 'in_progress', 'Add zero quantity test')

    def lines(self):
        with mock.patch.object(core, 'now', return_value=FIXED.isoformat()):
            brief, summary = core.brief_and_summary(self.root, 'T-1')
            start = start_line.with_check(self.root, 'T-1', summary)
            resumed = resume.build(self.root, 'T-1', notices=[])
        self.assertLessEqual(len(brief.split()), core.BRIEF_TOTAL_WORDS)
        self.assertLessEqual(len(summary), 120)
        self.assertLessEqual(len(resumed), resume.MAX_CHARS)
        return (start, next(l for l in brief.splitlines() if l.startswith('Status:')),
                next(l for l in resumed.splitlines() if l.startswith('State:')))

    def assert_age(self, age=None):
        for line in self.lines():
            if age is None: self.assertNotIn('last saved', line)
            else: self.assertIn(f'last saved {age} days ago', line)

    def test_thirteen_days(self):
        self.save(13); self.assert_age()

    def test_fourteen_days(self):
        self.save(14); self.assert_age()

    def test_fifteen_days(self):
        self.save(15); self.assert_age(15)

    def test_sixty_days(self):
        self.save(60); self.assert_age(60)

    def test_future_date(self):
        self.save(-1); self.assert_age()

    def test_no_save_timestamp(self):
        self.save(60)
        path = core.task_path(self.root, 'T-1')
        path.write_text(core.set_meta(path.read_text(), {'remembered_at': '', 'checkpoint_at': ''}))
        self.assert_age()

    def test_newer_checkpoint_counts(self):
        self.save(60)
        with mock.patch.object(core, 'now', return_value=(FIXED - datetime.timedelta(days=1)).isoformat()):
            core.checkpoint(self.root, 'T-1', 'in_progress', 'Add negative quantity test')
        self.assert_age()

    def test_newer_decision_counts(self):
        self.save(60)
        with mock.patch.object(core, 'now', return_value=(FIXED - datetime.timedelta(days=1)).isoformat()):
            core.remember(self.root, 'Keep rounded labels', 'T-1')
        self.assert_age()

    def test_claim_with_automatic_next_only_is_not_a_save(self):
        with mock.patch.object(core, 'now', return_value=(FIXED - datetime.timedelta(days=60)).isoformat()):
            core.claim(self.root, 'T-1', 'fixture')
            core.checkpoint(self.root, 'T-1', 'in_progress', core.BRANCH_NEXT)
        self.assert_age()

    def test_old_long_record_keeps_age_within_existing_caps(self):
        self.save(60)
        with mock.patch.object(core, 'now', return_value=(FIXED - datetime.timedelta(days=60)).isoformat()):
            for n in range(8):
                core.remember(self.root, f'Decision {n}: ' + ' '.join(['keep expected receipt amount'] * 20), 'T-1')
        self.assert_age(60)

    def test_normal_cli_and_both_session_start_messages(self):
        import json
        from testutil import run_ws
        self.save(60)
        with mock.patch.object(core, 'now', return_value=FIXED.isoformat()):
            for command in ('brief', 'resume'):
                result = run_ws('--workspace-root', self.root, command)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('last saved 60 days ago', result.stdout)
            for client in ('claude', 'codex'):
                result = run_ws('--workspace-root', self.root, 'brief', '--hook', '--client', client,
                                input=json.dumps({'hook_event_name': 'SessionStart', 'source': 'startup'}))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('last saved 60 days ago', json.loads(result.stdout)['systemMessage'])

    def record_capture(self, date):
        path = core.task_path(self.root, 'T-1')
        raw = path.read_text()
        handoff = core.section(raw, 'Handoff')
        capture = ('<!-- ws:captured:fixture -->\n'
                   f'### Captured {date} (unverified transcript)\n'
                   '- Discussed rounding.\n<!-- /ws:captured -->')
        path.write_text(core.set_section(raw, 'Handoff', handoff + '\n\n' + capture))

    def test_recent_capture_hides_old_age(self):
        self.save(60); self.record_capture('2026-12-10')
        for line in self.lines():
            self.assertNotIn('60 days ago', line)
            self.assertNotIn('last saved', line)

    def test_older_but_newer_capture_counts(self):
        self.save(60); self.record_capture('2026-11-24')
        self.assert_age(30)

    def test_unreadable_capture_date_does_not_replace_recorded_age(self):
        self.save(60); self.record_capture('2026-99-99')
        self.assert_age(60)
