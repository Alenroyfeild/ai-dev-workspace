import unittest
from testutil import run_ws


class FirstWeekHelpTests(unittest.TestCase):
    def test_first_screen_has_five_commands(self):
        for argv in (('help',), ('--help',)):
            result = run_ws(*argv)
            self.assertEqual(result.returncode, 0, result.stderr)
            lines = result.stdout.splitlines()
            front = [line.strip().split()[1] for line in lines[:8] if line.startswith('  ws ')]
            self.assertEqual(front, ['start', 'remember', 'checkpoint', 'brief', 'check'])
            self.assertIn('Preview setup first: ws start --dry-run. Only one assistant: --assistants codex.', result.stdout)
            self.assertIn('ws help all', result.stdout)
            self.assertLessEqual(len(result.stdout), 1250)
            self.assertLessEqual(len(lines), 40)
            self.assertRegex(result.stdout, r'(?m)^    check\s+\S')

    def test_full_help_keeps_original_commands(self):
        result = run_ws('help', 'all')
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in ('start', 'remember', 'checkpoint', 'brief', 'check', 'resume', 'task', 'claim'):
            self.assertRegex(result.stdout, rf'(?m)^    {name}\s+\S')
