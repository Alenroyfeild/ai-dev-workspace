"""scripts/local-check cleans its clone before each run, so it must never use a folder it did not make."""
import contextlib, importlib.machinery, importlib.util, io, os, shutil, subprocess, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def load():
    loader = importlib.machinery.SourceFileLoader('local_check', str(ROOT / 'scripts/local-check'))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader('local_check', loader))
    loader.exec_module(module)
    return module


class LocalCheckTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        clean = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
        patch = mock.patch.dict(os.environ, clean, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.hub = self.repo('hub')
        self.tool = load()
        self.tool.URL = str(self.hub)
        self.folder = self.tmp / 'check'

    def git(self, repo, *args):
        return subprocess.run(['git', '-C', str(repo), '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', *args],
                              check=True, capture_output=True, text=True).stdout.strip()

    def repo(self, name):
        repo = self.tmp / name
        (repo / 'tests').mkdir(parents=True)
        (repo / 'tests/test_one.py').write_text('import unittest\nclass T(unittest.TestCase):\n    def test_it(self): pass\n', encoding='utf-8')
        subprocess.run(['git', 'init', '-q', str(repo)], check=True, capture_output=True)
        self.git(repo, 'checkout', '-q', '-b', 'dev')
        self.git(repo, 'add', '-A')
        self.git(repo, 'commit', '-q', '-m', 'one')
        return repo

    def main(self, folder=None):
        out = io.StringIO()
        with mock.patch('sys.argv', ['local-check', '--only', 'test_one.py', '--folder', str(folder or self.folder)]), \
             mock.patch.object(self.tool.os, 'system'), contextlib.redirect_stdout(out): code = self.tool.main()
        return code, out.getvalue()

    def test_its_own_clone_is_used_again(self):
        for _ in range(2):
            code, out = self.main()
            self.assertEqual(code, 0, out)
            self.assertIn('Ran 1 test', out)

    def test_a_clone_of_somebody_else_stays_as_it_is(self):
        """Same address, same place, but made by a person: each run would delete the work in it."""
        self.folder.mkdir()
        subprocess.run(['git', 'clone', '-q', str(self.hub), str(self.folder / 'clone')], check=True, capture_output=True)
        self.keeps(self.folder)

    def test_a_copy_of_its_clone_stays_as_it_is(self):
        self.main()
        shutil.copytree(self.folder, self.tmp / 'copy', ignore=shutil.ignore_patterns('lock'))
        self.keeps(self.tmp / 'copy')

    def test_a_link_to_another_folder_stays_as_it_is(self):
        self.main()
        self.folder.with_name('linked').mkdir()
        try: (self.tmp / 'linked/clone').symlink_to(self.folder / 'clone', target_is_directory=True)
        except OSError: self.skipTest('no permission to make a link')
        self.keeps(self.tmp / 'linked')

    def test_a_link_inside_its_folder_is_refused(self):
        self.main()
        clone, away = self.folder / 'clone', self.tmp / 'away'
        clone.rename(away)
        shutil.copytree(self.hub / 'tests', clone / 'tests')
        try: (clone / '.git').symlink_to(away / '.git', target_is_directory=True)
        except OSError: self.skipTest('no permission to make a link')
        self.keeps(self.folder)

    def test_results_never_go_through_a_link(self):
        self.main()
        shutil.rmtree(self.folder / 'results')
        (self.tmp / 'mine').mkdir()
        try: (self.folder / 'results').symlink_to(self.tmp / 'mine', target_is_directory=True)
        except OSError: self.skipTest('no permission to make a link')
        self.assertEqual(self.main()[0], 2)
        self.assertEqual(list((self.tmp / 'mine').iterdir()), [])

    def test_a_result_file_never_goes_through_a_link(self):
        self.main()
        old = next((self.folder / 'results').iterdir())
        mine = self.tmp / 'mine.txt'
        mine.write_text('my text', encoding='utf-8')
        old.unlink()
        try: old.symlink_to(mine)
        except OSError: self.skipTest('no permission to make a link')
        self.assertEqual(self.main()[0], 0)
        self.assertEqual(mine.read_text(encoding='utf-8'), 'my text')
        self.assertIn('Ran 1 test', old.read_text(encoding='utf-8'))

    def keeps(self, folder):
        (folder / 'clone/tests/test_one.py').write_text('my change', encoding='utf-8')
        (folder / 'clone/new.txt').write_text('my note', encoding='utf-8')
        code, out = self.main(folder)
        self.assertEqual(code, 2, out)
        self.assertIn('was not made by this script', out)
        self.assertEqual((folder / 'clone/tests/test_one.py').read_text(encoding='utf-8'), 'my change')
        self.assertEqual((folder / 'clone/new.txt').read_text(encoding='utf-8'), 'my note')

    def test_two_runs_do_not_share_a_folder(self):
        self.folder.mkdir()
        with self.tool.only_one(self.folder):
            code, out = self.main()
        self.assertEqual(code, 2, out)
        self.assertIn('another local-check is using', out)
        self.assertEqual(self.main()[0], 0)

    def test_the_repository_of_the_caller_is_not_touched(self):
        """A Git hook exports GIT_DIR; `git checkout --force` in the clone would then move the caller's branch."""
        caller = self.repo('caller')
        self.git(caller, 'commit', '-q', '--allow-empty', '-m', 'two')
        before = (caller / '.git/HEAD').read_text(encoding='utf-8'), self.git(caller, 'rev-parse', 'HEAD')
        with mock.patch.dict(os.environ, GIT_DIR=str(caller / '.git')): code, out = self.main()
        self.assertEqual(code, 0, out)
        self.assertEqual(((caller / '.git/HEAD').read_text(encoding='utf-8'), self.git(caller, 'rev-parse', 'HEAD')), before)


if __name__ == '__main__':
    unittest.main()
