"""Long output of `ws check`: short on the screen, with the failure in it, and whole in the log."""
import errno
import os
import re
import signal
import subprocess
import sys
import time
import unittest
from unittest import mock

from test_ws import Base
from testutil import run_ws
from ws import check, core

FILLER = 'for i in range({}): print(f"tests/test_mod.py::test_error_case_{{i}} PASSED")\n'


class LongOutputTests(Base):
    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'synthetic')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Run the focused check.')

    def check(self, code, *options, cwd=None):
        extra = {'cwd': cwd} if cwd else {}
        result = run_ws('--workspace-root', self.root, 'check', '--task', 'T-1', *options, '--', sys.executable, '-c', code, **extra)
        return result, result.stdout.replace('\r\n', '\n')

    def log(self):
        (path,) = (core.vault(self.root) / 'Tasks' / 'logs').glob('T-1.check-*.txt')
        return path, path.read_text(encoding='utf-8')

    def test_a_failure_in_the_middle_is_shown_and_the_log_has_all(self):
        code = FILLER.format(2000) + 'print("--- FAIL: TestRefund (0.00s)\\n    refund_test.go:9: got 10.12, want 10.13")\n' + FILLER.format(2000) + 'raise SystemExit(4)'
        result, out = self.check(code)
        self.assertEqual(result.returncode, 4, result.stderr)
        self.assertLess(len(out.encode()), 2 * 1024 + 4 * 1024 + 1024)
        self.assertIn('\n2001: --- FAIL: TestRefund (0.00s)\n    refund_test.go:9: got 10.12, want 10.13\n', out)
        self.assertNotIn('may name a failure, with their number in the log; more', out)  # names of tests that passed do not count
        path, text = self.log()
        self.assertEqual(len(text.splitlines()), 4002)
        self.assertEqual(text.splitlines()[2000], '--- FAIL: TestRefund (0.00s)')
        self.assertTrue(out.endswith(f'{path.name} (4002 lines)\n'), out[-300:])
        self.assertIn(f'(full output: {path.relative_to(self.root).as_posix()})', core.task_read(self.root, 'T-1', ['Evidence'])['sections']['Evidence'])

    def test_the_first_and_the_last_of_many_failures_are_shown(self):
        code = FILLER.format(100) + 'for i in range(3000): print(f"FAILED tests/test_mod.py::test_{i} - " + "why " * 20)\n' + FILLER.format(100) + 'raise SystemExit(1)'
        _, out = self.check(code)
        self.assertIn('::test_0 - ', out); self.assertIn('::test_2999 - ', out)
        self.assertIn('; more there]', out)
        self.assertLess(len(out.encode()), 7 * 1024)

    def test_lines_that_only_may_name_a_failure_do_not_push_out_a_sure_one(self):
        code = 'for i in range(900): print(f"ERROR app: retry {i} of the gateway")\nprint("a.c:3:5: error: x undeclared")\nfor i in range(900): print(f"ERROR app: late {i}")\nraise SystemExit(1)'
        _, out = self.check(code)
        self.assertIn('901: a.c:3:5: error: x undeclared', out)

    def test_a_pass_shows_the_start_and_its_summary_only(self):
        result, out = self.check(FILLER.format(3000) + 'print("3000 passed in 2s")')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLess(len(out.encode()), 2 * 1024 + 1024)
        self.assertTrue(out.startswith('tests/test_mod.py::test_error_case_0 PASSED\n'))
        self.assertIn('\n3000 passed in 2s\nfull output: ', out)
        self.assertNotIn('may name a failure', out)

    def test_short_output_is_unchanged_and_makes_no_log(self):
        for size in (1, check.SHOWN - 1):
            result, out = self.check(f'print("x" * {size - 1})')
            self.assertEqual((result.returncode, out), (0, 'x' * (size - 1) + '\n'))
        self.assertFalse((core.vault(self.root) / 'Tasks' / 'logs').exists())

    def test_output_that_is_a_little_longer_is_shown_whole(self):
        result, out = self.check('for i in range(100): print("line", i, "x" * 40)')
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = [line for line in out.splitlines() if not line.startswith(('[ws check: ', 'full output: '))]
        self.assertEqual(lines, [f'line {i} {"x" * 40}' for i in range(100)])

    def test_full_shows_up_to_64_kib_and_then_the_end(self):
        code = FILLER.format(400) + 'raise SystemExit(1)'
        _, out = self.check(code, '--full')
        self.assertEqual(len(out.splitlines()), 400); self.assertNotIn('[ws check: ', out)
        _, out = self.check(FILLER.format(4000) + 'print("FAILED tests/test_last.py::test_x")\n' + FILLER.format(100) + 'raise SystemExit(1)', '--full')
        self.assertGreater(len(out), 60000); self.assertIn('4001: FAILED tests/test_last.py::test_x', out)

    def test_full_and_tail_do_not_go_together(self):
        result, _ = self.check('print(1)', '--full', '--tail', '3')
        self.assertEqual(result.returncode, 2); self.assertIn('not allowed with', result.stderr)

    @unittest.skipIf(sys.platform == 'win32', 'needs a pseudo-terminal')
    def test_a_terminal_shows_the_output_as_it_comes(self):
        import pty
        parent, child = pty.openpty()
        code = 'for i in range(200): print("line", i, "x" * 40)'
        with subprocess.Popen([sys.executable, str(core.KIT / 'bin/ws'), '--workspace-root', str(self.root), 'check', '--task', 'T-1', '--', sys.executable, '-c', code],
                              stdout=child, stderr=subprocess.DEVNULL, env={**os.environ, 'WS_OFFLINE': '1'}) as process:
            os.close(child); seen = b''
            try:
                while piece := os.read(parent, 65536): seen += piece
            except OSError: pass  # Linux says so when the other side is closed
            os.close(parent)
        self.assertEqual(process.returncode, 0); self.assertEqual(seen.count(b'\n'), 200); self.assertNotIn(b'[ws check: ', seen)

    def test_secrets_are_hidden_on_the_screen_and_in_the_log(self):
        secret = 'sk-' + 'Q' * 40
        code = f'print("{secret}")\n' + FILLER.format(500) + f'print("FAILED with key {secret}")\nprint("<private>hush\\nhush</private>")\n' + FILLER.format(500) + f'print("last {secret}"); raise SystemExit(1)'
        _, out = self.check(code)
        for text in (out, self.log()[1]):
            self.assertNotIn('QQQQ', text); self.assertNotIn('hush', text); self.assertIn('FAILED with key [REDACTED]', text)

    def test_one_very_long_line_is_cut_around_the_failure(self):
        code = 'print("x" * 3000 + " error: no such column " + "y" * 90000)\n' + FILLER.format(100) + 'raise SystemExit(1)'
        _, out = self.check(code)
        self.assertIn(' error: no such column ', out); self.assertLess(len(out.encode()), 6 * 1024)
        self.assertEqual(len(self.log()[1].splitlines()[0]), 93023)

    def test_the_path_opens_from_the_folder_of_the_check(self):
        folder = self.root / 'elsewhere'; folder.mkdir()
        _, out = self.check(FILLER.format(500), cwd=folder)
        shown = re.search(r'^full output: (.+) \(\d+ lines\)$', out, re.M)[1]
        self.assertTrue(os.path.isabs(shown)); self.assertTrue(os.path.samefile(shown, self.log()[0]))

    def test_a_log_that_cannot_be_written_does_not_stop_the_check(self):
        import contextlib, io
        def refused(*_): raise OSError(errno.ENOSPC, 'No space left on device')
        class Full(io.StringIO):
            def write(self, _): refused()
        code = [sys.executable, '-c', FILLER.format(500) + 'print("the end"); raise SystemExit(6)']
        path = self.root / 'full.txt'; path.write_text('')
        for opened in (refused, lambda *_: (path, Full())):
            out = io.StringIO()
            with self.subTest(opened=opened), mock.patch.object(check, '_open_log', opened), contextlib.redirect_stdout(out):
                exit_code, _ = check._stream(self.root, 'T-1', code, check.SHOWN)
            self.assertEqual(exit_code, 6); self.assertIn('the end\n', out.getvalue()); self.assertIn('No space left on device', out.getvalue())

    @unittest.skipIf(sys.platform == 'win32', 'uses a POSIX signal')
    def test_a_check_that_is_stopped_has_named_its_log_and_filled_it(self):
        code = FILLER.format(500) + 'print("it hangs here", flush=True)\nimport time; time.sleep(60)'
        with subprocess.Popen([sys.executable, str(core.KIT / 'bin/ws'), '--workspace-root', str(self.root), 'check', '--task', 'T-1', '--', sys.executable, '-c', code],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={**os.environ, 'WS_OFFLINE': '1'}, start_new_session=True) as process:
            end = time.monotonic() + 30
            while time.monotonic() < end:
                logs = list((core.vault(self.root) / 'Tasks' / 'logs').glob('*.txt'))
                if logs and 'it hangs here' in logs[0].read_text(encoding='utf-8'): break
                time.sleep(.05)
            os.killpg(process.pid, signal.SIGTERM)
            out, _ = process.communicate(timeout=30)
        self.assertIn('it hangs here', self.log()[1]); self.assertIn(self.log()[0].name.encode(), out)

    def test_lines_of_common_programs(self):
        for line, sure in (('FAILED tests/test_a.py::test_x - assert 1 == 2', True), ('E       AssertionError: 1 != 2', True), ('FAIL: test_x (a.T)', True), ('--- FAIL: TestX (0.00s)', True),
                           ('not ok 3 - rounds', True), ('  ✕ rounds half up (3 ms)', True), ('  ● Refund › rounds', True), ('test a::b ... FAILED', True), ("thread 'a' (7) panicked at src/lib.rs:3:5:", True),
                           ('error[E0308]: mismatched types', True), ("src/a.ts(3,5): error TS2322: Type 'x'", True), ('/a/B.swift:3:5: error: cannot find x', True), ("Test Case '-[A.B testC]' failed (0.1 seconds).", True),
                           ('npm ERR! code 1', True), ('** BUILD FAILED **', True), ('> Task :app:test FAILED', True), ('ValueError: bad', False), ('Traceback (most recent call last):', False),
                           ('ERROR app: retry', False), ('[ERROR] Tests run: 3, Failures: 1, Errors: 0', False), ('2 failed, 0 errors', False), ('  1) Refund rounds:', False), ('    refund_test.go:9: got 10.12, want 10.13', False)):
            with self.subTest(line=line): self.assertEqual((check._named(line) or (0, None))[1], sure)
        for line in ('tests/test_error.py::test_failed PASSED [ 50%]', 'test_fatal_error (a.T) ... ok', 'ok 4 - error is shown', '--- PASS: TestError (0.00s)', '12 passed, 0 failed', 'no errors', 'compiling errors.c', 'step 3 of 9'):
            with self.subTest(line=line): self.assertIsNone(check._named(line))


if __name__ == '__main__':
    unittest.main()
