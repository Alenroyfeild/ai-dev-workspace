import contextlib
import io
import json
import subprocess
import unittest
from pathlib import Path

import test_start
from ws import cli, core


class NotesInGitTests(unittest.TestCase):
    """A home folder kept in Git would take the private notes with its next `git add -A`."""
    setUp = test_start.StartTests.setUp
    start = test_start.StartTests.start

    def git(self, *args, where=None):
        return subprocess.run(['git', '-C', str(where or self.home), *args], capture_output=True, encoding='utf-8', check=True).stdout

    def home_in_git(self):
        self.git('init', '-q')
        self.exclude = self.home / '.git/info/exclude'

    def doctor(self, *args):
        output = io.StringIO()
        root = self.home / '.ai-dev-workspace/repo'
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()): cli.main(['--workspace-root', str(root), 'doctor', *args])
        return output.getvalue()

    def taken(self):
        return [name for name in self.git('ls-files', '--others', '--exclude-standard').splitlines() if name.startswith('.ai-dev-workspace/')]

    def test_start_says_it_before_it_writes_and_the_named_line_helps(self):
        self.home_in_git()
        before = self.exclude.read_bytes() if self.exclude.exists() else None
        code, out, err = self.start('--dry-run', '--no-import')
        self.assertEqual(code, 0, err)
        self.assertFalse((self.home / '.ai-dev-workspace').exists())
        self.assertIn('inside another Git repository', err)
        self.assertIn('/home/.git/info/exclude', err)
        self.assertIn('\n  /.ai-dev-workspace/\n', err)
        code, out, err = self.start('--yes', '--no-import')
        self.assertEqual(code, 0, err)
        self.assertLess(err.index('inside another Git repository'), err.index('AGENTS.override.md') if 'AGENTS.override.md' in err else len(err))
        self.assertEqual(self.exclude.read_bytes() if self.exclude.exists() else None, before)  # ws changes nothing there
        self.assertTrue(self.taken())  # the danger is real
        self.exclude.parent.mkdir(exist_ok=True)
        with self.exclude.open('a', encoding='utf-8') as handle: handle.write('/.ai-dev-workspace/\n')
        self.assertEqual(self.taken(), [])
        self.assertIsNone(core.notes_in_git(self.home / '.ai-dev-workspace/repo'))

    def test_doctor_says_it_for_a_setup_that_exists(self):
        self.assertEqual(self.start('--yes', '--no-import')[0], 0)
        self.assertNotIn('Git repository', self.doctor('--text'))
        self.home_in_git()
        text = self.doctor('--text')
        self.assertTrue(text.startswith('Needs attention: '), text)
        self.assertIn('inside another Git repository', text.splitlines()[0]); self.assertIn('its next `git add -A` would take them along', text.splitlines()[0])
        self.assertIn('/.ai-dev-workspace/', text)
        self.assertEqual(json.loads(self.doctor('--json'))['notes_in_git']['line'], '/.ai-dev-workspace/')
        (self.home / '.gitignore').write_text('.ai-dev-workspace\n', encoding='utf-8')  # any ignore rule counts, not only the named line
        self.assertNotIn('Git repository', self.doctor('--text'))
        self.assertIsNone(json.loads(self.doctor('--json'))['notes_in_git'])

    def test_notes_that_are_tracked_already_are_a_note_and_not_an_alarm(self):
        """Someone may keep them there on purpose, so the first line stays as it is."""
        self.assertEqual(self.start('--yes', '--no-import')[0], 0)
        first = self.doctor('--text').splitlines()[0]
        self.home_in_git()
        self.git('add', '-A', '.ai-dev-workspace')
        text = self.doctor('--text')
        self.assertEqual(text.splitlines()[0], first)
        self.assertIn('already tracks', text)
        self.assertIn(core.command_line(['rm', '-r', '--cached', '--', '.ai-dev-workspace/repo']), text)

    @unittest.skipIf(core.os.name == 'nt', 'these folder names and this shell do not exist on Windows')
    def test_the_command_for_tracked_notes_is_safe_to_paste(self):
        self.home_in_git()
        for name in ('$(touch PWNED)', 'w*', 'a"b', "it's `touch PWNED`", ':(top)x'):
            with self.subTest(name=name):
                folder, other = self.home / name, self.home / 'w-other'
                for where in (folder, other): where.mkdir(exist_ok=True); (where / 'workspace.json').write_text('{}', encoding='utf-8')
                self.git('--literal-pathspecs', 'add', '-A', '--', name, 'w-other')
                text = core.notes_in_git_text(core.notes_in_git(folder))
                command = text.split(', run `', 1)[1].rsplit('` (the files stay', 1)[0]
                run = subprocess.run(['/bin/sh', '-c', command], cwd=self.home, capture_output=True, text=True)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual(self.git('ls-files').split(), ['w-other/workspace.json'])  # only the notes left Git
                self.assertTrue((folder / 'workspace.json').is_file())
                self.assertFalse((self.home / 'PWNED').exists())

    def test_a_gitignore_that_takes_the_notes_in_again_is_named(self):
        self.home_in_git()
        folder = self.home / '.ai-dev-workspace/repo'
        (self.home / '.gitignore').write_text('!.*\n!.*/\n', encoding='utf-8')
        found = core.notes_in_git(folder)
        self.assertEqual(Path(found['exclude']).name, '.gitignore')  # at once: a line in info/exclude would do nothing
        with (self.home / '.gitignore').open('a', encoding='utf-8') as f: f.write(found['line'] + '\n')
        self.assertIsNone(core.notes_in_git(folder))

    def test_a_gitignore_that_works_as_a_white_list_is_named_at_once(self):
        self.home_in_git(); (self.home / '.gitignore').write_text('*\n!*/\n!.gitignore\n!*.md\n', encoding='utf-8'); found = core.notes_in_git(self.home / 'notes')
        self.assertEqual(Path(found['exclude']).name, '.gitignore')  # a line in info/exclude would change nothing: .gitignore is stronger
        with (self.home / '.gitignore').open('a', encoding='utf-8') as f: f.write(found['line'] + '\n')
        self.assertIsNone(core.notes_in_git(self.home / 'notes'))

    def test_only_a_rule_that_covers_the_notes_counts(self):
        self.home_in_git()
        folder = self.home / '.ai-dev-workspace/repo'
        for rule, quiet in (('*.json', False), ('*.md', False), ('/.ai-dev-workspace/', True), ('*', True)):
            for there in (False, True):  # before the first setup the folder does not exist yet
                with self.subTest(rule=rule, there=there):
                    if there: folder.mkdir(parents=True, exist_ok=True)
                    elif folder.exists(): folder.rmdir(); folder.parent.rmdir()
                    (self.home / '.gitignore').write_text(rule + '\n', encoding='utf-8')
                    self.assertEqual(core.notes_in_git(folder) is None, quiet)

    def test_quiet_without_a_repository_around_it(self):
        code, out, err = self.start('--yes', '--no-import')
        self.assertEqual(code, 0, err)
        self.assertNotIn('another Git repository', err)

    def test_an_own_repository_for_the_notes_is_fine(self):
        self.home_in_git()
        self.assertEqual(self.start('--yes', '--no-import')[0], 0)
        self.git('init', '-q', where=self.home / '.ai-dev-workspace/repo')
        self.assertIsNone(core.notes_in_git(self.home / '.ai-dev-workspace/repo'))

    def test_the_line_for_a_chosen_folder_is_exact(self):
        self.home_in_git()
        for name, line in (('my notes/a [x]', '/my notes/a \\[x]/'), ('n#o!t*e', '/n#o!t\\*e/'), ('deep/.ai-dev-workspace/api', '/deep/.ai-dev-workspace/')):
            with self.subTest(name=name):
                if '*' in name and core.os.name == 'nt': continue  # no such file name there
                folder = self.home / name
                self.assertEqual(core.notes_in_git(folder)['line'], line)
                folder.mkdir(parents=True)
                (folder / 'workspace.json').write_text('{}', encoding='utf-8')
                self.assertEqual(core.notes_in_git(folder)['line'], line)
                (self.home / '.gitignore').write_text(line + '\n', encoding='utf-8')
                self.assertIsNone(core.notes_in_git(folder))
                (self.home / '.gitignore').unlink()

    def test_a_folder_reached_through_a_link_is_judged_where_it_lies(self):
        self.home_in_git()
        away = Path(self.tmp.name) / 'away'; away.mkdir()
        try: (self.home / '.ai-dev-workspace').symlink_to(away, target_is_directory=True)
        except OSError: self.skipTest('links are not allowed here')
        self.assertIsNone(core.notes_in_git(self.home / '.ai-dev-workspace/repo'))


if __name__ == '__main__':
    unittest.main()
