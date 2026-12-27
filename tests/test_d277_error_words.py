import contextlib
import io
import os
from unittest import mock

from test_ws import Base
from ws import cli, core


class ErrorWordsTests(Base):
    def ws(self, *args, root=True):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()), mock.patch('sys.stdin', io.StringIO('')):
            try:
                result = cli.main((['--workspace-root', str(self.root)] if root else []) + list(args))
            except SystemExit as exc:
                result = exc.code
        return result, err.getvalue()

    def assert_error(self, args, text, code=2, root=True):
        result, message = self.ws(*args, root=root)
        self.assertEqual(result, code, message)
        self.assertIn(text, message)

    def test_missing_workspace(self):
        os.chdir(self.tmp.name)
        with mock.patch.dict(os.environ, {'WS_ROOT': ''}):
            self.assert_error(('brief',), 'No workspace found here. Open your connected Git project', root=False)

    def test_unknown_assistant(self):
        self.assert_error(('setup', '--assistants', 'not-valid'),
                          'Assistant not-valid is not supported here. Choose one of:')
        self.assert_error(('setup', '--assistants', 'not-valid'),
                          'ws setup --assistants codex')

    def test_missing_quotes(self):
        self.assert_error(('remember', 'Use', 'cents'), 'Put the decision or next step in one pair of quotes.')
        self.assert_error(('remember', 'Use cents', '--frob'), 'unrecognized arguments: --frob')

    def test_brief_with_task_id_gives_read_hint_without_selecting(self):
        path = core.task_path(self.root, 'T-1')
        before = path.read_bytes()
        hint = 'For the task on this branch, use `ws brief`. To read another task, use `ws task show <ID>`.'
        for word in ('T-1', 'not-a-task'):
            with self.subTest(word=word):
                code, error = self.ws('brief', word)
                self.assertEqual(code, 2)
                self.assertIn('unrecognized arguments: ' + word, error)
                self.assertIn(hint, error)
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse(core.task_path(self.root, 'not-a-task').exists())
        self.assert_error(('brief', '--frob'), 'Its options: `ws brief --help`.')

    def test_missing_task(self):
        self.assert_error(('task', 'show', 'NONE'), 'Task NONE was not found. Check the ID')

    def test_no_selected_task(self):
        self.assert_error(('remember', 'Use cents'), 'No task selected for this save.')

    def test_bad_status_and_missing_next(self):
        self.assert_error(('checkpoint', 'T-1', '--status', 'bogus', '--next', 'go'), 'Choose a status (CLI: --status): backlog, ready, in_progress, review, blocked, or done.')
        self.assert_error(('checkpoint', 'T-1', '--status', 'in_progress'), 'Save the next action: next (CLI: --next "<exact next step>"). Example: --next "Add the refund test". You can omit it for status done.')

    def test_bad_note(self):
        self.assert_error(('checkpoint', 'T-1', '--status', 'in_progress', '--next', 'go', '--note', 'nosplit'), 'Write a note as --note "Section=Text".')

    def test_missing_check(self):
        self.assert_error(('check',), 'No check command was provided.')

    def test_check_did_not_start(self):
        core.claim(self.root, 'T-1', 'synthetic')
        before = core.task_path(self.root, 'T-1').read_bytes()
        self.assert_error(('check', '--', 'no-such-program-here-d277'), 'Nothing ran or was saved; your last recorded check is unchanged.', code=127)
        self.assertEqual(core.task_path(self.root, 'T-1').read_bytes(), before)
