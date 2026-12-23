import os
import re
import unittest
from unittest import mock
import test_start
from ws import core, repo as repo_module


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
        self.assertIn(repo_module.setup_command(['ws', 'start', '--dry-run']), err)
        self.assertIn(repo_module.setup_command(['ws', 'start', '--diff']), err)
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
                    self.assertIn(repo_module.setup_command(['ws', 'start', '--diff', '--no-import']), err)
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
        self.assertIn(repo_module.setup_command(['ws', 'start', '--dry-run', '--diff']) + ' (no writes)', err)
        code, _, err = self.start('--dry-run', '--diff')
        self.assertEqual(code, 0, err)
        self.assertIn('@@', err)
        self.assertNotIn('Changed lines:', err)

    def test_every_hint_keeps_the_options_of_this_run(self):
        """Copied as printed, the short hint showed the plan of another setup: all assistants, and the default folder."""
        folder = self.home / 'my memory'
        chosen = ['--assistants', 'claude', '--workspace', str(folder), '--no-import']
        def command(*flags):  # `start` gives the preview with forward slashes on every system
            return repo_module.setup_command(['ws', 'start', *flags, '--assistants', 'claude', '--workspace', str(folder.resolve()), '--no-import']).replace(os.sep, '/')
        def check(text):
            self.assertIn(f"Changed lines: {command('--diff')} (asks before applying), or {command('--dry-run', '--diff')} (no writes).", text)
        code, _, plan = self.start('--dry-run', *chosen)
        self.assertEqual(code, 0, plan)
        check(plan)
        self.assertRegex(plan, r'plus \d+ private workspace files \(' + re.escape(command('--dry-run', '--diff')) + r' lists them\)')
        code, _, full = self.start('--dry-run', '--diff', *chosen)
        self.assertEqual(code, 0, full)
        self.assertIn(f'private workspace {folder.resolve().as_posix()}', full)
        self.assertEqual(self.start('--yes', *chosen)[0], 0)
        self.age_setup('.claude/rules/ai-dev-workspace.md', b'Old generated instructions.\n')
        code, _, refresh = self.start('--dry-run', *chosen)
        self.assertEqual(code, 0, refresh)
        self.assertIn('Refresh repo setup', refresh)
        check(refresh)

    def test_the_words_of_the_hint_and_its_form_for_powershell(self):
        """The other tests compare with the function that quotes for the system they run on."""
        with mock.patch.object(core, 'WINDOWS', True):
            self.assertEqual(repo_module._diff_hint(None, None, None, False), 'Changed lines: ws start --diff (asks before applying), or ws start --dry-run --diff (no writes).')
            chosen = "--assistants 'claude,codex' --workspace 'C:\\my memory' --no-import"
            self.assertEqual(repo_module._diff_hint(['claude', 'codex'], 'C:\\my memory', None, True),
                             f'Changed lines: ws start --diff {chosen} (asks before applying), or ws start --dry-run --diff {chosen} (no writes).')


if __name__ == '__main__':
    unittest.main()
