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

    def test_missing_user_claim_defaults_to_local_and_resumes_it(self):
        code, output, error = self.invoke('claim', 'T-1', no_user=True, human=False)
        self.assertEqual(code, 0, error)
        first = json.loads(output)
        self.assertEqual(first['worker'], 'local')
        code, output, error = self.invoke('claim', 'T-1', no_user=True, human=False)
        self.assertEqual(code, 0, error)
        again = json.loads(output)
        self.assertTrue(again['resumed'])
        self.assertEqual((again['worker'], again['token']), (first['worker'], first['token']))

    def test_explicit_worker_overrides_user_and_username(self):
        with mock.patch.dict(os.environ, USER='fixture-user', USERNAME='fixture-user2'):
            code, output, error = self.invoke('claim', 'T-1', '--worker', 'explicit', human=False)
        self.assertEqual(code, 0, error)
        self.assertEqual(json.loads(output)['worker'], 'explicit')

    def test_user_precedes_username_for_task_next(self):
        with mock.patch.dict(os.environ, USER='fixture-user', USERNAME='fixture-user2'):
            code, output, error = self.invoke('task', 'next', human=False)
        self.assertEqual(code, 0, error)
        self.assertEqual(json.loads(output)['worker'], 'fixture-user')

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

    def test_missing_user_task_next_defaults_to_local(self):
        code, output, error = self.invoke('task', 'next', no_user=True, human=False)
        self.assertEqual(code, 0, error)
        self.assertEqual(json.loads(output)['worker'], 'local')

    def test_explicit_worker_for_task_next_without_user(self):
        code, output, error = self.invoke('task', 'next', '--worker', 'explicit', no_user=True, human=False)
        self.assertEqual(code, 0, error)
        self.assertEqual(json.loads(output)['worker'], 'explicit')
