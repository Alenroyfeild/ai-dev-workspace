import contextlib
import io
import json
import os
from unittest import mock

from test_ws import Base
from ws import cli, core

HINT='See it with `ws brief`'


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

    def test_first_remember_then_checkpoint_and_duplicate(self):
        a,b=self.ws('remember','Use integer cents.')
        self.assertEqual((a+b).count(HINT),1)
        for args in (('remember','Use integer cents.'),('remember','Round when displaying.'),
                     ('checkpoint','T-1','--status','in_progress','--next','Add totals test.')):
            self.assertNotIn(HINT,''.join(self.ws(*args)))

    def test_a_save_for_another_task_names_the_command_that_shows_it(self):
        core.task_new(self.root, 'T-9', 'Another'); self.ws('remember', 'Use integer cents.')
        said = ''.join(self.ws('remember', 'Round when displaying.', '--task', 'T-9'))
        self.assertNotIn(HINT, said); self.assertIn('See it with `ws resume T-9`', said)
        self.assertNotIn('Round when displaying', core.brief(self.root)); self.assertIn('Round when displaying', ''.join(self.ws('resume', 'T-9')))

    def test_first_checkpoint_then_remember(self):
        a,b=self.ws('checkpoint','T-1','--status','in_progress','--next','Add totals test.')
        self.assertEqual((a+b).count(HINT),1)
        self.assertNotIn(HINT,''.join(self.ws('remember','Use integer cents.')))

    def test_json_has_no_hint_and_followup_human_is_silent(self):
        for human,json_mode,task in ((False,False,'T-1'),(True,True,'T-2')):
            if task!='T-1':
                core.task_new(self.root,task,'Second'); core.claim(self.root,task,'synthetic')
            a,b=self.ws('remember','Use integer cents.','--task',task,human=human,json_mode=json_mode)
            self.assertEqual(json.loads(a),{'task':task,'remembered':'Use integer cents.'})
            self.assertNotIn(HINT,a+b)
            self.assertNotIn(HINT,''.join(self.ws('checkpoint',task,'--status','in_progress','--next','Write test.')))

    def test_automatic_branch_placeholder_and_capture_are_not_explicit_saves(self):
        core.checkpoint(self.root,'T-1','in_progress',core.BRANCH_NEXT)
        transcript=self.root/'fictional.jsonl'
        transcript.write_text('\n'.join(map(json.dumps,[
            {'type':'user','message':{'content':'Use integer cents.'}},
            {'type':'assistant','message':{'content':[{'type':'tool_use','name':'Read'},{'type':'text','text':'Next step: write test.'}]}}])))
        self.assertTrue(core.capture_decisions(self.root,str(transcript)))
        self.assertEqual(''.join(self.ws('remember','Use positive cents.')).count(HINT),1)
        self.assertNotIn(HINT,''.join(self.ws('remember','Round for display.')))

    def test_prior_saved_evidence_is_not_a_first_save(self):
        path=core.task_path(self.root,'T-1')
        path.write_text(core.set_section(path.read_text(),'Evidence','Reviewed sample invoices.'))
        self.assertNotIn(HINT,''.join(self.ws('remember','Keep totals in cents.')))
