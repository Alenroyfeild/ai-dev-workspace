import json
import subprocess
from pathlib import Path

from test_ws import Base
from testutil import run_ws
from ws import core


class ResumeCheckpointTests(Base):
    def git(self, *args):
        subprocess.run(['git','-C',str(self.repo),'-c','user.name=Synthetic','-c',
                        'user.email=synthetic@example.invalid',*args], check=True, capture_output=True)

    def ws(self, *args, **more):
        result = run_ws(*args, cwd=self.repo, **more)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def setUp(self):
        super().setUp()
        self.repo = Path(self.tmp.name) / 'shop'; self.repo.mkdir()
        self.git('init','-q','-b','first')
        self.git('commit','-q','--allow-empty','-m','first')
        self.ws('start','--yes','--assistants','claude','--no-import')
        self.live_root = Path(json.loads((self.repo / '.ws-start.json').read_text())['workspace'])
        self.git('switch','-qc','second')
        self.ws('brief','--hook','--client','claude',
                input=json.dumps({'hook_event_name':'SessionStart','cwd':str(self.repo),'source':'startup','session_id':'fictional'}))
        self.task = next(t['id'] for t in core.task_list(self.live_root) if t['branch']=='second')
        self.path = core.task_path(self.live_root,self.task)
        self.assertEqual(core.parse_meta(self.path.read_text())['checkpoint_count'],'1')

    def capture(self):
        path = self.live_root / 'fictional.jsonl'
        path.write_text('\n'.join(map(json.dumps, [
            {'type':'user','message':{'content':'We decided: keep invoice IDs.'}},
            {'type':'assistant','message':{'content':[{'type':'tool_use','name':'Read'},
                                                     {'type':'text','text':'Next step: add invoice test.'}]}}])))
        self.assertTrue(core.capture_decisions(self.live_root,str(path),task_id=self.task))

    def test_automatically_opened_branch_has_no_explicit_checkpoint(self):
        before = self.path.read_bytes()
        text = self.ws('resume',self.task)
        self.assertIn('Last checkpoint: Not saved yet (branch task opened automatically)',text)
        self.assertIn('Next action: Not saved yet',text)
        self.assertNotIn('(count ',text)
        self.assertEqual(before,self.path.read_bytes())

    def test_capture_does_not_become_checkpoint_then_real_save_is_shown(self):
        self.capture()
        before = self.path.read_bytes()
        text = self.ws('resume',self.task)
        self.assertIn('Last checkpoint: Not saved yet (branch task opened automatically)',text)
        self.assertIn('unverified',text)
        self.assertIn('keep invoice IDs',text)
        self.assertEqual(before,self.path.read_bytes())
        self.ws('checkpoint',self.task,'--status','in_progress','--next','Write invoice test.')
        after = self.ws('resume',self.task)
        self.assertRegex(after,r'(?m)^Last checkpoint: \d{4}-\d\d-\d\d\S*$')
        self.assertNotIn('branch task opened automatically',after)
        self.assertNotIn('(count ',after)
        self.assertIn('Next action: Write invoice test.',after)
