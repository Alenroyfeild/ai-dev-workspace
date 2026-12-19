"""Stage one selected text hunk without changing the working tree."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


KIT = Path(__file__).resolve().parents[1]
WS = KIT / 'bin' / 'ws'


class StageHunkTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name) / 'repo with spaces'
        self.repo.mkdir()
        self.git('init', '--quiet')
        self.git('config', 'user.name', 'Synthetic Test')
        self.git('config', 'user.email', 'test@example.invalid')
        self.path = self.repo / 'notes.txt'
        self.base_lines = [f'line {index:02}' for index in range(1, 41)]
        self.path.write_text('\n'.join(self.base_lines) + '\n', encoding='utf-8')
        self.git('add', '--', 'notes.txt')
        self.git('commit', '--quiet', '-m', 'base')

    def git(self, *args):
        return subprocess.run(['git', '-C', str(self.repo), *args], capture_output=True,
                              text=True, encoding='utf-8', errors='replace', check=True)

    def ws(self, file, match, use_repo=True):
        args = [sys.executable, str(WS), 'stage-hunk', file, '--match', match]
        if use_repo:
            args += ['--repo', str(self.repo)]
        return subprocess.run(args, cwd=self.repo, capture_output=True, text=True,
                              encoding='utf-8', errors='replace', timeout=30, env=os.environ.copy())

    def edit(self, edits):
        lines = list(self.base_lines)
        for index, value in edits.items():
            lines[index] = value
        self.path.write_text('\n'.join(lines) + '\n', encoding='utf-8')

    def test_only_matching_hunk_is_staged_and_working_tree_is_unchanged(self):
        self.edit({2: 'first-marker: keep only this staged', 30: 'second-marker: leave unstaged'})
        before = self.path.read_bytes()
        result = self.ws('notes.txt', 'first-marker', use_repo=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Staged hunk:', result.stdout)
        self.assertIn('@@ -', result.stdout)
        self.assertEqual(self.path.read_bytes(), before)
        staged = self.git('diff', '--cached', '--', 'notes.txt').stdout
        unstaged = self.git('diff', '--', 'notes.txt').stdout
        self.assertIn('first-marker', staged)
        self.assertNotIn('second-marker', staged)
        self.assertNotIn('first-marker', unstaged)
        self.assertIn('second-marker', unstaged)

    def test_no_match_lists_available_hunk_headers_without_changed_text(self):
        self.edit({2: 'visible-fixture-one', 30: 'visible-fixture-two'})
        result = self.ws('notes.txt', 'missing-marker')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('No hunk matched', result.stderr)
        self.assertIn('@@ -', result.stderr)
        self.assertNotIn('visible-fixture', result.stderr)
        self.assertEqual(self.git('diff', '--cached').stdout, '')

    def test_ambiguous_match_names_matching_headers_and_asks_for_longer_text(self):
        self.edit({2: 'same-marker first', 30: 'same-marker second'})
        result = self.ws('notes.txt', 'same-marker')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('multiple hunks', result.stderr)
        self.assertIn('longer --match', result.stderr)
        self.assertGreaterEqual(result.stderr.count('@@ -'), 2)
        self.assertNotIn('same-marker', result.stderr)
        self.assertEqual(self.git('diff', '--cached').stdout, '')

    def test_untracked_file_is_refused_without_staging_it(self):
        path = self.repo / 'untracked.txt'
        path.write_text('new-marker\n', encoding='utf-8')
        before = path.read_bytes()
        result = self.ws('untracked.txt', 'new-marker')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('untracked', result.stderr.lower())
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(self.git('diff', '--cached').stdout, '')

    def test_binary_file_is_refused(self):
        self.path.write_bytes(b'line\x00binary\n')
        before = self.path.read_bytes()
        result = self.ws('notes.txt', 'binary')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('binary', result.stderr.lower())
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.git('diff', '--cached').stdout, '')

    def test_renamed_path_is_refused_without_changing_index_or_working_tree(self):
        old = self.repo / 'old.txt'
        old.write_text('original line\n', encoding='utf-8')
        self.git('add', '--', 'old.txt')
        self.git('commit', '--quiet', '-m', 'second file')
        self.git('mv', '--', 'old.txt', 'new.txt')
        new = self.repo / 'new.txt'
        new.write_text('changed line\n', encoding='utf-8')
        index_before = self.git('diff', '--cached', '--summary').stdout
        working_before = new.read_bytes()
        result = self.ws('new.txt', 'changed')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('rename', result.stderr.lower())
        self.assertEqual(self.git('diff', '--cached', '--summary').stdout, index_before)
        self.assertEqual(new.read_bytes(), working_before)


if __name__ == '__main__':
    unittest.main()
