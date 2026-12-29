"""A failed `ws check` keeps the person's own Failures note and adds its automatic entry below it."""
import sys
import unittest

from test_ws import Base
from testutil import run_ws
from ws import core

OWN = 'Raising the timeout does not help'


class KeepsFailureNote(Base):
    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'synthetic')

    def failures(self, code, *extra):
        result = run_ws('--workspace-root', self.root, 'check', '--task', 'T-1', '--next', 'Next step', *extra,
                        '--', sys.executable, '-c', f'raise SystemExit({code})')
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertRegex(result.stderr, 'checkpoint saved with status|status saved as review')
        return core._list_items(core.task_read(self.root, 'T-1', ['Failures'])['sections']['Failures'])

    def test_failed_check_keeps_the_note_and_adds_its_entry(self):
        items = self.failures(1, '--note', f'Failures={OWN}')
        self.assertEqual(items[0], OWN)
        self.assertEqual(len(items), 2, items)
        self.assertTrue(items[1].startswith('Check failed with exit code 1: '), items)

    def test_no_note_or_a_placeholder_saves_only_the_entry(self):
        for extra in ((), ('--note', 'Failures=None yet.')):
            with self.subTest(extra=extra):
                items = self.failures(1, *extra)
                self.assertEqual(len(items), 1, items)
                self.assertTrue(items[0].startswith('Check failed with exit code 1: '), items)

    def test_passing_check_saves_the_note_as_written(self):
        self.assertEqual(self.failures(0, '--note', f'Failures={OWN}'), [OWN])


if __name__ == '__main__':
    unittest.main()
