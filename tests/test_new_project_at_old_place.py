"""`ws start` where the private folder already knows this path: another project that lies there now must not get the notes of the
one before it, and a person's own notes connect as always. Every command runs as a user runs it, with the folder that ws picks itself."""
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from testutil import isolate_home, rmtree_owned
from ws import core, repo

OWN = 'Money is integer cents in the first project'
STOP = 'Existing notes found in '


def git(folder, *args):
    return subprocess.run(['git', '-c', 'protocol.file.allow=always', '-C', str(folder), *args], check=True, capture_output=True, text=True).stdout.strip()


class NewProjectAtOldPlaceTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix='old-place-')).resolve(); self.addCleanup(rmtree_owned, self.base, self.base); isolate_home(self, self.base)
        self.home = Path.home().resolve(); self.place = self.base / 'code' / 'app'

    def ws(self, folder, *args, given=None, code=0):
        run = subprocess.run([sys.executable, str(core.KIT / 'bin/ws'), *args], cwd=folder, input=given or '', capture_output=True, encoding='utf-8')  # one process each: ws remembers what lies at a path
        if code is not None: self.assertEqual(run.returncode, code, f'{args}: {run.stdout}{run.stderr}')
        return run.stdout + run.stderr

    def project(self, path, name='first', commit=True):
        path.mkdir(parents=True); git(path, 'init', '-q', '-b', 'main'); git(path, 'config', 'user.name', 'T'); git(path, 'config', 'user.email', 't@example.invalid')
        (path / 'README.md').write_text(name + '\n', encoding='utf-8')
        if commit: git(path, 'add', '-A'); git(path, 'commit', '-q', '-m', name)
        return path

    def saved(self, folder):
        self.ws(folder, 'start', '--yes', '--no-import'); self.ws(folder, 'remember', OWN)
        self.ws(folder, 'checkpoint', '--status', 'in_progress', '--next', 'Write the refund test')
        return folder

    def sees(self, folder):
        """Whether the start hook, as `ws start` wrote it, the brief and `ws resume` show the first project's decision."""
        payload = json.dumps({'hook_event_name': 'SessionStart', 'source': 'startup', 'cwd': str(folder)})
        written = json.loads((folder / '.claude/settings.local.json').read_text(encoding='utf-8'))['hooks']['SessionStart'][0]['hooks'][0]
        hook = subprocess.run(written['command'], shell=True, cwd=folder, input=payload, capture_output=True, encoding='utf-8')
        return [OWN in text for text in (hook.stdout, self.ws(folder, 'brief'), self.ws(folder, 'resume'))]

    def files(self, *roots):
        return {str(p): p.read_bytes() for root in roots for p in sorted(root.rglob('*')) if p.is_file() and '.git' + os.sep + 'index' not in str(p)}

    def notes(self): return self.home / '.ai-dev-workspace'

    def stops(self, folder, *more, tasks='1 task'):
        """Every way to run it stops, writes nothing and names both ways on: (command for a new project, command for the same one)."""
        before = self.files(folder, self.notes())
        for args, given in ((('--yes',), None), (('--dry-run',), None), (('--dry-run', '--diff'), None), ((), 'y\n')):
            said = self.ws(folder, 'start', '--no-import', *args, *more, given=given, code=2)
            self.assertIn(STOP, said); self.assertIn(tasks, said); self.assertNotIn(OWN, said)
            self.assertEqual(self.files(folder, self.notes()), before, args)
        lines = [line.strip() for line in said.splitlines() if line.startswith('  ')]
        self.assertEqual(len(lines), 2, said)
        return lines

    def follow(self, folder, line):
        """Run a printed command word for word, in a shell; only the question is answered with yes."""
        tools = self.base / 'tools'; tools.mkdir(exist_ok=True)
        if not (tools / 'ws').exists():
            (tools / 'ws').write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} {shlex.quote(str(core.KIT / "bin/ws"))} "$@"\n'); (tools / 'ws').chmod(0o755)
        run = subprocess.run(['/bin/sh', '-c', line], cwd=folder, input='y\n', capture_output=True, text=True, env={**os.environ, 'PATH': f'{tools}{os.pathsep}{os.environ["PATH"]}'})
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    # --- another project ---
    @unittest.skipIf(os.name == 'nt', 'the printed commands are run in a POSIX shell')
    def test_another_project_at_the_place_stops_and_both_ways_on_work(self):
        def deleted(): rmtree_owned(self.place, self.base)
        def renamed(): self.place.rename(self.base / 'code' / 'app-old')
        for name, leave in (('deleted', deleted), ('renamed', renamed)):
            for way in (0, 1):
                with self.subTest(name, way=way):
                    self.doCleanups(); self.setUp()
                    self.saved(self.project(self.place)); record = self.files(self.notes() / 'app' / 'vault' / 'Tasks')
                    leave(); self.project(self.place, 'second')
                    lines = self.stops(self.place)
                    self.follow(self.place, lines[way])
                    self.assertEqual(self.sees(self.place), [bool(way)] * 3)
                    self.assertTrue((self.place / '.ws-start.json').is_file())
                    if not way: self.assertEqual(self.files(self.notes() / 'app' / 'vault' / 'Tasks'), record)  # the first project's notes stay as they were

    @unittest.skipIf(os.name == 'nt', 'the printed commands are run in a POSIX shell')
    def test_a_worktree_at_the_place_of_another_projects_worktree_joins_its_own_project(self):
        first, second = self.project(self.base / 'code' / 'first'), self.project(self.base / 'code' / 'second', 'second'); side = self.base / 'code' / 'side'
        git(first, 'worktree', 'add', '-q', str(side), '-b', 'pay'); self.saved(side); git(first, 'worktree', 'remove', '--force', str(side))
        self.ws(second, 'start', '--yes', '--no-import'); self.ws(second, 'remember', 'The second one counts in euros')
        git(second, 'worktree', 'add', '-q', str(side), '-b', 'pay')
        new, same = self.stops(side)
        self.follow(side, new)
        self.assertEqual(self.sees(side), [False] * 3)
        self.assertEqual(json.loads((side / '.ws-start.json').read_text(encoding='utf-8'))['workspace'], str(self.notes() / 'second'))

    def test_a_task_that_was_released_or_checked_only_still_names_its_commit(self):
        self.saved(self.project(self.place)); self.ws(self.place, 'release', 'main'); rmtree_owned(self.place, self.base); self.project(self.place, 'second'); self.stops(self.place)
        self.doCleanups(); self.setUp()
        self.project(self.place); self.ws(self.place, 'start', '--yes', '--no-import'); self.ws(self.place, 'check', '--', 'git', '--version'); self.ws(self.place, 'release', 'main')
        rmtree_owned(self.place, self.base); self.project(self.place, 'second'); self.stops(self.place)

    def test_lessons_without_any_task_are_notes_too(self):
        self.project(self.place); self.ws(self.place, 'start', '--yes', '--no-import'); self.ws(self.place, 'lesson', 'add', 'Round only at the end')
        rmtree_owned(self.place, self.base); self.project(self.place, 'second'); self.stops(self.place, tasks='1 other note')

    def test_the_commands_keep_the_options_of_this_run(self):
        self.saved(self.project(self.place)); rmtree_owned(self.place, self.base); self.project(self.place, 'second')
        for line in self.stops(self.place, '--assistants', 'claude'):
            self.assertRegex(line, "--assistants '?claude'? "); self.assertIn('--no-import', line); self.assertIn('--workspace', line)

    def test_a_folder_named_by_hand_is_the_answer(self):
        self.saved(self.project(self.place)); rmtree_owned(self.place, self.base); self.project(self.place, 'second')
        self.ws(self.place, 'start', '--yes', '--no-import', '--workspace', str(self.notes() / 'app')); self.assertEqual(self.sees(self.place), [True] * 3)

    # --- a person's own notes ---
    def connects(self, folder, said=False):
        for args in (('--dry-run',), ('--yes',)):
            text = self.ws(folder, 'start', '--no-import', *args)
            self.assertEqual('Notes from before' in text, said, text)
            self.assertNotIn(STOP, text)
        self.assertEqual(self.sees(folder), [True] * 3)

    def test_own_notes_connect_after_an_undo(self):
        self.saved(self.project(self.place)); self.ws(self.place, 'start', '--undo'); self.connects(self.place)
        self.ws(self.place, 'start', '--undo'); (self.place / 'b').write_text('x', encoding='utf-8'); git(self.place, 'add', '-A'); git(self.place, 'commit', '-q', '--amend', '-m', 'rewritten')
        self.connects(self.place)  # the commit from before is still in this repository

    def test_own_notes_connect_in_a_new_clone(self):
        origin = self.base / 'origin.git'; self.project(self.place); git(self.base, 'clone', '-q', '--bare', str(self.place), str(origin)); git(self.place, 'remote', 'add', 'origin', str(origin))
        self.saved(self.place); git(self.place, 'commit', '-q', '--allow-empty', '-m', 'not pushed'); self.ws(self.place, 'checkpoint', '--status', 'in_progress', '--next', 'Push it')
        rmtree_owned(self.place, self.base); git(self.base, 'clone', '-q', str(origin), str(self.place)); self.connects(self.place)

    def test_own_notes_connect_when_the_folder_moved_away_and_back(self):
        self.saved(self.project(self.place)); away = self.base / 'away'; self.place.rename(away); away.rename(self.place); self.assertEqual(self.sees(self.place), [True] * 3)
        self.ws(self.place, 'start', '--undo'); self.place.rename(away); away.rename(self.place); self.connects(self.place)

    def test_own_notes_of_another_branch_ask_nothing(self):
        self.saved(self.project(self.place)); self.ws(self.place, 'start', '--undo'); git(self.place, 'switch', '-q', '-c', 'pay')
        self.assertNotIn('Notes from before', self.ws(self.place, 'start', '--yes', '--no-import')); git(self.place, 'switch', '-q', 'main'); self.assertEqual(self.sees(self.place), [True] * 3)

    def test_without_a_commit_to_compare_it_goes_on_and_says_so(self):
        self.project(self.place, commit=False); self.saved(self.place); self.ws(self.place, 'start', '--undo'); self.connects(self.place, said=True)

    def test_notes_of_an_old_version_without_any_commit_go_on_and_are_said(self):
        self.saved(self.project(self.place)); self.ws(self.place, 'start', '--undo'); self.forget_commits(); self.connects(self.place, said=True)

    def test_a_second_worktree_joins_also_when_the_saved_commit_is_gone(self):  # rewritten, then cleaned up by Git
        self.saved(self.project(self.place)); tree = self.base / 'tree'; saved = git(self.place, 'rev-parse', 'HEAD'); git(self.place, 'commit', '-q', '--amend', '-m', 'other words')
        git(self.place, 'reflog', 'expire', '--expire=now', '--all'); git(self.place, 'gc', '-q', '--prune=now'); git(self.place, 'worktree', 'add', '-q', '-b', 'side', str(tree))
        self.assertIs(repo._earlier_notes(self.notes() / 'app', self.place)[1], False, saved)
        self.assertNotIn('Notes from before', self.ws(tree, 'start', '--yes', '--no-import'))

    def test_what_only_a_worktree_of_the_first_project_saved_counts_too(self):
        self.project(self.place); self.ws(self.place, 'start', '--yes', '--no-import'); tree = self.base / 'tree'; git(self.place, 'worktree', 'add', '-q', '-b', 'side', str(tree))
        self.saved(tree); self.assertEqual(core.find_root(tree), self.notes() / 'app'); rmtree_owned(tree, self.base); rmtree_owned(self.place, self.base); self.project(self.place, 'second'); self.stops(self.place)

    def test_what_a_project_at_another_place_saved_in_the_same_folder_stops_nobody(self):
        self.project(self.place); self.ws(self.place, 'start', '--yes', '--no-import'); other = self.project(self.base / 'other', 'other')
        listed = self.notes() / 'app/workspace.json'; cfg = json.loads(listed.read_text(encoding='utf-8')); listed.write_text(json.dumps({**cfg, 'repos': [*cfg['repos'], str(other)]}), encoding='utf-8')
        self.ws(other, '--workspace-root', str(self.notes() / 'app'), 'remember', OWN)
        rmtree_owned(self.place, self.base); self.project(self.place, 'second'); self.assertNotIn('Notes from before', self.ws(self.place, 'start', '--yes', '--no-import'))
        self.assertNotIn(OWN, self.ws(self.place, 'brief'))

    def forget_commits(self):
        for path in (self.notes() / 'app').rglob('*'):
            if path.name == 'main.json': path.write_text(json.dumps({k: v for k, v in json.loads(path.read_text(encoding='utf-8')).items() if k in ('worker', 'token')}), encoding='utf-8')
            if path.name == 'main.md': path.write_text(''.join(l for l in path.read_text(encoding='utf-8').splitlines(True) if not l.startswith('checkpoint_commit:')), encoding='utf-8')

    def test_a_setup_that_saved_nothing_stops_nobody(self):
        self.project(self.place); self.ws(self.place, 'start', '--yes', '--no-import'); rmtree_owned(self.place, self.base); self.project(self.place, 'second')
        self.assertNotIn('Notes from before', self.ws(self.place, 'start', '--yes', '--no-import'))

    def test_when_git_gives_no_answer_it_goes_on_and_says_so(self):
        self.saved(self.project(self.place)); rmtree_owned(self.place, self.base); self.project(self.place, 'second')
        with mock.patch.object(repo.subprocess, 'run', side_effect=OSError('git')): self.assertIsNone(repo._earlier_notes(self.notes() / 'app', self.place)[1])


if __name__ == '__main__': unittest.main()
