import contextlib
import io
import os
import subprocess
from pathlib import Path
from unittest import mock

from test_ws import Base
from ws import cli


class DoctorSingleNextTests(Base):
    def report(self, **changes):
        result = {'core':{'python3':True,'git':True}, 'workspace':str(self.root),
                  'valid':True, 'configured_clients':{'codex':True}}
        result.update(changes)
        return result

    def test_missing_core_tool_one_step(self):
        for key, label in (('python3', 'Python 3'), ('git', 'Git')):
            values = {'python3':True, 'git':True, key:False}
            result = self.report(core=values)
            self.assertEqual(cli.doctor_verdict(result),
                             f'Needs attention: {label} is missing. Next: install {label} for your OS.')
            self.assertIn('run ws doctor again', cli.text_doctor(result))

    def test_no_workspace_choose_project_then_preview(self):
        result = self.report(workspace=None, valid=False)
        self.assertEqual(cli.doctor_verdict(result),
                         'Needs attention: no workspace found. Next: open the Git project you want to connect.')
        detail = cli.text_doctor(result)
        for command in ('ws start --dry-run','ws init <dir>','--workspace-root'):
            self.assertIn(command, detail)

    def test_older_kit_preview_only(self):
        result = self.report(upgrade_due=True)
        self.assertEqual(cli.doctor_verdict(result),
                         'Needs attention: workspace was written by an older kit. Next: ws upgrade --dry-run.')
        self.assertIn('ws upgrade --yes', cli.text_doctor(result))

    def test_no_assistant_preview_only(self):
        result = self.report(configured_clients={})
        self.assertEqual(cli.doctor_verdict(result),
                         'Needs attention: no assistant connected. Next: run ws start --dry-run in your repo.')
        self.assertIn('ws connect --help', cli.text_doctor(result))

    def test_real_empty_folder_diagnostic_exit_unchanged(self):
        os.chdir(self.tmp.name)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {'WS_ROOT':''}), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(['doctor', '--text'])
        self.assertEqual(code, 0, err.getvalue())
        self.assertIn('Next: open the Git project you want to connect.', out.getvalue())

    def test_actual_git_root_subfolder_and_worktree_use_preview(self):
        repo = Path(self.tmp.name) / 'new-project'
        repo.mkdir()
        def git(*args):
            subprocess.run(['git','-C',str(repo),*args], check=True, capture_output=True)
        git('init','-q','-b','main')
        git('-c','user.name=Synthetic','-c','user.email=synthetic@example.invalid','commit','-q','--allow-empty','-m','first')
        sub = repo / 'nested'; sub.mkdir()
        worktree = Path(self.tmp.name) / 'worktree'
        git('worktree','add','-q','-b','feature',str(worktree))
        for folder in (repo, sub, worktree):
            with self.subTest(folder=folder.name):
                os.chdir(folder)
                out, err = io.StringIO(), io.StringIO()
                with mock.patch.dict(os.environ, {'WS_ROOT':''}), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = cli.main(['doctor','--text'])
                self.assertEqual(code, 0, err.getvalue())
                self.assertEqual(out.getvalue().splitlines()[0], 'Needs attention: no workspace found. Next: ws start --dry-run.')
                self.assertFalse((repo / '.ws-start.json').exists())
                self.assertFalse((worktree / '.ws-start.json').exists())
