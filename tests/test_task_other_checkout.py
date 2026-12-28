"""An own task for a branch is taken by the start of a session and by a second `ws start` too, as by the brief: also when the workspace
still lists a worktree that was removed, and when the task was typed in another checkout. A task that nobody claimed stays with its project
after its worktree is removed. What may be another project's is never taken."""
import json
import unittest

from ws import core
import test_same_place

git, OTHER = test_same_place.git, test_same_place.OTHER
SAID, LATER, STEP = 'messages are kept for 30 days', 'refunds need a reason', 'Map the columns'
DONE = ('--status', 'done', '--note', 'Evidence=read it again')


class OtherCheckoutTests(unittest.TestCase):
    same = test_same_place.SamePlaceTests
    setUp, ws_proc, ok, folders, repository, worktree, start, set_up, at_session_start = same.setUp, same.ws_proc, same.ok, same.folders, same.repository, same.worktree, same.start, same.set_up, same.at_session_start
    assert_not_shown = same.assert_not_shown

    def project(self, branch='pay', other='fix'):
        """The project on `branch` and a worktree of it on `other`, both set up in one workspace."""
        self.folders(); place = self.repository('shop')
        if branch != 'main': git(place, 'switch', '-q', '-c', branch)
        self.start(place, '--workspace', str(self.notes)); tree = self.worktree(place, self.base / 'tree', other); self.start(tree, '--workspace', str(self.notes))
        return place, tree

    def two_projects(self, branch='main'):
        self.folders(); app, api = self.repository('app'), self.repository('api')
        if branch != 'main': git(app, 'switch', '-q', '-c', branch); git(api, 'switch', '-q', '-c', branch)
        self.ok(self.base, 'init', str(self.notes), '--repo', str(app), '--repo', str(api)); self.set_up(app); self.set_up(api, OTHER)
        return app, api

    def remove(self, place, tree):
        git(place, 'worktree', 'remove', '--force', str(tree)); self.assertIn(str(tree), core.config(self.notes)['repos'])  # nobody takes it off the list

    def own(self, folder, task, words=SAID):
        self.ok(folder, 'task', 'new', task, 'Own task', '--branch', 'pay'); self.ok(folder, 'claim', task); self.ok(folder, 'remember', '--task', task, words)

    def unclaimed(self, tree):
        """In a worktree: setup's task is finished; the next one is saved by its ID, and nobody claims it."""
        self.ok(tree, 'checkpoint', self.matches(tree)[0], *DONE); self.ok(tree, 'task', 'new', 'IMP-1', 'Import', '--branch', 'pay')
        self.save_by_id(tree)

    def save_by_id(self, folder):
        self.ok(folder, 'checkpoint', 'IMP-1', '--status', 'in_progress', '--next', STEP); self.assertFalse(self.claimed())

    def claimed(self):
        return core.task_read(self.notes, 'IMP-1', ['Handoff'])['meta'].get('claimed_by')

    def shown_unclaimed(self, folder):
        """Shown and named as in the checkout where it was made; and nobody has claimed it after that, no session start and no setup."""
        before = self.tasks(); self.assertIn(STEP, self.ok(folder, 'brief')); self.assertIn(STEP, self.at_session_start(folder))
        self.assertIn('Next: task IMP-1 (pay); run `ws claim IMP-1` before you save.', self.start(folder)); self.assertFalse(self.claimed()); self.assertEqual(self.tasks(), before)

    def tasks(self):
        return sorted(path.stem for path in (self.notes / 'vault/Tasks').glob('*.md'))

    def stored(self, task):
        return core.task_read(self.notes, task, ['Handoff'])['meta']['repo']

    def matches(self, folder):
        return [task['id'] for task in core.branch_matches(self.notes, folder, 'pay', core.task_list(self.notes))]

    def all_take(self, folder, task, words=SAID):
        before = self.tasks()
        self.assertIn(words, self.at_session_start(folder)); said = self.start(folder); self.assertIn(f'Next: task {task} (pay);', said); self.assertNotIn('are done', said)
        brief = self.ok(folder, 'brief'); self.assertIn(f'Task {task}:', brief); self.assertIn(words, brief)
        self.ok(folder, 'remember', 'one more decision'); self.assertIn('one more decision', core.task_read(self.notes, task, ['Handoff'])['sections']['Handoff'])
        self.assertEqual(self.tasks(), before)  # and no empty one was made

    def test_the_next_task_of_a_branch_is_not_denied_beside_a_removed_worktree(self):
        place, tree = self.project(); self.own(place, 'P-1'); self.remove(place, tree)
        for task in ('P-1', 'pay'): self.ok(place, 'checkpoint', task, *DONE)
        self.own(place, 'P-2', LATER); self.assertEqual(self.stored('P-2'), str(place)); self.all_take(place, 'P-2', LATER)

    def test_a_task_typed_before_its_branch_is_made_is_found_there(self):
        place, tree = self.project('main'); self.remove(place, tree); self.own(place, 'PAY-2'); self.assertEqual(self.stored('PAY-2'), str(place))
        git(place, 'switch', '-q', '-c', 'pay'); self.all_take(place, 'PAY-2')

    def test_on_the_branch_itself_no_claim_of_the_removed_worktree_is_needed(self):
        place, tree = self.project(); self.remove(place, tree); self.ok(place, 'release', 'fix'); self.own(place, 'PAY-2')
        self.assertEqual(self.stored('PAY-2'), str(place)); self.all_take(place, 'PAY-2')

    def test_a_gone_folder_that_nothing_proves_to_be_a_worktree_may_be_another_project(self):
        place, tree = self.project('main'); self.remove(place, tree); self.ok(place, 'release', 'fix'); self.own(place, 'PAY-2')
        self.assertEqual(self.stored('PAY-2'), str(place))  # what `ws release` leaves noted proves it
        core._local_claim_path(self.notes, 'fix').unlink(); self.own(place, 'PAY-3')  # as on another computer
        self.assertEqual(self.stored('PAY-3'), '')

    def test_a_task_for_a_project_whose_folder_is_away_does_not_come_into_this_one(self):
        app, api = self.two_projects(); away = self.base / 'away'; api.rename(away); self.own(app, 'PAY-1')  # a drive that is not connected
        git(app, 'switch', '-q', '-c', 'pay'); self.assertEqual((self.stored('PAY-1'), self.matches(app)), ('', []))
        self.own(app, 'APP-1', LATER); self.assertEqual((self.stored('APP-1'), self.matches(app)), (str(app), ['APP-1']))  # typed on that very branch: this one is meant
        away.rename(api); git(api, 'switch', '-q', '-c', 'pay'); brief = self.ok(api, 'brief'); self.assertIn(SAID, brief); self.assertNotIn(LATER, brief)  # the first is not hidden there

    def test_two_projects_with_a_branch_of_the_same_name_share_no_task(self):
        app, api = self.two_projects('pay'); own = {folder: self.matches(folder) for folder in (app, api)}; self.assertEqual([len(found) for found in own.values()], [1, 1]); self.assertNotEqual(own[app], own[api])
        tree = self.worktree(app, self.base / 'tree', 'fix'); self.start(tree, '--workspace', str(self.notes)); self.remove(app, tree)
        self.own(app, 'PAY-1'); self.assertEqual(self.stored('PAY-1'), str(app))  # typed on that very branch: this one is meant
        self.assertEqual((self.matches(app), self.matches(api)), (sorted([*own[app], 'PAY-1']), own[api])); self.assert_not_shown(api, SAID)

    def test_a_task_typed_in_one_of_two_clones_of_a_project_goes_on_in_the_other(self):
        self.folders(); one, two = self.repository('one'), self.base / 'two'; git(self.base, 'clone', '-q', str(one), str(two)); git(one, 'commit', '-q', '--allow-empty', '-m', 'never pushed')
        self.ok(self.base, 'init', str(self.notes), '--repo', str(one), '--repo', str(two))
        for folder in (one, two): git(folder, 'switch', '-q', '-c', 'pay'); self.start(folder, '--workspace', str(self.notes)); self.ok(folder, 'checkpoint', self.matches(folder)[0], *DONE)
        self.own(one, 'PAY-1')
        for folder in (one, two): self.assertIn(SAID, self.ok(folder, 'brief')); self.assertIn(SAID, self.at_session_start(folder))

    def test_a_task_typed_in_the_main_checkout_is_taken_in_the_worktree_of_its_branch(self):
        place, tree = self.project('main', 'pay'); self.own(place, 'PAY-1'); self.assertEqual(self.matches(tree), ['pay', 'PAY-1']); self.all_take(tree, 'PAY-1')

    def test_it_is_taken_beside_a_finished_task_of_that_worktree_too(self):
        place, tree = self.project('main', 'pay'); self.ok(tree, 'checkpoint', 'pay', *DONE); self.own(place, 'PAY-1'); self.all_take(tree, 'PAY-1')

    def test_there_a_task_that_nobody_claimed_is_named_and_not_claimed_by_itself(self):
        place, tree = self.project('main', 'pay'); self.ok(tree, 'checkpoint', 'pay', *DONE); self.ok(place, 'task', 'new', 'IMP-1', 'Import', '--branch', 'pay'); self.save_by_id(place); self.shown_unclaimed(tree)

    def test_a_task_that_holds_work_in_this_checkout_stays_the_one(self):
        place, tree = self.project('main', 'pay'); self.ok(tree, 'remember', LATER); self.own(place, 'PAY-1'); self.assertEqual(self.matches(tree), ['pay'])

    def test_an_unclaimed_task_of_a_removed_worktree_is_not_denied(self):
        place, tree = self.project('main', 'pay'); self.unclaimed(tree); self.remove(place, tree); git(place, 'switch', '-q', 'pay'); self.shown_unclaimed(place)
        self.ok(place, 'claim', 'IMP-1'); self.all_take(place, 'IMP-1', STEP)

    def test_an_unclaimed_task_of_a_moved_worktree_is_not_denied_there(self):
        place, tree = self.project('main', 'pay'); self.unclaimed(tree); moved = self.base / 'moved'; git(place, 'worktree', 'move', str(tree), str(moved)); self.start(moved); self.shown_unclaimed(moved)
        git(place, 'worktree', 'remove', '--force', str(moved)); git(place, 'switch', '-q', 'pay'); self.shown_unclaimed(place)

    def test_an_unclaimed_task_of_a_removed_worktree_goes_with_a_renamed_project(self):
        place, tree = self.project('main', 'pay'); self.unclaimed(tree); self.remove(place, tree); renamed = place.rename(self.base / 'renamed'); git(renamed, 'switch', '-q', 'pay')
        self.start(renamed); self.shown_unclaimed(renamed)

    def test_a_clone_at_the_place_goes_on_with_a_task_that_nobody_claimed(self):
        place, tree = self.project('main', 'pay'); self.unclaimed(tree); self.remove(place, tree); clone = self.base / 'clone'; git(self.base, 'clone', '-q', str(place), str(clone))
        self.worktree(clone, tree, new=False); self.assertIn('Next: task IMP-1 (pay);', self.start(tree, '--workspace', str(self.notes)))  # and it does not stop
        self.assertIn(STEP, self.ok(tree, 'brief')); self.assertIn(STEP, self.at_session_start(tree))

    def in_its_own_project_only(self, first):
        """Two real projects, each with a branch pay; the worktree belongs to one of them. Its place is used by a worktree of the other one later."""
        both = self.two_projects(); place, other = both if first else reversed(both); tree = self.worktree(place, self.base / 'tree'); self.start(tree, '--workspace', str(self.notes))
        self.unclaimed(tree); self.remove(place, tree); git(place, 'switch', '-q', 'pay'); git(other, 'switch', '-q', '-c', 'pay')
        self.assert_not_shown(other, STEP); self.start(other); self.assert_not_shown(other, STEP); self.shown_unclaimed(place)
        git(other, 'switch', '-q', 'main'); self.worktree(other, tree, new=False); self.start(tree, '--workspace', str(self.notes))
        self.assert_not_shown(tree, STEP); self.shown_unclaimed(place); self.ok(place, 'claim', 'IMP-1'); self.all_take(place, 'IMP-1', STEP)
        git(tree, 'switch', '-q', '-c', 'fix'); git(other, 'switch', '-q', 'pay'); self.assert_not_shown(other, STEP)  # the main folder of the other one is on pay again

    def released(self, more):
        """Two projects. In a worktree without a setup of its own a task is typed, claimed, saved and released; `more` says what happens to the worktree."""
        app, api = self.two_projects(); tree = self.worktree(app, self.base / 'tree', 'pay'); notes = ('--workspace-root', str(self.notes))
        for words in (('task', 'new', 'PAY-1', 'Pay', '--branch', 'pay'), ('claim', 'PAY-1'), ('checkpoint', 'PAY-1', '--status', 'in_progress', '--next', STEP), ('release', 'PAY-1')): self.ok(tree, *notes, *words)
        self.assertNotIn('token', json.loads(core._local_claim_path(self.notes, 'PAY-1').read_text(encoding='utf-8')))  # a place, no claim
        place = more(app, tree); self.assertIn(STEP, self.ok(place, *notes, 'brief')); self.assertNotIn(STEP, self.ws_proc(api, *notes, 'brief')[1])
        self.ok(place, *notes, 'claim', 'PAY-1'); self.assertIn(STEP, self.ok(place, *notes, 'brief')); before = self.tasks()
        self.ok(place, *notes, 'remember', 'Kept decision'); self.assertEqual(self.tasks(), before); self.assertIn('Kept decision', core.task_read(self.notes, 'PAY-1')['text'])

    def test_a_released_task_of_a_removed_worktree_is_found_in_its_project_beside_another_one(self):
        def remove(app, tree): git(app, 'worktree', 'remove', '--force', str(tree)); git(app, 'switch', '-q', 'pay'); return app
        self.released(remove)

    def test_a_released_task_of_a_moved_worktree_is_found_there_beside_another_project(self):
        def move(app, tree): git(app, 'worktree', 'move', str(tree), str(self.base / 'moved')); return self.base / 'moved'
        self.released(move)

    def test_a_task_whose_repository_cannot_be_noted_is_not_made(self):
        place, tree = self.project('main', 'pay'); claims = self.notes / '.ws/claims'; claims.rename(self.base / 'claims'); claims.write_text('no folder', encoding='utf-8')
        self.assertNotEqual(self.ws_proc(tree, 'task', 'new', 'IMP-1', 'Import', '--branch', 'pay')[0], 0); self.assertNotIn('IMP-1', self.tasks())
        claims.rename(self.base / 'no folder'); (self.base / 'claims').rename(claims); self.ok(tree, 'task', 'new', 'IMP-1', 'Import', '--branch', 'pay')  # and the same command works after that

    def test_an_unclaimed_task_of_a_removed_worktree_of_the_first_project_is_shown_there_only(self): self.in_its_own_project_only(True)

    def test_an_unclaimed_task_of_a_removed_worktree_of_the_second_project_is_shown_there_only(self): self.in_its_own_project_only(False)


if __name__ == '__main__':
    unittest.main()
