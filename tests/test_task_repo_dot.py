"""`ws task new ... --repo .`, typed in the project as the guide for spec tools says: the project is meant, not the folder with the notes."""
import unittest

from ws import core
import test_same_place

SAID = 'messages are kept for 30 days'


class RepoDotTests(unittest.TestCase):
    same = test_same_place.SamePlaceTests
    setUp, ws_proc, ok, folders, repository, worktree, start, set_up = same.setUp, same.ws_proc, same.ok, same.folders, same.repository, same.worktree, same.start, same.set_up

    def project(self, name='chat'):
        self.folders(); place = self.repository(name); self.set_up(place, 'the first decision, saved on main')
        test_same_place.git(place, 'switch', '-q', '-c', '003-chat'); return place

    def follow_the_page(self, place, repo='.'):
        self.ok(place, 'task', 'new', '003-chat', 'Chat system', '--branch', '003-chat', '--repo', repo); self.ok(place, 'claim', '003-chat')
        self.ok(place, 'checkpoint', '--status', 'in_progress', '--next', 'Write the message model'); self.ok(place, 'remember', SAID)

    def tasks(self):
        return sorted(path.stem for path in (self.notes / 'vault/Tasks').glob('*.md'))

    def as_stored_by_older_versions(self, repo='.'):
        path = core.task_path(self.notes, '003-chat'); path.write_text(core.set_meta(path.read_text(encoding='utf-8'), {'repo': repo}), encoding='utf-8')

    def test_the_commands_of_the_page_save_into_the_task_they_make(self):
        place = self.project(); self.follow_the_page(place)
        self.assertEqual(self.tasks(), ['003-chat', 'main'])
        self.assertEqual(core.task_read(self.notes, '003-chat', ['Next action'])['meta']['repo'], str(place))
        brief = self.ok(place, 'brief'); self.assertIn('Task 003-chat:', brief); self.assertIn('Write the message model', brief); self.assertIn(SAID, brief)

    def test_from_a_subfolder_the_project_is_meant_too(self):
        place = self.project(); (place / 'src').mkdir(); self.ok(place / 'src', 'task', 'new', 'S-1', 'Sub', '--repo', '..'); self.ok(place / 'src', 'task', 'new', 'S-2', 'Sub', '--repo', '.')
        for task in ('S-1', 'S-2'): self.assertEqual(core.task_read(self.notes, task, ['Handoff'])['meta']['repo'], str(place))

    def test_a_task_that_an_older_version_stored_with_a_dot_is_still_shown(self):
        place = self.project(); self.follow_the_page(place)
        for linked in (False, True):
            with self.subTest(linked=linked):
                if linked: tree = self.worktree(place, self.base / 'tree', 'pay'); self.start(tree, '--workspace', str(self.notes))
                self.as_stored_by_older_versions(); said = ' '.join(map(str, self.ws_proc(place, 'brief')))  # what is printed for a person and for the assistant
                self.assertIn('Task 003-chat:', said); self.assertIn(SAID, said); self.assertNotIn('belongs to', said)
                self.ok(place, 'remember', f'a later decision, linked {linked}'); self.assertEqual([name for name in self.tasks() if name.startswith('BR-')], [])

    def test_on_another_branch_it_is_not_shown(self):
        place = self.project(); self.follow_the_page(place); self.as_stored_by_older_versions(); test_same_place.git(place, 'switch', '-q', 'main')
        brief = self.ok(place, 'brief'); self.assertNotIn(SAID, brief); self.assertIn('the first decision, saved on main', brief)

    def test_a_name_that_the_notes_folder_knows_stays_relative_to_it(self):
        place = self.project(); inner = self.notes / 'code'; inner.mkdir(); test_same_place.git(inner, 'init', '-q')
        self.ok(place, 'task', 'new', 'R-1', 'Relative', '--repo', 'code'); self.assertEqual(core.task_read(self.notes, 'R-1', ['Handoff'])['meta']['repo'], 'code')
        self.ok(place, 'task', 'new', 'R-2', 'Unknown', '--repo', 'no such folder'); self.assertEqual(core.task_read(self.notes, 'R-2', ['Handoff'])['meta']['repo'], 'no such folder')

    def test_a_workspace_that_is_the_project_itself_keeps_the_dot(self):
        self.folders(); place = self.repository('both'); self.ok(place, 'init', '.', '--name', 'both')
        self.ok(place, 'task', 'new', 'W-1', 'Here', '--repo', '.'); self.assertEqual(core.repo_path(place, '.'), place)


if __name__ == '__main__':
    unittest.main()
