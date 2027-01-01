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
        '<title>': 'Refund totals', '<ID>': 'T-1', '<word>': 'refund', '<words of the old one>': 'Prices', '<command>': f'"{sys.executable}" -c pass', '<what failed, and why>': 'Floats lost a cent',
        '<your test command>': f'"{sys.executable}" -c pass'}
WRONG = {  # what a person types -> the commands that the answer names
    **dict.fromkeys(('remember Cents --note "Do not redo=Floats"', 'remember Cents --next Tests', 'remember Cents --note=Handoff=x'), ('ws remember', 'ws checkpoint --status in_progress --next "<exact next step>" --note "Do not redo=<what failed, and why>"')),
    'save Cents': ('ws remember "<your decision>"', 'ws checkpoint --status in_progress --next "<exact next step>"'),
    'note Cents': ('ws remember "<your decision>"', 'ws checkpoint --status in_progress --next "<exact next step>"'),
    'add Cents': ('ws remember "<your decision>"', 'ws checkpoint --status in_progress --next "<exact next step>"'),
    **dict.fromkeys(('list', 'ls', 'tasks'), ('ws task list', 'ws resume')),
    **dict.fromkeys(('show', 'notes', 'log', 'history', 'load', 'continue'), ('ws resume', 'ws search <word>')),
    'summary': ('ws resume', 'ws search <word>'),
    'find refund': ('ws search <word>',),
    **dict.fromkeys(('init', 'connect'), ('ws start',)),
    **dict.fromkeys(('disconnect', 'start --disconnect', 'start --remove'), ('ws start --undo',)),
    'stop': ('ws checkpoint --status in_progress --next "<exact next step>"', 'ws checkpoint --status done', 'ws start --undo'),
    'diagnose': ('ws doctor',),
    **dict.fromkeys(('example', 'tour'), ('ws demo',)),
    'pull': ('ws update', 'ws sync'),
    **dict.fromkeys(('checkpoint --status in_progress --next write tests', 'checkpoint --status in_progress --next=write tests'),
                    ('ws checkpoint --status in_progress --next "<exact next step>"', 'ws task list')),
    **dict.fromkeys(('forget Cents', 'delete'), ('ws remember "<your decision>" --replaces "<words of the old one>"', 'ws start --undo')),
    **dict.fromkeys(('install', 'hooks', 'update-hooks'), ('ws start',)),
    **dict.fromkeys(('test', 'run pytest'), ('ws check -- <command>',)),
    'remember -m Cents': ('ws remember "<your decision>"',),
    'checkpoint --status in_progress -m Tests': ('ws checkpoint --status in_progress --next "<exact next step>"',),
    'start --claude': ('ws start --assistants claude',),
    'start --assistants claude codex': ('ws start --assistants claude,codex',),
    'done': ('ws checkpoint --status done',),
    'finish': ('ws checkpoint --status done',),
    'undo': ('ws start --undo',),
    '': ('ws demo', 'ws help'),
    'remember': ('ws remember "<your decision>"',),
    'remember Use integer cents': ('ws remember "<your decision>"',),
    'checkpoint': ('ws checkpoint --status in_progress --next "<exact next step>"', 'ws checkpoint --status done', 'ws remember "<your decision>"'),
    'checkpoint --next Tests': ('ws checkpoint --status in_progress --next "<exact next step>"', 'ws checkpoint --status done', 'ws remember "<your decision>"'),
    'checkpoint --status in_progress --next Write the refund test': ('ws checkpoint --status in_progress --next "<exact next step>"',),
    'checkpoint done': ('ws checkpoint --status in_progress --next "<exact next step>"', 'ws checkpoint --status done', 'ws remember "<your decision>"'),
    'task new': ('ws task new T-1 "<title>"', 'ws claim T-1'),
    'claim': ('ws task list', 'ws claim <ID>'),
    'check': ('ws check -- <your test command>', 'ws checkpoint --status in_progress --next "<exact next step>"'),
    'check --next Tests': ('ws check -- <your test command>', 'ws checkpoint --status in_progress --next "<exact next step>"'),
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
        self.assertEqual(missing.returncode, 127); self.assertIn('Nothing ran or was saved', missing.stderr)

    def test_every_named_command_works_as_it_stands(self):
        self.project()
        self.assertEqual(self.ws('task new T-1 "Refund totals"').returncode, 0)
        self.assertEqual(self.ws('remember "Prices are cents"').returncode, 0)
        named = dict.fromkeys(c for commands in WRONG.values() for c in commands if c not in ('ws start --undo', 'ws task new T-1 "<title>"', 'ws demo', 'ws sync', 'ws remember'))  # sync needs a team
        for command in sorted(named, key=lambda c: c.endswith('done')):  # finishing the task comes last
            with self.subTest(command=command):
                line = command.removeprefix('ws ')
                for name, value in FILL.items(): line = line.replace(name, value.replace('\\', '/'))
                run = self.ws(line + ' --yes' * line.startswith('start'))  # nobody answers its question here
                self.assertEqual(run.returncode, 0, run.stderr)

    def test_a_note_with_a_colon_or_in_small_letters_is_saved(self):
        self.project(); step = 'checkpoint --status in_progress --next "Write the refund test" --note '
        for note, line in (('Do not redo: Floats lost a cent', 'Do not redo: Floats lost a cent'), ('do not redo=Rounding: twice was wrong', 'Rounding: twice was wrong'), ('Do not redo: a=b is slow', 'a=b is slow'),
                           ('Handoff=Decision: use cents', 'Decision: use cents'), ('HANDOFF : Decision: use kopecks', 'Decision: use kopecks')):
            with self.subTest(note):
                done = self.ws(step + f'"{note}"'); self.assertEqual(done.returncode, 0, done.stderr); self.assertIn(line, self.ws('brief').stdout)
        self.assertEqual(self.ws(f'check --note "Risks: none left" -- "{sys.executable}" -c pass'.replace('\\', '/')).returncode, 0)
        before = self.ws('task show main').stdout
        for note, said in (('Floats lost a cent', 'Write a note as --note "Section=Text"'), ('Lesson: floats', 'Write a note as --note "Section=Text"'), ('Lesson=floats', 'Unknown section Lesson;'), ('Lesson: Handoff=x', 'Unknown section Lesson: Handoff;')):
            with self.subTest(note):
                done = self.ws(step + f'"{note}"'); self.assertNotEqual(done.returncode, 0); self.assertIn(said, done.stderr)
        self.assertEqual(self.ws('task show main').stdout, before)

    def test_other_mistakes_read_as_before(self):
        self.project()
        self.assertIn("ws: unknown command 'breif'; did you mean: brief? Run ws --help", self.ws('breif').stderr)
        self.assertIn('ws: error: unrecognized arguments: --frob', self.ws('remember "Use cents" --frob').stderr)
        self.assertNotIn('quotes', self.ws('remember "Use cents" --frob').stderr)
        self.assertIn('`ws start --help`', self.ws('start --force').stderr)
        self.assertIn('Its options: `ws remember --help`.', self.ws('remember --colour Cents').stderr)
        self.assertIn('unknown choice', self.ws('run pytest').stderr)
        self.assertIn('ws task show: error: the following arguments are required: id', self.ws('task show').stderr)


if __name__ == '__main__':
    unittest.main()
