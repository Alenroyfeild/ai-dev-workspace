"""Plain instruction text only; no live clients or hook execution."""
import unittest
from pathlib import Path
from ws import repo

class SaveThisInstructionTests(unittest.TestCase):
    def assert_save(self, text, command):
        for phrase in ('save this with ws', 'Save this decision and my next step with ws, and what did not work.',
                       'Run my tests through ws check.', 'confirmed decision',
                       'next step and what failed and why', 'Do not redo=',
                       'what was actually saved', 'what could not be saved',
                       'authorized project tests', 'result actually recorded'):
            self.assertIn(phrase, text)
        for cmd in ('remember', 'checkpoint', 'check -- <test command>'):
            self.assertIn(f'`{command} {cmd}`', text)

    def test_rule_file_and_startup_context_share_instruction(self):
        command='python3 "/example kit/bin/ws" --workspace-root "/example memory"'
        for at_start in (True, False):
            with self.subTest(at_start=at_start):
                text=repo.memory_instructions('/example memory', command, at_start)
                self.assert_save(text, command)
                self.assertEqual('At session start' in text, at_start)
        # Codex gets the same generated text without the initial brief request.
        self.assertEqual(repo.memory_instructions('X', 'ws', True).split('Follow the current request.',1)[1],
                         repo.memory_instructions('X', 'ws', False).split('Follow the current request.',1)[1])

    def test_shipped_plugin_text_stays_in_sync(self):
        actual=(Path(__file__).resolve().parents[1]/'rules/ai-dev-workspace.mdc').read_text()
        self.assertEqual(actual, repo.plugin_cursor_rule())
        self.assert_save(actual, 'ws')
