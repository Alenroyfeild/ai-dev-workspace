"""The first project was moved or renamed, and something else lies at its old place when `ws start` runs in it again.
Its own notes must come back; a copy that is still there keeps its records, and the other project keeps its own."""
import json
import os
import re
import shutil
import unittest

from test_new_project_at_old_place import OWN, NewProjectAtOldPlaceTests, git


class FirstProjectMovedAwayTests(NewProjectAtOldPlaceTests):
    def own_notes(self): return self.notes() / 'app'

    def back(self, folder, *args):
        """`ws start` in the moved folder says what it does, and afterwards the hook, the brief and `ws resume` show its decision."""
        self.ws(folder, 'start', '--yes', '--no-import', *args); self.assertEqual(self.sees(folder), [True] * 3)

    def test_the_renamed_project_gets_its_notes_back(self):
        for number, what in enumerate(('nothing', 'plain folder', 'repository without a commit', 'another project', 'another project with notes')):
            with self.subTest(what):
                if os.name == 'nt' and what == 'another project with notes': self.skipTest('the printed commands are run in a POSIX shell')
                shutil.rmtree(self.notes(), ignore_errors=True)
                place = self.base / f'code {number}' / 'app'; self.saved(self.project(place)); moved = place.with_name('app-old'); place.rename(moved)
                if what == 'plain folder': place.mkdir()
                elif what != 'nothing': self.project(place, 'second', commit=what != 'repository without a commit')
                if what == 'another project with notes':
                    self.follow(place, self.stops(place)[0]); self.ws(place, 'remember', 'Second project decision')
                self.back(moved)
                if what == 'another project with notes':
                    self.assertEqual(self.sees(place), [False] * 3); self.assertIn('Second project decision', self.ws(place, 'brief')); self.assertNotIn('Second project', self.ws(moved, 'resume'))

    def test_two_projects_in_one_notes_folder_named_by_hand_keep_their_own(self):
        self.saved(self.project(self.place)); moved = self.place.with_name('app-old'); self.place.rename(moved); self.project(self.place, 'second')
        git(self.place, 'switch', '-q', '-c', 'second'); self.ws(self.place, 'start', '--yes', '--no-import', '--workspace', str(self.own_notes()))
        self.ws(self.place, 'remember', 'Second project decision'); self.back(moved)
        self.assertNotIn('Second project', self.ws(moved, 'brief')); self.assertIn('Second project decision', self.ws(self.place, 'brief')); self.assertNotIn(OWN, self.ws(self.place, 'brief'))
        self.assertEqual(sorted(json.loads((self.own_notes() / 'workspace.json').read_text(encoding='utf-8'))['repos']), sorted(map(str, (self.place, moved))))

    def test_a_released_task_that_was_only_checked_stays_with_its_project(self):
        self.saved(self.project(self.place)); moved = self.place.with_name('app-old'); self.place.rename(moved); self.project(self.place, 'second'); git(self.place, 'switch', '-q', '-c', 'second')
        self.ws(self.place, 'start', '--yes', '--no-import', '--workspace', str(self.own_notes())); self.ws(self.place, 'check', '--', 'git', 'status')
        self.ws(self.place, 'release', 'second'); record = self.own_notes() / 'vault/Tasks/second.md'; before = record.read_bytes()
        self.back(moved); self.assertEqual(record.read_bytes(), before)

    def test_a_copy_does_not_take_the_notes_of_the_original(self):
        self.saved(self.project(self.place)); copy = self.place.with_name('copy'); shutil.copytree(self.place, copy, symlinks=True)
        self.ws(copy, 'start', '--yes', '--no-import'); self.assertEqual(self.sees(self.place), [True] * 3)
        self.assertIn(f'repo: {self.place}\n', (self.own_notes() / 'vault/Tasks/main.md').read_text(encoding='utf-8'))

    def test_a_copy_does_not_take_a_record_that_names_no_commit(self):
        """As older versions left them: then only the folder that is still there tells that this is a copy."""
        self.saved(self.project(self.place)); record = self.own_notes() / 'vault/Tasks/main.md'
        text = re.sub(r'(?m)^checkpoint_commit:.*$', 'checkpoint_commit:', record.read_text(encoding='utf-8')); record.write_text(text, encoding='utf-8')
        for claim in (self.own_notes() / '.ws').rglob('*.json'):
            held = json.loads(claim.read_text(encoding='utf-8'))
            if isinstance(held, dict) and held.pop('git_head', None): held.pop('common', None); claim.write_text(json.dumps(held), encoding='utf-8')
        copy = self.place.with_name('copy'); shutil.copytree(self.place, copy, symlinks=True); self.ws(copy, 'start', '--yes', '--no-import')
        self.assertIn(f'repo: {self.place}\n', record.read_text(encoding='utf-8')); self.assertEqual(self.sees(self.place), [True] * 3)

    def test_the_place_that_was_left_is_not_listed_any_more(self):
        self.saved(self.project(self.place)); moved = self.place.with_name('app-old'); self.place.rename(moved); self.project(self.place, 'second'); self.back(moved)
        self.assertEqual(json.loads((self.own_notes() / 'workspace.json').read_text(encoding='utf-8'))['repos'], [str(moved)])

    def worktree(self, first, path, branch): git(first, 'worktree', 'add', '-q', '-b', branch, str(path)); return path

    def test_a_moved_worktree_gets_its_notes_back_whatever_is_at_its_old_place(self):
        for number, what in enumerate(('worktree of another project', 'another worktree of the same project', 'another project')):
            with self.subTest(what):
                shutil.rmtree(self.notes(), ignore_errors=True)
                base = self.base / f'trees {number}'; first = self.project(base / 'first'); place = self.saved(self.worktree(first, base / 'place', 'pay')); moved = base / 'moved'
                git(first, 'worktree', 'move', str(place), str(moved))
                if what == 'another project': self.project(place, 'second')
                else: self.worktree(first if 'same' in what else self.project(base / 'second', 'second'), place, 'next')
                self.back(moved); self.assertNotIn(OWN, self.ws(place, 'brief', code=None))

    def test_when_the_worktree_at_the_old_place_uses_these_notes_nothing_is_taken_from_it(self):
        first = self.project(self.base / 'first'); place = self.saved(self.worktree(first, self.base / 'place', 'pay')); moved = self.base / 'moved'
        git(first, 'worktree', 'move', str(place), str(moved)); self.worktree(first, place, 'next'); self.ws(place, 'start', '--yes', '--no-import', '--workspace', json.loads((moved / '.ws-start.json').read_text(encoding='utf-8'))['workspace'])
        self.ws(place, 'remember', 'Decision of the next one'); before = self.files(moved, place, self.notes())
        said = self.ws(moved, 'start', '--yes', '--no-import', code=2); self.assertIn('nothing was changed', said); self.assertIn(str(place), said)
        self.assertEqual(self.files(moved, place, self.notes()), before)
        self.assertIn('Decision of the next one', self.ws(place, 'brief'))

    def test_a_copied_worktree_is_not_connected(self):
        first = self.project(self.base / 'first'); place = self.saved(self.worktree(first, self.base / 'place', 'pay')); copy = self.base / 'copy'
        shutil.copytree(place, copy, symlinks=True); self.assertIn('nothing was changed', self.ws(copy, 'start', '--yes', '--no-import', code=2)); self.assertEqual(self.sees(place), [True] * 3)

    def test_a_copied_worktree_is_not_connected_when_the_original_has_no_setup_any_more(self):
        first = self.project(self.base / 'first'); place = self.saved(self.worktree(first, self.base / 'place', 'pay')); copy = self.base / 'copy'
        shutil.copytree(place, copy, symlinks=True); (place / '.ws-start.json').unlink(); before = self.files(self.notes())
        self.assertIn('nothing was changed', self.ws(copy, 'start', '--yes', '--no-import', code=2)); self.assertEqual(self.files(self.notes()), before)


for name in [n for n in dir(NewProjectAtOldPlaceTests) if n.startswith('test_')]: setattr(FirstProjectMovedAwayTests, name, None)  # only its helpers
del NewProjectAtOldPlaceTests

if __name__ == '__main__':
    unittest.main()
