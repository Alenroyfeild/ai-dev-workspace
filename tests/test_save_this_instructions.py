"""Plain instruction text only; no live clients or hook execution."""
import unittest
from pathlib import Path
from ws import repo

class SaveThisInstructionTests(unittest.TestCase):
    def assert_save(self, text, command):
        for phrase in ('save this with ws', 'same command', '`remember` instead of `checkpoint` for each confirmed decision',
                       '`checkpoint` for the next step and what failed and why', 'Do not redo=',
                       'show the saved lines', 'what could not be saved',
                       'run tests through ws check', '`check -- <test command>`', 'only the recorded result'):
            self.assertIn(phrase, text)
        self.assertIn(f'`{command} checkpoint`', text)

    def test_rule_file_and_startup_context_share_instruction(self):
        command='python3 "/example kit/bin/ws" --workspace-root "/example memory"'
        for at_start in (True, False):
            with self.subTest(at_start=at_start):
                text=repo.memory_instructions('/example memory', command, at_start)
                self.assert_save(text, command)
                self.assertEqual('At session start' in text, at_start)
                # Every new session reads this text: the long command stands in it once (twice with `brief`), not once per sentence.
                self.assertEqual(text.count(command), 2 if at_start else 1)
                self.assertLessEqual(len(text.replace(command, 'ws').split()), 140)
        # Codex gets the same generated text without the initial brief request.
        self.assertEqual(repo.memory_instructions('X', 'ws', True).split('Follow the current request.',1)[1],
                         repo.memory_instructions('X', 'ws', False).split('Follow the current request.',1)[1])

    def test_shipped_plugin_text_stays_in_sync(self):
        actual=(Path(__file__).resolve().parents[1]/'rules/ai-dev-workspace.mdc').read_text()
        self.assertEqual(actual, repo.plugin_cursor_rule())
        self.assert_save(actual, 'ws')
