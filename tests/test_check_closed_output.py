"""A reader such as head may close stdout without cancelling a check."""
import errno
import io
import os
import subprocess
import sys
from pathlib import Path
from unittest import mock

from test_ws import Base
from ws import check, core


class ClosedOutputTests(Base):
    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'synthetic')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Review test output.')

    def run_with_closed_reader(self, exit_code, tail=None):
        directory = Path(self.tmp.name)
        proceed = directory / f'continue-{exit_code}-{tail}'
        finished = directory / f'finished-{exit_code}-{tail}'
        code = ('from pathlib import Path; import sys, time\n'
                'print("first line", flush=True)\n'
                'deadline = time.monotonic() + 15\n'
                f'while not Path({str(proceed)!r}).exists() and time.monotonic() < deadline: time.sleep(0.01)\n'
                f'assert Path({str(proceed)!r}).exists()\n'
                'for i in range(500): print("line", i, "x" * 40, flush=True)\n'
                f'Path({str(finished)!r}).write_text("finished", encoding="utf-8")\n'
                f'sys.exit({exit_code})\n')
        args = [sys.executable, str(core.KIT / 'bin/ws'), '--workspace-root', str(self.root),
                'check', '--task', 'T-1']
        if tail is not None: args += ['--tail', str(tail)]
        args += ['--', sys.executable, '-c', code]
        with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              env={**os.environ, 'WS_OFFLINE': '1'}, text=True) as check:
            if tail is None:
                self.assertEqual(check.stdout.readline().strip(), 'first line')
            check.stdout.close()  # head got its line (or closed before the final tail summary).
            proceed.touch()
            try:
                result = check.wait(timeout=30)
                stderr = check.stderr.read()
            except subprocess.TimeoutExpired:
                check.kill()
                check.wait()
                self.fail('The check did not complete after its reader closed.')
        self.assertEqual(result, exit_code, stderr)
        self.assertTrue(finished.is_file(), stderr)
        self.assertNotIn('BrokenPipeError', stderr)
        saved = core.task_read(self.root, 'T-1', ['Evidence', 'Failures', 'Next action'])
        self.assertIn(f'Check {"passed" if not exit_code else "failed"} (exit {exit_code})', saved['sections']['Evidence'])
        self.assertEqual(saved['meta']['status'], 'review' if not exit_code else 'in_progress')
        self.assertEqual(saved['sections']['Next action'], 'Review test output.')
        if exit_code:
            self.assertIn(f'exit code {exit_code}', saved['sections']['Failures'])
        if tail is not None:
            log = max((core.vault(self.root) / 'Tasks/logs').glob('T-1.check-*.txt'))
            self.assertIn('line 499', log.read_text(encoding='utf-8'))
            self.assertIn(log.relative_to(self.root).as_posix(), saved['sections']['Evidence'])

    def test_windows_names_a_closed_reader_an_invalid_argument(self):
        def write(*_): raise OSError(errno.EINVAL, 'Invalid argument')
        for windows, stdout in ((True, io.StringIO()), (False, io.StringIO())):
            with self.subTest(windows=windows), mock.patch.object(core, 'WINDOWS', windows), mock.patch('sys.stdout', stdout):
                display = check._Display()
                if windows:
                    display.call(write, 'x'); display.call(write, 'y'); self.assertTrue(display.closed)
                else:
                    with self.assertRaises(OSError): display.call(write, 'x')  # elsewhere it is a real fault
        with mock.patch.object(core, 'WINDOWS', True), self.assertRaises(OSError):
            check._Display().call(lambda: (_ for _ in ()).throw(OSError(errno.ENOSPC, 'No space left')))

    def test_stream_pass_after_reader_closes(self):
        self.run_with_closed_reader(0)

    def test_stream_failure_after_reader_closes(self):
        self.run_with_closed_reader(7)

    def test_tail_pass_after_reader_closes(self):
        self.run_with_closed_reader(0, tail=2)

    def test_tail_failure_after_reader_closes(self):
        self.run_with_closed_reader(7, tail=2)
