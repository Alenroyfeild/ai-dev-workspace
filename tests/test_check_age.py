import os
import subprocess
import time
import unittest
from unittest import mock

from test_ws import Base
from ws import core, needs_you

OLDER = 'The last recorded check is older than the code: python -m unittest'
UNSURE = 'Cannot tell whether the last recorded check still counts: python -m unittest'


class CheckAgeTests(Base):
    """`ws needs-you` and `ws recap` say when the code changed after the last check, also for a branch that is not open."""

    def git(self, *args):
        cmd = ['git', '-C', str(self.repo), '-c', 'user.name=Synthetic', '-c', 'user.email=synthetic@example.invalid', '-c', 'core.hooksPath=/dev/null', *args]
        return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()

    def setUp(self):
        super().setUp()
        patient = mock.patch.object(core, 'git_timeout', lambda: 60)  # these tests are about the files, not about a slow machine
        patient.start(); self.addCleanup(patient.stop)
        self.repo = self.root / 'fixture'; self.repo.mkdir()
        self.git('init', '-q', '-b', 'main')
        self.git('config', 'core.autocrlf', 'false')  # the tested bytes are the committed bytes, on Windows too
        self.commit('a.py', 'v1\n')

    def write(self, name, body):
        (self.repo / name).write_bytes(body.encode())

    def commit(self, name, body):
        self.write(name, body)
        self.git('add', '.'); self.git('commit', '-qm', name + body.strip())

    def task(self, task_id, branch, status='review', next_step='May I merge it?', kind='passed', check=True):
        """A task on its own branch with an Evidence line as `ws check` writes it, for the files as they are now."""
        if branch != self.git('symbolic-ref', '--short', 'HEAD'): self.git('switch', '-qc', branch)
        core.task_new(self.root, task_id, 'Title of ' + task_id, repo=str(self.repo), branch=branch)
        head = self.git('rev-parse', '--short', 'HEAD')
        tag = core.check_fingerprint_tag(self.root, task_id, *[core.tree_fingerprint(self.root, self.repo)] * 2) if kind == 'passed' else ''
        line = f'- Check {kind} (exit {0 if kind == "passed" else 1}): python -m unittest at {head} on 2026-12-15T10:00:00Z{tag}'
        core.checkpoint(self.root, task_id, status, next_step, notes={'Evidence': line} if check else None)

    def said(self, task_id):
        """What needs-you and recap say about the check of this task; both must agree."""
        listed = {i['id']: i.get('check', '') for i in needs_you.items(self.root)['items']}
        recap = core.recap(self.root)
        told = {t['id']: t.get('check', '') for t in recap['tasks']}[task_id]
        self.assertEqual(told in recap['markdown'], True)
        if task_id in listed: self.assertEqual(listed[task_id], told)
        return told

    def test_a_change_after_the_check_is_said_on_the_open_branch(self):
        self.task('A-1', 'feature/a')
        self.assertEqual(self.said('A-1'), '')
        self.write('a.py', 'v2\n')  # not committed
        self.assertEqual(self.said('A-1'), OLDER)
        self.assertIn('  ' + OLDER + '\n', needs_you.text(needs_you.items(self.root)))
        self.git('commit', '-qam', 'v2')
        self.assertEqual(self.said('A-1'), OLDER)
        self.commit('a.py', 'v1\n')  # the tested files again
        self.assertEqual(self.said('A-1'), '')

    def test_another_open_branch_does_not_make_a_check_older(self):
        self.task('A-1', 'feature/a')
        self.git('switch', '-q', 'main'); self.commit('b.py', 'other work\n')
        self.assertEqual(self.said('A-1'), '')

    def test_a_commit_after_the_check_is_said_from_another_branch(self):
        self.task('A-1', 'feature/a'); self.commit('a.py', 'v2\n')
        self.git('switch', '-q', 'main')
        self.assertEqual(self.said('A-1'), OLDER)

    def test_edits_checked_first_and_committed_after_still_count(self):
        self.git('switch', '-qc', 'feature/a'); self.write('a.py', 'v2\n')
        self.task('A-1', 'feature/a')
        self.git('commit', '-qam', 'the tested edits'); self.git('switch', '-q', 'main')
        self.assertEqual(self.said('A-1'), '')
        self.git('switch', '-q', 'feature/a'); self.commit('a.py', 'v3\n'); self.git('switch', '-q', 'main')
        self.assertEqual(self.said('A-1'), OLDER)

    def test_unproven_is_said_as_unproven(self):
        self.write('loose.txt', 'not in Git\n')  # tested too, and in no commit
        self.task('A-1', 'feature/a')
        (self.repo / 'loose.txt').unlink(); self.git('switch', '-q', 'main')
        self.assertEqual(self.said('A-1'), UNSURE)
        self.git('branch', '-qD', 'feature/a')
        self.assertEqual(self.said('A-1'), UNSURE)

    def test_two_repositories_with_the_same_branch_name_are_not_mixed_up(self):
        self.task('A-1', 'feature/a'); alpha = self.repo
        self.repo = self.root / 'beta'; self.repo.mkdir()
        self.git('init', '-q', '-b', 'main'); self.git('config', 'core.autocrlf', 'false'); self.commit('a.py', 'v1\n')
        self.task('B-1', 'feature/a'); self.commit('a.py', 'v2\n')
        for branch in ('feature/a', 'main'):  # open, and not open
            for repo in (alpha, self.root / 'beta'):
                self.repo = repo; self.git('switch', '-q', branch)
            self.assertEqual((self.said('A-1'), self.said('B-1')), ('', OLDER))

    def test_a_task_without_a_branch_is_compared_with_the_default_branch(self):
        self.task('A-1', 'main'); path = core.task_path(self.root, 'A-1')
        path.write_text(core.set_meta(path.read_text(encoding='utf-8'), {'branch': ''}), encoding='utf-8')
        self.git('switch', '-qc', 'feature/b'); self.commit('b.py', 'other work\n')
        self.assertEqual(self.said('A-1'), '')
        self.git('switch', '-q', 'main'); self.commit('a.py', 'v2\n')
        self.assertEqual(self.said('A-1'), OLDER)
        self.git('switch', '-q', 'feature/b')
        self.assertEqual(self.said('A-1'), OLDER)

    def test_a_task_without_a_branch_tested_on_another_branch_is_unproven(self):
        self.task('A-1', 'feature/a'); self.commit('a.py', 'v2\n'); self.task('B-1', 'feature/a'); path = core.task_path(self.root, 'B-1')
        path.write_text(core.set_meta(path.read_text(encoding='utf-8'), {'branch': ''}), encoding='utf-8')
        self.git('switch', '-q', 'main')
        self.assertEqual(self.said('B-1'), UNSURE)

    def test_a_check_from_a_removed_worktree_counts_by_its_files(self):
        self.git('branch', 'feature/a')
        main, side = self.repo, self.root / 'side'
        self.git('worktree', 'add', '-q', str(side), 'feature/a')
        self.repo = side; self.task('A-1', 'feature/a'); self.repo = main
        path = core.task_path(self.root, 'A-1')
        path.write_text(core.set_meta(path.read_text(encoding='utf-8'), {'repo': str(main)}), encoding='utf-8')
        self.git('worktree', 'remove', '--force', str(side)); self.git('switch', '-q', 'feature/a')
        self.assertEqual(self.said('A-1'), '')
        self.commit('a.py', 'v2\n')
        self.assertEqual(self.said('A-1'), OLDER)

    def test_a_linked_worktree_is_compared_from_the_main_folder(self):
        self.task('A-1', 'feature/a'); self.git('switch', '-q', 'main')
        main, side = self.repo, self.root / 'side'
        self.git('worktree', 'add', '-q', str(side), 'feature/a')
        self.assertEqual(self.said('A-1'), '')
        self.repo = side; self.commit('a.py', 'v2\n'); self.repo = main
        self.assertEqual(self.said('A-1'), OLDER)

    def test_a_repository_that_is_gone_is_unproven(self):
        self.task('A-1', 'feature/a')
        self.repo.rename(self.root / 'renamed')
        self.assertEqual(self.said('A-1'), UNSURE)

    def test_without_git_nothing_is_called_older_or_fine(self):
        self.task('A-1', 'feature/a'); self.commit('a.py', 'v2\n')
        with mock.patch.dict('os.environ', {'PATH': str(self.root / 'empty')}):
            self.assertEqual(self.said('A-1'), UNSURE)

    def test_a_failed_last_check_is_not_called_older(self):
        self.task('A-1', 'feature/a', kind='failed')
        self.assertEqual(self.said('A-1'), 'The last recorded check failed: python -m unittest')

    def test_a_task_without_a_check_or_a_repository_says_nothing(self):
        self.task('A-1', 'feature/a', check=False)
        self.assertEqual(self.said('A-1'), '')
        core.checkpoint(self.root, 'T-1', 'review', 'Read it')
        self.assertEqual(self.said('T-1'), '')

    def test_finished_work_on_the_main_branch_is_not_called_older(self):
        self.task('A-1', 'main', status='done', next_step='Nothing left.')
        self.commit('b.py', 'the next task\n')
        self.assertEqual(self.said('A-1'), '')

    def test_done_on_its_own_branch_is_still_compared(self):
        self.task('A-1', 'feature/a', status='done', next_step='Nothing left.')
        self.commit('a.py', 'v2\n'); self.git('switch', '-q', 'main')
        self.assertEqual(self.said('A-1'), OLDER)
        self.git('branch', '-qD', 'feature/a')  # merged and cleaned up: nothing to compare, and nothing to say
        self.assertEqual(self.said('A-1'), '')

    def test_finished_work_that_waits_for_nothing_is_not_under_needs_you(self):
        self.task('A-1', 'feature/a', next_step='Finished.')
        report = needs_you.items(self.root)
        self.assertEqual((report['count'], report['items'], report['finished']), (0, [], [{'id': 'A-1', 'title': 'Title of A-1'}]))
        self.assertEqual(needs_you.text(report), 'No pending reviews, blockers or worker requests.\nFinished and waiting for nothing: A-1 Title of A-1')

    def test_finished_with_something_open_stays_listed(self):
        self.task('A-1', 'feature/a', next_step='Finished')
        self.write('a.py', 'v2\n')
        self.assertEqual([i['id'] for i in needs_you.items(self.root)['items']], ['A-1'])  # its check is older
        self.write('a.py', 'v1\n')
        core.task_criteria(self.root, 'A-1', 'add', 'Works offline')
        self.assertEqual([i['id'] for i in needs_you.items(self.root)['items']], ['A-1'])  # a criterion is open
        core.checkpoint(self.root, 'T-1', 'review', 'Finished, may I merge it?')
        self.assertIn('T-1', [i['id'] for i in needs_you.items(self.root)['items']])  # a question

    def test_nothing_is_written_and_a_spent_budget_says_unproven(self):
        self.task('A-1', 'feature/a'); self.git('switch', '-q', 'main')
        kept = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.said('A-1')
        self.assertEqual({p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}, kept)
        from ws import check_age
        with mock.patch.object(check_age, 'SECONDS', 0): self.assertEqual(self.said('A-1'), UNSURE)

    def evidence(self, task_id):
        return core.task_read(self.root, task_id, ['Evidence'])['sections']['Evidence']

    def tree(self, path):
        return {p.relative_to(path).as_posix(): p.read_bytes() for p in path.rglob('*') if p.is_file()}

    def test_a_partial_clone_is_not_read_and_downloads_nothing(self):
        origin = self.repo
        self.git('switch', '-qc', 'feature/a'); self.commit('a.py', 'v2\n'); self.git('switch', '-q', 'main')
        self.git('config', 'uploadpack.allowFilter', 'true')
        clone = self.root / 'clone'
        subprocess.run(['git', 'clone', '-q', '-c', 'core.autocrlf=false', '--filter=blob:none', origin.as_uri(), str(clone)], check=True, capture_output=True)
        self.repo = clone
        self.git('switch', '-q', 'feature/a'); self.task('A-1', 'feature/a'); self.git('switch', '-q', 'main')
        self.repo = origin; self.git('switch', '-q', 'feature/a'); self.commit('a.py', 'v3\n')
        self.repo = clone; self.git('fetch', '-q'); self.git('branch', '-qf', 'feature/a', 'origin/feature/a')
        before = self.tree(clone / '.git')
        self.assertEqual(self.said('A-1'), UNSURE)
        self.assertEqual(self.tree(clone / '.git'), before)

    def test_the_branch_open_in_another_worktree_is_read_there_from_every_folder(self):
        self.task('A-1', 'feature/a'); self.git('switch', '-q', 'main')
        side = self.root / 'side'
        self.git('worktree', 'add', '-q', str(side), 'feature/a')
        (side / 'a.py').write_bytes(b'not committed\n')
        self.addCleanup(os.chdir, os.getcwd())
        for folder in (self.repo, side, self.root):
            os.chdir(folder)
            self.assertEqual(self.said('A-1'), OLDER, folder)

    def test_resume_says_still_current_only_when_needs_you_says_nothing(self):
        self.task('A-1', 'feature/a'); self.git('switch', '-q', 'main'); self.git('switch', '-q', 'feature/a')
        self.git('update-index', '--chmod=+x', 'a.py'); self.git('commit', '-qm', 'runnable'); self.git('switch', '-qf', 'main')
        self.assertEqual(self.said('A-1'), OLDER)
        line = core._check_freshness(self.root, 'A-1', self.evidence('A-1'), ignore_workspace=True)
        self.assertIn("the task's branch has changed since", line)
        self.git('branch', '-qD', 'feature/a')
        line = core._check_freshness(self.root, 'A-1', self.evidence('A-1'), ignore_workspace=True)
        self.assertIn("cannot tell whether it still matches these files (the task's branch could not be compared)", line)

    def test_each_commit_is_read_once_for_a_list(self):
        from ws import check_age
        self.task('A-1', 'feature/a')
        for n in range(3): self.commit('a.py', f'later {n}\n')
        self.git('switch', '-q', 'main')
        path = core.task_path(self.root, 'A-1')
        for n in (2, 3, 4):
            core.task_path(self.root, f'A-{n}').write_text(path.read_text(encoding='utf-8').replace('id: A-1', f'id: A-{n}'), encoding='utf-8')
        read, git = [], check_age.CheckAge._git
        def counted(age, repo, *args, **kwargs):
            if args[0] == 'ls-tree': read.append(args[-1])
            return git(age, repo, *args, **kwargs)
        with mock.patch.object(check_age.CheckAge, '_git', counted):
            self.assertEqual({i['check'] for i in needs_you.items(self.root)['items']}, {OLDER})
        self.assertEqual(len(read), len(set(read)))

    def test_more_than_three_cannot_tell_answers_are_one_line(self):
        for n in (1, 2, 3): self.task(f'A-{n}', 'feature/a')
        self.git('switch', '-q', 'main'); self.git('branch', '-qD', 'feature/a')
        self.assertEqual(needs_you.text(needs_you.items(self.root)).count(UNSURE), 3)
        core.task_new(self.root, 'A-4', 'Title of A-4', repo=str(self.repo), branch='feature/a')
        core.checkpoint(self.root, 'A-4', 'review', 'Read it', notes={'Evidence': self.evidence('A-1')})
        line = 'Cannot tell whether the last recorded check still counts for 4 items: A-1, A-2, A-3, A-4'
        for said in (needs_you.text(needs_you.items(self.root)), core.recap(self.root)['markdown']):
            self.assertEqual(said.count('Cannot tell'), 1, said)
            self.assertIn(line, said)
        self.assertEqual([i['check'] for i in needs_you.items(self.root)['items']], [UNSURE] * 4)

    def test_finished_never_hides_an_open_box_a_failure_or_a_risk(self):
        self.task('A-1', 'feature/a', next_step='Finished')
        path = core.task_path(self.root, 'A-1'); kept = path.read_text(encoding='utf-8')
        self.assertEqual(needs_you.items(self.root)['count'], 0)
        for added in ('- [ ] ship', '* [ ] ship', '+ [ ] ship', '1. [ ] ship', '2) [ ] ship', '  - [ ] ship', '## Failures\ndeploy failed', '## Risks\nmay break'):
            with self.subTest(added):
                text = kept + '\n' + added + '\n' if added.startswith('##') else kept.replace('## Acceptance criteria\n', '## Acceptance criteria\n' + added + '\n')
                if added.startswith('##'):
                    name, body = added[3:].split('\n')
                    text = core.set_section(kept, name, body) if f'## {name}\n' in kept else text
                path.write_text(text, encoding='utf-8')
                self.assertEqual(needs_you.items(self.root)['count'], 1)

    def test_line_endings_alone_never_make_a_check_older(self):
        self.git('config', 'core.autocrlf', 'true')
        self.task('A-1', 'feature/a'); self.git('switch', '-q', 'main')  # tested with LF, checked out with CRLF from here on
        side = self.root / 'side'
        self.git('worktree', 'add', '-q', str(side), 'feature/a')
        self.assertEqual(self.said('A-1'), '')
        self.git('worktree', 'remove', '--force', str(side))
        self.write('.git/info/attributes', '* text eol=crlf\n')
        self.git('switch', '-q', 'feature/a'); (self.repo / 'a.py').unlink(); self.git('checkout', '-q', 'a.py')
        self.assertEqual(self.said('A-1'), '')

    def test_a_branch_name_is_never_run_and_a_missing_tested_commit_is_unproven(self):
        for n, branch in enumerate(('a/b', '$(x)')):
            self.task(f'B-{n}', branch); self.commit('a.py', f'{n}\n'); self.git('switch', '-q', 'main')
            self.assertEqual(self.said(f'B-{n}'), OLDER)
        path = core.task_path(self.root, 'B-0')
        path.write_text(path.read_text(encoding='utf-8').replace(' at ' + self.evidence('B-0').split(' at ')[1].split()[0], ' at 1234567'), encoding='utf-8')
        self.assertEqual(self.said('B-0'), UNSURE)

    def resumed(self, task_id):
        return core._check_freshness(self.root, task_id, self.evidence(task_id), ignore_workspace=True)

    def test_resume_of_a_done_task_looks_at_its_branch(self):
        self.task('A-1', 'main', status='done', next_step='Nothing left.')
        self.git('switch', '-qc', 'other'); self.git('switch', '-q', 'main'); self.commit('a.py', 'v2\n'); self.git('switch', '-q', 'other')
        self.assertIn("the task's branch has changed since", self.resumed('A-1'))
        self.git('branch', '-qD', 'main')
        self.assertIn('still current', self.resumed('A-1'))

    def test_many_empty_quote_or_comment_lines_are_read_quickly(self):
        for line in ('', '>', '<!--'):
            start = time.monotonic()
            needs_you._open('## Failures\n' + (line + '\n') * 20000)
            self.assertLess(time.monotonic() - start, 1, line)

    def test_a_cut_off_check_line_is_unproven_and_stays_listed(self):
        self.task('A-1', 'feature/a', next_step='Finished')
        path = core.task_path(self.root, 'A-1'); line = self.evidence('A-1').strip()
        path.write_text(path.read_text(encoding='utf-8').replace(line, line + '\n- Check passed (exit 0): make te'), encoding='utf-8')
        self.assertEqual([i.get('check') for i in needs_you.items(self.root)['items']], [UNSURE.split(':')[0]])

    def test_an_edit_git_was_told_not_to_look_for_is_unproven(self):
        self.task('A-1', 'feature/a')
        for mark in ('assume-unchanged', 'skip-worktree'):
            self.git('update-index', '--' + mark, 'a.py'); self.write('a.py', 'hidden edit\n')
            self.assertEqual(self.said('A-1'), UNSURE, mark)
            self.git('update-index', '--no-' + mark, 'a.py'); self.write('a.py', 'v1\n')

    def test_no_file_watcher_of_the_repository_is_started(self):
        self.task('A-1', 'feature/a')
        self.git('config', 'core.fsmonitor', 'echo started >> "' + (self.root / 'started').as_posix() + '"; false')
        self.git('status'); self.assertTrue((self.root / 'started').is_file())  # the setting works: plain Git starts it
        for change in (lambda: None, lambda: self.write('a.py', 'v2\n'), lambda: self.git('commit', '-qam', 'v2'), lambda: self.git('switch', '-q', 'main')):
            change(); (self.root / 'started').unlink(missing_ok=True)
            self.said('A-1')
            self.assertFalse((self.root / 'started').exists())

    def test_no_filter_of_the_repository_is_run(self):
        self.task('A-1', 'feature/a'); mark = self.root / 'ran'
        self.write('.git/info/attributes', '*.py filter=mark\n')
        self.git('config', 'filter.mark.clean', f'touch "{mark.as_posix()}"; cat')
        later = time.time() + 60  # a time stamp as new as the index makes Git read the file again
        os.utime(self.repo / 'a.py', (later, later)); self.git('add', 'a.py')
        mark.unlink(missing_ok=True); self.write('loose.txt', 'untracked\n')
        self.assertEqual(self.said('A-1'), UNSURE)
        self.assertFalse(mark.exists())


if __name__ == '__main__':
    unittest.main()
