"""`ws start --workspace <old notes>` in a renamed folder with a new `.git`: ws cannot prove that it is the same project, so a person answers."""
import os
import shutil
import unittest
from unittest import mock

import test_start_leaves_nothing_open
import test_start_repair
from testutil import rmtree_owned
from ws import repo


class OldNotesRenamedTests(unittest.TestCase):
    run_ws = test_start_repair.StartRepairTests.run_ws
    git, good, go, open_files = (getattr(test_start_leaves_nothing_open.NothingOpenTests, name) for name in ('git', 'good', 'go', 'open_files'))

    def setUp(self):
        """A project `shop` with notes, renamed to `store`, where Git begins anew."""
        test_start_repair.StartRepairTests.setUp(self); self.repo = self.repo.resolve(); base = self.repo.parent / 'code'; base.mkdir(); self.shop = base / 'shop'; self.shop.mkdir(); self.store = base / 'store'
        self.project(self.shop, 'one'); self.good('start', '--yes', '--no-import', '--assistants', 'claude'); self.good('remember', 'amounts are cents'); self.good('checkpoint', '--status', 'in_progress', '--next', 'Add the price test <private>for hush</private>')
        self.notes = next(p for p in self.repo.parent.rglob('workspace.json') if p.parent.name == 'shop').parent

    def again(self): self.doCleanups(); self.setUp()

    def project(self, folder, text):
        self.go(folder); self.git('init', '-q', cwd=folder); (folder / 'a.txt').write_text(text + '\n'); self.git('add', 'a.txt', cwd=folder); self.git('commit', '-qm', text, cwd=folder)

    def renamed(self, undo=True):
        os.chdir(self.repo); self.shop.rename(self.store); rmtree_owned(self.store / '.git', self.store); self.project(self.store, 'one again'); self.git('commit', '-q', '--allow-empty', '-m', 'began anew', cwd=self.store)
        if undo: self.good('start', '--undo')

    def answer(self, *said, args=()):
        """(code, all that was printed, questions asked) of the way back to the old notes."""
        left, asked = list(said), []
        def reply(*_):
            asked.append(1)
            if not left: raise EOFError
            return left.pop(0)
        with mock.patch('builtins.input', reply): code, out, err = self.run_ws('start', '--no-import', '--assistants', 'claude', '--workspace', str(self.notes), *args)
        return code, out + err, len(asked)

    def state(self): return {p: p.read_bytes() for folder in (self.notes, self.store) for p in sorted(folder.rglob('*')) if p.is_file() and '.git' not in p.parts and p.name != 'lock'}

    def test_a_yes_connects_the_old_notes(self):
        for undo in (True, False):
            with self.subTest(undo=undo):
                self.again(); self.renamed(undo); code, said, asked = self.answer('y', 'y'); self.assertEqual(code, 0, said); self.assertGreaterEqual(asked, 1)
                for part in ('These notes were saved for ', f'code{os.sep}shop, which is no longer there: 1 task, the newest ', 'next step "Add the price test"', 'This repository has none of the commits they name.', 'Answer yes only if it is the same project.'): self.assertIn(part, said)
                self.assertNotIn('hush', said); brief = self.good('brief'); self.assertIn('amounts are cents', brief); self.assertIn('Add the price test', brief); self.assertEqual(self.open_files(), [])
                self.assertNotIn(str(self.shop) + '"', (self.notes / 'workspace.json').read_text(encoding='utf-8')); self.good('start', '--yes', '--no-import'); self.good('start', '--undo'); self.assertEqual(self.open_files(), [])

    def test_a_no_changes_nothing(self):
        for undo in (True, False):
            for said_no in ('n', ''):
                with self.subTest(undo=undo, answer=said_no):
                    self.again(); self.renamed(undo); before = self.state(); code, said, asked = self.answer(said_no); self.assertEqual((code, asked), (0, 1), said); self.assertEqual(self.state(), before)

    def test_yes_on_the_command_line_does_not_answer_it(self):
        for undo in (True, False):
            with self.subTest(undo=undo):
                self.again(); self.renamed(undo); before = self.state(); code, said, asked = self.answer('y', args=('--yes',)); self.assertEqual((code, asked), (2, 0), said)
                self.assertIn('--yes does not answer it', said); self.assertIn('in a terminal', said); self.assertEqual(self.state(), before)
                code, said, asked = self.answer(); self.assertEqual(code, 2, said); self.assertEqual(self.state(), before)  # nobody at the terminal
                code, said, asked = self.answer(args=('--dry-run',)); self.assertEqual((code, asked), (0, 0), said); self.assertIn('These notes were saved for ', said); self.assertEqual(self.state(), before)

    def test_the_old_folder_is_still_there(self):
        os.chdir(self.repo); shutil.copytree(self.shop, self.store); rmtree_owned(self.store / '.git', self.store); self.project(self.store, 'two'); self.good('start', '--undo'); before = self.state()
        code, said, asked = self.answer('y'); self.assertEqual((code, asked), (2, 0), said); self.assertIn('These notes belong to ', said); self.assertIn(f'code{os.sep}shop, which is still there', said); self.assertEqual(self.state(), before)

    def test_a_disk_that_is_not_there_is_no_renamed_folder(self):
        self.renamed(); os.chdir(self.repo); away = self.store.parent.parent / 'work'; self.store.rename(away); self.store.parent.rename(self.store.parent.with_name('unplugged')); self.go(away); self.store = away; before = self.state()
        code, said, asked = self.answer('y'); self.assertEqual((code, asked), (2, 0), said); self.assertIn('is not there', said); self.assertIn('disk', said); self.assertEqual(self.state(), before)

    def test_the_stop_in_the_connected_folder_names_this_way(self):
        self.renamed(undo=False); code, out, err = self.run_ws('start', '--yes', '--no-import'); self.assertEqual(code, 2); self.assertIn(repo.setup_command(['ws', 'start', '--workspace', str(self.notes)]), err); self.assertIn('if it is the same project', err.lower())
