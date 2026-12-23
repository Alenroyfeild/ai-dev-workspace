"""The ordinary task-new and missing worker guidance can be copied."""
import contextlib
import io
import json
import os
from unittest import mock

from test_ws import Base
from ws import cli, core


class CopyableAdviceTests(Base):
    def invoke(self, *args, human=True, no_user=False):
        output, errors = io.StringIO(), io.StringIO()
        with mock.patch.object(cli, 'human', return_value=human), mock.patch.dict(os.environ):
            if no_user:
                os.environ.pop('USER', None)
                os.environ.pop('USERNAME', None)
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                code = cli.main(['--workspace-root', str(self.root), *args])
        return code, output.getvalue(), errors.getvalue()

    def test_new_task_text_prints_one_command_per_line(self):
        code, output, _ = self.invoke('task', 'new', 'COPY-1', 'Sample')
        self.assertEqual(code, 0)
        self.assertIn('next:\n  ws claim COPY-1\n  ws checkpoint COPY-1 --status in_progress --next "<exact next step>"', output)

    def test_new_task_json_keeps_the_command_list(self):
        code, output, _ = self.invoke('task', 'new', 'COPY-2', 'Sample', human=False)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output)['next'], [
            'ws claim COPY-2', 'ws checkpoint COPY-2 --status in_progress --next "<exact next step>"'])

    def test_missing_user_claim_names_copyable_command(self):
        for windows, expected in (
            (False, 'ws claim T-1 --worker local'),
            (True, "ws claim 'T-1' --worker 'local'"),
        ):
            with self.subTest(windows=windows), mock.patch.object(core, 'WINDOWS', windows):
                code, _, error = self.invoke('claim', 'T-1', no_user=True)
                self.assertEqual(code, 2)
                self.assertIn(f'No user name is set. To select this task, run `{expected}`.', error)
        self.assertEqual(self.invoke('claim', 'T-1', '--worker', 'local', no_user=True)[0], 0)

    def test_username_only_can_claim(self):
        with mock.patch.dict(os.environ, USERNAME='fixture-user'):
            os.environ.pop('USER', None)
            code, output, _ = self.invoke('claim', 'T-1', human=False)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output)['worker'], 'fixture-user')

    def test_username_only_can_claim_next(self):
        with mock.patch.dict(os.environ, USERNAME='fixture-user'):
            os.environ.pop('USER', None)
            code, output, _ = self.invoke('task', 'next', human=False)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output)['worker'], 'fixture-user')

    def test_missing_user_task_next_names_copyable_command(self):
        code, _, error = self.invoke('task', 'next', no_user=True)
        self.assertEqual(code, 2)
        self.assertIn('ws task next --worker local', error)
        self.assertEqual(self.invoke('task', 'next', '--worker', 'local', no_user=True)[0], 0)
