"""Without an ID, saving picks the task the briefs show: the one claim holding work, not only a sole claim."""
import json
import re
import sys
import unittest
from unittest import mock
import test_task_proof as proof
from ws import core


class SavePicksLikeBriefTests(unittest.TestCase):
    git, repo, run_at, ws, ok, records, hook, mcp = (getattr(proof.TaskProofTests, n) for n in
                                                     ('git', 'repo', 'run_at', 'ws', 'ok', 'records', 'hook', 'mcp'))

    def setUp(self):
        proof.TaskProofTests.setUp(self)
        # Start over with setup's untouched branch task: the shared fixture already saved into it.
        self.mem = self.tmp / 'empty'
        self.env.pop('WS_ROOT')
        self.ok(self.ws(self.a, 'start', '--undo', '--yes'))
        self.ok(self.ws(self.a, 'start', '--yes', '--no-import', '--workspace', str(self.mem)))
        self.env['WS_ROOT'] = str(self.mem)
        (self.shell,) = self.tasks()

    def tasks(self):
        return sorted(p.stem for p in (self.mem / 'vault' / 'Tasks').glob('*.md') if p.stem.lower() != 'readme')

    def own(self, task, repo=None, branch='fix'):
        self.ok(self.ws(repo or self.a, 'task', 'new', task, 'Own work ' + task, '--branch', branch, '--repo', str(repo or self.a)))
        self.ok(self.ws(repo or self.a, 'claim', task))

    def saves(self):
        return (('remember', 'keep the parser small'), ('checkpoint', '--status', 'in_progress', '--next', 'write the parser'),
                ('check', '--next', 'run it again', '--', *proof.RUNS))

    def saved_into(self, task):
        for args in self.saves():
            before = self.records()
            said = self.ok(self.ws(self.a, *args))
            changed = [name for name, data in self.records().items() if before.get(name) != data]
            self.assertEqual(changed, [task + '.md'], (args, said))
            self.assertNotIn('Created and claimed', said)

    def refused_as_before(self):
        before = self.records()
        for args in self.saves():
            result = self.ws(self.a, *args)
            self.assertEqual(result.returncode, 2, (args, result.stdout, result.stderr))
            self.assertIn('No single claimed task: this branch has', result.stderr)
        self.assertEqual(self.records(), before)

    def test_own_task_beside_the_untouched_one_gets_the_save(self):
        self.check_own('AAA-1')

    def test_own_task_named_after_the_branch_task_gets_the_save(self):
        self.check_own('zzz-1')

    def check_own(self, task):
        self.own(task)
        self.briefs_show(task)
        self.saved_into(task)

    def briefs_show(self, task):
        for said in (self.hook(self.a, 'brief', 'SessionStart'), self.ok(self.ws(self.a, 'brief'))):
            self.assertRegex(said, r'Task %s(:|\\n|\n)' % re.escape(task))  # a task without a title of its own has no colon
        self.assertIn('Task: %s ' % task, self.mcp(self.a, 'brief', {}))

    def placeholder(self):
        """Replace setup's untouched task with the untouched BR- task a session start makes on a new branch."""
        (self.mem / 'vault' / 'Tasks' / (self.shell + '.md')).unlink()
        (self.mem / '.ws' / 'claims' / (self.shell + '.json')).unlink()
        self.hook(self.a, 'brief', 'SessionStart')
        (self.shell,) = self.tasks()
        self.assertTrue(self.shell.startswith('BR-'), self.shell)

    def done(self, task='AAA-0'):
        self.own(task)
        self.ok(self.ws(self.a, 'checkpoint', task, '--status', 'done'))

    def teammate(self, task='AAA-9'):
        self.own(task)
        self.ok(self.ws(self.a, 'remember', 'their work', '--task', task))
        (self.mem / '.ws' / 'claims' / (task + '.json')).unlink()  # claimed on another machine

    def test_own_task_named_after_the_placeholder_is_shown_and_saved(self):
        self.placeholder()
        self.check_own('GR-1')

    def test_a_done_task_does_not_bring_back_the_untouched_one(self):
        self.done()
        self.check_own('zzz-1')

    def test_session_start_selects_the_open_task_beside_a_done_one(self):
        self.done(); self.own('zzz-1')
        code = 'import sys; from pathlib import Path; from ws import core; print(core.session_task(Path(sys.argv[1]), sys.argv[2]))'
        self.assertEqual(self.ok(self.run_at(self.a, [sys.executable, '-c', code, str(self.mem), str(self.a)])).strip(), 'zzz-1')

    def test_a_teammates_task_on_the_branch_changes_nothing(self):
        self.teammate()
        self.check_own('zzz-1')

    def test_two_worked_tasks_still_refuse(self):
        self.own('AAA-1'); self.own('AAA-2')
        for task in ('AAA-1', 'AAA-2'): self.ok(self.ws(self.a, 'remember', 'used', '--task', task))
        for brief in (self.hook(self.a, 'brief', 'SessionStart'), self.ok(self.ws(self.a, 'brief')), self.mcp(self.a, 'brief', {})):
            self.assertNotIn('Own work', brief)  # IDs only, no task picked
        self.refused_as_before()

    def test_a_worked_branch_task_and_an_own_task_still_refuse(self):
        self.ok(self.ws(self.a, 'remember', 'the branch task was used'))
        self.own('AAA-1')
        self.refused_as_before()

    def test_the_untouched_task_alone_takes_the_first_save(self):
        self.saved_into(self.shell)

    def test_open_branchless_work_on_the_default_branch_still_stops_the_save(self):
        self.git(self.a, 'switch', '-q', 'main')
        self.hook(self.a, 'brief', 'SessionStart')  # the untouched task of this branch
        self.own('AAA-1', branch='main')
        self.ok(self.ws(self.a, 'task', 'new', 'TTT-1', 'Open work', '--repo', str(self.a)))
        self.ok(self.ws(self.a, 'claim', 'TTT-1', '--worker', 'mate'))
        self.ok(self.ws(self.a, 'checkpoint', 'TTT-1', '--status', 'in_progress', '--next', 'open step', '--worker', 'mate'))
        self.ok(self.ws(self.a, 'release', 'TTT-1', '--worker', 'mate'))
        self.assertNotIn('Task AAA-1:', self.ok(self.ws(self.a, 'brief')))
        before = self.records()
        for args in self.saves():  # checkpoint names the open task, the others the claims
            result = self.ws(self.a, *args)
            self.assertEqual(result.returncode, 2, (args, result.stdout, result.stderr))
        self.assertEqual(self.records(), before)

    def other_repository_task(self):
        other = self.repo('b')
        config = self.mem / 'workspace.json'
        data = json.loads(config.read_text(encoding='utf-8'))
        config.write_text(json.dumps(dict(data, repos=[str(self.a), str(other)])), encoding='utf-8')
        self.own('BBB-1', other)

    def test_a_task_of_another_listed_repository_is_never_chosen(self):
        self.other_repository_task()
        self.saved_into(self.shell)

    def test_the_own_task_wins_over_one_of_another_listed_repository(self):
        self.other_repository_task()
        self.own('AAA-1')
        self.saved_into('AAA-1')

    def without_a_repository(self, task, branch):
        """With two folders listed, `ws task new ... --branch` does not say which one is meant when that branch is not open here; 0.4.2 never saved it."""
        config = self.mem / 'workspace.json'
        data = json.loads(config.read_text(encoding='utf-8'))
        if len(data['repos']) < 2: config.write_text(json.dumps(dict(data, repos=[*data['repos'], str(self.tmp / 'removed')])), encoding='utf-8')
        self.ok(self.ws(self.a, 'task', 'new', task, 'Own work ' + task, '--branch', branch))
        record = self.mem / 'vault/Tasks' / (task + '.md'); record.write_text(core.set_meta(record.read_text(encoding='utf-8'), {'repo': ''}), encoding='utf-8')
        self.assertRegex((self.mem / "vault/Tasks" / (task + ".md")).read_text(encoding="utf-8"), r"(?m)^repo: *('')?$")
        self.ok(self.ws(self.a, 'claim', task))
        self.ok(self.ws(self.a, 'checkpoint', task, '--status', 'in_progress', '--next', 'Write the refund test'))

    def test_a_save_never_goes_into_the_task_of_another_branch(self):
        self.without_a_repository('PAY-1', 'pay')
        self.briefs_show(self.shell)
        self.saved_into(self.shell)
        self.assertIn('Write the refund test', (self.mem / 'vault/Tasks/PAY-1.md').read_text(encoding='utf-8'))
        self.git(self.a, 'switch', '-q', '-c', 'pay')
        self.assertIn('Task PAY-1:', self.ok(self.ws(self.a, 'brief')))
        self.saved_into('PAY-1')

    def test_a_task_of_this_branch_without_a_repository_still_gets_the_save(self):
        self.without_a_repository('FIX-1', 'fix')
        self.assertIn('Task FIX-1:', self.ok(self.ws(self.a, 'brief')))
        self.saved_into('FIX-1')

    def test_the_branch_of_this_folder_is_asked_once_for_many_tasks(self):
        self.without_a_repository('PAY-1', 'pay')
        one = self.mem / 'vault/Tasks/PAY-1.md'
        for n in range(2, 12): one.with_name(f'PAY-{n}.md').write_text(one.read_text(encoding='utf-8').replace('PAY-1', f'PAY-{n}'), encoding='utf-8')
        with mock.patch.object(core.Path, 'cwd', return_value=self.a), mock.patch.object(core, '_branch_here', return_value=self.a) as asked:
            core.current_task(self.mem)
        self.assertLessEqual(asked.call_count, 2)


if __name__ == '__main__':
    unittest.main()
