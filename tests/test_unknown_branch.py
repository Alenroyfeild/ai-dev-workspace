"""When neither Git nor ws can tell a task's branch, no task is chosen, and one line says what to do."""
import json
import os
import re
import subprocess
import sys
import unittest
from unittest import mock

from test_doctor_instruction_files import Case
from testutil import rmtree_owned
from ws import core


class UnknownBranchTests(Case):
    def git(self, repo, *args):
        return subprocess.run(['git', '-C', str(repo), '-c', 'user.name=Fixture', '-c', 'user.email=f@example.invalid', *args], check=True, capture_output=True, encoding='utf-8').stdout

    def enter(self, folder):
        self.addCleanup(os.chdir, os.getcwd()); os.chdir(folder)

    def tasks(self):
        return {p.name: p.read_bytes() for p in (core.vault(self.root) / 'Tasks').glob('*.md')}

    def run_ws(self, folder, *args, code=0):
        run = self.ws(folder, '--workspace-root', str(self.root), *args, code=code)
        return run.stdout + run.stderr

    def worktree(self):
        """A main folder with a worktree on `feat`, whose task holds one rule; then the worktree goes to `other`."""
        main = self.start('alpha', clients='claude'); tree = self.base / 'tree'
        self.git(main, 'worktree', 'add', '-q', '-b', 'feat', str(tree))
        self.run_ws(tree, 'remember', 'FEAT-ONLY rule'); self.run_ws(tree, 'checkpoint', '--status', 'in_progress', '--next', 'FEAT-NEXT step')
        self.assertIn('FEAT-ONLY', self.run_ws(tree, 'brief'))
        self.git(tree, 'switch', '-q', '-c', 'other')
        self.assertEqual([l for l in self.run_ws(tree, 'brief').splitlines() if 'FEAT' in l], ['From branch feat: FEAT-ONLY rule'])  # not as its own
        return main, tree

    def assert_nothing_chosen(self, folder, *words):
        before = self.tasks()
        for args in (('brief',), ('resume',), ('remember', 'a new rule'), ('checkpoint', '--status', 'in_progress', '--next', 'x'), ('check', '--', 'true')):
            text = self.run_ws(folder, *args, code=None)
            self.assertNotIn('FEAT-', text, args)
            for word in ('no task was picked', *words): self.assertIn(word, text, args)
        self.assertEqual(self.tasks(), before)

    def test_a_renamed_main_folder_with_its_way_out(self):
        main, tree = self.worktree()
        moved = main.rename(main.with_name('alpha moved'))
        self.assert_nothing_chosen(tree, 'git worktree repair', 'ws start')
        self.git(moved, 'worktree', 'repair', str(tree))  # Git is healthy again, but the workspace does not know the new place
        self.assert_nothing_chosen(tree, f'Run `ws start` in {moved}')
        self.ws(moved, 'start', '--yes', '--no-import', '--workspace', str(self.root))
        self.assertIn('Branch other has no task yet', self.run_ws(tree, 'brief'))
        self.git(tree, 'switch', '-q', 'feat')
        self.assertIn('FEAT-ONLY', self.run_ws(tree, 'brief'))

    def saved(self, name='alpha'):
        repo = self.start(name, clients='claude')
        self.run_ws(repo, 'remember', 'FEAT-ONLY rule'); self.run_ws(repo, 'checkpoint', '--status', 'in_progress', '--next', 'FEAT-NEXT step')
        return repo

    def test_a_repository_git_cannot_read(self):
        repo = self.saved()
        head = repo / '.git/HEAD'; text = head.read_bytes(); head.unlink()
        self.assert_nothing_chosen(repo, 'Git could not read it', 'status` says why')
        head.write_bytes(text)
        self.assertIn('FEAT-ONLY', self.run_ws(repo, 'brief'))

    def test_a_git_that_does_not_answer_goes_by_the_head_file(self):
        repo = self.saved(); task = core.task_list(self.root)[0]; self.enter(repo)
        self.assertTrue(core._on_current_branch(self.root, task))
        with mock.patch.object(core, 'git_read', side_effect=subprocess.TimeoutExpired('git', 2)), mock.patch.object(core, '_task_git', return_value=''):
            for head, yes, asked in ((f"ref: refs/heads/{task['branch']}", True, 0), ('ref: refs/heads/other', False, 0), ('0' * 40, False, 0),
                                     ('ref: refs/heads/.invalid', False, 1), ('', False, 1)):  # the last two: kept in another format, damaged
                for place in (repo, self.base):  # in the task's folder and outside every repository
                    with self.subTest(head=head, place=place):
                        (repo / '.git/HEAD').write_text(head + chr(10), encoding='utf-8'); os.chdir(place); unsure = []
                        self.assertEqual(core._on_current_branch(self.root, task, unsure=unsure), yes)
                        self.assertEqual(unsure, [(task['id'], repo)] * asked)

    def test_a_folder_without_git_and_a_task_without_a_repository_stay_a_yes(self):
        plain = self.base / 'plain'; plain.mkdir(); self.enter(plain)
        for n, repos in enumerate(([str(plain)], [])):
            root = self.base / f'root{n}'; core.init(root, 'fixture', repos=repos, clients=[])
            core.task_new(root, 'IN-1', 'title', branch='feat', repo=''.join(repos))
            unsure = []
            self.assertTrue(core._on_current_branch(root, core.task_list(root)[0], unsure=unsure), repos)
            self.assertEqual(unsure, [])

    def test_a_moved_repository_goes_by_the_branch_checked_out_there(self):
        repo = self.saved(); moved = repo.rename(repo.with_name('beta'))
        self.assertIn('FEAT-ONLY', self.run_ws(moved, 'brief'))
        self.git(moved, 'switch', '-q', '-c', 'other')
        self.assertNotIn('FEAT-', self.run_ws(moved, 'brief'))
        self.assertIn('is gone', self.run_ws(self.base, 'brief'))  # outside every repository

    def test_a_moved_repository_never_shows_or_fills_another_ones_task(self):
        main, other = self.saved('alpha'), self.start('beta', clients='claude')
        for repo, name in ((main, 'alpha tree'), (other, 'beta tree')): self.git(repo, 'worktree', 'add', '-q', '-b', 'a-' + repo.name, str(self.base / name))
        self.run_ws(self.base / 'alpha tree', 'checkpoint', '--status', 'in_progress', '--next', 'TREE step')
        self.run_ws(self.base / 'beta tree', 'remember', 'BETA-ONLY rule'); self.run_ws(self.base / 'beta tree', 'checkpoint', '--status', 'in_progress', '--next', 'BETA step')
        beta = {n: t for n, t in self.tasks().items() if b'BETA' in t}; self.assertEqual(len(beta), 1)
        moved = main.rename(main.with_name('alpha moved'))
        for args in (('brief',), ('resume',)):
            text = self.run_ws(moved, *args)
            self.assertIn('FEAT-NEXT', text, args); self.assertNotIn('BETA', text, args); self.assertNotIn('belongs to', text, args)
        self.run_ws(moved, 'remember', 'a new rule')
        self.run_ws(moved, 'checkpoint', '--status', 'done')  # its own task; then none is left here, and none of beta's is taken
        self.assertNotIn('BETA', self.run_ws(moved, 'brief'))
        self.run_ws(moved, 'remember', 'one more rule', code=None)
        self.assertEqual({n: t for n, t in self.tasks().items() if n in beta}, beta)

    def two_under_one_parent(self):
        """alpha and beta side by side; both on `dev`, where only beta has a task with a rule."""
        alpha, beta = self.start('code/alpha', clients='claude'), self.start('code/beta', clients='claude')
        for repo in (beta, alpha): self.git(repo, 'switch', '-q', '-c', 'dev')
        self.run_ws(beta, 'remember', 'BETA-ONLY rule'); self.run_ws(beta, 'checkpoint', '--status', 'in_progress', '--next', 'BETA step')
        (name, text), = [(n, t) for n, t in self.tasks().items() if b'BETA-ONLY' in t]
        return alpha, beta, name, text

    def assert_beta_untouched(self, folder, name, text):
        for args in (('brief',), ('resume',), ('remember', 'FROM-ALPHA rule'), ('checkpoint', '--status', 'done'),
                     ('check', '--', sys.executable, '-c', 'pass'), ('check', name[:-3], '--', sys.executable, '-c', 'pass')):
            out = self.run_ws(folder, *args, code=None)
            self.assertNotIn('BETA-ONLY', out, args)
            self.assertEqual(self.tasks()[name], text, args)

    def test_a_renamed_parent_of_two_repositories_leaves_the_other_ones_task_alone(self):
        alpha, _, name, text = self.two_under_one_parent()
        alpha.parent.rename(self.base / 'src'); alpha = self.base / 'src/alpha'
        self.assert_beta_untouched(alpha, name, text)
        self.ws(alpha, 'start', '--yes', '--no-import', '--workspace', str(self.root))
        self.run_ws(alpha, 'remember', 'AFTER-START rule')
        self.assertIn('AFTER-START', self.run_ws(alpha, 'brief'))
        self.assertEqual(self.tasks()[name], text)

    def test_a_deleted_neighbour_of_a_renamed_repository_stays_untouched(self):
        alpha, beta, name, text = self.two_under_one_parent()
        rmtree_owned(beta, self.base)
        self.assert_beta_untouched(alpha.rename(alpha.with_name('alpha moved')), name, text)

    def test_a_renamed_repository_beside_a_gone_one_keeps_its_own_task_only_with_its_old_place(self):
        alpha, _, name, text = self.two_under_one_parent()
        self.run_ws(alpha, 'remember', 'ALPHA-ONLY rule')
        alpha.parent.rename(self.base / 'src'); alpha = self.base / 'src/alpha'
        self.assertIn('ALPHA-ONLY', self.run_ws(alpha, 'brief'))
        link = alpha / '.ws-start.json'; record = json.loads(link.read_text(encoding='utf-8'))
        del record['exclude']; link.write_text(json.dumps(record), encoding='utf-8')
        self.assertNotIn('-ONLY', self.run_ws(alpha, 'brief'))  # nothing says which old place was this one

    def without_git(self):
        empty = self.base / 'no programs'; empty.mkdir(exist_ok=True)
        return mock.patch.dict(os.environ, PATH=str(empty))

    def main_and_tree(self):
        """A main folder and its worktree on `feat`, each branch with its own task."""
        main = self.start('alpha', clients='claude'); tree = self.base / 'tree'
        self.git(main, 'worktree', 'add', '-q', '-b', 'feat', str(tree))
        self.run_ws(main, 'remember', 'MAIN-ONLY rule')
        self.run_ws(tree, 'remember', 'FEAT-ONLY rule')
        return main, tree

    def holding(self, mark):
        return {n: t for n, t in self.tasks().items() if mark in t}

    def test_without_git_a_worktree_saves_to_the_task_of_its_own_branch(self):
        _, tree = self.main_and_tree()
        main_task = self.holding(b'MAIN-ONLY')
        with self.without_git():
            self.run_ws(tree, 'remember', 'FROM-FEAT rule', code=None)
            brief = self.run_ws(tree, 'brief')
        self.assertIn('FEAT-ONLY', brief); self.assertNotIn('MAIN-ONLY', brief)
        self.assertEqual(self.holding(b'MAIN-ONLY'), main_task)
        self.assertEqual(list(self.holding(b'FROM-FEAT')), list(self.holding(b'FEAT-ONLY')))

    def test_without_git_a_worktree_shows_the_only_task_of_its_branch(self):
        main = self.start('alpha', clients='claude'); tree = self.base / 'tree'
        self.git(main, 'worktree', 'add', '-q', '-b', 'feat', str(tree))
        core.task_new(self.root, 'feat-task', 'title', branch='feat', repo=str(main))
        self.run_ws(tree, 'checkpoint', 'feat-task', '--status', 'in_progress', '--next', 'FEAT-NEXT step')
        with self.without_git():
            self.assertIn('FEAT-NEXT', self.run_ws(tree, 'brief'))
            self.assertNotIn('FEAT-NEXT', self.run_ws(main, 'brief'))

    def test_without_git_a_worktree_nobody_listed_shows_its_own_task(self):
        main = self.start('alpha', clients='claude'); tree = self.base / 'tree'
        self.git(main, 'worktree', 'add', '-q', '-b', 'feat', str(tree))
        for name in self.tasks(): (core.vault(self.root) / 'Tasks' / name).unlink()  # only feat gets a task
        self.run_ws(tree, 'remember', 'FEAT-ONLY rule')
        with self.without_git():
            self.assertIn('FEAT-ONLY', self.run_ws(tree, 'brief'))

    def test_without_git_a_copied_worktree_is_not_proven(self):
        _, tree = self.main_and_tree()
        copy = self.base / 'copy'; copy.mkdir()
        (copy / '.git').write_bytes((tree / '.git').read_bytes())  # Git's files name `tree` back, not this folder
        before = self.tasks()
        with self.without_git():
            self.assertNotIn('-ONLY', self.run_ws(copy, 'brief', code=None))
            self.run_ws(copy, 'remember', 'FROM-COPY rule', code=None)
        self.assertEqual(self.tasks(), before)

    def test_without_git_another_repositorys_task_is_not_filled(self):
        alpha, _, name, text = self.two_under_one_parent()
        with self.without_git():
            self.assert_beta_untouched(alpha, name, text)

    def test_without_git_one_unusual_repository_does_not_mix_up_the_others(self):
        alpha, beta, name, text = self.two_under_one_parent()
        odd = self.start('code/odd', clients='claude')
        self.git(odd, 'init', '-q', '--separate-git-dir', str(self.base / 'odd-git'))  # its `.git` is a file that is no worktree's
        self.assertTrue((odd / '.git').is_file())
        self.git(odd, 'switch', '-q', '-c', 'dev'); self.run_ws(odd, 'remember', 'ODD-ONLY rule')
        (mine, saved), = [(n, t) for n, t in self.tasks().items() if b'ODD-ONLY' in t]
        with self.without_git():
            self.assertIn('ODD-ONLY', self.run_ws(odd, 'brief'))
            self.assertNotIn('ODD-ONLY', self.run_ws(beta, 'brief'))
            self.assert_beta_untouched(alpha, name, text); self.assert_beta_untouched(odd, name, text)
            self.assertNotIn('ODD-ONLY', self.run_ws(alpha, 'brief', code=None))

    def test_without_git_another_repositorys_task_without_a_branch_is_not_shown(self):
        alpha, _, name, text = self.two_under_one_parent()
        path = core.vault(self.root) / 'Tasks' / name
        text = re.sub(r'(?m)^branch:.*$', 'branch:', path.read_text(encoding='utf-8'), count=1)
        path.write_text(text, encoding='utf-8')
        silent = mock.patch.object(core, 'git_read', side_effect=subprocess.TimeoutExpired('git', 1))
        for lost in (self.without_git(), silent):
            with lost:
                self.assertNotIn('BETA-ONLY', self.run_ws(alpha, 'brief', code=None))
        self.assertEqual(path.read_text(encoding='utf-8'), text)


if __name__ == '__main__':
    unittest.main()
