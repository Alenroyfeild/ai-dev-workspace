import json
import os
import subprocess
from unittest import mock

from test_ws import Base
from testutil import run_ws, seeded_repo
from ws import core


class RecordedPrNotesTests(Base):
    def setUp(self):
        super().setUp()
        self.repo = self.root / 'fixture'
        seeded_repo(self.repo, 'main', {'code.txt': 'original\n'})
        subprocess.run(['git', 'config', 'core.autocrlf', 'false'], cwd=self.repo, check=True, capture_output=True)  # Git on Windows else commits other bytes than were tested
        core.task_new(self.root, 'R-1', 'Refund rounding', branch='main', repo=str(self.repo))
        core.claim(self.root, 'R-1', 'fixture')
        core.checkpoint(self.root, 'R-1', 'in_progress', 'Inspect rounding',
                        notes={'Checks': '- Manual review: read totals\n- Compare two examples'})

    def ws(self, *args, code=0):
        result = run_ws('--workspace-root', self.root, *args, cwd=self.repo)
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stdout

    def brief(self, task):
        previous = os.getcwd()
        try:
            os.chdir(self.repo)
            return core.brief(self.root, task)
        finally:
            os.chdir(previous)

    def pr(self, *args):
        return self.ws('pr-notes', 'R-1', '--no-link', *args)

    def run_pass(self):
        self.ws('check', '--task', 'R-1', '--', 'git', 'ls-files', '--error-unmatch', 'code.txt')

    def run_fail(self):
        self.ws('check', '--task', 'R-1', '--', 'git', 'ls-files', '--error-unmatch', 'missing.txt', code=1)

    def test_actual_pass_edited_and_read_only(self):
        self.run_pass()
        before = core.task_path(self.root, 'R-1').read_bytes()
        base = self.pr()
        self.assertNotIn('#### Recorded check', base)
        notes = self.pr('--recorded-check')
        self.assertIn('#### Checks\n- Manual review: read totals\n- Compare two examples', notes)
        self.assertIn('Command: git ls-files --error-unmatch code.txt', notes)
        self.assertIn('Result: recorded passed (exit 0)', notes)
        self.assertIn('Files changed since: no (recorded project files match)', notes)
        self.assertEqual(json.loads(self.pr('--recorded-check', '--json'))['markdown'], notes)
        self.assertEqual(core.task_path(self.root, 'R-1').read_bytes(), before)
        (self.repo / 'code.txt').write_text('changed\n', encoding='utf-8')
        notes = self.pr('--recorded-check')
        self.assertIn('Files changed since: yes (recorded project files differ)', notes)
        self.assertNotIn('tested', notes.lower())
        self.assertEqual(core.task_path(self.root, 'R-1').read_bytes(), before)

    def test_committed_change_reports_new_snapshot(self):
        self.run_pass()
        (self.repo / 'code.txt').write_text('new committed text\n', encoding='utf-8')
        subprocess.run(['git', 'add', 'code.txt'], cwd=self.repo, check=True, capture_output=True)
        subprocess.run(['git', '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                        '-c', 'commit.gpgSign=false', 'commit', '-qm', 'Update fixture'],
                       cwd=self.repo, check=True, capture_output=True)
        self.assertIn('Files changed since: yes (recorded project files differ)', self.pr('--recorded-check'))

    def test_latest_failed_wins_and_does_not_infer_coverage(self):
        self.run_pass()
        self.run_fail()
        notes = self.pr('--recorded-check')
        self.assertIn('Command: git ls-files --error-unmatch missing.txt', notes)
        self.assertIn('Result: recorded failed (exit 1)', notes)
        self.assertIn('Files changed since: unknown', notes)
        self.assertNotIn('Result: recorded passed', notes)
        self.assertIn('#### Checks\n- Manual review: read totals\n- Compare two examples', notes)
        self.run_pass()
        self.assertIn('Result: recorded passed (exit 0)', self.pr('--recorded-check'))

    def test_prior_open_checks_match_brief_and_bounded_more_count(self):
        for name in ('one.txt', 'two.txt', 'three.txt'):
            self.ws('check', '--task', 'R-1', '--', 'git', 'ls-files', '--error-unmatch', name, code=1)
        self.ws('check', '--task', 'R-1', '--', 'git', 'log', '-1')
        evidence = core.task_read(self.root, 'R-1', ['Evidence'])['sections']['Evidence']
        expected = core._failed_earlier_line(evidence)
        self.assertIn('(+1 more)', expected)
        self.assertIn(expected, self.brief('R-1'))
        self.assertIn(expected, self.pr('--recorded-check'))

    def test_branchless_compares_open_files_like_brief(self):
        core.task_new(self.root, 'B-1', 'Totals', repo=str(self.repo))
        core.claim(self.root, 'B-1', 'fixture')
        core.checkpoint(self.root, 'B-1', 'in_progress', 'Inspect totals')
        self.ws('check', '--task', 'B-1', '--', 'git', 'ls-files', '--error-unmatch', 'code.txt')
        self.assertIn('Files changed since: no', self.ws('pr-notes', 'B-1', '--recorded-check'))
        subprocess.run(['git', 'checkout', '-b', 'ordinary-topic'], cwd=self.repo, check=True, capture_output=True)
        (self.repo / 'code.txt').write_text('changed on open branch\n', encoding='utf-8')
        for installed, said in (('ws', 'the code changed since'), (None, 'the files now differ')):  # without a `ws` to call the brief names no command
            with mock.patch.object(core.shutil, 'which', return_value=installed): self.assertIn(said, self.brief('B-1'))
        self.assertIn('Files changed since: yes', self.ws('pr-notes', 'B-1', '--recorded-check'))

    def test_a_plain_pytest_settles_no_file_outside_the_testpaths(self):
        (self.repo / 'pytest.ini').write_text('[pytest]\ntestpaths = tests/unit\n', encoding='utf-8')
        core.checkpoint(self.root, 'R-1', 'in_progress', 'Inspect rounding', notes={'Evidence': '- Check failed (exit 1): pytest tests/slow/test_pay.py at no-git on 2026-01-01T00:00:00Z\n'
                                                                                               '- Check passed (exit 0): pytest at no-git on 2026-01-02T00:00:00Z'})
        self.assertIn('Failed earlier, not run again since: pytest tests/slow/test_pay.py.', self.pr('--recorded-check'))

    def test_empty_and_old_record_without_snapshot(self):
        self.assertIn('No check result recorded.', self.pr('--recorded-check'))
        core.checkpoint(self.root, 'R-1', 'in_progress', 'Inspect rounding',
                        notes={'Evidence': '- Check passed (exit 0): python -m unittest at no-git on 2026-01-01T00:00:00Z'})
        notes = self.pr('--recorded-check')
        self.assertIn('Command: python -m unittest', notes)
        self.assertIn('Result: recorded passed (exit 0)', notes)
        self.assertIn('Files changed since: unknown', notes)

    def test_recorded_only_without_handwritten_checks(self):
        core.checkpoint(self.root, 'R-1', 'in_progress', 'Inspect rounding', notes={'Checks': ''})
        self.run_pass()
        notes = self.pr('--recorded-check')
        self.assertIn('Result: recorded passed (exit 0)', notes)
        self.assertNotIn('No decisions or checks saved yet', notes)
