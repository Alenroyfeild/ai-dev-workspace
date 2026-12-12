import unittest
from ws import core
import test_branch_task_on_save as base
from test_branch_task_on_save import git


B = base.BranchTaskOnSaveTests


class BranchRenameTests(unittest.TestCase):
    setUp, run_ws, started, second_branch, branch_task, handoff = B.setUp, B.run_ws, B.started, B.second_branch, B.branch_task, B.handoff

    def second_task(self, name='old-name'):
        self.second_branch(name)
        code, _, err = self.run_ws('remember', 'Earlier decision')
        self.assertEqual(code, 0, err)
        return self.branch_task()

    def task_ids(self):
        return {t['id'] for t in core.task_list(self.root)}

    def task_bytes(self, task):
        return core.task_path(self.root, task).read_bytes()

    def test_rename_follows_open_task(self):
        old = self.second_task()
        git(self.repo, 'branch', '-m', 'old-name', 'new-name')
        before = self.task_ids()
        code, _, err = self.run_ws('remember', 'After rename')
        self.assertEqual(code, 0, err)
        self.assertIn(f'Task {old} follows the renamed branch old-name -> new-name.', err)
        self.assertEqual(self.task_ids(), before)
        self.assertFalse([t for t in self.task_ids() if t.startswith('BR-') and t != old])
        meta = core.task_read(self.root, old, ['Handoff'])['meta']
        self.assertEqual(meta['branch'], 'new-name')
        handoff = self.handoff(old)
        self.assertIn('Decision: Earlier decision', handoff)
        self.assertIn('Decision: After rename', handoff)
        self.assertRegex(handoff, r'(?m)^Branch renamed old-name to new-name \(\d{4}-\d\d-\d\d\)\.$')
        self.assertEqual(next(t['title'] for t in core.task_list(self.root) if t['id'] == old), 'new-name')

    def test_task_claimed_elsewhere_is_not_moved(self):
        old = self.second_task()
        (self.root / '.ws' / 'claims' / f'{old}.json').unlink()  # the claim now belongs to another machine
        git(self.repo, 'branch', '-m', 'old-name', 'new-name')
        before = self.task_bytes(old)
        with self.assertRaisesRegex(core.WsError, 'claimed by'):
            core.session_task(self.root, str(self.repo))
        self.assertEqual(self.task_bytes(old), before)

    def test_session_start_path_follows(self):
        old = self.second_task()
        git(self.repo, 'branch', '-m', 'old-name', 'new-name')
        self.assertEqual(core.session_task(self.root, str(self.repo)), old)
        self.assertEqual(core.task_read(self.root, old, ['Handoff'])['meta']['branch'], 'new-name')

    def test_commit_after_rename_still_follows(self):
        old = self.second_task()
        git(self.repo, 'branch', '-m', 'old-name', 'new-name')
        git(self.repo, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-q', '--allow-empty', '-m', 'more')
        self.assertEqual(core.session_task(self.root, str(self.repo)), old)

    def test_done_task_not_repointed(self):
        old = self.second_task()
        code, _, err = self.run_ws('checkpoint', old, '--status', 'done')
        self.assertEqual(code, 0, err)
        git(self.repo, 'branch', '-m', 'old-name', 'new-name')
        before = self.task_bytes(old)
        self.run_ws('remember', 'After rename')
        self.assertEqual(self.task_bytes(old), before)
        self.assertEqual(core.task_read(self.root, old, ['Handoff'])['meta']['branch'], 'old-name')

    def test_recreated_branch_without_rename_entry(self):
        old = self.second_task()
        git(self.repo, 'switch', '-q', '-c', 'new-name')
        git(self.repo, 'branch', '-D', 'old-name')
        before = self.task_bytes(old)
        code, _, err = self.run_ws('remember', 'Fresh')
        self.assertEqual(code, 0, err)
        self.assertNotIn('follows the renamed', err)
        self.assertEqual(self.task_bytes(old), before)
        self.assertRegex(self.branch_task(), r'BR-[0-9a-f]{10}')

    def test_two_open_tasks_on_old_branch(self):
        old = self.second_task()
        core.task_new(self.root, 'hand-made', 'hand-made', branch='old-name', repo=str(self.repo))
        git(self.repo, 'branch', '-m', 'old-name', 'new-name')
        before = (self.task_bytes(old), self.task_bytes('hand-made'))
        self.run_ws('remember', 'After rename')  # run_ws turns WsError into an exit code
        self.assertEqual((self.task_bytes(old), self.task_bytes('hand-made')), before)

    def test_unreadable_reflog_behaves_as_before(self):
        self.started()
        git(self.repo, 'config', 'core.logAllRefUpdates', 'false')
        git(self.repo, 'switch', '-q', '-c', 'old-name')
        code, _, err = self.run_ws('remember', 'Earlier decision')
        self.assertEqual(code, 0, err)
        old = self.branch_task()
        git(self.repo, 'branch', '-m', 'old-name', 'new-name')
        before = self.task_bytes(old)
        self.run_ws('remember', 'After rename')
        self.assertEqual(self.task_bytes(old), before)

    def test_brief_hint_after_rename(self):
        old = self.second_task()
        git(self.repo, 'branch', '-m', 'old-name', 'new-name')
        self.assertIn(f'Branch new-name was renamed from old-name: the first ws remember or ws checkpoint moves task {old} to it.', core._branch_hint(self.root))


del B
