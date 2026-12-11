import contextlib
import io
import os
import subprocess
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
        self.assertEqual(self.run_ws('claim', 'wt-task')[0], 0)
        self.assertEqual(core.sole_local_claim(self.root), 'wt-task')
        os.chdir(self.repo)
        self.assertEqual(core.sole_local_claim(self.root), main_task)
        self.assertEqual(core.current_task(self.root)[0]['id'], main_task)

    def test_other_repo_or_no_repo_keeps_old_rule(self):
        main_task = self.started_with_worktree()
        os.chdir(self.root)  # the workspace folder is not a checkout of the repo
        self.assertEqual(core.sole_local_claim(self.root), main_task)


if __name__ == '__main__':
    unittest.main()
