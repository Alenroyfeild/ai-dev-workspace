import unittest
from unittest import mock
import test_start


class StartQuietTests(unittest.TestCase):
    setUp = test_start.StartTests.setUp
    start = test_start.StartTests.start
    age_setup = test_start.StartTests.age_setup

    def test_yes_prints_summary_not_diff(self):
        code, out, err = self.start('--yes')
        self.assertEqual(code, 0, err)
        self.assertNotIn('@@', err)
        self.assertNotIn('+++', err)
        self.assertRegex(err, r'\.claude/rules/ai-dev-workspace\.md: \+\d+ -0')
        self.assertIn('ws start --dry-run', err)
        self.assertIn('ws start --diff', err)
        self.assertLess(len(err), 3000)

    def test_the_preview_names_the_assistants_that_were_chosen(self):
        code, _, err = self.start('--dry-run', '--no-import')
        self.assertEqual(code, 0, err)
        self.assertIn('(Claude and Codex always, plus detected assistants)', err)
        code, _, err = self.start('--dry-run', '--no-import', '--assistants', 'claude')
        self.assertEqual(code, 0, err)
        self.assertIn('Assistant files: only for claude, as chosen with --assistants.', err)
        self.assertNotIn('always', err)

    def test_interactive_summary_and_full_diff_keep_confirmation_before_writes(self):
        for args, expect_diff in [((), False), (('--diff',), True)]:
            with self.subTest(args=args), mock.patch('builtins.input', return_value='n') as ask:
                code, _, err = self.start(*args, '--no-import')
                self.assertEqual(code, 0, err)
                self.assertEqual('@@' in err, expect_diff)
                if not expect_diff:
                    self.assertRegex(err, r'\.claude/rules/ai-dev-workspace\.md: \+\d+ -0')
                    self.assertIn('ws start --diff', err)
                ask.assert_called_once()
                self.assertIn('Apply this setup? [y/N]', err)
                self.assertFalse((self.repo / '.ws-start.json').exists())
                self.assertFalse((self.home / '.ai-dev-workspace').exists())

    def test_interactive_refresh_summary_leaves_aged_files_until_confirmed(self):
        code, _, err = self.start('--yes')
        self.assertEqual(code, 0, err)
        file = self.repo / '.claude/rules/ai-dev-workspace.md'
        prior = b'Old generated instructions.\n'
        self.age_setup('.claude/rules/ai-dev-workspace.md', prior)
        link_before = (self.repo / '.ws-start.json').read_bytes()
        for args, expect_diff in [((), False), (('--diff',), True)]:
            with self.subTest(args=args), mock.patch('builtins.input', return_value='n') as ask:
                code, _, err = self.start(*args)
                self.assertEqual(code, 0, err)
                self.assertIn('Refresh repo setup', err)
                self.assertEqual('@@' in err, expect_diff)
                ask.assert_called_once()
                self.assertEqual(file.read_bytes(), prior)
                self.assertEqual((self.repo / '.ws-start.json').read_bytes(), link_before)

    def test_diff_flag_keeps_full_diff(self):
        code, out, err = self.start('--yes', '--diff')
        self.assertEqual(code, 0, err)
        self.assertIn('@@', err)

    def test_a_dry_run_shows_every_changed_line_when_asked(self):
        code, _, err = self.start('--dry-run')
        self.assertEqual(code, 0, err)
        self.assertNotIn('@@', err)
        self.assertIn('ws start --dry-run --diff (no writes)', err)
        code, _, err = self.start('--dry-run', '--diff')
        self.assertEqual(code, 0, err)
        self.assertIn('@@', err)
        self.assertNotIn('Every changed line:', err)


if __name__ == '__main__':
    unittest.main()
