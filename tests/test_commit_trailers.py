"""scripts/commit-trailers rejects Co-Authored-By trailers in a commit range (AGENTS.md rule)."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CHECKER = Path(__file__).resolve().parents[1] / 'scripts' / 'commit-trailers'
ENV = dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@example.invalid',
           GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@example.invalid', GIT_CONFIG_NOSYSTEM='1')


class CommitTrailerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name)
        self.git('init', '-q')
        self.commit('base', 'a.txt')
        self.base = self.git('rev-parse', 'HEAD')

    def git(self, *args):
        return subprocess.run(['git', '-C', str(self.repo), '-c', 'commit.gpgsign=false', *args], check=True,
                              capture_output=True, text=True, env=ENV).stdout.strip()

    def commit(self, message, name):
        (self.repo / name).write_text(message + '\n', encoding='utf-8')
        self.git('add', name)
        self.git('commit', '-q', '-m', message)

    def check(self):
        return subprocess.run([sys.executable, str(CHECKER), self.base, 'HEAD'], cwd=self.repo,
                              capture_output=True, text=True)

    def test_clean_range_passes(self):
        self.commit('Fix a thing\n\nProblem: x\nFix: y\nVerified: z', 'b.txt')
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_trailer_fails_and_names_the_commit(self):
        self.commit('Clean one', 'b.txt')
        self.commit('Add feature\n\nFix: y\n\nCo-authored-by: Someone <s@example.invalid>', 'c.txt')
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('Add feature: has a Co-Authored-By trailer', result.stdout)
        self.assertNotIn('Clean one', result.stdout)

    def test_mentioning_the_rule_in_prose_passes(self):
        self.commit('Docs: say there is no Co-Authored-By trailer', 'b.txt')
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_bad_range_is_an_error_not_a_pass(self):
        result = subprocess.run([sys.executable, str(CHECKER), 'no-such-ref', 'HEAD'], cwd=self.repo,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
