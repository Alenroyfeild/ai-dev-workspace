"""Tests compare whole folders with `.git` in them: no Git command of a test may leave something running in the background."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import testutil


class QuietGitTests(unittest.TestCase):
    def git(self, *args, env=None):
        return subprocess.run(['git', '-C', self.folder, '-c', 'user.name=Fixture', '-c', 'user.email=f@example.invalid', *args], env=env, capture_output=True, encoding='utf-8')

    def setUp(self):
        tmp = tempfile.mkdtemp(); self.addCleanup(testutil.rmtree_owned, tmp, tmp); self.folder = tmp; self.git('init', '-q')

    def test_a_commit_starts_no_maintenance(self):
        done = self.git('commit', '--allow-empty', '-qm', 'one', env=dict(os.environ, GIT_TRACE='1'))
        self.assertEqual(done.returncode, 0, done.stderr); self.assertNotIn('maintenance run', done.stderr); self.assertNotIn('gc --auto', done.stderr)

    def test_the_options_do_it_too_where_a_test_builds_its_own_environment(self):
        env = {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}
        done = self.git(*testutil.QUIET_GIT, 'commit', '--allow-empty', '-qm', 'one', env=dict(env, GIT_TRACE='1'))
        self.assertEqual(done.returncode, 0, done.stderr); self.assertNotIn('maintenance run', done.stderr); self.assertNotIn('gc --auto', done.stderr)

    def test_the_settings_of_the_computer_still_count(self):
        """On Windows the file of the computer says how line ends are written."""
        other = Path(self.folder) / 'computer'; other.write_text('[fixture]\n\tkept = yes\n', encoding='utf-8')
        made = testutil.quiet_git_file(str(other)); self.addCleanup(os.unlink, made)
        self.assertEqual(self.git('config', 'fixture.kept', env=dict(os.environ, GIT_CONFIG_SYSTEM=made)).stdout.strip(), 'yes')


if __name__ == '__main__':
    unittest.main()
