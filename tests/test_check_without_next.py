"""`ws check` without a saved next step runs the test and saves its result; it invents no step and is no checkpoint."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_ws import Base
from testutil import run_ws, seeded_repo
from ws import check, cli, core

STAYS = ('status', 'checkpoint_at', 'checkpoint_count', 'checkpoint_commit', 'checkpoint_dirty', 'claimed_by', 'claim_token')
NOT_SAVED = 'Next action: Not saved yet. Choose the next step before continuing.'
WAY = ' Next step: not saved. Save it with: ws checkpoint {} --status in_progress --next "<exact next step>"'


class CheckWithoutNextTests(Base):
    def setUp(self):
        super().setUp()
        self.repo = self.root / 'repo'; seeded_repo(self.repo, 'main', {'code.py': 'x = 1\n'})
        config = json.loads((self.root / 'workspace.json').read_text(encoding='utf-8')); config['repos'] = [str(self.repo.resolve())]
        (self.root / 'workspace.json').write_text(json.dumps(config), encoding='utf-8')
        core.task_new(self.root, 'N-1', 'A task without a next step', repo='repo', branch='main'); core.claim(self.root, 'N-1', 'synthetic')
        self.addCleanup(os.chdir, os.getcwd()); os.chdir(self.repo)

    def ws(self, *args):
        return run_ws('--workspace-root', self.root, *args)

    def check(self, code='pass', *options, task='N-1'):
        return self.ws('check', '--task', task, *options, '--', sys.executable, '-c', code)

    def record(self):
        saved = core.task_read(self.root, 'N-1', ['Next action', 'Evidence', 'Failures', 'Findings'])
        return {k: saved['meta'].get(k) for k in STAYS}, saved['sections']

    def test_a_pass_is_recorded_and_nothing_else_changes(self):
        before, sections = self.record(); self.assertEqual(core.saved_next_action(sections['Next action'], before), '')
        result = self.check('print("tested")')
        self.assertEqual((result.returncode, result.stdout.strip()), (0, 'tested'), result.stderr)
        self.assertEqual(result.stderr.strip(), 'ws check: passed and recorded.' + WAY.format('N-1'))
        after, now = self.record()
        self.assertEqual(after, before)
        self.assertEqual((now['Next action'], now['Failures']), (sections['Next action'], sections['Failures']))
        self.assertIn('- Check passed (exit 0): ', now['Evidence'])
        brief = self.ws('brief').stdout
        self.assertIn(NOT_SAVED, brief); self.assertIn(', still current.', brief)
        self.assertEqual(core.validate(self.root)['errors'], [])
        (self.repo / 'code.py').write_text('x = 2\n', encoding='utf-8')
        self.assertNotIn('still current', self.ws('brief').stdout)

    def test_a_failure_is_recorded_with_its_exit_code_and_is_no_rejected_approach(self):
        before, sections = self.record()
        result = self.check('raise SystemExit(7)')
        self.assertEqual(result.returncode, 7)
        self.assertEqual(result.stderr.strip(), 'ws check: failed (exit 7) and recorded.' + WAY.format('N-1'))
        after, now = self.record()
        self.assertEqual((after, now['Next action']), (before, sections['Next action']))
        self.assertIn('- Check failed (exit 7): ', now['Evidence']); self.assertIn('exit code 7', now['Failures'])
        brief = self.ws('brief').stdout
        self.assertIn('Last recorded check failed', brief); self.assertNotIn('Do not redo', brief)
        self.assertEqual(core.validate(self.root)['errors'], [])

    def test_a_next_step_saved_while_the_test_runs_stays_and_counts(self):
        save = f'import subprocess, sys; subprocess.run([sys.executable, {str(core.KIT / "bin/ws")!r}, "--workspace-root", {str(self.root)!r}, "checkpoint", "N-1", "--status", "in_progress", "--next", "Written meanwhile"], check=True, capture_output=True)'
        result = self.check(save)
        self.assertEqual(result.returncode, 0, result.stderr)
        after, now = self.record()
        self.assertEqual((now['Next action'], after['status']), ('Written meanwhile', 'review'))
        self.assertIn('Check passed; task status saved as review.', result.stderr); self.assertNotIn('not saved', result.stderr)

    def test_a_change_between_reading_and_saving_loses_nothing(self):
        """Somebody saves in the moment after ws read the task again and before it writes."""
        real, turns = core.checkpoint, []
        def between(root, task, *args, **kwargs):
            if not turns: turns.append(1); real(root, task, 'in_progress', 'Written in between')
            return real(root, task, *args, **kwargs)
        with mock.patch.object(core, 'checkpoint', side_effect=between), mock.patch.object(sys, 'stderr'):
            self.assertEqual(check.run(self.root, 'N-1', [sys.executable, '-c', 'pass']), 0)
        after, now = self.record()
        self.assertEqual((now['Next action'], after['status']), ('Written in between', 'review'))
        self.assertEqual(now['Evidence'].count('- Check passed'), 1)

    def test_a_given_or_saved_next_step_works_as_before(self):
        result = self.check('pass', '--next', 'Ask for review.')
        self.assertIn('Check passed; task status saved as review. Review the work; if it is finished: ws checkpoint N-1 --status done\n', result.stderr)
        after, now = self.record(); self.assertEqual((now['Next action'], after['status'], after['checkpoint_count']), ('Ask for review.', 'review', '1'))
        failed = self.check('raise SystemExit(1)').stderr
        self.assertIn('checkpoint saved with status in_progress', failed)
        self.assertNotIn('Check passed; task status saved as review.', failed)
        self.assertEqual(self.record()[1]['Next action'], 'Ask for review.')

    def test_review_message_names_the_task_when_two_share_the_branch(self):
        core.task_new(self.root, 'N-2', 'Other work', repo='repo', branch='main')
        core.claim(self.root, 'N-2', 'synthetic')
        core.checkpoint(self.root, 'N-2', 'in_progress', 'Keep other task open.')
        before = core.task_read(self.root, 'N-2')['sha']
        result = self.check('pass', '--next', 'Look at the work.')
        self.assertEqual(result.returncode, 0, result.stderr)
        command = 'ws checkpoint N-1 --status done'
        self.assertIn(command + '\n', result.stderr)
        finished = self.ws(*command.split()[1:])
        self.assertEqual(finished.returncode, 0, finished.stderr)
        self.assertEqual(core.task_read(self.root, 'N-1', ['Next action'])['meta']['status'], 'done')
        self.assertEqual(core.task_read(self.root, 'N-2')['sha'], before)

    def test_an_empty_next_is_refused_before_the_run(self):
        ran = self.root / 'ran.txt'
        for value in ('', '  '):
            result = self.check(f'open({str(ran)!r}, "w")', '--next', value)
            self.assertEqual(result.returncode, 2); self.assertIn('`--next` is empty', result.stderr)
        self.assertFalse(ran.exists())

    def test_two_other_sessions_at_the_same_time_lose_nothing(self):
        """One check without a next step, one session that saves a next step and one that saves a decision."""
        ws = [sys.executable, str(core.KIT / 'bin/ws'), '--workspace-root', str(self.root)]
        for turn in range(5):
            with self.subTest(turn=turn):
                task, step, words = f'M-{turn}', f'Step {turn}', f'Decision {turn}'  # a new task each time: none has a step yet
                core.task_new(self.root, task, 'At the same time', repo='repo', branch='main'); core.claim(self.root, task, 'synthetic')
                jobs = [subprocess.Popen([*ws, *args], cwd=self.repo, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, encoding='utf-8') for args in (
                    ('check', '--task', task, '--', sys.executable, '-c', f'"turn {turn}"'), ('checkpoint', task, '--status', 'in_progress', '--next', step), ('remember', '--task', task, words))]
                said = [job.communicate(timeout=120)[1] for job in jobs]
                self.assertEqual([job.returncode for job in jobs], [0, 0, 0], said)
                text = core.task_path(self.root, task).read_text(encoding='utf-8')
                self.assertIn(f'turn {turn}', core.section(text, 'Evidence')); self.assertIn(words, core.section(text, 'Handoff'))
                self.assertEqual(core.section(text, 'Next action'), step)

    def test_notes_and_a_short_output_are_saved_too(self):
        result = self.check('print("a\\nb\\nc")', '--note', 'Findings=The third line counts', '--tail', '1')
        self.assertEqual(result.returncode, 0, result.stderr); self.assertTrue(result.stdout.startswith('c\n'), result.stdout)
        _, now = self.record(); self.assertIn('The third line counts', now['Findings']); self.assertIn('(full output: ', now['Evidence'])

    def test_a_finished_task_stays_finished(self):
        core.checkpoint(self.root, 'N-1', 'done'); before, _ = self.record()
        for code in (0, 3):
            result = self.check(f'raise SystemExit({code})'); self.assertEqual(result.returncode, code)
            self.assertIn(' and recorded.', result.stderr); self.assertNotIn('Next step', result.stderr)  # it needs none
            after, now = self.record(); self.assertEqual((after, now['Next action']), (before, ''))
        self.assertEqual(now['Evidence'].count('- Check '), 2)

    def test_a_result_that_cannot_be_saved_is_said(self):
        folder = core.task_path(self.root, 'N-1').parent
        for code, want in ((0, 3), (5, 5)):
            with self.subTest(code=code), mock.patch.object(core, 'atomic_write', side_effect=OSError(28, 'No space left on device')), mock.patch('sys.stderr') as err:
                self.assertEqual(check.run(self.root, 'N-1', [sys.executable, '-c', f'raise SystemExit({code})']), want)
                said = ''.join(c.args[0] for c in err.write.call_args_list)
                self.assertIn('but its result is not saved: ', said); self.assertIn('ws check: the test ran and ' + ('passed' if code == 0 else 'failed'), said); self.assertIn('run the same command again', said); self.assertNotIn('and recorded', said)
                self.assertEqual('the check passed but nothing was saved; exiting 3' in said, code == 0)
        self.assertTrue(folder.is_dir()); self.assertNotIn('- Check', self.record()[1]['Evidence'])

    def test_unclear_tasks_conflicts_and_another_repository_are_refused_before_the_run(self):
        ran = self.root / 'ran.txt'; code = f'open({str(ran)!r}, "w")'
        core.task_new(self.root, 'N-2', 'Another one', repo='repo', branch='main'); core.claim(self.root, 'N-2', 'synthetic')
        result = self.ws('check', '--', sys.executable, '-c', code); self.assertEqual(result.returncode, 2, result.stderr)
        with tempfile.TemporaryDirectory() as other:  # outside the private folder: inside it a check may run
            seeded_repo(Path(other) / 'shop', 'main', {'a': 'a'}); os.chdir(Path(other) / 'shop')
            result = self.check(code); os.chdir(self.repo)
        self.assertEqual(result.returncode, 2); self.assertIn('did not run the command', result.stderr)
        path = core.task_path(self.root, 'N-1'); good = path.read_text(encoding='utf-8')
        path.write_text(good.replace('## Evidence', '<<<<<<< ours\n## Evidence\n=======\n>>>>>>> theirs', 1), encoding='utf-8')
        self.assertEqual(self.check(code).returncode, 2)
        self.assertFalse(ran.exists())

    def test_the_claim_of_somebody_else_is_not_written_to(self):
        path = core.task_path(self.root, 'N-1'); meta = core.parse_meta(path.read_text(encoding='utf-8'))
        path.write_text(path.read_text(encoding='utf-8').replace('claim_token: ' + meta['claim_token'], 'claim_token: another'), encoding='utf-8'); before = path.read_bytes()
        for code, want in ((0, 3), (5, 5)):
            result = self.check(f'raise SystemExit({code})')
            self.assertEqual(result.returncode, want); self.assertIn('but its result is not saved: N-1 is claimed by', result.stderr)
        self.assertEqual(path.read_bytes(), before)

    def test_a_status_that_ws_does_not_know_stays_and_loses_no_result(self):
        path = core.task_path(self.root, 'N-1')
        for written in ('status: someday', 'other: x'):  # changed by hand, or gone
            with self.subTest(written):
                path.write_text(core.re.sub(r'(?m)^(status: .*|other: x)$', written, path.read_text(encoding='utf-8'), count=1), encoding='utf-8')
                result = self.check(f'"{written}"'); self.assertEqual(result.returncode, 0, result.stderr)
                text = path.read_text(encoding='utf-8'); self.assertIn(f'\n{written}\n', text); self.assertIn(written, core.section(text, 'Evidence'))

    def reminder(self, *commands):
        use = lambda name, **data: {'type': 'tool_use', 'name': name, 'input': data}
        return cli.unrecorded_work(self.root, [use('Edit', file_path='code.py'), *(use('Bash', command=c) for c in commands)])

    def test_the_reminder_asks_for_the_missing_step_after_a_check(self):
        self.check()
        said = self.reminder('ws check -- pytest')
        self.assertIn('The test result is saved. N-1 has no next step yet.', said); self.assertIn('`ws checkpoint N-1 --status in_progress --next "..."`', said)
        self.assertEqual(self.reminder('ws check -- pytest', 'ws checkpoint N-1 --status in_progress --next "Go on"'), '')
        self.assertEqual(self.reminder('ws check -- pytest && ws checkpoint N-1 --status in_progress --next "Go on"'), '')
        core.checkpoint(self.root, 'N-1', 'in_progress', 'Go on'); self.assertEqual(self.reminder('ws check -- pytest'), '')
        core.checkpoint(self.root, 'N-1', 'done'); self.assertEqual(self.reminder('ws check -- pytest'), '')

    def test_private_text_is_not_saved(self):
        ran = self.root / 'ran.txt'
        self.assertEqual(self.check(f'open({str(ran)!r}, "w")', '--note', 'Findings=secret #private').returncode, 2); self.assertFalse(ran.exists())
        self.assertEqual(self.check('pass', '--note', 'Findings=Known <private>secret</private>').returncode, 0)
        self.assertIn('Known', self.record()[1]['Findings'])
        self.assertNotIn('secret', core.task_path(self.root, 'N-1').read_text(encoding='utf-8'))

    def start_line(self, session):
        payload = json.dumps({'hook_event_name': 'SessionStart', 'cwd': str(self.repo.resolve()), 'session_id': session})
        out = subprocess.run([sys.executable, str(core.KIT / 'bin/ws'), '--workspace-root', str(self.root), 'brief', '--hook', '--client', 'claude'],
                             input=payload, cwd=self.repo, capture_output=True, encoding='utf-8').stdout
        return json.loads(out)['systemMessage']

    def test_the_line_at_session_start_names_a_check_that_is_all_there_is(self):
        self.assertEqual(self.start_line('1'), 'No saved memory yet for N-1 · next: ws remember "<decision>" or /handoff')
        self.check()
        self.assertEqual(self.start_line('2'), 'No decision or next step saved yet for N-1 · last recorded check still counts · next: ws remember "<decision>" or /handoff')
        self.check('raise SystemExit(1)')
        self.assertIn(' · last recorded check failed', self.start_line('3'))

    def tasks(self, branch):
        return [t for t in core.task_list(self.root) if t['branch'] == branch]

    def test_the_first_check_on_a_new_branch_makes_its_task_as_remember_does(self):
        other = core.task_path(self.root, 'N-1').read_bytes()
        for branch, options, want in (('fix-a', (), ('in_progress', core.BRANCH_NEXT)), ('fix-b', ('--next', 'Write the test'), ('review', 'Write the test'))):
            with self.subTest(branch=branch):
                subprocess.run(['git', 'switch', '-qc', branch], check=True, cwd=self.repo); self.assertEqual(self.tasks(branch), [])
                result = self.ws('check', *options, '--', sys.executable, '-c', 'print("ran")')
                self.assertEqual((result.returncode, result.stdout.strip()), (0, 'ran'), result.stderr)
                task, = self.tasks(branch); self.assertIn(f'Created and claimed task {task["id"]} for branch {branch}.', result.stderr)
                saved = core.task_read(self.root, task['id'], ['Next action', 'Evidence'])
                self.assertEqual((saved['meta']['status'], saved['sections']['Next action']), want)
                self.assertIn('- Check passed (exit 0): ', saved['sections']['Evidence'])
        self.assertEqual(core.task_path(self.root, 'N-1').read_bytes(), other)

    def test_a_refused_check_makes_no_task(self):
        ran = self.root / 'ran.txt'; code = f'open({str(ran)!r}, "w")'
        subprocess.run(['git', 'switch', '-qc', 'fix-a'], check=True, cwd=self.repo)
        for options in (('--next', ' '), ('--next', '<exact next action>'), ('--next', 'Go on', '--note', 'Findings=secret #private')):
            with self.subTest(options=options):
                self.assertEqual(self.ws('check', *options, '--', sys.executable, '-c', code).returncode, 2); self.assertEqual(self.tasks('fix-a'), [])
        for name in ('A-1', 'A-2'): core.task_new(self.root, name, name, repo='repo', branch='fix-a'); core.claim(self.root, name, 'synthetic')
        self.assertEqual(self.ws('check', '--', sys.executable, '-c', code).returncode, 2)  # two are in question: the person chooses
        self.assertEqual(sorted(t['id'] for t in self.tasks('fix-a')), ['A-1', 'A-2']); self.assertFalse(ran.exists())

    def test_a_command_that_never_started_leaves_no_result(self):
        before = core.task_path(self.root, 'N-1').read_bytes()
        result = self.ws('check', '--task', 'N-1', '--', 'no-such-program-here')
        self.assertEqual(result.returncode, 127); self.assertIn('Nothing ran or was saved', result.stderr)
        self.assertEqual(core.task_path(self.root, 'N-1').read_bytes(), before)

    def test_exit_3_of_the_test_is_not_the_exit_3_of_a_lost_save(self):
        self.check(); result = self.check('raise SystemExit(3)')
        self.assertEqual(result.returncode, 3); self.assertIn('ws check: failed (exit 3) and recorded.', result.stderr); self.assertNotIn('nothing was saved', result.stderr)
        self.assertEqual(self.record()[1]['Evidence'].count('- Check '), 2)  # the earlier result stays

    def test_the_placeholder_of_a_new_branch_is_not_a_saved_step(self):
        subprocess.run(['git', 'switch', '-qc', 'fix-login'], check=True, cwd=self.repo)
        self.start_line('1'); task, = [t for t in core.task_list(self.root) if t['branch'] == 'fix-login']
        before = core.task_read(self.root, task['id'], ['Next action']); self.assertEqual(before['sections']['Next action'], core.BRANCH_NEXT)
        result = self.check(task=task['id'])
        self.assertEqual((result.returncode, result.stderr.strip()), (0, 'ws check: passed and recorded.' + WAY.format(task['id'])))
        after = core.task_read(self.root, task['id'], ['Next action'])
        self.assertEqual({k: after['meta'].get(k) for k in STAYS}, {k: before['meta'].get(k) for k in STAYS})
        brief = self.ws('brief').stdout; self.assertIn(task['id'], brief)
        self.assertIn(NOT_SAVED, brief); self.assertNotIn(core.BRANCH_NEXT, self.start_line('2'))
        self.assertEqual(core.validate(self.root)['errors'], [])


if __name__ == '__main__':
    unittest.main()
