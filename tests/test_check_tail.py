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
        self.assertRegex(lines[5], r'^full output: .*Tasks/logs/T-1\.check-\d{8}T\d+Z(-\d{3})?\.txt \(20 lines\)$')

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
        self.assertEqual(result.stdout.replace('\r\n', '\n'), 'a\nb\n')  # Windows text-mode stdout
        self.assertEqual(self.logs(), [])

    def test_only_newest_five_logs_are_kept(self):
        for i in range(7):
            result = _check(self.root, '--tail', '1', code=f'print("run {i}")')
            self.assertEqual(result.returncode, 0, result.stderr)
        logs = self.logs()
        self.assertEqual(len(logs), 5)
        self.assertEqual([p.read_text().strip() for p in logs], [f'run {i}' for i in range(2, 7)])

    def test_eight_checks_in_one_second_keep_newest_five_and_the_new_file(self):
        for i in range(8):
            result = _check(self.root, '--tail', '1', code=f'print("run {i}")')
            self.assertEqual(result.returncode, 0, result.stderr)
            printed = result.stdout.splitlines()[-1]
            path = self.root / printed.split()[2]
            self.assertTrue(path.exists(), printed)
            self.assertEqual(path.read_text().strip(), f'run {i}')
        self.assertEqual(len(self.logs()), 5)

    def test_private_key_block_and_private_span_are_redacted_across_lines(self):
        code = ('print("a"); print("-----BEGIN RSA PRIVATE KEY-----"); print("MIIBsecretbody"); '
                'print("-----END RSA PRIVATE KEY-----"); print("<private>hidden"); print("inside</private>"); print("z")')
        result = _check(self.root, '--tail', '10', code=code)
        (log,) = self.logs()
        for text in (log.read_text(), result.stdout):
            self.assertNotIn('MIIBsecretbody', text)
            self.assertNotIn('inside', text)
            self.assertNotIn('hidden', text)
        self.assertIn('z', log.read_text())

    def test_a_private_mark_without_its_end_hides_nothing_in_the_output(self):
        """Apple's system logs write a bare <private> for each value that the system hides."""
        log = ['user <private> signed in'] + [f'step {n} for <private>' for n in range(20)] + ['at <private-ip>10.0.0.5</private-ip>', 'Fatal error in CartView.swift:88']
        closed = log[:21] + ['<private>my note: hush', 'hush</private>'] + log[21:]  # everything from the first mark to that end is left out, as in `ws paste`
        for lines, kept in ((log, log), (closed, ['user'] + log[21:])):
            code = f'print({chr(10).join(lines)!r}); raise SystemExit(3)'
            for options in ((), ('--tail', '40')):
                with self.subTest(options=options, lines=len(lines)):
                    result = _check(self.root, *options, code=code); self.assertEqual(result.returncode, 3, result.stderr)
                    self.assertEqual([line.strip() for line in result.stdout.splitlines()][:len(kept)], kept)
            self.assertEqual([line.strip() for line in self.logs()[-1].read_text(encoding='utf-8').splitlines()], kept)

    def test_nul_bytes_are_not_printed(self):
        result = _check(self.root, '--tail', '2', code='import sys; sys.stdout.write("a\\x00b\\n")')
        self.assertIn('ab', result.stdout.splitlines()[0])
        self.assertNotIn('\x00', result.stdout)

    def test_tokens_straddling_the_old_1mib_split_are_redacted(self):
        ghp, sk = 'ghp_' + 'A' * 36, 'sk-' + 'B' * 40
        code = (f'import sys; n = (1 << 20) - 10\n'
                f'sys.stdout.write("x" * (n - 1) + " " + "{ghp}\\n")\n'
                f'sys.stdout.write("y" * (n - 1) + " " + "{sk}\\n")\n')
        result = _check(self.root, '--tail', '0', code=code)
        self.assertEqual(result.returncode, 0, result.stderr)
        (log,) = self.logs()
        text = log.read_text()
        for secret in (ghp, sk, ghp[:8], sk[:8]):
            self.assertNotIn(secret, text)
        self.assertEqual(len(text.splitlines()), 2)

    def test_line_over_8mib_is_dropped_with_a_marker(self):
        code = ('import sys; sys.stdout.write("before\\n"); sys.stdout.write("z" * (9 << 20) + "RAWTAIL\\n"); '
                'sys.stdout.write("after\\n")')
        result = _check(self.root, '--tail', '5', code=code)
        self.assertEqual(result.returncode, 0, result.stderr)
        (log,) = self.logs()
        self.assertEqual(log.read_text().splitlines(), ['before', '[ws: line over 8 MiB dropped]', 'after'])
        self.assertNotIn('RAWTAIL', result.stdout)
        self.assertNotIn('zzzz', result.stdout)

    def test_log_file_uses_plain_newlines(self):
        _check(self.root, '--tail', '1', code='print("a"); print("b")')
        (log,) = self.logs()
        self.assertEqual(log.read_bytes(), b'a\nb\n')


if __name__ == '__main__':
    unittest.main()
