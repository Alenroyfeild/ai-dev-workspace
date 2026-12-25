import contextlib
import io
import json
import os
from unittest import mock

from test_ws import Base
from ws import cli, core

HINT = 'See saved notes: '


class Terminal(io.StringIO):
    def isatty(self): return True


class FirstSaveHintTests(Base):
    def setUp(self):
        super().setUp()
        core.claim(self.root,'T-1','synthetic')

    def ws(self,*args,human=True,json_mode=False):
        out=Terminal() if human else io.StringIO()
        err=io.StringIO()
        with contextlib.redirect_stdout(out),contextlib.redirect_stderr(err),mock.patch.dict(os.environ,{'WS_JSON':'1' if json_mode else ''}), mock.patch('sys.stdin',io.StringIO('')):
            code=cli.main(['--workspace-root',str(self.root),*args])
        self.assertEqual(code,0,err.getvalue())
        return out.getvalue(),err.getvalue()

    def test_every_save_without_an_id_names_the_brief_that_shows_it(self):
        for args, said in ((('remember', 'Use integer cents.'), 'Use integer cents.'), (('checkpoint', '--status', 'in_progress', '--next', 'Add totals test.'), 'Add totals test.')):
            out, err = self.ws(*args); self.assertEqual(out.splitlines()[-1], HINT + 'ws brief'); self.assertEqual((out + err).count(HINT), 1); self.assertIn(said, ''.join(self.ws('brief')))

    def test_a_save_for_another_task_names_the_command_that_shows_it(self):
        core.task_new(self.root, 'T-9', 'Another'); self.ws('remember', 'Use integer cents.')
        for args, text in ((('remember', 'Round when displaying.', '--task', 'T-9'), 'Round when displaying.'), (('checkpoint', 'T-9', '--status', 'in_progress', '--next', 'Test the display.'), 'Test the display.')):
            out, _ = self.ws(*args); self.assertEqual(out.splitlines()[-1], HINT + 'ws resume T-9')
            self.assertNotIn(text, core.brief(self.root)); self.assertIn(text, ''.join(self.ws('resume', 'T-9')))

    def test_scripts_get_the_record_and_no_hint(self):
        for human, json_mode, task in ((False, False, 'T-1'), (True, True, 'T-2')):
            if task != 'T-1': core.task_new(self.root, task, 'Second'); core.claim(self.root, task, 'synthetic')
            out, err = self.ws('remember', 'Use integer cents.', '--task', task, human=human, json_mode=json_mode)
            self.assertEqual(json.loads(out), {'task': task, 'remembered': 'Use integer cents.'}); self.assertNotIn(HINT, out + err)

    def test_nothing_new_and_done_name_no_command(self):
        self.ws('remember', 'Use integer cents.'); out, _ = self.ws('remember', 'Use integer cents.'); self.assertIn('Already saved in T-1', out); self.assertNotIn(HINT, out)
        out, _ = self.ws('checkpoint', '--status', 'done', '--note', 'Evidence=read it'); self.assertNotIn(HINT, out)
