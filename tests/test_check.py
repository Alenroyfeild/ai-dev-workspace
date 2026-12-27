import json
import os
import shlex
import subprocess
import sys
import unittest
from pathlib import Path

from test_ws import Base
from testutil import run_ws, seeded_repo
from ws import core


class CheckFuseTests(Base):
    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'synthetic')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Run the focused check.')

    def test_passing_check_saves_review_and_preserves_output(self):
        result = run_ws('--workspace-root', self.root, 'check', '--task', 'T-1', '--next', 'Ask for review.', '--',
                        sys.executable, '-c', 'print("check passed")')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('check passed', result.stdout)
        saved = core.task_read(self.root, 'T-1', ['Next action'])
        self.assertEqual(saved['meta']['status'], 'review')
        self.assertEqual(saved['sections']['Next action'], 'Ask for review.')

    def test_failing_check_saves_wip_and_records_failure(self):
        result = run_ws('--workspace-root', self.root, 'check', '--task', 'T-1', '--', sys.executable,
                        '-c', 'print("check failed"); raise SystemExit(7)')
        self.assertEqual(result.returncode, 7)
        self.assertIn('Check failed (exit 7); checkpoint saved with status in_progress.', result.stderr)
        saved = core.task_read(self.root, 'T-1', ['Failures', 'Next action'])
        self.assertEqual(saved['meta']['status'], 'in_progress')
        self.assertIn('exit code 7', saved['sections']['Failures'])
        self.assertEqual(saved['sections']['Next action'], 'Run the focused check.')

    def test_passing_check_records_evidence_line(self):
        result = run_ws('--workspace-root', self.root, 'check', '--task', 'T-1', '--', sys.executable, '-c', 'pass')
        self.assertEqual(result.returncode, 0, result.stderr)
        saved = core.task_read(self.root, 'T-1', ['Evidence', 'Failures'])
        line = saved['sections']['Evidence']
        self.assertIn('Check passed (exit 0)', line)
        self.assertIn('-c pass at no-git', line)
        self.assertRegex(line, r'on \d{4}-\d\d-\d\dT[\d:]+Z')
        self.assertNotIn('exit code', saved['sections']['Failures'])
        run_ws('--workspace-root', self.root, 'check', '--task', 'T-1', '--', sys.executable, '-c', 'pass')
        again = core.task_read(self.root, 'T-1', ['Evidence'])['sections']['Evidence']
        self.assertEqual(len(again.splitlines()), 2)  # earlier evidence is kept

    def test_evidence_cli_shows_task_repo_head_on_one_line(self):
        repo = self.root / 'repo'
        seeded_repo(repo, 'main', {'example.txt': 'fixture'})
        head = subprocess.check_output(['git', 'rev-parse', '--short=7', 'HEAD'], cwd=repo, text=True).strip()
        core.task_new(self.root, 'GIT-1', 'Fixture with a repo', repo='repo')
        core.claim(self.root, 'GIT-1', 'synthetic')
        core.checkpoint(self.root, 'GIT-1', 'in_progress', 'Run the focused check.')
        self.addCleanup(os.chdir, os.getcwd()); os.chdir(repo)  # a check starts only in the task's repository
        result = run_ws('--workspace-root', self.root, 'check', '--task', 'GIT-1', '--',
                        sys.executable, '-c', 'pass', 'first\nsecond')
        self.assertEqual(result.returncode, 0, result.stderr)
        evidence = run_ws('--workspace-root', self.root, 'task', 'show', 'GIT-1', '--section', 'Evidence')
        self.assertEqual(evidence.returncode, 0, evidence.stderr)
        line, = json.loads(evidence.stdout)['sections']['Evidence'].splitlines()
        self.assertRegex(line, rf'first second.* at {head} on \d{{4}}-\d\d-\d\dT[\d:]+Z')

    def test_evidence_keeps_foreign_lines_and_caps_check_lines(self):
        path = core.existing_task_path(self.root, 'T-1')
        block = '<!-- ws:captured:x -->\ncaptured fact\n<!-- /ws:captured -->'
        text = core.set_section(path.read_text(encoding='utf-8'), 'Evidence', 'Ran the suite by hand.\n' + block + '\nSee PR 12.')
        path.write_text(text, encoding='utf-8')
        for _ in range(12):
            run_ws('--workspace-root', self.root, 'check', '--task', 'T-1', '--', sys.executable, '-c', 'pass')
        evidence = core.task_read(self.root, 'T-1', ['Evidence'])['sections']['Evidence']
        for kept in ('Ran the suite by hand.', block, 'See PR 12.'):
            self.assertIn(kept, evidence)
        self.assertEqual(evidence.count('- Check passed (exit 0): '), 10)

    def test_failing_check_records_no_evidence(self):
        run_ws('--workspace-root', self.root, 'check', '--task', 'T-1', '--', sys.executable, '-c', 'raise SystemExit(3)')
        saved = core.task_read(self.root, 'T-1', ['Evidence', 'Failures'])
        self.assertNotIn('Check passed', saved['sections']['Evidence'])
        self.assertIn('exit code 3', saved['sections']['Failures'])

    def test_evidence_redacts_secrets_in_command(self):
        secret = 'sk-ant-api03-' + 'A1b2C3d4' * 5
        run_ws('--workspace-root', self.root, 'check', '--task', 'T-1', '--', sys.executable, '-c', 'pass', secret)
        evidence = core.task_read(self.root, 'T-1', ['Evidence'])['sections']['Evidence']
        self.assertIn('Check passed', evidence)
        self.assertNotIn(secret, evidence)

    def test_no_claim_hint_names_the_task_flag(self):
        core.release(self.root, 'T-1', None, None)
        result = run_ws('--workspace-root', self.root, 'check', '--next', 'n', '--', sys.executable, '-c', 'pass')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('`ws task new <id> "<title>"`', result.stderr)
        self.assertIn('`ws check --task <id> --next "<exact next action>" -- <command>`', result.stderr)
        self.assertNotIn('`ws check <id>', result.stderr)

        create = run_ws('--workspace-root', self.root, 'task', 'new', 'T-2', 'First check')
        self.assertEqual(create.returncode, 0, create.stderr)
        recovered = run_ws('--workspace-root', self.root, 'check', '--task', 'T-2', '--next',
                           'Review the check result.', '--', sys.executable, '-c', 'print("first check passed")')
        self.assertEqual(recovered.returncode, 0, recovered.stderr)
        self.assertIn('first check passed', recovered.stdout)
        self.assertEqual(core.task_read(self.root, 'T-2', ['Next action'])['sections']['Next action'],
                         'Review the check result.')

    def test_no_command_behaves_like_plain_checkpoint(self):
        result = run_ws('--workspace-root', self.root, 'check', '--task', 'T-1', '--status', 'done')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['status'], 'done')
        self.assertEqual(core.task_read(self.root, 'T-1', ['Next action'])['meta']['status'], 'done')

    def test_large_output_is_bounded_and_child_exit_code_is_unchanged(self):
        result = run_ws('--workspace-root', self.root, 'check', '--task', 'T-1', '--', sys.executable,
                        '-c', 'import sys; sys.stdout.write("x" * 200000); raise SystemExit(23)')
        self.assertEqual(result.returncode, 23)
        self.assertLessEqual(len(result.stdout.encode()), 1024)
        self.assertIn('long output; the rest goes to ', result.stdout)
        self.assertEqual(core.task_read(self.root, 'T-1', ['Next action'])['meta']['status'], 'in_progress')

    def _check(self, *args):
        return run_ws('--workspace-root', self.root, 'check', '--task', 'T-1', *args)

    def test_task_changed_during_run_still_saves(self):
        path = str(core.existing_task_path(self.root, 'T-1'))
        code = f'open({path!r}, "a").write("\\n<!-- edited during check -->\\n")'
        result = self._check('--', sys.executable, '-c', code)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(result.stderr, 'checkpoint saved with status|status saved as review')
        self.assertEqual(core.task_read(self.root, 'T-1', ['Next action'])['meta']['status'], 'review')

    def test_passing_check_with_failed_save_exits_3(self):
        result = self._check('--expected-sha', 'stale', '--', sys.executable, '-c', 'print("ok")')
        self.assertEqual(result.returncode, 3)
        self.assertIn('but its result and the next step are not saved: Your update was not saved: ', result.stderr)
        self.assertEqual(core.task_read(self.root, 'T-1', ['Next action'])['meta']['status'], 'in_progress')

    def test_failing_check_with_failed_save_keeps_child_code(self):
        result = self._check('--expected-sha', 'stale', '--', sys.executable, '-c', 'raise SystemExit(5)')
        self.assertEqual(result.returncode, 5)
        self.assertIn('but its result and the next step are not saved: Your update was not saved: ', result.stderr)

    def test_next_after_double_dash_belongs_to_child(self):
        result = self._check('--', sys.executable, '-c', 'import sys; print(sys.argv[1:])', '--next', 'x')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("['--next', 'x']", result.stdout)
        self.assertEqual(core.task_read(self.root, 'T-1', ['Next action'])['sections']['Next action'], 'Run the focused check.')

    def test_passing_check_keeps_done_task_done(self):
        core.checkpoint(self.root, 'T-1', 'done')
        result = self._check('--next', 'Nothing.', '--', sys.executable, '-c', 'print(1)')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(core.task_read(self.root, 'T-1', ['Next action'])['meta']['status'], 'done')

    def test_runs_and_records_without_saved_or_given_next_action(self):  # it refused until 0.5.0; more in test_check_without_next.py
        core.checkpoint(self.root, 'T-1', 'done')
        marker = self.root / 'ran.txt'
        code = f'open({str(marker)!r}, "w").write("x")'
        result = self._check('--', sys.executable, '-c', code)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(marker.exists())
        saved = core.task_read(self.root, 'T-1', ['Next action', 'Evidence'])
        self.assertEqual((saved['meta']['status'], saved['sections']['Next action']), ('done', ''))
        self.assertIn('- Check passed (exit 0): ', saved['sections']['Evidence'])

    def test_output_cap_cuts_on_utf8_boundary(self):
        result = self._check('--', sys.executable, '-c',
                             'import sys; sys.stdout.buffer.write(b"a" + "\\u00e9".encode() * 40000)')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('\ufffd', result.stdout)
        self.assertIn('é…\nfull output: ', result.stdout.replace('\r\n', '\n'))

    def _bytes(self, expr):
        return self._check('--full', '--', sys.executable, '-c', 'import sys; sys.stdout.buffer.write(' + expr + ')')

    def test_split_char_at_read_boundary_keeps_full_output(self):
        for char, count in (('\\u00e9', 5000), ('\\U0001F600', 3000)):
            result = self._bytes('b"a" + "' + char + '".encode() * ' + str(count))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn('[ws check: ', result.stdout)
            self.assertNotIn('\ufffd', result.stdout)
            self.assertEqual(result.stdout.count(char.encode().decode('unicode_escape')), count)

    def test_cap_boundary_exact(self):
        self.assertEqual(self._bytes('b"x" * 65536').stdout, 'x' * 65536)
        self.assertIn('long output', self._bytes('b"x" * 65537').stdout)

    def test_explicit_expected_sha_keeps_done_task_done(self):
        core.checkpoint(self.root, 'T-1', 'done')
        sha = core.task_read(self.root, 'T-1', ['Next action'])['sha']
        result = self._check('--next', 'Nothing.', '--expected-sha', sha, '--', sys.executable, '-c', 'print(1)')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(core.task_read(self.root, 'T-1', ['Next action'])['meta']['status'], 'done')


@unittest.skipIf(sys.platform == 'win32', 'uses a POSIX shell')
class FinalTestThenDoneTests(Base):
    """`<test> && ws checkpoint --status done`: the finish form the instructions name."""
    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'synthetic')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Run the final test.')

    def shell(self, test_code):
        ws = Path(__file__).resolve().parent.parent / 'bin/ws'
        line = (f'{shlex.quote(sys.executable)} -c {shlex.quote(test_code)} && '
                f'{shlex.quote(str(ws))} --workspace-root {shlex.quote(str(self.root))} checkpoint T-1 --status done')
        return subprocess.run(['sh', '-c', line], capture_output=True, text=True)

    def test_passing_test_saves_done(self):
        result = self.shell('print("ok")')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(core.task_read(self.root, 'T-1', ['Next action'])['meta']['status'], 'done')

    def test_failing_test_leaves_task_unchanged(self):
        before = core.task_read(self.root, 'T-1', ['Next action'])
        result = self.shell('raise SystemExit(6)')
        self.assertEqual(result.returncode, 6)
        after = core.task_read(self.root, 'T-1', ['Next action'])
        self.assertEqual(after['meta']['status'], 'in_progress')
        self.assertEqual(after['sha'], before['sha'])

    def test_instruction_wording_names_the_form(self):
        template = (core.KIT / 'template/AGENTS.md').read_text(encoding='utf-8')
        handoff = (core.KIT / 'skills/handoff/SKILL.md').read_text(encoding='utf-8')
        self.assertIn('[<test> &&] ws checkpoint --status done', template)
        self.assertIn('nothing new: skip', template)
        self.assertIn('runs it: no one-shots', template)
        self.assertIn('objective met', template)
        self.assertIn('repeatable test', handoff)
        self.assertIn('never a command that must run once', handoff)
        self.assertIn('task Objective', handoff)
        self.assertIn('ws checkpoint --status in_progress --next', handoff)
        commands = (core.KIT / 'docs/COMMANDS.md').read_text(encoding='utf-8')
        self.assertIn('repeatable test', commands)
        self.assertIn('never a command that must run once', commands)
        self.assertIn('task Objective', commands)
        self.assertIn('[<test> &&] ws checkpoint --status done', handoff)
        self.assertIn('with no test, `ws checkpoint --status done` alone', handoff)
