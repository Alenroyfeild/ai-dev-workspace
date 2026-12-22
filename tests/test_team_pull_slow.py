"""A slow team merge never costs the session its brief, and Git is never stopped in the middle of it."""
import json
import subprocess
import sys
import time
import unittest
from pathlib import Path

import test_sharing
import test_team_auto
from ws import team, team_auto

BIN = Path(__file__).resolve().parents[1] / 'bin' / 'ws'
SLOW = 'import sys, time\ndata = sys.stdin.buffer.read()\ntime.sleep(12)\nsys.stdout.buffer.write(data)\n'


class SlowTeamPullTests(unittest.TestCase):
    setUp = test_sharing.SharingTests.setUp
    consent = test_team_auto.TeamAutoTests.consent
    remote_notice = test_team_auto.TeamAutoTests.remote_notice

    def test_session_start_returns_the_brief_and_leaves_git_to_finish(self):
        self.slow_pull(fails=False)

    def test_index_comes_back_when_the_slow_merge_fails_later(self):
        self.slow_pull(fails=True)

    def slow_pull(self, fails):
        self.remote_notice(); self.consent()
        index = self.clone / 'INDEX.md'; index.write_text('derived')
        script = self.base / 'slow.py'; script.write_text(SLOW + ('sys.exit(1)\n' if fails else ''))
        if fails: team._git(self.clone, 'config', 'filter.slow.required', 'true')
        # A real merge that takes longer than the assistant waits: Git holds index.lock while this filter runs.
        team._git(self.clone, 'config', 'filter.slow.smudge', f'"{Path(sys.executable).as_posix()}" "{script.as_posix()}"')
        (self.clone / '.git/info/attributes').write_text('notice.md filter=slow\n')
        lock = self.clone / '.git/index.lock'
        hook = [sys.executable, str(BIN), '--workspace-root', str(self.root), 'brief', '--hook']
        payload = json.dumps({'hook_event_name': 'SessionStart', 'cwd': str(self.base)})
        began = time.monotonic()
        run = subprocess.run(hook, input=payload, capture_output=True, encoding='utf-8', errors='replace', timeout=60)
        self.assertLess(time.monotonic() - began, 10, run.stderr)  # output pipes closed too: Git does not hold them
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn('T1', run.stdout)
        self.assertIn('Team folder is still being updated', run.stderr)
        self.assertTrue(lock.exists())  # Git is still at work
        again = team_auto.maybe_pull(self.root)  # the next pull says so and leaves the lock alone
        self.assertIn('index.lock', again['warning'])
        self.assertTrue(lock.exists())
        head = team._git(self.remote, 'rev-parse', 'HEAD')
        end = time.monotonic() + 60
        while time.monotonic() < end and (lock.exists() or not fails and team._git(self.clone, 'rev-parse', 'HEAD') != head): time.sleep(0.2)
        self.assertFalse(index.exists())  # dropped for the merge; Git finished without us
        if fails:
            self.assertNotEqual(team._git(self.clone, 'rev-parse', 'HEAD'), head)
            for name in ('required', 'smudge'): team._git(self.clone, 'config', '--unset-all', 'filter.slow.' + name)
        if not fails: self.assertEqual(team._git(self.clone, 'rev-parse', 'HEAD'), head)
        self.assertNotIn('warning', team_auto.pull(self.root, automatic=True))
        self.assertEqual(team._git(self.clone, 'rev-parse', 'HEAD'), head)
        self.assertIn('Shared memory index', index.read_text())  # the next pull rebuilt it
        self.assertFalse((self.clone / '.git/ws-index-pending').exists())
        self.assertEqual((self.clone / 'notice.md').read_text(), 'Remote notice.')


if __name__ == '__main__':
    unittest.main()
