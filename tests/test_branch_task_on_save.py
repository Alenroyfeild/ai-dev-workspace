import contextlib
import io
import json
import subprocess
import unittest
from ws import cli, core
from mcp import server
import test_start


def git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], check=True, capture_output=True, encoding='utf-8').stdout


class BranchTaskOnSaveTests(unittest.TestCase):
    setUp = test_start.StartTests.setUp

    def run_ws(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try: code = cli.main(list(args))
            except core.WsError as exc: code, err = 1, io.StringIO(str(exc))
        return code, out.getvalue(), err.getvalue() if isinstance(err, io.StringIO) else str(err)

    def started(self):
        code, _, err = test_start.StartTests.start(self, '--yes')
        self.assertEqual(code, 0, err)
        self.root = core.find_root(None)

    def second_branch(self, name='second-task'):
        self.started()
        git(self.repo, 'switch', '-q', '-c', name)

    def branch_task(self):
        return core._branch_task_target(self.root)[2]

    def handoff(self, task):
        return core.task_read(self.root, task, ['Handoff'])['sections']['Handoff'] if 'sections' in core.task_read(self.root, task, ['Handoff']) else core.section(core.read_exact(core.task_path(self.root, task)), 'Handoff')

    def test_remember_on_new_branch_creates_and_claims(self):
        self.second_branch()
        code, out, err = self.run_ws('remember', 'Second decision')
        self.assertEqual(code, 0, err)
        self.assertRegex(err, r'Created and claimed task BR-[0-9a-f]{10} for branch second-task\.')
        self.assertIn('Decision: Second decision', self.handoff(self.branch_task()))
        self.assertEqual(core.sole_local_claim(self.root), self.branch_task())

    def test_checkpoint_on_new_branch_creates_and_claims(self):
        self.second_branch()
        code, out, err = self.run_ws('checkpoint', '--status', 'in_progress', '--next', 'Do the step')
        self.assertEqual(code, 0, err)
        self.assertRegex(err, r'Created and claimed task BR-[0-9a-f]{10} for branch second-task\.')
        self.assertEqual(json.loads(out)['task'], self.branch_task())

    def test_mcp_remember_on_new_branch(self):
        self.second_branch()
        reply = server.handle(self.root, {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': 'remember', 'arguments': {'text': 'MCP decision'}}})
        self.assertFalse(reply['result'].get('isError'), reply)
        self.assertIn('Decision: MCP decision', self.handoff(self.branch_task()))

    def test_existing_unclaimed_branch_task_is_claimed_not_duplicated(self):
        self.second_branch()
        core.task_new(self.root, 'second-task', 'second-task', branch='second-task', repo=str(self.repo))
        before = {t['id'] for t in core.task_list(self.root)}
        code, out, err = self.run_ws('remember', 'Reuse it')
        self.assertEqual(code, 0, err)
        self.assertIn('Claimed task second-task for branch second-task.', err)
        self.assertNotIn('Created', err)
        self.assertEqual({t['id'] for t in core.task_list(self.root)}, before)

    def test_branch_task_claimed_by_another_keeps_error(self):
        self.second_branch()
        core.task_new(self.root, 'second-task', 'second-task', branch='second-task', repo=str(self.repo))
        core.claim(self.root, 'second-task', 'someone-else')
        (self.root / '.ws' / 'claims' / 'second-task.json').unlink()  # another machine's claim
        code, out, err = self.run_ws('remember', 'Nope')
        self.assertNotEqual(code, 0)
        self.assertIn('No task selected for this save', err)

    def test_detached_head_keeps_error(self):
        self.started()
        git(self.repo, 'checkout', '-q', '--detach')
        before = {t['id'] for t in core.task_list(self.root)}
        code, out, err = self.run_ws('remember', 'Nope')
        self.assertNotEqual(code, 0)
        self.assertIn('HEAD is detached', err)
        self.assertEqual({t['id'] for t in core.task_list(self.root)}, before)

    def test_two_claimed_tasks_on_one_branch_keep_the_error(self):
        self.second_branch()
        self.assertEqual(self.run_ws('remember', 'First')[0], 0)
        core.task_new(self.root, 'second-task', 'second-task', branch='second-task', repo=str(self.repo))
        self.assertEqual(self.run_ws('claim', 'second-task', '--worker', 'fixture')[0], 0)
        self.assertEqual(self.run_ws('remember', 'In use', '--task', 'second-task')[0], 0)  # both tasks now hold work
        before = {t['id'] for t in core.task_list(self.root)}
        code, out, err = self.run_ws('remember', 'Which one?')
        self.assertNotEqual(code, 0)
        self.assertIn('No single claimed task', err)
        self.assertNotIn('Created', err)
        self.assertEqual({t['id'] for t in core.task_list(self.root)}, before)

    def test_capture_off_creates_no_task(self):
        self.second_branch()
        (self.root / 'workspace.json').write_text(json.dumps({**core.config(self.root), 'capture': False}), encoding='utf-8')
        before = {t['id'] for t in core.task_list(self.root)}
        code, out, err = self.run_ws('remember', 'Nope')
        self.assertNotEqual(code, 0)
        self.assertNotIn('Created', err)
        self.assertEqual({t['id'] for t in core.task_list(self.root)}, before)

    def test_private_text_is_refused_before_any_task_is_created(self):
        self.second_branch()
        before = {t['id'] for t in core.task_list(self.root)}
        code, out, err = self.run_ws('remember', 'secret #private')
        self.assertNotEqual(code, 0)
        self.assertEqual({t['id'] for t in core.task_list(self.root)}, before)

    def test_done_branch_task_is_not_claimed_and_can_be_reopened(self):
        self.second_branch()
        core.task_new(self.root, 'second-task', 'second-task', branch='second-task', repo=str(self.repo))
        core.claim(self.root, 'second-task', 'me')
        self.assertEqual(self.run_ws('checkpoint', '--status', 'done', '--next', 'Merged')[0], 0)
        core.release(self.root, 'second-task', None, None)
        path = core.task_path(self.root, 'second-task'); before = path.read_bytes()
        code, out, err = self.run_ws('remember', 'x')
        self.assertNotEqual(code, 0)
        self.assertIn('Task second-task for branch second-task is done. To reopen it: ws checkpoint second-task --status in_progress --next "<next step>"; for new work, create a branch. To read what it saved: ws task show second-task.', err)
        self.assertEqual(path.read_bytes(), before)
        code, out, err = self.run_ws('checkpoint', 'second-task', '--status', 'in_progress', '--next', 'Again')
        self.assertEqual(code, 0, err)

    def test_brief_hint_unchanged_when_nothing_saved(self):
        self.second_branch()
        hint = core._branch_hint(self.root)
        self.assertEqual(hint, 'Branch second-task has no task yet: the first ws remember or ws checkpoint creates and claims it.')
        self.assertFalse(core.task_path(self.root, 'second-task').exists())

    def test_brief_with_frontmatterless_branch_task_file_still_gives_a_hint(self):
        self.second_branch()
        path = core.task_path(self.root, 'second-task'); path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'just some notes, no frontmatter\n'); before = path.read_bytes()
        code, out, err = self.run_ws('brief')
        self.assertEqual(code, 0, err)
        self.assertNotIn('Traceback', out + err)
        self.assertIn('Branch second-task has no task yet', out)  # the hint falls back to a fresh task name
        self.assertEqual(path.read_bytes(), before)

    def test_brief_hint_with_capture_off_gives_the_commands(self):
        self.second_branch()
        (self.root / 'workspace.json').write_text(json.dumps({**core.config(self.root), 'capture': False}), encoding='utf-8')
        self.assertRegex(core._branch_hint(self.root), r'^Branch second-task has no task yet: run ws task new second-task second-task --branch second-task --repo \S+, then ws claim second-task\.$')
        core.task_new(self.root, 'second-task', 'second-task', branch='second-task', repo=str(self.repo))
        self.assertEqual(core._branch_hint(self.root), 'Branch second-task has task second-task: run ws claim second-task.')

    def test_brief_hint_for_done_task_gives_reopen_command(self):
        self.second_branch()
        core.task_new(self.root, 'second-task', 'second-task', branch='second-task', repo=str(self.repo))
        core.claim(self.root, 'second-task', 'me')
        self.assertEqual(self.run_ws('checkpoint', '--status', 'done', '--next', 'Merged')[0], 0)
        core.release(self.root, 'second-task', None, None)
        self.assertEqual(core._branch_hint(self.root), 'Task second-task for branch second-task is done. To reopen it: ws checkpoint second-task --status in_progress --next "<next step>"; for new work, create a branch. To read what it saved: ws task show second-task.')
        path = core.task_path(self.root, 'second-task')
        before = path.read_bytes()
        code, out, err = self.run_ws('task', 'show', 'second-task')
        self.assertEqual(code, 0, err)
        self.assertIn('Merged', out)
        self.assertEqual(path.read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
