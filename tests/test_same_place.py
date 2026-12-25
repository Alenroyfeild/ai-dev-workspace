"""A folder that another repository uses now does not bring the notes of the repository that used it before; and a person's
own notes are never hidden, whatever they moved, removed, copied or renamed."""
import json
import os
import shlex
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from ws import core
import test_start
import test_worktree_memory as memory
git = memory.git
OWN, OTHER = 'Own decision: totals are cents', 'Other decision: amounts are floats'


class SamePlaceTests(unittest.TestCase):
    setUp = test_start.StartTests.setUp
    ws_proc, ok = memory.SharedMemory.ws_proc, memory.SharedMemory.ok

    def folders(self):
        self.base = Path(self.tmp.name).resolve(); self.notes = self.base / 'notes'
        return self.base

    def repository(self, name):
        path = self.base / name; path.mkdir()
        for args in (('init', '-q', '-b', 'main'), ('config', 'user.name', 'T'), ('config', 'user.email', 't@example.invalid'), ('commit', '-q', '--allow-empty', '-m', name)): git(path, *args)
        return path

    def worktree(self, main, place, branch='pay', new=True):
        git(main, 'worktree', 'add', '-q', str(place), *(['-b', branch] if new else [branch]))
        return place

    def start(self, folder, *more):
        return self.ok(folder, 'start', '--yes', '--no-import', *more)

    def set_up(self, folder, words=OWN):
        self.start(folder, '--workspace', str(self.notes)); self.ok(folder, 'remember', words)
        return folder

    def shows(self, folder, words=OWN):
        for args in (('brief',), ('resume',)): self.assertIn(words, self.ok(folder, *args), f'{args} in {folder}')
        self.assertIn(words, self.at_session_start(folder))

    def at_session_start(self, folder):
        env = {k: v for k, v in os.environ.items() if k != 'WS_ROOT'}
        payload = json.dumps({'hook_event_name': 'SessionStart', 'cwd': str(folder), 'session_id': 's'})
        return subprocess.run([memory.sys.executable, str(core.KIT / 'bin/ws'), '--workspace-root', str(self.notes), 'brief', '--hook', '--client', 'claude'],
                              cwd=folder, env=env, input=payload, capture_output=True, encoding='utf-8').stdout

    def assert_not_shown(self, folder, words):
        for args in (('brief',), ('resume',)): self.assertNotIn(words, ''.join(self.ws_proc(folder, *args)[1:]), args)
        self.assertNotIn(words, self.at_session_start(folder))

    # 1
    def test_another_repository_at_the_same_place_does_not_get_the_notes(self):
        base = self.folders(); front, back = self.repository('front'), self.repository('back')
        place = self.set_up(self.worktree(front, base / 'place')); task = self.saved()
        git(front, 'worktree', 'move', str(place), str(base / 'front new')); self.worktree(back, place)
        self.start(place, '--workspace', str(self.notes))
        self.assert_not_shown(place, OWN)
        self.ok(place, 'remember', OTHER); self.shows(place, OTHER)
        self.assertEqual({n: b for n, b in self.saved().items() if n in task}, task)

    def saved(self):
        return {p.name: p.read_bytes() for p in (self.notes / 'vault/Tasks').glob('*.md')}

    # 2
    def test_own_notes_after_the_main_folder_was_moved(self):
        base = self.folders(); main = self.set_up(self.repository('main')); git(main, 'switch', '-q', '-c', 'work'); self.ok(main, 'remember', 'Work decision')
        side = self.worktree(main, base / 'side'); self.start(side); self.ok(side, 'remember', 'Side decision')
        moved = base / 'moved'; main.rename(moved); git(moved, 'worktree', 'repair', str(side))
        self.start(moved); self.shows(moved, 'Work decision')
        self.shows(side, 'Side decision')
        self.ok(side, 'checkpoint', '--status', 'in_progress', '--next', 'Go on'); self.shows(side, 'Side decision')

    # 3
    def test_own_notes_after_a_worktree_was_moved_or_made_again_at_its_place(self):
        base = self.folders(); main = self.repository('main'); place = self.set_up(self.worktree(main, base / 'place'))
        git(main, 'worktree', 'move', str(place), str(base / 'new')); self.start(base / 'new'); self.shows(base / 'new')
        git(main, 'worktree', 'move', str(base / 'new'), str(place)); self.start(place); self.shows(place)
        git(main, 'worktree', 'remove', '--force', str(place)); self.worktree(main, place, new=False)
        self.start(place, '--workspace', str(self.notes)); self.shows(place)

    # 4
    def test_own_notes_when_the_main_folder_was_away_for_a_while(self):  # a drive that was not connected, or connected under another name
        base = self.folders(); drive = base / 'drive'; drive.mkdir(); self.base = drive; main = self.repository('main'); self.base = base
        place = self.set_up(self.worktree(main, base / 'place'))
        drive.rename(base / 'drive 1'); before = self.saved(); self.ws_proc(place, 'brief'); self.assertEqual(self.saved(), before)
        git(base / 'drive 1/main', 'worktree', 'repair', str(place)); self.shows(place)
        self.ok(place, 'checkpoint', '--status', 'in_progress', '--next', 'Go on'); self.shows(place)
        (base / 'drive 1').rename(drive); git(main, 'worktree', 'repair', str(place)); self.shows(place)

    # 5
    def test_own_notes_through_another_name_of_the_same_folder(self):
        base = self.folders(); real = base / 'real'; real.mkdir(); self.base = real; main = self.repository('main'); self.base = base
        place = self.set_up(self.worktree(main, real / 'place'))
        names = []
        try: (base / 'link').symlink_to(real, target_is_directory=True); names.append(base / 'link/place')
        except OSError: pass  # Windows without the right to make links
        if (base / 'REAL').exists(): names.append(base / 'REAL/PLACE')
        for name in names:
            with self.subTest(name=name.parent.name):
                self.shows(name); self.ok(name, 'checkpoint', '--status', 'in_progress', '--next', 'Go on')
                self.shows(name); self.shows(place)
        if names:  # the main folder is reached through the link afterwards
            real.rename(base / 'store'); real.symlink_to(base / 'store', target_is_directory=True)
            self.start(real / 'place'); self.shows(real / 'place')

    # 6
    def test_own_notes_without_a_claim_or_with_an_older_one(self):
        base = self.folders(); main = self.repository('main'); place = self.set_up(self.worktree(main, base / 'place'))
        claim, = (self.notes / '.ws/claims').glob('*.json'); data = json.loads(claim.read_text(encoding='utf-8')); self.assertTrue(data.pop('common'))
        for common in ({}, {'common': None}, {'common': 5}, {'common': ''}, {'common': str(base / 'never there')}):
            with self.subTest(claim=common):
                claim.write_text(json.dumps({**data, **common}), encoding='utf-8'); self.shows(place)
        self.ok(place, 'release', claim.stem); self.assertFalse(claim.exists()); self.shows(place)

    # 7
    def test_two_projects_at_their_own_places_keep_their_own_notes(self):
        base = self.folders(); front, back = self.repository('front'), self.repository('back')
        a, b = self.worktree(front, base / 'a'), self.worktree(back, base / 'b')
        self.ok(base, 'init', str(self.notes), '--repo', str(a), '--repo', str(b)); self.set_up(a); self.set_up(b, OTHER)
        self.shows(a); self.assert_not_shown(a, OTHER); self.shows(b, OTHER); self.assert_not_shown(b, OWN)

    # 8
    def test_own_notes_when_the_copy_of_the_main_folder_takes_its_place(self):
        base = self.folders(); main = self.set_up(self.repository('main'))
        shutil.copytree(main, base / 'copy', symlinks=True); main.rename(base / 'kept'); (base / 'copy').rename(main)
        self.shows(main); self.start(main); self.shows(main)

    def test_a_worktree_of_a_copy_at_the_place_of_the_original_stops_with_the_way_out(self):
        base = self.folders(); main = self.repository('main'); place = self.set_up(self.worktree(main, base / 'place'))
        shutil.copytree(main, base / 'copy', symlinks=True)
        git(main, 'worktree', 'remove', '--force', str(place)); git(base / 'copy', 'worktree', 'prune'); self.worktree(base / 'copy', place, new=False)
        before = self.saved(); code, out, err = self.ws_proc(place, 'start', '--yes', '--no-import', '--workspace', str(self.notes))
        self.assertEqual((code, self.saved()), (2, before), out + err)
        self.assertIn(str(main), err)
        self.assert_not_shown(place, OWN)

    def copy_at_the_place(self):
        base = self.folders(); main = self.repository('main'); place = self.set_up(self.worktree(main, base / 'place'))
        shutil.copytree(main, base / 'copy', symlinks=True)
        git(main, 'worktree', 'remove', '--force', str(place)); git(base / 'copy', 'worktree', 'prune'); self.worktree(base / 'copy', place, new=False)
        code, _, err = self.ws_proc(place, 'start', '--yes', '--no-import', '--workspace', str(self.notes)); self.assertEqual(code, 2, err)
        return place, [shlex.split(line)[1:] for line in err.splitlines() if line.startswith('  ws ')]

    def test_the_way_out_that_keeps_the_notes_works_as_printed(self):
        place, commands = self.copy_at_the_place()
        for command in commands[:2]: self.ok(place, *command, *(['--yes'] if command[0] == 'start' else []))
        self.shows(place)

    def test_the_way_out_with_notes_of_its_own_works_as_printed(self):
        place, commands = self.copy_at_the_place(); before = self.saved()
        self.ok(place, *commands[2], '--yes'); self.assertNotIn(OWN, self.ok(place, 'brief')); self.assertEqual(self.saved(), before)

    def test_the_way_out_works_when_a_clone_is_at_the_old_place_of_the_moved_main_folder(self):
        base = self.folders(); main = self.repository('main'); side = self.set_up(self.worktree(main, base / 'side'))
        self.ok(side, 'start', '--undo'); main.rename(base / 'moved'); git(base / 'moved', 'worktree', 'repair', str(side)); git(base, 'clone', '-q', str(base / 'moved'), str(main))
        code, _, err = self.ws_proc(side, 'start', '--yes', '--no-import', '--workspace', str(self.notes)); self.assertEqual(code, 2, err)
        for line in [line for line in err.splitlines() if line.startswith('  ws ')][:2]: self.ok(side, *shlex.split(line)[1:], *(['--yes'] if ' start ' in line else []))
        self.shows(side)

    def test_start_goes_on_when_another_project_is_at_the_old_place_of_the_moved_main_folder(self):
        base = self.folders(); main = self.repository('main'); side = self.set_up(self.worktree(main, base / 'side'))
        self.ok(side, 'start', '--undo'); main.rename(base / 'moved'); git(base / 'moved', 'worktree', 'repair', str(side)); self.repository('main')
        git(main, 'commit', '-q', '--amend', '--allow-empty', '-m', 'another project'); git(main, 'reflog', 'expire', '--expire=now', '--all'); git(main, 'gc', '-q', '--prune=now')
        self.start(side, '--workspace', str(self.notes)); self.shows(side)

    def test_one_brief_asks_git_once_about_each_repository(self):
        base, front, back, place = self.another_at_the_place(); git(front, 'worktree', 'move', str(place), str(base / 'front new')); self.worktree(back, place)
        core.memo_git(True); self.addCleanup(core.memo_git, False); self.assertEqual(core.saved_by_another(self.notes, 'pay', place)[1], False)
        with mock.patch.object(core.subprocess, 'run', side_effect=AssertionError('Git was asked again')): self.assertEqual(core.saved_by_another(self.notes, 'pay', place)[1], False)

    def another_at_the_place(self):
        base = self.folders(); front, back = self.repository('front'), self.repository('back'); place = self.worktree(front, base / 'place')
        self.set_up(place); return base, front, back, place

    def test_an_open_task_without_a_branch_stays_with_the_repository_that_saved_it(self):
        base, front, back, place = self.another_at_the_place()
        self.ok(place, 'task', 'new', 'cents', 'Own title about cents', '--repo', str(place)); self.ok(place, 'claim', 'cents')
        self.ok(place, 'checkpoint', 'cents', '--status', 'in_progress', '--next', 'Own next step'); task = self.saved()
        git(front, 'worktree', 'move', str(place), str(base / 'front new')); git(back, 'switch', '-q', '-c', 'side'); self.worktree(back, place, 'main', new=False)
        self.start(place, '--workspace', str(self.notes))
        for words in ('Own next step', 'Own title about cents'): self.assert_not_shown(place, words)
        self.assertEqual({n: b for n, b in self.saved().items() if n in task}, task)

    def test_a_renamed_branch_does_not_take_over_the_task_of_the_repository_that_was_here(self):
        base, front, back, place = self.another_at_the_place(); task = self.saved()
        git(front, 'worktree', 'move', str(place), str(base / 'front new')); self.worktree(back, place, 'other')
        self.start(place, '--workspace', str(self.notes))
        git(place, 'switch', '-q', '-c', 'pay'); git(place, 'branch', '-m', 'pay', 'wages'); self.assert_not_shown(place, OWN)
        self.assertEqual({n: b for n, b in self.saved().items() if n in task}, task)

    def test_own_notes_in_a_new_clone_that_lacks_the_saved_commit(self):  # it was never pushed, or the history was rewritten
        base = self.folders(); main = self.repository('main'); place = self.worktree(main, base / 'place'); git(place, 'commit', '-q', '--allow-empty', '-m', 'not pushed'); self.set_up(place)
        git(base, 'clone', '-q', '--single-branch', '--branch', 'main', main.as_uri(), str(base / 'new clone'))  # a URL: a path would copy every object
        git(main, 'worktree', 'remove', '--force', str(place)); self.worktree(base / 'new clone', place)
        self.start(place, '--workspace', str(self.notes)); self.shows(place)

    def test_own_notes_in_a_copy_that_kept_the_setup_record(self):
        base = self.folders(); main = self.repository('main'); place = self.set_up(self.worktree(main, base / 'place')); link = (place / '.ws-start.json').read_bytes()
        shutil.copytree(main, base / 'copy', symlinks=True)
        git(main, 'worktree', 'remove', '--force', str(place)); git(base / 'copy', 'worktree', 'prune'); self.worktree(base / 'copy', place, new=False)
        (place / '.ws-start.json').write_bytes(link); self.assertTrue(core.saved_by_another(self.notes, 'pay', place)[1]); self.shows(place)

    def test_a_task_the_session_start_made_is_not_taken_over_on_the_same_branch(self):
        base = self.folders(); front, back = self.repository('front'), self.repository('back'); place = self.worktree(front, base / 'place', 'first')
        self.start(place, '--workspace', str(self.notes)); git(place, 'switch', '-q', '-c', 'pay'); self.at_session_start(place); self.ok(place, 'remember', OWN); self.shows(place); task = self.saved()
        git(front, 'worktree', 'move', str(place), str(base / 'front new')); self.worktree(back, place, 'other')
        self.start(place, '--workspace', str(self.notes)); git(place, 'switch', '-q', '-c', 'pay'); self.assert_not_shown(place, OWN)
        self.ok(place, 'remember', OTHER); self.shows(place, OTHER); self.assert_not_shown(place, OWN)
        self.assertEqual({n: b for n, b in self.saved().items() if n in task}, task)

    def test_the_task_stays_as_it_is_when_the_next_repository_moves_on(self):
        base, front, back, place = self.another_at_the_place(); task = self.saved()
        git(front, 'worktree', 'move', str(place), str(base / 'front new')); self.worktree(back, place)
        self.start(place, '--workspace', str(self.notes)); self.ok(place, 'remember', OTHER)
        git(back, 'worktree', 'move', str(place), str(base / 'back new')); self.start(base / 'back new')
        self.shows(base / 'back new', OTHER); self.assert_not_shown(base / 'back new', OWN)
        self.assertEqual({n: b for n, b in self.saved().items() if n in task}, task)

    def test_a_third_repository_at_the_same_place_and_branch_gets_its_own_task(self):
        base, front, back, place = self.another_at_the_place(); third = self.repository('third')
        git(front, 'worktree', 'move', str(place), str(base / 'front new')); self.worktree(back, place)
        self.start(place, '--workspace', str(self.notes)); self.ok(place, 'remember', OTHER); tasks = self.saved()
        git(back, 'worktree', 'move', str(place), str(base / 'back new')); self.worktree(third, place)
        self.start(place, '--workspace', str(self.notes)); self.ok(place, 'remember', 'Third decision'); self.shows(place, 'Third decision')
        for words in (OWN, OTHER): self.assert_not_shown(place, words)
        self.assertEqual({n: b for n, b in self.saved().items() if n in tasks}, tasks)

    def test_without_a_branch_the_task_is_not_named_as_one_of_this_repository(self):
        base = self.folders(); front, back = self.repository('front'), self.repository('back'); place = self.set_up(self.worktree(front, base / 'place', 'cents-work'))
        git(front, 'worktree', 'move', str(place), str(base / 'front new')); self.worktree(back, place, 'other')
        self.start(place, '--workspace', str(self.notes)); git(place, 'checkout', '-q', '--detach')
        out = ''.join(self.ws_proc(place, 'brief')[1:]); self.assertIn('other', out); self.assertNotIn('cents-work', out)

    def test_every_missing_proof_leaves_the_task_shown(self):
        base, front, back, place = self.another_at_the_place(); git(front, 'worktree', 'move', str(place), str(base / 'front new')); self.worktree(back, place)
        claim, = (self.notes / '.ws/claims').glob('*.json'); text = claim.read_text(encoding='utf-8'); data = json.loads(text)
        proof = lambda: core.saved_by_another(self.notes, claim.stem, place)
        theirs, both = proof(); self.assertTrue(os.path.samefile(theirs, front / '.git')); self.assertIs(both, False)
        for change in ({'token': 'of another claim'}, {'token': None}, {'repo': str(base / 'elsewhere')}, {'git_head': None}, {'git_head': 'main'}, {'git_head': '0' * 40},
                       {'common': str(base / 'never there')}, {'common': str(back / '.git')}, {'common': 5}):
            with self.subTest(change): claim.write_text(json.dumps({**data, **change}), encoding='utf-8'); self.assertIsNone(proof())
        for broken in ('', '[]', '{'):
            with self.subTest(broken): claim.write_text(broken, encoding='utf-8'); self.assertIsNone(proof())
        claim.write_text(text, encoding='utf-8'); self.assertTrue(proof()); front.rename(base / 'away'); self.assertIsNone(proof())

    def test_the_notes_folder_kept_in_git_still_names_the_task(self):
        base, front, back, place = self.another_at_the_place(); git(self.notes, 'init', '-q', '-b', 'pay')
        for args in (('config', 'user.name', 'T'), ('config', 'user.email', 't@example.invalid'), ('commit', '-q', '--allow-empty', '-m', 'notes')): git(self.notes, *args)
        git(front, 'worktree', 'move', str(place), str(base / 'front new')); self.assertIsNone(core.saved_by_another(self.notes, 'pay', self.notes))
        self.worktree(back, place)
        self.assertIn(OWN, self.ok(self.notes, 'brief'))

    def test_a_shallow_clone_at_the_place_is_no_proof_of_another_project(self):
        base = self.folders(); main = self.repository('main'); place = self.set_up(self.worktree(main, base / 'place'))
        git(main, 'commit', '-q', '--allow-empty', '-m', 'later')
        git(base, 'clone', '-q', '--depth', '1', '--branch', 'main', main.as_uri(), str(base / 'shallow')); self.assertTrue((base / 'shallow/.git/shallow').is_file())
        git(main, 'worktree', 'remove', '--force', str(place)); self.worktree(base / 'shallow', place)
        self.start(place, '--workspace', str(self.notes)); self.shows(place)

    # 9
    def test_own_notes_when_something_else_is_at_the_old_place_of_the_main_folder(self):
        """The claim still names the old place, where another repository is now: another project, or a fresh clone of this one."""
        for name, fill in (('another project', lambda main, moved: self.repository(main.name)), ('fresh clone', lambda main, moved: git(moved, 'clone', '-q', str(moved), str(main)))):
            with self.subTest(name):
                base = self.folders(); self.base = base / name.replace(' ', '-'); self.base.mkdir(); self.notes = self.base / 'notes'
                main = self.set_up(self.repository('main')); git(main, 'switch', '-q', '-c', 'work'); self.ok(main, 'remember', 'Work decision')
                side = self.worktree(main, self.base / 'side'); self.start(side); self.ok(side, 'remember', 'Side decision')
                moved = self.base / 'moved'; main.rename(moved); git(moved, 'worktree', 'repair', str(side)); self.start(moved)
                fill(main, moved)
                self.shows(moved, 'Work decision'); self.shows(side, 'Side decision')
                self.ok(side, 'checkpoint', '--status', 'in_progress', '--next', 'Go on'); self.shows(side, 'Side decision')


if __name__ == '__main__':
    unittest.main()
