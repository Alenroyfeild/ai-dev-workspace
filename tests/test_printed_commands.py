"""A command that ws prints is made to be pasted, and names in it may be someone else's text."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

WS = Path(__file__).resolve().parents[1] / 'bin' / 'ws'
NAMES = ('$(touch PWNED)', "it's `touch PWNED`", 'w*', 'a;touch PWNED', ':(top)x')


@unittest.skipIf(os.name == 'nt', 'these names and this shell do not exist on Windows')
class PrintedCommandTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve(); (self.base / 'home').mkdir()
        self.env = {**os.environ, 'HOME': str(self.base / 'home'), 'WS_OFFLINE': '1', 'GIT_CONFIG_GLOBAL': os.devnull,
                    'GIT_AUTHOR_NAME': 'a', 'GIT_AUTHOR_EMAIL': 'a@x.invalid', 'GIT_COMMITTER_NAME': 'a', 'GIT_COMMITTER_EMAIL': 'a@x.invalid'}

    def run_in(self, where, *command):
        return subprocess.run(command, cwd=where, env=self.env, capture_output=True, encoding='utf-8', stdin=subprocess.DEVNULL)

    def paste(self, where, command):
        result = self.run_in(where, '/bin/sh', '-c', command)
        self.assertEqual(result.returncode, 0, f'{command}\n{result.stderr}')
        self.assertEqual(list(self.base.rglob('PWNED')), [], command)
        return result.stdout

    def test_stage_hunk_names_a_whole_file(self):
        repo = self.base / "it's $(touch PWNED)"; repo.mkdir()
        self.run_in(repo, 'git', 'init', '-q'); (repo / 'first').write_text('x', encoding='utf-8')
        self.run_in(repo, 'git', 'add', 'first'); self.run_in(repo, 'git', 'commit', '-qm', 'one')
        (repo / 'w-other').write_text('not asked for', encoding='utf-8')
        for name in (*NAMES, 'a"b'):
            for where, extra in ((repo, ()), (self.base, ('--repo', str(repo)))):
                with self.subTest(name=name, extra=bool(extra)):
                    (repo / name).write_text('new', encoding='utf-8')
                    said = self.run_in(where, sys.executable, str(WS), 'stage-hunk', name, '--match', 'new', *extra)
                    self.assertIn('is untracked', said.stderr)
                    self.paste(where, said.stderr.split('Run `', 1)[1].rsplit('` to stage it whole', 1)[0])
                    self.assertEqual(self.run_in(repo, 'git', 'diff', '--cached', '--name-only', '-z').stdout.split('\0'), [name, ''])
                    self.run_in(repo, 'git', 'rm', '-q', '--cached', '-r', '.'); self.run_in(repo, 'git', 'add', 'first'); (repo / name).unlink()

    def test_init_names_the_new_folder(self):
        for name in (*NAMES, '~/x', '-x', 'deep/er'):  # a quoted `~` is a folder of that name, not the home folder
            with self.subTest(name=name):
                said = self.run_in(self.base, sys.executable, str(WS), 'init', '--name', 'demo', '--', name)
                self.assertEqual(said.returncode, 0, said.stderr)
                command = said.stdout.split('Next: ', 1)[1].split(' && ws connect', 1)[0]
                self.assertEqual(self.paste(self.base, command + ' && pwd -P').rstrip('\n'), str(self.base / name))


if __name__ == '__main__':
    unittest.main()
