import unittest
import test_start


class StartQuietTests(unittest.TestCase):
    setUp = test_start.StartTests.setUp
    start = test_start.StartTests.start

    def test_yes_prints_summary_not_diff(self):
        code, out, err = self.start('--yes')
        self.assertEqual(code, 0, err)
        self.assertNotIn('@@', err)
        self.assertNotIn('+++', err)
        self.assertRegex(err, r'CLAUDE\.local\.md: \+\d+ -0')
        self.assertIn('ws start --dry-run', err)
        self.assertIn('ws start --yes --diff', err)
        self.assertLess(len(err), 3000)

    def test_diff_flag_keeps_full_diff(self):
        code, out, err = self.start('--yes', '--diff')
        self.assertEqual(code, 0, err)
        self.assertIn('@@', err)

    def test_dry_run_still_shows_full_diff(self):
        code, out, err = self.start('--dry-run')
        self.assertEqual(code, 0, err)
        self.assertIn('@@', err)
        self.assertNotIn('Full diff:', err)


if __name__ == '__main__':
    unittest.main()
