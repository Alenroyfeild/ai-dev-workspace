"""`ws check` keeps a next step saved while it ran, and every view tells the newest recorded run from what was rejected."""
import contextlib
import io
import os
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from test_ws import Base
from testutil import run_ws
from ws import check, cli, core, needs_you, portable_export, resume, sharing, start_line

WS = [sys.executable, str(Path(__file__).resolve().parents[1] / 'bin/ws')]
STEP_A, STEP_B = 'Step A: write the form', 'Step B: call the supplier first'
WAIT = "import os,sys,time\nopen('started','w').close()\nend=time.time()+60\nwhile not os.path.exists('go') and time.time()<end: time.sleep(.05)\nsys.exit(int(sys.argv[1]))"


class NewestTruth(Base):
    def setUp(self):
        super().setUp()
        patch = mock.patch('ws.core.shutil.which', return_value=None)  # no host claude or codex may shape the output
        patch.start(); self.addCleanup(patch.stop)
        self.repo = self.root / 'fixture'
        self.repo.mkdir()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.repo)
        self.git('init', '-q')
        (self.repo / '.gitignore').write_text('started\ngo\n')
        (self.repo / 'code.py').write_text('a = 1\n')
        self.git('add', '.'); self.git('commit', '-qm', 'first')
        core.task_new(self.root, 'N-1', 'Order form', repo=str(self.repo))
        core.claim(self.root, 'N-1', 'synthetic')
        core.checkpoint(self.root, 'N-1', 'in_progress', STEP_A)

    def git(self, *args):
        subprocess.run(['git', '-c', 'user.name=Synthetic', '-c', 'user.email=synthetic@example.invalid', '-c', 'core.hooksPath=', *args],
                       cwd=self.repo, check=True, capture_output=True)

    def ws(self, *args, code=0):
        result = run_ws('--workspace-root', self.root, *args, cwd=self.repo)
        self.assertEqual(result.returncode, code, result.stderr)
        return result

    def run_check(self, name, code=0):
        """A short command that names itself in every view: it passes, or with code 1 it looks for a file that is not there."""
        command = ('git', 'ls-files', '--error-unmatch', name) if code else ('git', 'log', '-1', '--grep=' + name)
        return self.ws('check', '--task', 'N-1', '--', *command, code=code)

    def section(self, name):
        return core.task_read(self.root, 'N-1', [name])['sections'][name]

    def inline(self, *args):
        """`ws check` in this process; (exit code, what it said)."""
        said = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(said):
            return cli.main(['--workspace-root', str(self.root), 'check', '--task', 'N-1', *args]), said.getvalue()

    def views(self):
        return {'brief': core.brief(self.root), 'resume': resume.build(self.root), 'recap': core.recap(self.root)['markdown'],
                'start': start_line.with_check(self.root, 'N-1', 'Remembered: next: go')}

    # --- (a) the next step ---

    def two_terminals(self, code):
        first = subprocess.Popen([*WS, '--workspace-root', str(self.root), 'check', '--task', 'N-1', '--',
                                  sys.executable, '-c', WAIT, str(code)], cwd=self.repo, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(lambda: first.poll() is None and first.kill())
        end = time.monotonic() + 60
        while not (self.repo / 'started').exists() and time.monotonic() < end and first.poll() is None: time.sleep(.05)
        self.ws('checkpoint', 'N-1', '--status', 'in_progress', '--next', STEP_B)
        (self.repo / 'go').touch()
        _, said = first.communicate(timeout=60)
        self.assertEqual(first.returncode, code, said)
        return said

    def test_step_saved_in_a_second_terminal_stays_after_a_pass(self):
        said = self.two_terminals(0)
        self.assertEqual(self.section('Next action'), STEP_B)
        self.assertIn('- Check passed', self.section('Evidence'))
        self.assertNotIn('replaced the next step', said)
        self.assertIn(STEP_B, core.brief(self.root))

    def test_step_saved_in_a_second_terminal_stays_after_a_failure(self):
        self.two_terminals(3)
        self.assertEqual(self.section('Next action'), STEP_B)
        self.assertIn('- Check failed (exit 3)', self.section('Evidence'))

    def test_two_checks_at_once_are_both_recorded(self):
        running = [subprocess.Popen([*WS, '--workspace-root', str(self.root), 'check', '--task', 'N-1', '--', 'git', 'log', '-1', f'--grep=at-once-{n}'],
                                    cwd=self.repo, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for n in range(4)]
        said = [one.communicate(timeout=120)[1] for one in running]
        self.assertEqual([one.returncode for one in running], [0] * 4, said)
        for n in range(4): self.assertIn(f'--grep=at-once-{n} ', self.section('Evidence'))
        self.assertEqual(self.section('Next action'), STEP_A)

    def save_between_read_and_write(self, times):
        """Another terminal saves right after `ws check` read the record for its own save."""
        real, left = check.core.task_read, [times]
        def read(root, task_id, sections=None, **more):
            record = real(root, task_id, sections, **more)
            if sections == ['Next action', 'Evidence'] and left[0]:
                left[0] -= 1
                core.checkpoint(self.root, 'N-1', 'in_progress', f'{STEP_B} {left[0]}')
            return record
        return mock.patch.object(check.core, 'task_read', read)

    def test_step_saved_in_the_last_moment_stays_and_the_result_is_saved(self):
        with self.save_between_read_and_write(2):
            code, said = self.inline('--', sys.executable, '-c', '')
        self.assertEqual(code, 0, said)
        self.assertEqual(self.section('Next action'), STEP_B + ' 0')
        self.assertEqual(self.section('Evidence').count('- Check passed'), 1)

    @contextlib.contextmanager
    def busy_for(self, seconds):
        """Another update holds the workspace for this long, longer than one save waits for it."""
        held, free = threading.Event(), threading.Event()
        def hold():
            with core.lock(self.root): held.set(); free.wait(seconds)
        other = threading.Thread(target=hold); other.start()
        try:
            self.assertTrue(held.wait(30))
            yield
        finally: free.set(); other.join()  # not addCleanup, which runs after tearDown: Windows cannot delete the open lock file

    def test_a_check_waits_for_a_busy_workspace_and_is_saved_once(self):
        with self.busy_for(1.5), mock.patch.object(core, 'LOCK_WAIT', .1): code, said = self.inline('--', sys.executable, '-c', '')
        self.assertEqual(code, 0, said)
        self.assertEqual(self.section('Evidence').count('- Check passed'), 1)

    def test_the_wait_for_a_busy_workspace_has_an_end(self):
        with self.busy_for(60), mock.patch.object(core, 'LOCK_WAIT', .1), mock.patch.object(check, 'SAVE_SECONDS', .5): code, said = self.inline('--', sys.executable, '-c', '')
        self.assertEqual(code, 3, said)
        self.assertIn('Another workspace update is running', said)

    def test_a_caller_with_its_own_sha_is_still_refused(self):
        sha = core.task_read(self.root, 'N-1')['sha']
        with self.save_between_read_and_write(1):
            code, said = self.inline('--expected-sha', sha, '--', sys.executable, '-c', '')
        self.assertEqual(code, 3, said)
        self.assertEqual(self.section('Next action'), STEP_B + ' 0')
        self.assertNotIn('- Check passed', self.section('Evidence'))

    def test_a_given_next_step_wins_and_names_what_it_replaced(self):
        code, said = self.inline('--next', 'Step C', '--', *WS, '--workspace-root', str(self.root), 'checkpoint', 'N-1', '--status', 'in_progress', '--next', STEP_B)
        self.assertEqual(code, 0, said)
        self.assertEqual(self.section('Next action'), 'Step C')
        self.assertIn('replaced the next step: ' + STEP_B, said)

    def test_task_finished_meanwhile_does_not_get_its_old_step_back(self):
        finish = [*WS, '--workspace-root', str(self.root), 'checkpoint', 'N-1', '--status', 'done']
        code, said = self.inline('--', sys.executable, '-c', f'import subprocess, sys; subprocess.run({finish!r}, check=True); sys.exit(4)')
        self.assertEqual(code, 4, said)
        self.assertNotIn(STEP_A, self.section('Next action'))
        self.assertIn('- Check failed (exit 4)', self.section('Evidence'))
        self.assertEqual(core.task_read(self.root, 'N-1', ['Evidence'])['meta']['status'], 'done')

    # --- (b) a failed run is history, not a rejected approach ---

    def advice(self):
        """What each view lists as tried and rejected."""
        record = core.task_read(self.root, 'N-1')['text']
        kept = lambda text, start: '\n'.join(l for l in text.splitlines() if l.strip().startswith(start))
        exported = str(portable_export.render_handoff(self.root, 'N-1'))
        listed = core.brief(self.root).partition('Do not redo:')[2]
        for after in ('\nLast evidence', '\nLast recorded check', '\nLast passing check'): listed = listed.partition(after)[0]  # what the brief says about checks is no advice
        return {'brief': listed, 'resume': kept(resume.build(self.root), 'Do not redo:'),
                'recap': kept(core.recap(self.root)['markdown'], '- Rejected:'),
                'pr-notes': core.pr_notes(self.root, 'N-1')['markdown'].partition('Tried and rejected')[2],
                'export': exported.partition('Do not redo')[2].partition('Last evidence')[0],
                'runbook': sharing._runbook(record, {'status': 'done'}).partition('## Dead ends')[2].partition('## ')[0]}

    def test_failed_run_is_never_listed_as_rejected(self):
        self.run_check('unit-suite', code=1)
        for when in ('after the failure', 'after the pass'):
            for view, said in self.advice().items():
                with self.subTest(view=view, when=when): self.assertNotIn('unit-suite', said)
            (self.repo / 'unit-suite').touch(); self.git('add', 'unit-suite')
            self.ws('check', '--task', 'N-1', '--', 'git', 'ls-files', '--error-unmatch', 'unit-suite')  # the same command passes now
        self.assertIn('unit-suite', self.section('Failures'))  # the history keeps it
        self.assertIn('- Check failed (exit 1)', self.section('Evidence'))

    def test_the_persons_own_notes_stay_rejected(self):
        self.ws('check', '--task', 'N-1', '--note', 'Failures=A longer timeout hides it', '--note', 'Do not redo=Raw requests',
                '--', sys.executable, '-c', 'raise SystemExit(1)', 'unit-suite', code=1)
        for view, said in self.advice().items():
            with self.subTest(view=view):
                self.assertIn('A longer timeout hides it', said)
                self.assertIn('Raw requests', said)
                self.assertNotIn('unit-suite', said)

    def test_a_run_that_a_person_put_under_do_not_redo_stays_there(self):
        self.ws('checkpoint', 'N-1', '--status', 'in_progress', '--next', STEP_A, '--note', 'Do not redo=Check failed with exit code 1: the old load test')
        for view, said in self.advice().items():
            with self.subTest(view=view): self.assertIn('the old load test', said)

    def test_no_line_of_a_command_with_line_breaks_is_left_behind(self):
        self.ws('check', '--task', 'N-1', '--', sys.executable, '-c', 'import sys\nsecond_line = 1\nsys.exit(1)', code=1)
        for view, said in self.advice().items():
            with self.subTest(view=view): self.assertNotIn('second_line', said)

    # --- (c) the newest run, and apart from it the last pass ---

    def test_every_view_names_the_newest_of_several_failures(self):
        self.run_check('unit-suite'); self.run_check('integration-suite', code=1); self.run_check('lint-suite', code=1)
        views = self.views()
        for view in ('brief', 'resume'):
            line = next(l for l in views[view].splitlines() if l.startswith('Last passing check'))
            with self.subTest(view=view):
                self.assertIn('unit-suite', line.partition(';')[0])
                self.assertIn('still current', line)  # the pass still matches the files
                self.assertIn('the last recorded check failed: ', line)
                self.assertIn('lint-suite', line)
                self.assertNotIn('integration-suite', line)
        self.assertIn('lint-suite', views['recap'].partition('The last recorded check failed')[2].splitlines()[0])
        self.assertIn('; the last pass still matches the files: git log -1 --grep=unit-suite', views['recap'])
        self.assertEqual(views['start'], 'Remembered: last recorded check failed, the last pass still matches the files · next: go')

    def test_the_last_pass_is_judged_apart_from_a_newer_failure(self):
        self.run_check('unit-suite'); self.run_check('lint-suite', code=1)
        (self.repo / 'code.py').write_text('a = 2\n')
        for view in ('brief', 'resume'):
            line = next(l for l in self.views()[view].splitlines() if l.startswith('Last passing check'))
            with self.subTest(view=view):
                self.assertNotIn('still current', line)
                self.assertIn('the last recorded check failed', line)
        self.assertIn('; the last pass is older than the code: git log -1 --grep=unit-suite', self.views()['recap'])
        self.assertIn('last recorded check failed, the last pass is older than the code', self.views()['start'])

    def test_the_last_pass_is_not_forgotten_after_many_failures(self):
        self.run_check('unit-suite')
        for n in range(check.MAX_CHECK_LINES + 2): self.run_check(f'lint-{n}', code=1)
        lines = [l for l in self.section('Evidence').splitlines() if l.startswith('- Check ')]
        self.assertEqual(len(lines), check.MAX_CHECK_LINES + 3)  # the pass and all twelve failures: each is another command, and none has passed since
        self.assertIn('--grep=unit-suite', lines[0])
        self.assertIn(f'lint-{check.MAX_CHECK_LINES + 1} ', lines[-1])
        self.assertIn('unit-suite at', next(l for l in core.brief(self.root).splitlines() if l.startswith('Last passing check')))

    @unittest.skipUnless(os.name == 'posix', 'only here a process ends by a signal, with a negative code')
    def test_a_check_that_was_killed_is_the_newest_too(self):
        self.run_check('unit-suite')
        self.inline('--', sys.executable, '-c', 'import os, signal; os.kill(os.getpid(), signal.SIGKILL)')
        self.assertIn('- Check failed (exit -9)', self.section('Evidence'))
        for view, said in self.views().items():
            with self.subTest(view=view): self.assertIn('last recorded check failed', said)
        for view, said in self.advice().items():
            with self.subTest(view=view): self.assertNotIn('SIGKILL', said)

    def test_a_failure__without_any_pass_is_said(self):
        self.run_check('unit-suite', code=1)
        views = self.views()
        for view in ('brief', 'resume'):
            with self.subTest(view=view):
                self.assertTrue([l for l in views[view].splitlines() if l.startswith('Last recorded check failed: ') and l.endswith('no passing check is recorded.')], views[view])

    def test_a_pass_after_failures_is_the_newest(self):
        self.run_check('lint-suite', code=1); self.run_check('lint-suite')
        for view, said in self.views().items():
            with self.subTest(view=view): self.assertNotIn('check failed:', said.lower())
        self.assertIn('last recorded check still counts', self.views()['start'])

    def test_resume_shows_the_newest_evidence_first_of_all(self):
        for n in range(6): self.run_check(f'suite-{n}')
        self.run_check('suite-last', code=1)
        line = next(l for l in resume.build(self.root).splitlines() if l.startswith('Evidence: '))
        self.assertIn('Check failed', line + self.section('Evidence').splitlines()[-1])
        self.assertIn(self.section('Evidence').splitlines()[-1].split(' on ')[1][:16], line)
        self.assertIn('ws task show N-1 --section Evidence', line)

    # --- (d) and (e) the words ---

    def test_an_empty_list_says_what_it_looked_for(self):
        self.run_check('unit-suite', code=1)
        self.assertEqual(needs_you.text(needs_you.items(self.root)), 'No pending reviews, blockers or worker requests.')

    def test_a_check_that_cannot_start_leaves_the_last_recorded_one(self):
        self.run_check('unit-suite')
        before = self.section('Evidence')
        said = self.ws('check', '--task', 'N-1', '--', 'no-such-runner-for-this-test', code=127).stderr
        self.assertIn('your last recorded check is unchanged', said)
        self.assertEqual(self.section('Evidence'), before)
        self.assertIn('last recorded check still counts', self.views()['start'])


if __name__ == '__main__':
    unittest.main()
