"""A branch name that is used again: the output says that the notes are from the earlier branch. They all stay, and a branch keeps its own without a word."""
import contextlib
import datetime
import io
import os
import unittest
from unittest import mock

from ws import branch_start, core, handover, resume
import test_branch_task_on_save as base
from test_branch_task_on_save import git

B = base.BranchTaskOnSaveTests
OLD, STEP = 'Round half up', 'Ask the bank about cents'
AGAIN = 'holds notes from an earlier branch with this name'
MAYBE = 'saved before this branch was made; may be from an earlier one'


class BranchNameAgainTests(unittest.TestCase):
    """Git and ws share one clock here, and it moves one minute with every step, so no test waits."""
    begin, run_ws, started, handoff = B.setUp, B.run_ws, B.started, B.handoff

    def setUp(self):
        self.begin()
        self.clock = datetime.datetime.fromisoformat(core.now())
        env = mock.patch.dict(os.environ); env.start(); self.addCleanup(env.stop)
        time = mock.patch.object(core, 'now', lambda: self.clock.isoformat(timespec='seconds')); time.start(); self.addCleanup(time.stop)
        self.started()
        self.main = core.current_branch(self.repo)

    def git(self, *args):
        self.clock += datetime.timedelta(minutes=1)
        os.environ['GIT_COMMITTER_DATE'] = os.environ['GIT_AUTHOR_DATE'] = f'{int(self.clock.timestamp())} +0000'
        return git(self.repo, '-c', 'user.name=t', '-c', 'user.email=t@t', *args)

    def ws(self, *args):
        self.clock += datetime.timedelta(minutes=1)
        code, out, err = self.run_ws(*args)
        self.assertEqual(code, 0, err)
        return out + err

    def notes(self, name='fix'):
        """A branch with a decision, a next step and one commit; its task."""
        self.git('switch', '-qc', name)
        self.ws('remember', OLD); self.ws('checkpoint', '--status', 'in_progress', '--next', STEP)
        self.git('commit', '-q', '--allow-empty', '-m', name)
        return self.current()

    def current(self):
        with contextlib.redirect_stderr(io.StringIO()): return core.session_task(self.root, str(self.repo))

    def remove(self, *merge, name='fix'):
        self.git('switch', '-q', self.main)
        if merge: self.git('merge', '-q', *merge, name)
        self.git('branch', '-D', name)

    def assertSays(self, line, old, *, decision=OLD):
        """The brief, the page and the user's line say `line` ('' for nothing), and show the notes with it."""
        text, summary = core.brief_and_summary(self.root)
        for said in (text, resume.build(self.root)):
            self.assertIn(decision, said); self.assertIn(STEP, said); self.assertRegex(said, rf'Task {old}(?::|\n)' if said is text else f'Task: {old} ')
        for said in (text, summary, resume.build(self.root)):
            for each in (AGAIN, MAYBE): self.assertEqual(said.count(each), int(each == line), said)
        self.assertIn('next: Ask', summary)
        self.assertEqual(self.current(), old)

    def ways(self, old, line, ways, words=()):
        for name, commands in ways.items():
            with self.subTest(name):
                for command in commands: self.git(*(dict(words).get(part, part) for part in command))
                self.assertSays(line, old)

    # --- a new branch with an old name ---

    def test_merged_deleted_and_made_again(self):
        old = self.notes()
        for merge in (('--ff-only',), ('--no-ff', '-m', 'merge'), ()):
            with self.subTest(merge):
                if merge[:1] == ('--no-ff',): self.git('commit', '-q', '--allow-empty', '-m', 'more')
                self.remove(*merge); self.git('switch', '-qc', 'fix'); self.assertSays(AGAIN, old)

    def test_every_way_to_make_it(self):
        self.git('branch', 'other'); self.git('tag', 'v1'); old = self.notes()
        away = [('switch', '-q', self.main), ('branch', '-D', 'fix')]
        self.ways(old, AGAIN, {
            'name': [*away, ('switch', '-qc', 'fix', 'other')], 'tag': [*away, ('switch', '-qc', 'fix', 'v1')], 'before': [*away, ('switch', '-qc', 'fix', 'HEAD~0')],
            'branch': [*away, ('branch', 'fix'), ('switch', '-q', 'fix')], 'checkout': [*away, ('checkout', '-qb', 'fix')],
            'rename': [*away, ('branch', 'draft'), ('branch', '-m', 'draft', 'fix'), ('switch', '-q', 'fix')]})

    def test_in_a_worktree(self):
        side, last = self.repo.parent / 'side', self.repo.parent / 'last'; self.addCleanup(os.chdir, self.repo)
        self.git('worktree', 'add', '-q', '-b', 'fix', str(side)); os.chdir(side)
        core.session_task(self.root, str(side)); self.ws('remember', OLD)
        self.assertNotIn(AGAIN, core.brief(self.root))
        os.chdir(self.repo); self.git('worktree', 'remove', '--force', str(side)); self.git('worktree', 'add', '-q', str(side), 'fix'); os.chdir(side)
        self.assertIn(OLD, core.brief(self.root)); self.assertNotIn(AGAIN, core.brief(self.root))  # the same branch in a new folder
        os.chdir(self.repo); self.git('worktree', 'remove', '--force', str(side)); self.git('branch', '-D', 'fix')
        self.git('worktree', 'add', '-q', '-b', 'fix', str(last)); os.chdir(last)
        self.assertIn(OLD, core.brief(self.root)); self.assertIn(AGAIN, core.brief(self.root))

    def test_the_line_stays_while_the_old_notes_stand_there(self):
        old = self.notes(); self.remove(); self.git('switch', '-qc', 'fix')
        self.ws('remember', 'Second decision'); self.assertSays(AGAIN, old, decision='Second decision'); self.assertIn(OLD, core.brief(self.root))
        self.ws('checkpoint', '--status', 'in_progress', '--next', STEP); self.assertSays(AGAIN, old)
        self.assertEqual(core.task_read(self.root, old, ['Handoff'])['meta']['earlier_branch'], 'kept')

    def test_a_first_checkpoint_keeps_the_line_too(self):
        old = self.notes(); self.remove(); self.git('switch', '-qc', 'fix')
        self.ws('checkpoint', '--status', 'in_progress', '--next', STEP); self.assertSays(AGAIN, old)

    # --- the same branch: nothing is said, and nothing written ---

    def test_a_branch_that_was_left_reset_rebased_or_renamed(self):
        old = self.notes()
        self.ways(old, '', {
            'left': [('switch', '-q', '@main'), ('switch', '-q', 'fix')], 'detached': [('switch', '-q', '--detach'), ('switch', '-q', 'fix')],
            'rebased': [('switch', '-q', '@main'), ('commit', '-q', '--allow-empty', '-m', 'main'), ('switch', '-q', 'fix'), ('rebase', '-q', '--keep-empty', '@main')],
            'reset': [('reset', '-q', '--hard', '@main')], 'forced': [('switch', '-q', '@main'), ('branch', '-f', 'fix', '@main'), ('switch', '-q', 'fix')],
            'made over': [('switch', '-q', '-C', 'fix', '@main')], 'renamed and back': [('branch', '-m', 'fix', 'x'), ('branch', '-m', 'x', 'fix')]}, {'@main': self.main})
        self.ws('remember', 'Second decision')
        self.assertNotIn('earlier_branch', core.task_read(self.root, old)['text'])

    def test_a_renamed_branch(self):
        old = self.notes(); self.git('branch', '-m', 'fix', 'other')
        self.assertEqual(self.current(), old); self.assertSays('', old)

    def test_a_branch_from_the_server(self):
        server = self.repo.parent / 'server.git'; self.git('init', '-q', '--bare', str(server)); self.git('remote', 'add', 'origin', str(server))
        old = self.notes(); self.git('push', '-q', 'origin', 'fix'); away = [('switch', '-q', self.main), ('branch', '-D', 'fix')]
        self.ways(old, '', {'by its name': [*away, ('switch', '-q', 'fix')], 'tracked': [*away, ('switch', '-qc', 'fix', '--track', 'origin/fix')],
                            'fetched': [*away, ('fetch', '-q', 'origin', 'fix:fix'), ('switch', '-q', 'fix')]})

    def test_an_untouched_task_says_nothing(self):
        self.git('switch', '-qc', 'fix'); old = self.current(); self.remove(); self.git('switch', '-qc', 'fix')
        self.assertEqual(self.current(), old); self.assertNotIn(AGAIN, core.brief(self.root))

    def test_a_save_on_the_new_branch_by_an_older_version(self):
        old = self.notes(); self.remove(); self.git('switch', '-qc', 'fix')
        with mock.patch.object(branch_start, 'at_save', return_value={}): self.ws('remember', 'Second decision')
        self.assertSays('', old, decision='Second decision')

    # --- Git does not prove it ---

    def test_a_branch_that_may_be_the_old_one_brought_back(self):
        old = self.notes(); tip = self.git('rev-parse', 'HEAD').strip(); self.git('branch', 'spare'); away = [('switch', '-q', self.main), ('branch', '-D', 'fix')]
        self.ways(old, MAYBE, {
            'commit': [*away, ('switch', '-qc', 'fix', tip)], 'short commit': [*away, ('branch', 'fix', tip[:8]), ('switch', '-q', 'fix')], 'log': [*away, ('switch', '-qc', 'fix', 'HEAD@{1}')],
            'detached': [*away, ('switch', '-q', '--detach', tip), ('switch', '-qc', 'fix')], 'copy': [*away, ('branch', '-c', 'spare', 'fix'), ('switch', '-q', 'fix')],
            'a tool': [*away, ('update-ref', 'refs/heads/fix', tip), ('switch', '-q', 'fix')],
            'detached, opened later': [*away, ('switch', '-q', '--detach', tip), ('branch', 'fix'), ('switch', '-q', 'fix')]})
        self.ws('checkpoint', '--status', 'in_progress', '--next', STEP); self.assertSays('', old)  # somebody went on with it here

    def test_a_task_written_before_its_branch_was_made(self):
        core.task_new(self.root, 'plan', 'The plan', branch='fix', repo=str(self.repo)); core.claim(self.root, 'plan', 'local')
        self.ws('remember', OLD, '--task', 'plan'); self.ws('checkpoint', 'plan', '--status', 'in_progress', '--next', STEP)
        self.git('switch', '-qc', 'fix'); self.assertSays(MAYBE, 'plan')

    def test_the_task_of_setup_needs_git_s_log_or_a_session_start_as_proof(self):
        self.git('switch', '-qc', 'fix'); core.task_new(self.root, 'fix', 'fix', branch='fix', repo=str(self.repo)); core.claim(self.root, 'fix', 'local')
        self.ws('remember', OLD); self.ws('checkpoint', '--status', 'in_progress', '--next', STEP); began = self.clock.timestamp()
        self.remove(); self.git('switch', '-qc', 'fix')
        for _ in range(2): self.assertSays(AGAIN, 'fix')  # Git noted that `fix` was checked out at the last save; a session start changes nothing
        self.ws('remember', 'Second decision'); self.assertSays(AGAIN, 'fix'); self.assertIn(OLD, self.handoff('fix'))
        for _ in range(2): self.git('reflog', 'delete', 'HEAD@{1}')
        text = core.task_path(self.root, 'fix').read_text(encoding='utf-8'); saved = datetime.datetime.fromtimestamp(began, datetime.timezone.utc).isoformat()
        core.task_path(self.root, 'fix').write_text(core.set_meta(text, {'earlier_branch': '', 'remembered_at': saved, 'updated': saved}), encoding='utf-8')
        folder = self.root / '.ws' / 'handover'
        for file in folder.glob('*.json'): file.unlink()
        self.assertSays(MAYBE, 'fix')
        for file in folder.glob('*.json'): file.unlink()
        with mock.patch('time.time', return_value=began): handover.record(self.root, 'claude', 'fix', {'parts': []})
        self.assertSays(AGAIN, 'fix')

    def test_in_the_same_second_nothing_is_certain(self):
        old = self.notes(); self.git('switch', '-q', self.main); self.git('branch', '-D', 'fix')
        os.environ['GIT_COMMITTER_DATE'] = f"{int(core._last_save(core.task_read(self.root, old, ['Handoff'])['meta']).timestamp())} +0000"
        git(self.repo, 'switch', '-qc', 'fix'); self.assertSays(MAYBE, old)

    def test_without_a_log_nothing_changes(self):
        self.git('config', 'core.logAllRefUpdates', 'false')
        old = self.notes(); self.remove(); self.git('switch', '-qc', 'fix'); self.assertSays('', old)

    def test_the_rest_of_an_expired_log_says_nothing(self):
        old = self.notes(); self.git('commit', '-q', '--allow-empty', '-m', 'later')
        for _ in range(2): self.git('reflog', 'delete', 'refs/heads/fix@{1}')
        self.assertEqual(self.git('reflog', 'show', '--format=%gs', 'fix').strip(), 'commit: later')
        self.assertSays('', old)

    def test_a_task_that_another_computer_claimed(self):
        old = self.notes(); self.remove(); self.git('switch', '-qc', 'fix')
        (self.root / '.ws' / 'claims' / f'{old}.json').unlink()
        self.assertEqual(branch_start.older(self.root, old, core.task_read(self.root, old, ['Handoff'])['meta']), '')

    # --- a finished task ---

    def again(self): self.remove('--ff-only'); self.git('switch', '-qc', 'fix')

    def test_a_finished_task_does_not_stop_the_new_branch(self):
        old = self.notes(); self.ws('checkpoint', '--status', 'done'); self.again(); before = core.task_read(self.root, old)['text']
        line = f'Finished on an earlier branch with this name: ws task show {old}'
        for start in (False, True):
            if start: new = self.current(); self.assertNotEqual(new, old)
            for said in (core.brief(self.root), resume.build(self.root)):
                self.assertIn(line, said); self.assertNotIn(OLD, said); self.assertNotIn('is done', said)
        self.assertIn(f'read_task tool, {old}', resume.build(self.root, mcp=True))
        self.ws('remember', 'Second decision'); said = core.brief(self.root)
        self.assertIn('Second decision', said); self.assertNotIn(line, said); self.assertNotIn(AGAIN, said)
        self.assertEqual(core.task_read(self.root, old)['text'], before)
        self.ws('remember', 'Late word', '--task', old); self.assertEqual(self.current(), new)
        self.ws('checkpoint', '--status', 'done'); self.again()  # a third branch
        self.assertIn(f'ws task show {new}', core.brief(self.root)); self.assertNotIn(self.current(), (old, new))

    def test_a_first_save_without_a_session_start(self):
        old = self.notes(); self.ws('checkpoint', '--status', 'done'); self.again()
        said = self.ws('remember', 'Second decision')
        self.assertRegex(said, r'Created and claimed task BR-[0-9a-f]{10} for branch fix\.'); self.assertNotIn('Second decision', self.handoff(old))

    def test_finishing_the_old_task_starts_a_new_one(self):
        old = self.notes(); self.again(); self.assertSays(AGAIN, old)
        self.ws('checkpoint', '--status', 'done'); self.assertNotIn('is done', core.brief(self.root))
        self.ws('remember', 'Second decision'); self.assertNotIn(OLD, core.brief(self.root)); self.assertIn(OLD, self.handoff(old))
        self.ws('checkpoint', '--status', 'done'); self.assertIn('for new work, create a branch.', core.brief(self.root))

    def test_work_on_the_new_branch_is_finished_as_always(self):
        old = self.notes(); self.again(); self.ws('remember', 'Second decision'); self.ws('checkpoint', '--status', 'done')
        self.assertIn(f'Task {old} for branch fix is done.', core.brief(self.root)); self.assertNotIn('If this branch is new', core.brief(self.root))
        self.assertNotEqual(self.run_ws('remember', 'Third')[0], 0)

    def test_a_finished_task_that_is_taken_up_again(self):
        old = self.notes(); self.ws('checkpoint', '--status', 'done'); self.again()
        self.ws('checkpoint', old, '--status', 'in_progress', '--next', STEP); self.assertSays(AGAIN, old)

    def test_a_finished_task_when_git_cannot_tell(self):
        old = self.notes(); tip = self.git('rev-parse', 'HEAD').strip(); self.ws('checkpoint', '--status', 'done'); self.remove(); self.git('switch', '-qc', 'fix', tip)
        way = f'If this branch is new: ws checkpoint {old} --status done, then save again.'
        code, _, err = self.run_ws('remember', 'Second decision')
        self.assertNotEqual(code, 0); self.assertIn(way, err); self.assertIn(way, core.brief(self.root)); self.assertIn(way, resume.build(self.root))
        self.assertIn(f'If this branch is new: checkpoint tool with {{"id": "{old}", "status": "done"}}', resume.build(self.root, mcp=True))
        self.ws('checkpoint', old, '--status', 'done'); self.ws('remember', 'Second decision'); self.assertIn('Second decision', core.brief(self.root)); self.assertNotIn('Second decision', self.handoff(old))

    def test_a_claim_a_check_and_a_criterion_do_not_end_the_line(self):
        for step in ((), ('check', '--', 'true'), ('task', 'criteria', None, 'add', 'It rounds')):
            with self.subTest(step):
                name = f'fix{len(step)}'; old = self.notes(name); self.ws('release', old); self.remove(name=name); self.git('switch', '-qc', name)
                self.assertEqual(self.current(), old); self.assertSays(AGAIN, old)  # the start of a session claims it
                if step: self.ws(*(part or old for part in step)); self.assertSays(AGAIN, old)

    def test_work_that_was_planned_before_its_branch_is_no_earlier_branch(self):
        self.ws('task', 'new', 'plan', 'The plan', '--branch', 'pay', '--repo', str(self.repo)); self.ws('claim', 'plan'); self.ws('remember', OLD, '--task', 'plan')
        self.git('switch', '-qc', 'pay'); self.git('commit', '-q', '--allow-empty', '-m', 'work'); self.ws('checkpoint', '--status', 'done')
        code, _, err = self.run_ws('remember', 'A late decision')
        self.assertNotEqual(code, 0); self.assertIn('To reopen it: ws checkpoint plan --status in_progress', err); self.assertIn('for new work, create a branch', err)
        for said in (core.brief(self.root), resume.build(self.root)): self.assertNotIn('earlier branch', said)

    def test_a_second_branch_that_is_renamed_takes_its_notes_along(self):
        first = self.notes(); self.ws('checkpoint', '--status', 'done'); self.remove()
        self.git('switch', '-qc', 'fix'); self.ws('remember', 'Second try'); self.ws('checkpoint', '--status', 'in_progress', '--next', 'Drill the holes'); second = self.current()
        self.assertNotEqual(first, second)
        self.git('branch', '-m', 'fix', 'fix-v2')
        self.assertEqual(self.current(), second); self.assertIn('Second try', core.brief(self.root)); self.assertIn('Drill the holes', core.brief(self.root))

    def test_a_new_version_that_takes_the_old_name_and_the_old_one_each_keep_their_notes(self):
        first = self.notes(); self.git('switch', '-qc', 'fix-new'); self.ws('remember', 'Second try'); second = self.current(); self.assertNotEqual(first, second)
        self.git('switch', '-q', 'fix'); self.ws('remember', 'The clamp helps')  # saved after the new version began
        self.git('branch', '-m', 'fix', 'fix-old'); self.git('branch', '-m', 'fix-new', 'fix')  # the log of the new version goes back to before the change of names
        self.git('switch', '-q', 'fix-old'); self.assertEqual(self.current(), first); said = core.brief(self.root); self.assertIn(OLD, said); self.assertNotIn('Its earlier notes are in', said)
        self.git('switch', '-q', 'fix'); self.assertEqual(self.current(), second); self.assertIn('Second try', core.brief(self.root))

    def test_a_name_that_was_given_away_and_comes_back_brings_its_own_notes(self):
        for name, away in (('swapped', '-m'), ('copied', '-c')):  # a second try under the old name, or the work goes on beside a backup; then the first one takes its name back
            with self.subTest(name):
                old, bad = f'{name}-old', f'{name}-bad'
                first = self.notes(name); self.git('branch', away, name, old); self.git('switch', '-q', old)
                if away == '-m': self.assertEqual(self.current(), first); self.git('switch', '-q', self.main); self.git('switch', '-qc', name)
                else: self.git('switch', '-q', name)
                self.ws('remember', 'Second try'); second = self.current(); self.assertEqual(first != second, away == '-m')
                self.git('branch', '-m', name, bad); self.git('branch', '-m', old, name)
                self.git('switch', '-q', bad); self.assertEqual(self.current(), second); said = core.brief(self.root); self.assertIn('Second try', said); self.assertNotIn('Its earlier notes are in', said)
                if away == '-m': self.git('switch', '-q', name); self.assertEqual(self.current(), first); self.assertIn(OLD, core.brief(self.root))

    def test_a_name_that_only_gets_other_capitals_keeps_its_notes(self):
        old = self.notes('Fix'); self.git('branch', '-M', 'Fix', 'fix')  # on a Mac or Windows Git finds the log of `fix` under `Fix` too
        self.assertNotIn('Its earlier notes are in', core.brief(self.root)); self.assertEqual(self.current(), old); self.assertSays('', old)

    def test_after_a_rename_the_line_does_not_say_that_this_name_was_used_before(self):
        old = self.notes(); self.remove(); self.git('switch', '-qc', 'fix'); self.ws('remember', 'Second try'); self.assertIn(AGAIN, core.brief(self.root))
        self.git('branch', '-m', 'fix', 'rounding'); self.assertEqual(self.current(), old); self.ws('remember', 'Third try')
        for said in (*core.brief_and_summary(self.root), resume.build(self.root)):
            self.assertNotIn(AGAIN, said); self.assertEqual(said.count('holds notes from an earlier branch with the old name of this one'), 1, said)

    def test_notes_saved_on_the_new_branch_do_not_follow_the_renamed_one(self):
        task = self.notes(); self.git('branch', '-m', 'fix', 'fix-old'); self.git('switch', '-q', self.main)
        self.git('switch', '-qc', 'fix'); self.ws('remember', 'Second try'); self.ws('checkpoint', '--status', 'in_progress', '--next', 'Drill the holes')
        self.git('switch', '-q', 'fix-old')
        for said in (core.brief(self.root), (self.current(), core.brief(self.root))[1], resume.build(self.root)):
            self.assertIn(f'This branch was renamed from fix. Its earlier notes are in the task of the new fix: ws resume {task}', said)
        self.ws('remember', 'The glue did not hold'); self.assertNotIn('Its earlier notes are in', core.brief(self.root))
        self.git('switch', '-q', 'fix'); self.assertEqual(self.current(), task)
        for text in ('Second try', 'Drill the holes'): self.assertIn(text, core.brief(self.root))

    def test_a_renamed_branch_is_sent_to_the_new_one_only_for_notes_that_are_there(self):
        for name, first in (('nothing-saved', ()), ('finished', ('done',))):
            with self.subTest(name):
                self.git('switch', '-q', self.main); self.git('switch', '-qc', name); self.current()
                if first: self.ws('remember', OLD); self.ws('checkpoint', '--status', 'done')
                self.git('branch', '-m', name, f'{name}-old'); self.git('switch', '-q', self.main); self.git('switch', '-qc', name); self.git('status'); self.current()  # a session start, a minute later
                if not first: self.ws('remember', 'Second try')
                self.git('switch', '-q', f'{name}-old')
                for said in (core.brief(self.root), (self.current(), core.brief(self.root))[1], resume.build(self.root)): self.assertNotIn('Its earlier notes are in', said)

    def test_a_branch_that_is_renamed_to_a_name_with_a_task_says_where_its_notes_are(self):
        self.notes('fix'); self.git('switch', '-q', self.main); own = 'Ship on Tuesday'
        self.git('switch', '-qc', 'fix-2'); self.ws('remember', own); task = self.current()
        for old, new in (('fix', 'fix'), (self.main, self.main)):  # one with notes of its own, and the empty one of setup
            with self.subTest(new):
                was = core.current_branch(self.repo); self.git('branch', '-qD', old); self.git('branch', '-m', new)
                line = f'This branch was renamed from {was}. What was saved there is in another task: ws resume {task}'
                for said in (self.ws('brief'), self.ws('resume')): self.assertIn(line, said); self.assertNotIn(own, said)
                self.assertIn(own, self.ws('resume', task)); self.git('branch', '-m', was); self.assertNotIn('renamed from', self.ws('brief')); self.assertIn(own, self.ws('brief'))
        self.assertNotIn('renamed from', self.ws('resume', task))

    def test_the_name_of_a_renamed_branch_can_be_used_again(self):
        old = self.notes(); self.git('branch', '-m', 'fix', 'other'); self.assertEqual(self.current(), old)
        self.git('switch', '-q', self.main); self.git('switch', '-qc', 'fix')
        self.assertNotIn(self.current(), (old, None)); self.assertNotIn(OLD, core.brief(self.root))
        self.git('switch', '-q', 'other'); self.assertSays('', old)


del B
