"""Test error copy without running a concurrent update or modifying saved notes."""
import unittest

from ws import cli, core


class BusySaveWords(unittest.TestCase):
    def test_refused_remember_recommends_same_command(self):
        message = cli.command_error_message(
            core.WorkspaceBusy('Another workspace update is running; retry in a moment.'),
            'remember',
        )
        self.assertEqual(message, 'Another workspace update is running; nothing was saved. '
                                  'Next: run the same command again in a moment.')
        self.assertNotIn('--help', message)

    def test_normal_error_keeps_command_help(self):
        self.assertEqual(cli.command_error_message(core.WsError('Unknown task'), 'remember'),
                         'Unknown task. Next: run `ws remember --help`.')

    def test_existing_explicit_hint_is_preserved(self):
        message = 'Unknown task. Next: run ws task list.'
        self.assertEqual(cli.command_error_message(core.WsError(message), 'remember'), message)

    def test_other_command_does_not_claim_no_save(self):
        message = cli.command_error_message(
            core.WorkspaceBusy('Another workspace update is running; retry in a moment.'), 'check')
        self.assertNotIn('nothing was saved', message)


if __name__ == '__main__':
    unittest.main()
