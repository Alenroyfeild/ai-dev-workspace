from test_ws import Base
from testutil import run_ws
from ws import core, resume


class StatusFooterTests(Base):
    def test_all_six_saved_statuses(self):
        for status in core.STATUSES:
            with self.subTest(status=status):
                self.tearDown(); self.setUp()
                core.claim(self.root,'T-1','synthetic')
                core.checkpoint(self.root,'T-1',status,'' if status=='done' else 'Review totals.')
                before = core.task_path(self.root,'T-1').read_bytes()
                brief = resume.brief_with_commands(self.root,core.brief(self.root,'T-1'))
                page = resume.build(self.root,'T-1')
                for name,text in (('brief',brief),('resume',page)):
                    saves=[line for line in text.splitlines() if line.startswith('To save your place:')]
                    print(status,name,saves,flush=True)
                    if status=='done': self.assertEqual(saves,[])
                    else:
                        self.assertEqual(len(saves),1,text)
                        expected_status = 'blocked' if status == 'blocked' else 'in_progress'
                        self.assertIn(f'--status {expected_status} --next',saves[0])
                    self.assertIn('When finished: ws checkpoint T-1 --status done',text)
                self.assertLessEqual(len(brief.split()),280)
                self.assertEqual(core.task_path(self.root,'T-1').read_bytes(),before)

    def test_real_blocked_brief_and_ready_placeholder(self):
        core.claim(self.root,'T-1','synthetic')
        ready=run_ws('--workspace-root',self.root,'brief')
        self.assertEqual(ready.returncode,0,ready.stderr)
        self.assertIn('--status in_progress --next "<exact next step>"',ready.stdout)
        core.checkpoint(self.root,'T-1','blocked','Wait for design review.')
        blocked=run_ws('--workspace-root',self.root,'brief')
        self.assertEqual(blocked.returncode,0,blocked.stderr)
        self.assertIn('--status blocked --next',blocked.stdout)
        self.assertNotIn('To save your place: ws checkpoint T-1 --status in_progress',blocked.stdout)
