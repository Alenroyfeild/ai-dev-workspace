import sys
import unittest

from test_ws import Base
from testutil import run_ws
from ws import core


def _check(root, *args, code):
    return run_ws('--workspace-root', root, 'check', '--task', 'T-1', *args, '--', sys.executable, '-c', code)


class CheckTailTests(Base):
    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'synthetic')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Run the focused check.')

    def logs(self):
        return sorted((core.vault(self.root) / 'Tasks' / 'logs').glob('T-1.check-*.txt'), key=lambda p: p.stem)

    def test_tail_prints_last_lines_and_path_line(self):
        result = _check(self.root, '--tail', '5', code='print("\\n".join(f"line {i}" for i in range(1, 21)))')
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        self.assertEqual(lines[:5], [f'line {i}' for i in range(16, 21)])
        self.assertEqual(len(lines), 6)
        self.assertRegex(lines[5], r'^full output: .*Tasks/logs/T-1\.check-\d{8}T\d{6}Z\.txt \(20 lines\)$')

    def test_log_holds_full_redacted_output_and_evidence_names_it(self):
        secret = 'sk-' + 'A' * 40
        result = _check(self.root, '--tail', '1', code=f'print("first"); print("key {secret}"); print("last")')
        self.assertEqual(result.returncode, 0, result.stderr)
        (log,) = self.logs()
        text = log.read_text(encoding='utf-8')
        self.assertIn('first', text)
        self.assertIn('last', text)
        self.assertNotIn(secret, text)
        self.assertNotIn(secret, result.stdout)
        evidence = core.task_read(self.root, 'T-1', ['Evidence'])['sections']['Evidence']
        self.assertIn(f'(full output: {log.relative_to(self.root).as_posix()})', evidence)

    def test_exit_code_passes_through(self):
        result = _check(self.root, '--tail', '2', code='print("a"); print("b"); print("c"); raise SystemExit(7)')
        self.assertEqual(result.returncode, 7)
        self.assertEqual(result.stdout.splitlines()[:2], ['b', 'c'])
        self.assertEqual(len(self.logs()), 1)

    def test_default_output_is_unchanged_and_writes_no_log(self):
        result = _check(self.root, code='print("a"); print("b")')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, 'a\nb\n')
        self.assertEqual(self.logs(), [])

    def test_only_newest_five_logs_are_kept(self):
        for i in range(7):
            result = _check(self.root, '--tail', '1', code=f'print("run {i}")')
            self.assertEqual(result.returncode, 0, result.stderr)
        logs = self.logs()
        self.assertEqual(len(logs), 5)
        self.assertEqual([p.read_text().strip() for p in logs], [f'run {i}' for i in range(2, 7)])


if __name__ == '__main__':
    unittest.main()
