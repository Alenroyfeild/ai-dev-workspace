import json
import sys

from test_ws import Base
from testutil import run_ws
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
        saved = core.task_read(self.root, 'T-1', ['Failures', 'Next action'])
        self.assertEqual(saved['meta']['status'], 'in_progress')
        self.assertIn('exit code 7', saved['sections']['Failures'])
        self.assertEqual(saved['sections']['Next action'], 'Run the focused check.')

    def test_no_command_behaves_like_plain_checkpoint(self):
        result = run_ws('--workspace-root', self.root, 'check', '--task', 'T-1', '--status', 'done')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['status'], 'done')
        self.assertEqual(core.task_read(self.root, 'T-1', ['Next action'])['meta']['status'], 'done')

    def test_large_output_is_bounded_and_child_exit_code_is_unchanged(self):
        result = run_ws('--workspace-root', self.root, 'check', '--task', 'T-1', '--', sys.executable,
                        '-c', 'import sys; sys.stdout.write("x" * 200000); raise SystemExit(23)')
        self.assertEqual(result.returncode, 23)
        self.assertLessEqual(len(result.stdout.encode()), 66 * 1024)
        self.assertIn('output truncated', result.stdout)
        self.assertEqual(core.task_read(self.root, 'T-1', ['Next action'])['meta']['status'], 'in_progress')

    def _check(self, *args):
        return run_ws('--workspace-root', self.root, 'check', '--task', 'T-1', *args)

    def test_task_changed_during_run_still_saves(self):
        path = str(core.existing_task_path(self.root, 'T-1'))
        code = f'open({path!r}, "a").write("\\n<!-- edited during check -->\\n")'
        result = self._check('--', sys.executable, '-c', code)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('checkpoint saved', result.stderr)
        self.assertEqual(core.task_read(self.root, 'T-1', ['Next action'])['meta']['status'], 'review')

    def test_passing_check_with_failed_save_exits_3(self):
        result = self._check('--expected-sha', 'stale', '--', sys.executable, '-c', 'print("ok")')
        self.assertEqual(result.returncode, 3)
        self.assertIn('checkpoint not saved', result.stderr)
        self.assertEqual(core.task_read(self.root, 'T-1', ['Next action'])['meta']['status'], 'in_progress')

    def test_failing_check_with_failed_save_keeps_child_code(self):
        result = self._check('--expected-sha', 'stale', '--', sys.executable, '-c', 'raise SystemExit(5)')
        self.assertEqual(result.returncode, 5)
        self.assertIn('checkpoint not saved', result.stderr)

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

    def test_refuses_without_saved_or_given_next_action(self):
        core.checkpoint(self.root, 'T-1', 'done')
        marker = self.root / 'ran.txt'
        code = f'open({str(marker)!r}, "w").write("x")'
        result = self._check('--', sys.executable, '-c', code)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('No saved next action', result.stderr + result.stdout)
        self.assertFalse(marker.exists())

    def test_output_cap_cuts_on_utf8_boundary(self):
        result = self._check('--', sys.executable, '-c',
                             'import sys; sys.stdout.buffer.write(b"a" + "\\u00e9".encode() * 40000)')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('\ufffd', result.stdout)
        self.assertIn('output truncated', result.stdout)

    def _bytes(self, expr):
        return self._check('--', sys.executable, '-c', 'import sys; sys.stdout.buffer.write(' + expr + ')')

    def test_split_char_at_read_boundary_keeps_full_output(self):
        for char, count in (('\\u00e9', 5000), ('\\U0001F600', 3000)):
            result = self._bytes('b"a" + "' + char + '".encode() * ' + str(count))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn('truncated', result.stdout)
            self.assertNotIn('\ufffd', result.stdout)
            self.assertEqual(result.stdout.count(char.encode().decode('unicode_escape')), count)

    def test_cap_boundary_exact(self):
        self.assertNotIn('truncated', self._bytes('b"x" * 65536').stdout)
        self.assertIn('truncated', self._bytes('b"x" * 65537').stdout)

    def test_explicit_expected_sha_keeps_done_task_done(self):
        core.checkpoint(self.root, 'T-1', 'done')
        sha = core.task_read(self.root, 'T-1', ['Next action'])['sha']
        result = self._check('--next', 'Nothing.', '--expected-sha', sha, '--', sys.executable, '-c', 'print(1)')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(core.task_read(self.root, 'T-1', ['Next action'])['meta']['status'], 'done')

    def test_status_done_with_passing_command_saves_done_without_next(self):
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Run the focused check.')
        result = self._check('--status', 'done', '--', sys.executable, '-c', 'print("final ok")')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('final ok', result.stdout)
        self.assertIn('status done', result.stderr)
        saved = core.task_read(self.root, 'T-1', ['Next action'])
        self.assertEqual(saved['meta']['status'], 'done')
        self.assertEqual(saved['sections']['Next action'], '')

    def test_status_done_needs_no_saved_next_action(self):
        core.checkpoint(self.root, 'T-1', 'done')
        result = self._check('--status', 'done', '--', sys.executable, '-c', 'print(1)')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(core.task_read(self.root, 'T-1', ['Next action'])['meta']['status'], 'done')

    def test_status_done_with_failing_command_never_saves_done(self):
        result = self._check('--status', 'done', '--', sys.executable, '-c', 'print("bad"); raise SystemExit(9)')
        self.assertEqual(result.returncode, 9)
        saved = core.task_read(self.root, 'T-1', ['Failures', 'Next action'])
        self.assertEqual(saved['meta']['status'], 'in_progress')
        self.assertIn('exit code 9', saved['sections']['Failures'])
        self.assertEqual(saved['sections']['Next action'], 'Run the focused check.')

    def test_status_done_failure_on_done_task_without_next_still_saves_in_progress(self):
        core.checkpoint(self.root, 'T-1', 'done')
        result = self._check('--status', 'done', '--', sys.executable, '-c', 'raise SystemExit(4)')
        self.assertEqual(result.returncode, 4)
        saved = core.task_read(self.root, 'T-1', ['Next action'])
        self.assertEqual(saved['meta']['status'], 'in_progress')
        self.assertTrue(saved['sections']['Next action'].strip())

    def test_other_statuses_with_a_command_are_still_refused_and_nothing_runs(self):
        marker = self.root / 'ran.txt'
        code = f'open({str(marker)!r}, "w").write("x")'
        for status in ('review', 'in_progress'):
            with self.subTest(status=status):
                result = self._check('--status', status, '--', sys.executable, '-c', code)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('omit `--status`', result.stderr + result.stdout)
                self.assertFalse(marker.exists())

    def test_instruction_text_finishes_with_one_check_call(self):
        template = (core.KIT / 'template/AGENTS.md').read_text(encoding='utf-8')
        handoff = (core.KIT / 'skills/handoff/SKILL.md').read_text(encoding='utf-8')
        for text in (template, handoff):
            self.assertIn('ws check --status done -- <', text)
        self.assertIn('nothing new: skip', template)
        self.assertIn('ws checkpoint <ID> --status done` when there is no test to run', handoff)
        self.assertNotIn('done: explicit `ws checkpoint', template)

    def test_done_pass_with_no_saved_next_leaves_next_empty(self):
        core.checkpoint(self.root, 'T-1', 'done')
        result = self._check('--status', 'done', '--', sys.executable, '-c', 'print(1)')
        self.assertEqual(result.returncode, 0, result.stderr)
        saved = core.task_read(self.root, 'T-1', ['Next action'])
        self.assertEqual(saved['meta']['status'], 'done')
        self.assertEqual(saved['sections']['Next action'], '')

    def test_done_pass_clears_saved_next(self):
        result = self._check('--status', 'done', '--', sys.executable, '-c', 'print(1)')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(core.task_read(self.root, 'T-1', ['Next action'])['sections']['Next action'], '')

    def test_done_pass_keeps_explicit_next_even_if_equal_to_saved(self):
        result = self._check('--next', 'Run the focused check.', '--status', 'done', '--', sys.executable, '-c', 'print(1)')
        self.assertEqual(result.returncode, 0, result.stderr)
        saved = core.task_read(self.root, 'T-1', ['Next action'])
        self.assertEqual(saved['meta']['status'], 'done')
        self.assertEqual(saved['sections']['Next action'], 'Run the focused check.')

    def test_done_fail_prefers_explicit_next(self):
        result = self._check('--next', 'Look at the log.', '--status', 'done', '--', sys.executable, '-c', 'raise SystemExit(2)')
        self.assertEqual(result.returncode, 2)
        saved = core.task_read(self.root, 'T-1', ['Next action'])
        self.assertEqual(saved['meta']['status'], 'in_progress')
        self.assertEqual(saved['sections']['Next action'], 'Look at the log.')
