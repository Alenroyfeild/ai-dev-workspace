import subprocess

from test_ws import Base
from testutil import needs_symlinks
from ws import core


class DoneCheckTests(Base):
    """Saving done warns (never refuses) on unticked criteria and on a stale last passing check."""

    def git(self, repo, *args):
        cmd = ['git', '-C', str(repo), '-c', 'user.name=Synthetic', '-c', 'user.email=synthetic@example.invalid', '-c', 'core.hooksPath=/dev/null', *args]
        return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, repo, name, body):
        (repo / name).write_text(body)
        self.git(repo, 'add', '.'); self.git(repo, 'commit', '-qm', name + body)
        return self.git(repo, 'rev-parse', 'HEAD')

    def record(self, head, repo):
        """An Evidence line as `ws check` writes it now, naming the files it tested."""
        fingerprint = core.tree_fingerprint(self.root, repo)
        return f'- Check passed (exit 0): python -m unittest at {head[:7]} on 2026-12-15T10:00:00Z' + core.check_fingerprint_tag(self.root, 'CF-1', fingerprint, fingerprint)

    def setup_task(self, criteria=(), check=True):
        repo = self.root / 'fixture'; repo.mkdir()
        self.git(repo, 'init', '-q')
        head = self.commit(repo, 'a.py', 'v1\n')
        core.task_new(self.root, 'CF-1', 'Publish daily output', repo=str(repo))
        core.claim(self.root, 'CF-1', 'synthetic')
        for text in criteria: core.task_criteria(self.root, 'CF-1', 'add', text)
        notes = {'Evidence': self.record(head, repo)} if check else None
        core.checkpoint(self.root, 'CF-1', 'in_progress', 'Finish a.py output.', notes=notes)
        return repo

    def test_stale_check_warns_and_still_saves(self):
        repo = self.setup_task()
        self.commit(repo, 'a.py', 'v2\n')
        res = core.checkpoint(self.root, 'CF-1', 'done')
        self.assertIn('rerun before relying on it', res['warning'])
        self.assertEqual(core.task_read(self.root, 'CF-1', ['Next action'])['meta']['status'], 'done')

    @needs_symlinks
    def test_symlink_loop_in_repo_never_crashes_done(self):
        repo = self.setup_task()
        (repo / 'loop').symlink_to('loop')
        self.git(repo, 'add', '.'); self.git(repo, 'commit', '-qm', 'loop')
        res = core.checkpoint(self.root, 'CF-1', 'done')
        self.assertEqual(core.task_read(self.root, 'CF-1', ['Next action'])['meta']['status'], 'done')
        self.assertIn('rerun before relying on it', res['warning'])

    def test_current_check_gives_no_warning(self):
        self.setup_task()
        self.assertNotIn('warning', core.checkpoint(self.root, 'CF-1', 'done'))

    def test_no_recorded_check_gives_no_warning(self):
        self.setup_task(check=False)
        self.assertNotIn('warning', core.checkpoint(self.root, 'CF-1', 'done'))

    def test_stale_check_other_status_gives_no_warning(self):
        repo = self.setup_task()
        self.commit(repo, 'a.py', 'v2\n')
        self.assertNotIn('warning', core.checkpoint(self.root, 'CF-1', 'review', 'Look again.'))

    def test_unticked_and_stale_both_in_one_warning(self):
        repo = self.setup_task(criteria=('alpha works',))
        self.commit(repo, 'a.py', 'v2\n')
        warning = core.checkpoint(self.root, 'CF-1', 'done')['warning']
        self.assertIn('unmet acceptance criteria', warning)
        self.assertIn('rerun before relying on it', warning)

    def test_unticked_warns_for_done_only(self):
        self.setup_task(criteria=('alpha works',))
        self.assertIn('unmet acceptance criteria', core.checkpoint(self.root, 'CF-1', 'done')['warning'])
        self.assertNotIn('warning', core.checkpoint(self.root, 'CF-1', 'review', 'Look again.'))

    def test_all_ticked_no_warning(self):
        self.setup_task(criteria=('alpha works',))
        core.task_criteria(self.root, 'CF-1', 'pass', '1', 'unit test')
        self.assertNotIn('warning', core.checkpoint(self.root, 'CF-1', 'done'))

    def test_no_criteria_section_content_no_warning(self):
        self.setup_task()
        self.assertNotIn('warning', core.checkpoint(self.root, 'CF-1', 'done'))


class SelfRepoDoneCheckTests(DoneCheckTests):
    """A task whose repo is the workspace itself: its own saved files are not code changes."""

    def setup_self(self):
        core.task_new(self.root, 'CF-1', 'Self repo', repo='.')
        core.claim(self.root, 'CF-1', 'synthetic')
        self.git(self.root, 'init', '-q')
        self.git(self.root, 'add', '-A'); self.git(self.root, 'commit', '-qm', 'task')
        head = self.git(self.root, 'rev-parse', 'HEAD')
        note = {'Evidence': self.record(head, self.root)}
        core.checkpoint(self.root, 'CF-1', 'in_progress', 'x', notes=note)

    def test_self_repo_done_no_warning(self):
        self.setup_self()
        self.assertNotIn('warning', core.checkpoint(self.root, 'CF-1', 'done'))

    def test_self_repo_uncommitted_code_edit_warns_without_guessing_count(self):
        self.setup_self()
        (self.root / 'code.py').write_text('x\n')
        self.git(self.root, 'add', 'code.py')
        self.assertIn('the files now differ from the ones it tested', core.checkpoint(self.root, 'CF-1', 'done')['warning'])

    def test_self_repo_task_only_commit_no_warning(self):
        self.setup_self()
        self.git(self.root, 'add', '-A'); self.git(self.root, 'commit', '-qm', 'task only')
        self.assertNotIn('warning', core.checkpoint(self.root, 'CF-1', 'done'))
