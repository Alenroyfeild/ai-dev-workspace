import contextlib
import io
import os
import subprocess
import sys
import unittest
from ws import cli, core
import test_start


def git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], check=True, capture_output=True, encoding='utf-8').stdout


class WorktreeBranchTests(unittest.TestCase):
    """A Claude Code worktree (<repo>/.claude/worktrees/<name>) shares the workspace but has its own branch."""
    setUp = test_start.StartTests.setUp

    def run_ws(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try: code = cli.main(list(args))
            except core.WsError as exc: return 1, out.getvalue(), str(exc)
        return code, out.getvalue(), err.getvalue()

    def started_with_worktree(self):
        code, _, err = test_start.StartTests.start(self, '--yes')
        self.assertEqual(code, 0, err)
        self.root = core.find_root(None)
        self.main_task = core.sole_local_claim(self.root)
        self.assertTrue(self.main_task)
        self.worktree = self.repo / '.claude' / 'worktrees' / 'wt'
        git(self.repo, 'worktree', 'add', '-q', str(self.worktree), '-b', 'worktree-wt')
        return self.main_task

    def handoff(self, task):
        return core.task_read(self.root, task, ['Handoff'])['sections']['Handoff']

    def test_worktree_does_not_pick_the_main_checkout_task(self):
        main_task = self.started_with_worktree()
        before = self.handoff(main_task)
        os.chdir(self.worktree)
        self.assertEqual(core.sole_local_claim(self.root), '')
        self.assertNotEqual((core.current_task(self.root)[0] or {}).get('id'), main_task)
        self.run_ws('remember', 'Worktree decision')
        self.assertEqual(self.handoff(main_task), before)  # never saved into another branch's task

    def test_main_checkout_does_not_pick_the_worktree_task(self):
        main_task = self.started_with_worktree()
        core.task_new(self.root, 'wt-task', 'wt', branch='worktree-wt', repo=str(self.worktree))
        os.chdir(self.worktree)
        self.assertEqual(self.run_ws('claim', 'wt-task', '--worker', 'fixture')[0], 0)
        self.assertEqual(core.sole_local_claim(self.root), 'wt-task')
        os.chdir(self.repo)
        self.assertEqual(core.sole_local_claim(self.root), main_task)
        self.assertEqual(core.current_task(self.root)[0]['id'], main_task)

    def test_branch_target_and_save_name_the_worktree_branch(self):
        self.started_with_worktree()
        os.chdir(self.worktree)
        target = core._branch_task_target(self.root)
        self.assertEqual((target[0], target[1]), (self.worktree.resolve(), 'worktree-wt'))
        code, out, err = self.run_ws('remember', 'Worktree decision')
        self.assertEqual(code, 0, err)
        self.assertRegex(err, r'Created and claimed task BR-[0-9a-f]{10} for branch worktree-wt\.')

    def ws_proc(self, cwd, *args):
        """Run ws as a fresh process from cwd (a restart); returns (code, stdout, stderr)."""
        r = subprocess.run([sys.executable, str(core.KIT / 'bin/ws'), '--workspace-root', str(self.root), *args], cwd=cwd, capture_output=True, encoding='utf-8')
        return r.returncode, r.stdout, r.stderr

    def test_two_worktree_branches_keep_their_own_decisions_and_next_steps(self):
        """Branch A claimed by a first save; branch B unclaimed: B's first save creates and claims B's task, A unchanged."""
        code, _, err = test_start.StartTests.start(self, '--yes')
        self.assertEqual(code, 0, err)
        self.root = core.find_root(None)
        wt = {}
        for name in ('a', 'b'):
            wt[name] = self.repo / '.claude' / 'worktrees' / name
            git(self.repo, 'worktree', 'add', '-q', '-b', f'branch-{name}', str(wt[name]))
        code, _, err = self.ws_proc(wt['a'], 'remember', 'decision A'); self.assertEqual(code, 0, err)
        code, _, err = self.ws_proc(wt['a'], 'checkpoint', '--status', 'in_progress', '--next', 'next A'); self.assertEqual(code, 0, err)
        a_file = next(f for f in (self.root / 'vault' / 'Tasks').rglob('*.md') if 'decision A' in f.read_text(encoding='utf-8'))
        a_bytes = a_file.read_bytes()
        code, out, err = self.ws_proc(wt['b'], 'remember', 'decision B')
        self.assertEqual(code, 0, err)
        self.assertRegex(err, r'Created and claimed task BR-[0-9a-f]{10} for branch branch-b\.')
        self.assertEqual(a_file.read_bytes(), a_bytes)  # A never changed by B's first save
        code, _, err = self.ws_proc(wt['b'], 'checkpoint', '--status', 'in_progress', '--next', 'next B'); self.assertEqual(code, 0, err)
        for here, mine, other in (('a', ('decision A', 'next A'), ('decision B', 'next B')), ('b', ('decision B', 'next B'), ('decision A', 'next A'))):
            code, out, err = self.ws_proc(wt[here], 'brief'); self.assertEqual(code, 0, err)
            for text in mine: self.assertIn(text, out)
            for text in other: self.assertNotIn(text, out)

    def test_detached_worktree_picks_and_creates_no_branch_task(self):
        main_task = self.started_with_worktree()
        detached = self.repo / '.claude' / 'worktrees' / 'd'
        git(self.repo, 'worktree', 'add', '-q', '--detach', str(detached))
        before, tasks = self.handoff(main_task), sorted(t['id'] for t in core.task_list(self.root))
        os.chdir(detached)
        self.assertEqual(core.sole_local_claim(self.root), '')
        code, _, err = self.run_ws('brief')
        self.assertEqual(code, 0, err)
        self.run_ws('remember', 'Detached decision')
        self.assertEqual(self.handoff(main_task), before)  # never saved into the main checkout's task
        self.assertEqual(sorted(t['id'] for t in core.task_list(self.root)), tasks)  # and no task created

    def test_other_repo_or_no_repo_keeps_old_rule(self):
        main_task = self.started_with_worktree()
        os.chdir(self.root)  # the workspace folder is not a checkout of the repo
        self.assertEqual(core.sole_local_claim(self.root), main_task)


if __name__ == '__main__':
    unittest.main()
