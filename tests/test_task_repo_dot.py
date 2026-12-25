"""`ws task new ... --repo .`, typed in the project as the guide for spec tools says: the project is meant, not the folder with the notes."""
import json
import os
import unittest

from ws import core, resume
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

    def test_a_second_start_takes_the_own_task_and_not_the_empty_one_of_setup(self):
        self.folders(); place = self.repository('chat'); test_same_place.git(place, 'switch', '-q', '-c', 'pay'); self.start(place, '--workspace', str(self.notes))
        self.assertEqual(self.tasks(), ['pay']); self.ok(place, 'task', 'new', 'PAY-1', 'Own task', '--branch', 'pay'); self.ok(place, 'claim', 'PAY-1')
        self.ok(place, 'checkpoint', 'PAY-1', '--status', 'in_progress', '--next', 'Write the page')
        self.start(place, '--workspace', str(self.notes)); self.assertIn('Task PAY-1:', self.ok(place, 'brief'))
        self.ok(place, 'checkpoint', 'pay', '--status', 'in_progress', '--next', 'Something else')  # now both hold work: a connected project is renewed all the same
        record = place / '.ws-start.json'; state = json.loads(record.read_text(encoding='utf-8')); now = state['kit_version']; state['kit_version'] = '0.4.2'; record.write_text(json.dumps(state), encoding='utf-8')
        before = {task: core.task_path(self.notes, task).read_bytes() for task in self.tasks()}
        said = self.start(place); self.assertEqual(json.loads(record.read_text(encoding='utf-8'))['kit_version'], now)
        self.assertIn('Next: several open tasks (pay); `ws task list` shows them.', said); self.assertNotIn('no saved task', said)
        self.assertEqual({task: core.task_path(self.notes, task).read_bytes() for task in self.tasks()}, before)

    def test_a_second_start_calls_no_finished_task_open(self):
        self.folders(); place = self.repository('chat'); test_same_place.git(place, 'switch', '-q', '-c', 'pay'); self.start(place, '--workspace', str(self.notes))
        self.ok(place, 'task', 'new', 'PAY-1', 'Own task', '--branch', 'pay'); self.ok(place, 'claim', 'PAY-1'); self.ok(place, 'checkpoint', 'PAY-1', '--status', 'done', '--note', 'Evidence=read it again')
        said = self.start(place); self.assertIn('Next: task pay (pay);', said); self.assertNotIn('several', said)  # setup's own one is still open, and a save goes there
        self.ok(place, 'checkpoint', '--status', 'in_progress', '--next', 'Go on'); self.assertEqual(core.task_read(self.notes, 'pay', ['Next action'])['sections']['Next action'].strip(), 'Go on')
        self.ok(place, 'checkpoint', 'pay', '--status', 'done', '--note', 'Evidence=read it again'); said = self.start(place)
        self.assertIn('Next: all tasks found for branch pay are done; `ws task list` shows every task.', said); self.assertNotIn('several', said); self.assertNotIn('no saved task', said)
        self.assertIn('`ws task new <id> "<title>" --branch pay`, then `ws claim <id>`', said); self.ok(place, 'task', 'new', 'PAY-2', 'The next one', '--branch', 'pay'); self.ok(place, 'claim', 'PAY-2'); self.ok(place, 'checkpoint', '--status', 'in_progress', '--next', 'Begin'); self.assertIn('Begin', self.ok(place, 'brief'))  # as that line says
        self.assertIn('Next: task PAY-2 (pay); work normally', self.start(place))

    def test_beside_a_finished_task_the_brief_promises_no_save_that_is_refused(self):
        self.folders(); place = self.repository('chat'); self.start(place, '--workspace', str(self.notes)); test_same_place.git(place, 'switch', '-q', '-c', 'pay')
        self.ok(place, 'task', 'new', 'PAY-1', 'First part', '--branch', 'pay'); self.ok(place, 'claim', 'PAY-1'); self.ok(place, 'checkpoint', 'PAY-1', '--status', 'done', '--note', 'Evidence=read it again')
        self.ok(place, 'task', 'new', 'PAY-2', 'Second part', '--branch', 'pay'); self.assertIn('Next: task PAY-2 (pay); run `ws claim PAY-2` before you save.', self.start(place)); said = self.ok(place, 'brief')
        self.assertIn('Branch pay has task PAY-2: run ws claim PAY-2.', said); self.assertNotIn('the next ws remember', said)  # with two tasks a save claims none by itself
        self.addCleanup(os.chdir, os.getcwd()); os.chdir(place); said = self.ok(place, 'resume'); self.assertIn('select one with ws claim <ID>', said); self.assertNotIn('the first save', said)
        said = resume.build(self.notes, notices=[], mcp=True); self.assertIn('Use find_task, then pass its ID', said); self.assertNotIn('the first save', said)
        self.ok(place, 'claim', 'PAY-2'); self.ok(place, 'remember', SAID); self.assertIn(SAID, self.ok(place, 'brief')); self.assertIn('Next: task PAY-2 (pay); work normally and save', self.start(place))

    def test_with_two_worktrees_set_up_a_task_for_a_branch_belongs_to_the_one_you_stand_in(self):
        place = self.project(); tree = self.worktree(place, self.base / 'tree', 'pay'); self.start(tree, '--workspace', str(self.notes))
        self.assertEqual(len(core.config(self.notes)['repos']), 2)
        for task, folder, branch in (('IMP-1', place, '003-chat'), ('PAY-1', tree, 'pay')):
            with self.subTest(task):
                self.ok(folder, 'task', 'new', task, 'Own task', '--branch', branch); self.ok(folder, 'remember', '--task', task, f'{SAID}, says {task}')  # as the help prints it, without --repo
                self.assertEqual(core.task_read(self.notes, task, ['Handoff'])['meta']['repo'], str(folder))
                before = self.tasks(); self.start(folder, '--workspace', str(self.notes))  # makes a task for a branch that has none
                self.ok(folder, 'claim', task)
                self.assertEqual(self.tasks(), before); self.assertIn(f'{SAID}, says {task}', self.ok(folder, 'brief'))
        self.ok(place, 'task', 'new', 'IDEA-1', 'No branch'); self.assertEqual(core.task_read(self.notes, 'IDEA-1', ['Handoff'])['meta']['repo'], '')
        self.ok(self.notes, 'task', 'new', 'ELSE-1', 'From the notes folder', '--branch', 'x'); self.assertEqual(core.task_read(self.notes, 'ELSE-1', ['Handoff'])['meta']['repo'], '')

    def test_a_workspace_that_is_the_project_itself_keeps_the_dot(self):
        self.folders(); place = self.repository('both'); self.ok(place, 'init', '.', '--name', 'both')
        self.ok(place, 'task', 'new', 'W-1', 'Here', '--repo', '.'); self.assertEqual(core.repo_path(place, '.'), place)

    def test_a_task_for_the_other_listed_repository_is_found_there(self):
        self.folders(); app, api = self.repository('app'), self.repository('api'); test_same_place.git(api, 'switch', '-q', '-c', 'login')
        self.ok(self.base, 'init', str(self.notes), '--name', 'team', '--repo', str(app), '--repo', str(api)); here = ('--workspace-root', str(self.notes))
        self.ok(app, *here, 'task', 'new', 'LOGIN-1', 'Login endpoint', '--branch', 'login'); self.ok(app, *here, 'claim', 'LOGIN-1')
        self.ok(app, *here, 'remember', SAID, '--task', 'LOGIN-1')
        self.assertEqual(core.task_read(self.notes, 'LOGIN-1', ['Handoff'])['meta']['repo'], '')  # nobody said for which of the two
        brief = self.ok(api, *here, 'brief'); self.assertIn('Task LOGIN-1:', brief); self.assertIn(SAID, brief)
        self.ok(api, *here, 'checkpoint', '--status', 'in_progress', '--next', 'Write the handler'); self.assertEqual(self.tasks(), ['LOGIN-1'])


if __name__ == '__main__':
    unittest.main()
