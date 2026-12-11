import os
import subprocess
import unittest
from pathlib import Path
from ws import core
import test_start
import test_worktree_branch
git = test_worktree_branch.git


class WorktreeOutsideTests(unittest.TestCase):
    """A worktree outside the repo is served only when the declared repo lists it."""
    setUp = test_start.StartTests.setUp
    ws_proc = test_worktree_branch.WorktreeBranchTests.ws_proc

    def started(self):
        code, _, err = test_start.StartTests.start(self, '--yes')
        self.assertEqual(code, 0, err)
        self.root = core.find_root(None)
        return Path(self.tmp.name) / 'outside-wt'

    def tasks(self):
        return sorted(f.name for f in (self.root / 'vault' / 'Tasks').rglob('*.md'))

    def test_listed_worktree_outside_repo_saves_to_its_branch_task(self):
        wt = self.started()
        git(self.repo, 'worktree', 'add', '-q', str(wt), '-b', 'side')
        code, _, err = self.ws_proc(wt, 'remember', 'outside decision')
        self.assertEqual(code, 0, err)
        self.assertRegex(err, r'Created and claimed task BR-[0-9a-f]{10} for branch side\.')
        code, out, err = self.ws_proc(wt, 'brief')
        self.assertEqual(code, 0, err)
        self.assertIn('outside decision', out)

    def test_handmade_gitdir_file_is_still_refused(self):
        wt = self.started()
        wt.mkdir()
        (wt / '.git').write_text(f'gitdir: {self.repo / ".git"}\n', encoding='utf-8')
        before = self.tasks()
        code, _, err = self.ws_proc(wt, 'remember', 'forged')  # dev: no branch task, nothing created
        self.assertNotIn('Created and claimed', err)
        self.assertEqual(self.tasks(), before)
        with self.assertRaises(core.WsError):
            core.inside(wt, core.read_roots(self.root))

    def test_removed_worktree_is_refused_again(self):
        wt = self.started()
        git(self.repo, 'worktree', 'add', '-q', str(wt), '-b', 'gone')
        core.inside(wt, core.read_roots(self.root))  # listed: accepted
        git(self.repo, 'worktree', 'remove', '--force', str(wt))
        wt.mkdir()  # same path, no longer a worktree
        with self.assertRaises(core.WsError):
            core.inside(wt, core.read_roots(self.root))
        before = self.tasks()
        code, _, err = self.ws_proc(wt, 'remember', 'late')
        self.assertNotIn('Created and claimed', err)
        self.assertEqual(self.tasks(), before)

    def test_removed_worktree_is_refused_in_the_same_process(self):
        # The list is read live, so a long-running MCP server stops accepting a removed worktree at once.
        wt = self.started()
        git(self.repo, 'worktree', 'add', '-q', str(wt), '-b', 'brief')
        core.inside(wt, core.read_roots(self.root))
        git(self.repo, 'worktree', 'remove', '--force', str(wt))
        wt.mkdir()
        with self.assertRaises(core.WsError):
            core.inside(wt, core.read_roots(self.root))

    @unittest.skipIf(os.name == 'nt', 'Windows file names cannot contain newlines, so the forged listing cannot be created')
    def test_newline_in_a_worktree_name_cannot_forge_a_listing(self):
        # Plain --porcelain does not quote newlines: this name would add a fake "worktree /" entry.
        self.started()
        forged = Path(self.tmp.name) / 'inj\n\nworktree /\n'
        git(self.repo, 'worktree', 'add', '-q', str(forged), '-b', 'inj')
        for target in (Path('/'), Path(self.tmp.name) / 'elsewhere'):
            target.mkdir(exist_ok=True)
            with self.assertRaises(core.WsError):
                core.inside(target, core.read_roots(self.root))

    def test_deleted_but_unpruned_worktree_path_is_refused(self):
        # rm -rf leaves a "prunable" entry in git worktree list; a new directory at that path is not that worktree.
        wt = self.started()
        git(self.repo, 'worktree', 'add', '-q', str(wt), '-b', 'stale')
        subprocess.run(['rm', '-rf', str(wt)], check=True)
        wt.mkdir()
        with self.assertRaises(core.WsError):
            core.inside(wt, core.read_roots(self.root))

    def test_worktree_added_after_the_first_lookup_is_accepted(self):
        wt = self.started()
        with self.assertRaises(core.WsError):
            core.inside(wt, core.read_roots(self.root))  # fills the cache without wt
        git(self.repo, 'worktree', 'add', '-q', str(wt), '-b', 'later')
        core.inside(wt, core.read_roots(self.root))  # a miss re-reads the list once

    def test_subdirectory_of_listed_worktree_is_accepted_but_sibling_is_not(self):
        wt = self.started()
        git(self.repo, 'worktree', 'add', '-q', str(wt), '-b', 'sub')
        (wt / 'src').mkdir()
        core.inside(wt / 'src', core.read_roots(self.root))
        with self.assertRaises(core.WsError):
            core.inside(Path(self.tmp.name) / 'outside-wt-evil', core.read_roots(self.root))

    def test_other_roots_lists_stay_strict(self):
        wt = self.started()
        git(self.repo, 'worktree', 'add', '-q', str(wt), '-b', 'strict')
        with self.assertRaises(core.WsError): core.inside(wt, [self.root])
        with self.assertRaises(core.WsError): core.inside(wt, core.read_roots(self.root)[1:])


if __name__ == '__main__':
    unittest.main()
