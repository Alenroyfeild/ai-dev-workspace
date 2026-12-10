"""Static Windows checks stay limited to failures seen in CI logs."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


CHECKER = Path(__file__).resolve().parents[1] / 'scripts' / 'windows-preflight'


class WindowsPreflightTests(unittest.TestCase):
    def check(self, relative, source):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding='utf-8')
        return subprocess.run([sys.executable, str(CHECKER), str(path)], capture_output=True, text=True)

    def test_raw_cli_print_positive_and_normalized_negative(self):
        bad = self.check('ws/cli.py', 'def out(value):\n    print(core.printable(value))\n')
        self.assertEqual(bad.returncode, 1, bad.stdout)
        self.assertIn('W001', bad.stdout)
        good = self.check('ws/cli.py', 'def out(value):\n    print(_stdout_text(core.printable(value)))\n')
        self.assertEqual(good.returncode, 0, good.stdout)

    def test_posix_only_test_positive_and_windows_guard_negative(self):
        bad = self.check('tests/test_fixture.py', "def test_audit_posix_case():\n    run('cat /dev/null')\n")
        self.assertEqual(bad.returncode, 1, bad.stdout)
        self.assertIn('W002', bad.stdout)
        good = self.check('tests/test_fixture.py',
                          "@unittest.skipIf(os.name == 'nt', 'POSIX fixture')\ndef test_audit_posix_case():\n    run('cat /dev/null')\n")
        self.assertEqual(good.returncode, 0, good.stdout)

    def test_timestamp_only_guard_positive_and_snapshot_comparison_negative(self):
        bad = self.check('ws/support.py',
                         "if existing.get('observed_at', 0) > observed_at:\n    continue\n")
        self.assertEqual(bad.returncode, 1, bad.stdout)
        self.assertIn('W003', bad.stdout)
        good = self.check('ws/support.py', 'if existing != old.get(url, {}):\n    continue\n')
        self.assertEqual(good.returncode, 0, good.stdout)

    def test_deliberate_case_can_be_allowed_with_reason(self):
        result = self.check('tests/test_fixture.py',
                            "# windows-preflight: allow W002 -- fixture exercises the POSIX parser only\n"
                            "def test_posix_case():\n    run('cat /dev/null')\n")
        self.assertEqual(result.returncode, 0, result.stdout)


if __name__ == '__main__':
    unittest.main()
