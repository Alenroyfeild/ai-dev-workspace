"""What three first-time users stumbled over: lines that did not say what they were for."""
import contextlib
import io
import json
import unittest
from pathlib import Path
from unittest import mock

from test_ws import Base
from ws import cli, core, repo, resume


class PlainReplyTests(Base):
    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'alice')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Write the migration')

    def test_a_brief_says_when_to_run_each_command(self):
        save, done = resume.checkpoint_commands('T-1', 'Write the migration')
        for text in (resume.brief_with_commands(self.root, core.brief(self.root)), resume.build(self.root, 'T-1')):
            self.assertIn('\nTo save your place: ' + save, text)
            self.assertIn('\nWhen finished: ' + done, text)
            self.assertNotIn('Checkpoint: ws', text)
        self.assertIn('\nWhen finished: checkpoint tool with ', resume.build(self.root, 'T-1', mcp=True))

    def test_a_person_sees_no_checksum_after_a_save_and_a_program_does(self):
        for person in (True, False):
            shown = io.StringIO()
            with mock.patch.object(cli, 'human', return_value=person), contextlib.redirect_stdout(shown):
                self.assertEqual(cli.main(['--workspace-root', str(self.root), 'checkpoint', 'T-1', '--status', 'in_progress', '--next', 'Test it']), 0)
            if person:
                self.assertIn('in_progress', shown.getvalue()); self.assertNotIn('sha', shown.getvalue())
            else:
                self.assertEqual(json.loads(shown.getvalue())['sha'], core.task_read(self.root, 'T-1')['sha'])

    def test_an_app_folder_that_may_not_be_read_counts_as_not_found(self):
        with mock.patch('os.stat', side_effect=PermissionError(1, 'Operation not permitted')), \
                mock.patch.object(Path, 'stat', side_effect=PermissionError(1, 'Operation not permitted')):
            self.assertFalse(core._has_app('Claude'))

    def test_the_command_to_repeat_keeps_a_folder_that_begins_with_a_dash(self):
        self.assertIn('--memory-dir=-m', repo._rerun(None, None, '-m', False))
        self.assertIn('--workspace=-w', repo._rerun(None, '-w', None, False))
        with mock.patch.object(core, 'WINDOWS', True):
            self.assertEqual(repo._rerun(['codex'], None, "-my $(calc) it's", True),
                             "ws start --assistants 'codex' '--memory-dir=-my $(calc) it''s' --no-import")


if __name__ == '__main__':
    unittest.main()
