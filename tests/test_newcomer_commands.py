"""A wrong command of a newcomer gets one line that names the right one, and that line works."""
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CLI = Path(__file__).resolve().parents[1] / 'bin/ws'
FILL = {'<your decision>': 'Totals are integer cents', '<exact next step>': 'Write the refund test', '<exact next action>': 'Write the refund test',
        '<title>': 'Refund totals', '<ID>': 'T-1', '<command>': f'"{sys.executable}" -c pass'}
WRONG = {  # what a person types -> the commands that the answer names
    'save Cents': ('ws remember "<your decision>"', 'ws checkpoint --status in_progress --next "<exact next step>"'),
    'note Cents': ('ws remember "<your decision>"', 'ws checkpoint --status in_progress --next "<exact next step>"'),
    'done': ('ws checkpoint --status done',),
    'finish': ('ws checkpoint --status done',),
    'undo': ('ws start --undo',),
    '': ('ws demo', 'ws help'),
    'remember': ('ws remember "<your decision>"',),
    'remember Use integer cents': ('ws remember "<your decision>"',),
    'checkpoint': ('ws checkpoint --status in_progress --next "<exact next step>"', 'ws remember "<your decision>"'),
    'checkpoint --next Tests': ('ws checkpoint --status in_progress --next "<exact next step>"', 'ws remember "<your decision>"'),
    'checkpoint --status in_progress --next Write the refund test': ('ws checkpoint --status in_progress --next "<exact next step>"',),
    'task new': ('ws task new T-1 "<title>"', 'ws claim T-1'),
    'claim': ('ws task list', 'ws claim <ID>'),
    'check': ('ws check --next "<exact next action>" -- <command>',),
    'check --next Tests': ('ws check --next "<exact next action>" -- <command>',),
}


class NewcomerCommandTests(unittest.TestCase):
    def project(self):
        """A repository of a new user, set up, nothing saved."""
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve(); repo = base / 'shop'; (base / 'home').mkdir(); repo.mkdir()
        self.env = {**os.environ, 'HOME': str(base / 'home'), 'USERPROFILE': str(base / 'home'), 'WS_OFFLINE': '1', 'USER': 'demo', 'USERNAME': 'demo'}
        for args in (('init', '-q', '-b', 'fix'), ('-c', 'user.name=T', '-c', 'user.email=t@example.invalid', 'commit', '-q', '--allow-empty', '-m', 'first')):
            subprocess.run(['git', '-c', 'core.hooksPath=/dev/null', *args], cwd=repo, env=self.env, check=True, capture_output=True)
        self.repo = repo
        self.assertEqual(self.ws('start --yes --assistants claude --no-import').returncode, 0)

    def ws(self, line):
        import shlex
        return subprocess.run([sys.executable, str(CLI), *shlex.split(line)], cwd=self.repo, env=self.env, stdin=subprocess.DEVNULL, text=True, capture_output=True, timeout=120)

    def test_the_answer_names_the_right_command(self):
        self.project()
        for typed, commands in WRONG.items():
            with self.subTest(typed=typed):
                run = self.ws(typed)
                self.assertEqual((run.returncode, run.stdout), (2, ''))
                self.assertEqual(tuple(c for c in re.findall(r'`(ws [^`]+)`', run.stderr) if not c.endswith('--help')), commands, run.stderr)
                self.assertNotIn('did you mean', run.stderr)

    def test_a_first_check_without_a_step_or_the_two_dashes_runs(self):
        self.project()
        run = self.ws('check git --version')
        self.assertEqual(run.returncode, 0, run.stderr); self.assertTrue(run.stdout.startswith('git version'), run.stdout)
        self.assertIn('passed and recorded. Next step: not saved. Save it with: ws checkpoint fix --status in_progress --next "<exact next step>"', run.stderr)
        self.assertIn('git --version', self.ws('brief').stdout)
        missing = self.ws('check no-such-program-here')
        self.assertEqual(missing.returncode, 127); self.assertIn('nothing ran and nothing was saved', missing.stderr)

    def test_every_named_command_works_as_it_stands(self):
        self.project()
        self.assertEqual(self.ws('task new T-1 "Refund totals"').returncode, 0)
        for command in dict.fromkeys(c for commands in WRONG.values() for c in commands if c not in ('ws start --undo', 'ws task new T-1 "<title>"', 'ws demo')):
            with self.subTest(command=command):
                line = command.removeprefix('ws ')
                for name, value in FILL.items(): line = line.replace(name, value.replace('\\', '/'))
                run = self.ws(line)
                self.assertEqual(run.returncode, 0, run.stderr)

    def test_other_mistakes_read_as_before(self):
        self.project()
        self.assertIn("ws: unknown command 'breif'; did you mean: brief? Run ws --help", self.ws('breif').stderr)
        self.assertIn('ws: error: unrecognized arguments: --frob', self.ws('remember "Use cents" --frob').stderr)
        self.assertNotIn('quotes', self.ws('remember "Use cents" --frob').stderr)
        self.assertIn('ws task show: error: the following arguments are required: id', self.ws('task show').stderr)


if __name__ == '__main__':
    unittest.main()
