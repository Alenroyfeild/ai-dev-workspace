import contextlib
import datetime
import io
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from unittest import mock

from test_ws import Base
from testutil import run_ws
from ws import cli, core, resume


class Terminal(io.StringIO):
    def isatty(self): return True


class NewSituationsTests(Base):
    def say(self, n, label, value):
        print(json.dumps({'case':n,'observed':label,'value':value}, ensure_ascii=False),flush=True)

    def repo(self, name='project'):
        repo=Path(self.tmp.name) / name; repo.mkdir()
        self.git(repo,'init','-q','-b','first')
        self.git(repo,'commit','-q','--allow-empty','-m','first')
        return repo

    def git(self, repo, *args):
        subprocess.run(['git','-C',str(repo),'-c','user.name=Synthetic','-c',
                        'user.email=synthetic@example.invalid',*args],check=True,capture_output=True)

    def ws(self,*args,**more):
        result=run_ws(*args,**more)
        self.assertEqual(result.returncode,0,result.stderr)
        return result.stdout

    def capture(self):
        path=self.root/'chat.jsonl'
        path.write_text('\n'.join(map(json.dumps,[
            {'type':'user','message':{'content':'Please inspect invoice rows.'}},
            {'type':'assistant','message':{'content':[{'type':'tool_use','name':'Read'},
                                                     {'type':'text','text':'Next step: write invoice test.'}]}}])))
        self.assertTrue(core.capture_decisions(self.root,str(path)))

    def test_01_unicode_nested_git_text_only(self):
        repo=self.repo('space café project'); sub=repo/'nested'; sub.mkdir()
        text=self.ws('doctor','--text',cwd=sub)
        self.assertEqual(text.splitlines()[0],'Needs attention: no workspace found. Next: ws start --dry-run.')
        report=json.loads(self.ws('doctor','--json',cwd=sub))
        self.assertNotIn('in_git_worktree',report)
        self.assertFalse((repo/'.ws-start.json').exists())
        self.say(1,'doctor first line and JSON shape',text.splitlines()[0])

    def test_02_missing_git_priority(self):
        report={'core':{'python3':True,'git':False},'in_git_worktree':True,'workspace':None}
        value=cli.doctor_verdict(report)
        self.assertEqual(value,'Needs attention: Git is missing. Next: install Git for your OS.')
        self.say(2,'missing Git before preview',value)

    def test_03_aged_mixed_context(self):
        core.claim(self.root,'T-1','synthetic')
        path=core.task_path(self.root,'T-1')
        text=path.read_text()
        for name,value in (('Blockers','Waiting for layout.'),('Do not redo','Sorting display amounts was wrong.'),('Evidence','Reviewed three invoices.')):
            text=core.set_section(text,name,value)
        path.write_text(text); self.capture()
        old=(datetime.datetime.fromisoformat(core.now()).date()-datetime.timedelta(days=35)).isoformat()
        path.write_text(path.read_text().replace('### Captured '+core.now()[:10],'### Captured '+old))
        line=core.memory_summary(self.root); text=core.brief(self.root,'T-1')
        self.assertLessEqual(len(line.split()),15)
        for expected in ('saved notes','unverified chat','next not saved','last saved 35 days ago'):
            self.assertIn(expected,line)
        for fact in ('Waiting for layout.','Sorting display amounts was wrong.','Reviewed three invoices.'):
            self.assertIn(fact,text)
        self.assertNotIn('Chat context only (unverified)',text)
        self.assertNotIn('No check result recorded.',text)
        self.say(3,'mixed aged summary',line)

    def test_04_automatic_branch_remember_not_checkpoint(self):
        repo=self.repo('branch-project')
        self.ws('start','--yes','--assistants','claude','--no-import',cwd=repo)
        self.git(repo,'switch','-qc','second')
        self.ws('brief','--hook','--client','claude',cwd=repo,input=json.dumps(
            {'hook_event_name':'SessionStart','cwd':str(repo),'source':'startup','session_id':'fictional'}))
        saved=json.loads(self.ws('remember','Invoice IDs remain stable.',cwd=repo))
        tid=saved['task']
        before=self.ws('resume',tid,cwd=repo)
        self.assertIn('Last checkpoint: Not saved yet (branch task opened automatically)',before)
        self.assertIn('Invoice IDs remain stable.',before)
        self.ws('checkpoint',tid,'--status','in_progress','--next','Write invoice test.',cwd=repo)
        after=self.ws('resume',tid,cwd=repo)
        self.assertRegex(after,r'(?m)^Last checkpoint: \d{4}-\d\d-\d\d\S*$');self.assertIn('Next action: Write invoice test.',after)
        self.say(4,'before and after checkpoint',[l for text in (before,after) for l in text.splitlines() if l.startswith('Last checkpoint:')])

    def test_05_literal_help_preview_matches_assistant(self):
        repo=self.repo('preview-project')
        help=self.ws('help',cwd=repo)
        command,only=next(l.split(': ',1)[1].rstrip('.').split('. Only one assistant: ') for l in help.splitlines() if l.startswith('Preview setup first:'))
        self.assertEqual((command,only),('ws start --dry-run','--assistants codex')); command+=' '+only
        result=run_ws(*shlex.split(command)[1:],cwd=repo)
        self.assertEqual(result.returncode,0,result.stderr)
        preview=result.stdout+'\n'+result.stderr
        self.assertIn('only for codex',preview)
        self.assertFalse((repo/'.ws-start.json').exists())
        self.say(5,'help preview exact assistant',[l for l in preview.splitlines() if l.startswith('Assistant files:')])

    def test_06_same_explicit_next_is_silent(self):
        core.claim(self.root,'T-1','synthetic')
        core.checkpoint(self.root,'T-1','in_progress','Review totals.')
        result=run_ws('--workspace-root',self.root,'check','--task','T-1','--next','Review totals.','--',sys.executable,'-c','pass')
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertNotIn('Next step unchanged.',result.stderr)
        self.assertIn('Check passed; task status saved as review.',result.stderr)
        self.say(6,'explicit same next',result.stderr.strip())

    def test_07_long_blocked_footer(self):
        core.claim(self.root,'T-1','synthetic')
        step='Wait for the product answer and then review the totals example with the invoice team.'
        core.checkpoint(self.root,'T-1','blocked',step)
        before=core.task_path(self.root,'T-1').read_bytes()
        brief=resume.brief_with_commands(self.root,core.brief(self.root,'T-1'))
        page=resume.build(self.root,'T-1')
        self.assertEqual(brief.count(step),1)
        self.assertIn('--status blocked --next "<exact next step>"',brief)
        self.assertIn('--status blocked --next',page)
        self.assertLessEqual(len(brief.split()),280)
        self.assertEqual(before,core.task_path(self.root,'T-1').read_bytes())
        self.say(7,'blocked long step footer',next(l for l in brief.splitlines() if l.startswith('To save your place:')))

    def test_08_real_first_check_suppresses_first_save_hint(self):
        core.claim(self.root,'T-1','synthetic')
        result=run_ws('--workspace-root',self.root,'check','--task','T-1','--',sys.executable,'-c','pass')
        self.assertEqual(result.returncode,0,result.stderr)
        for value in ('Keep cents.','Round only for display.'):
            out=Terminal(); err=io.StringIO()
            with contextlib.redirect_stdout(out),contextlib.redirect_stderr(err),mock.patch.dict(os.environ,{'WS_JSON':''}),mock.patch('sys.stdin',io.StringIO('')):
                self.assertEqual(cli.main(['--workspace-root',str(self.root),'remember',value]),0)
            self.assertNotIn('See it with',out.getvalue()+err.getvalue())
        machine=Terminal(); errs=io.StringIO()
        with contextlib.redirect_stdout(machine),contextlib.redirect_stderr(errs),mock.patch.dict(os.environ,{'WS_JSON':'1'}):
            self.assertEqual(cli.main(['--workspace-root',str(self.root),'remember','One more decision.']),0)
        self.assertEqual(json.loads(machine.getvalue())['remembered'],'One more decision.')
        self.assertNotIn('See it with',machine.getvalue()+errs.getvalue())
        text=core.brief(self.root,'T-1')
        self.assertIn('Keep cents.',text);self.assertIn('Round only for display.',text)
        self.say(8,'prior recorded check; save hint silent','Both later human decisions recovered in brief; third JSON output parses without hint.')
