"""What a save says and does while another update holds the workspace lock."""
import contextlib
import io
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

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

    def test_other_saves_say_what_to_do_and_claim_nothing(self):
        for command in ('checkpoint', 'claim', 'check'):
            self.assertEqual(cli.command_error_message(core.WorkspaceBusy('Another workspace update is running; retry in a moment.'), command),
                             'Another workspace update is running. Next: run the same command again in a moment.')


class PatientSave(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve() / 'w'
        env = mock.patch.dict(os.environ, {'HOME': folder.name, 'USERPROFILE': folder.name, 'WS_OFFLINE': '1'}); env.start(); self.addCleanup(env.stop)
        core.init(self.root, 'busy'); core.task_new(self.root, 'T-1', 'Busy', repo='', branch='')
        for name, value in (('LOCK_WAIT', 0.4), ('PATIENT_TIMES', 5)):
            wait = mock.patch.object(core, name, value); wait.start(); self.addCleanup(wait.stop)

    @contextlib.contextmanager
    def held(self, seconds):
        """Another update holds the lock for so long."""
        ready = threading.Event()
        def hold():
            with core.lock(self.root): ready.set(); time.sleep(seconds)
        other = threading.Thread(target=hold); other.start(); ready.wait(10)
        try: yield
        finally: other.join()

    def ws(self, *args):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as said:
            return cli.main(['--workspace-root', str(self.root), *args]), said.getvalue()

    def test_only_somebody_at_a_terminal_is_told_that_it_waits_and_once(self):
        class Terminal(io.StringIO):
            def isatty(self): return True
        for stream, seconds, times in ((Terminal(), 1.0, 1), (Terminal(), 0.05, 0), (io.StringIO(), 1.0, 0)):
            with self.subTest(terminal=stream.isatty(), seconds=seconds), self.held(seconds), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(stream):
                self.assertEqual(cli.main(['--workspace-root', str(self.root), 'remember', '--task', 'T-1', f'Keep the order {seconds} {times}']), 0)
            self.assertEqual(stream.getvalue().count('another session is saving; waiting up to 2 seconds'), times)
        with mock.patch('sys.stderr', Terminal()) as stream, self.held(1.0), self.assertRaises(core.WorkspaceBusy), core.lock(self.root): pass
        self.assertEqual(stream.getvalue(), '')  # a hook says nothing

    def test_a_typed_save_outlasts_an_update_that_a_hook_would_not(self):
        with self.held(1.0):
            with self.assertRaises(core.WorkspaceBusy):  # as a hook does, which must end within 10 s
                with core.lock(self.root): pass
            code, said = self.ws('remember', '--task', 'T-1', 'Keep amounts in cents')
        self.assertEqual(code, 0, said)
        self.assertIn('Keep amounts in cents', core.task_path(self.root, 'T-1').read_text(encoding='utf-8'))
        self.assertEqual(core.PATIENCE.times, 1)  # the next caller in this process has the short wait again

    def test_a_save_over_mcp_waits_as_long(self):
        from mcp import server
        with self.held(1.0):
            answer = server.handle(self.root, {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': 'remember', 'arguments': {'task': 'T-1', 'text': 'Keep amounts in cents'}}})
        self.assertFalse(answer['result']['isError'], answer); self.assertEqual(core.PATIENCE.times, 1)
        self.assertIn('Keep amounts in cents', core.task_path(self.root, 'T-1').read_text(encoding='utf-8'))

    def test_a_save_that_waited_in_vain_is_refused_and_says_so(self):
        with self.held(3.0): code, said = self.ws('remember', '--task', 'T-1', 'Never arrives')
        self.assertEqual(code, 2); self.assertIn('nothing was saved. Next: run the same command again', said)
        self.assertNotIn('Never arrives', core.task_path(self.root, 'T-1').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
