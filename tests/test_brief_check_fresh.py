import os
import subprocess
from unittest import mock

from test_ws import Base
from testutil import seeded_repo
from ws import core, resume


class BriefCheckFreshTests(Base):
    def git(self, repo, *args):
        cmd = ['git', '-C', str(repo), '-c', 'user.name=Synthetic', '-c', 'user.email=synthetic@example.invalid', '-c', 'core.hooksPath=/dev/null', *args]
        return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, repo, name, body):
        (repo / name).write_text(body)
        self.git(repo, 'add', '.'); self.git(repo, 'commit', '-qm', name + body)
        return self.git(repo, 'rev-parse', 'HEAD')

    def setup_task(self, sha=None, evidence=True):
        repo = self.root / 'fixture'; repo.mkdir()
        self.git(repo, 'init', '-q')
        head = self.commit(repo, 'a.py', 'v1\n')
        core.task_new(self.root, 'CF-1', 'Publish daily output', repo=str(repo))
        core.claim(self.root, 'CF-1', 'synthetic')
        line = f'- Check passed (exit 0): python -m unittest at {(sha or head)[:7]} on 2026-12-15T10:00:00Z'
        if sha is None:  # a record as `ws check` writes it now: it names the files it tested
            line += core.check_fingerprint_tag(self.root, 'CF-1', *[core.tree_fingerprint(self.root, repo)] * 2)
        core.checkpoint(self.root, 'CF-1', 'in_progress', 'Finish a.py output.', notes={'Evidence': line} if evidence else None)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(repo)
        return repo

    def lines(self):
        return [l for l in core.brief(self.root).splitlines() if l.startswith("Last passing check")]

    def test_current_when_nothing_moved(self):
        repo = self.setup_task()
        short = self.git(repo, 'rev-parse', '--short=7', 'HEAD')
        self.assertEqual(self.lines(), [f'Last passing check: python -m unittest at {short}, still current.'])

    def test_two_commits_later_gives_counts(self):
        repo = self.setup_task()
        short = self.git(repo, 'rev-parse', '--short=7', 'HEAD')
        self.commit(repo, 'b.py', 'v1\n'); self.commit(repo, 'a.py', 'v2\n')
        self.assertEqual(self.lines(), [f'Last passing check: python -m unittest at {short}, 2 commits and 2 files changed since; rerun before relying on it.'])

    def test_one_commit_one_file_is_singular(self):
        repo = self.setup_task()
        short = self.git(repo, 'rev-parse', '--short', 'HEAD')
        self.commit(repo, 'a.py', 'v2\n')
        self.assertEqual(self.lines(), [f'Last passing check: python -m unittest at {short}, 1 commit and 1 file changed since; rerun before relying on it.'])

    def test_dirty_tree_is_not_current(self):
        repo = self.setup_task()
        (repo / 'a.py').write_text('edited\n')
        (repo / 'new.py').write_text('x\n')
        line = self.lines()[0]
        self.assertIn('the files now differ from the ones it tested; rerun before relying on it.', line)
        self.assertNotIn('still current', line)

    def test_unknown_sha(self):
        self.setup_task(sha='deadbeefdeadbeefdeadbeefdeadbeefdeadbeef')
        self.assertEqual(self.lines(), ["Last passing check's commit is not in this repo; rerun it."])

    def test_no_git_evidence_warns_after_task_gets_a_repo(self):
        for label in ('no repo', 'no-git'):
            with self.subTest(label=label):
                line = f'- Check passed (exit 0): python -m unittest at {label} on 2026-12-15T10:00:00Z'
                core.claim(self.root, 'T-1', 'synthetic')
                core.checkpoint(self.root, 'T-1', 'in_progress', 'Inspect the result.', notes={'Evidence': line})
                path = core.task_path(self.root, 'T-1')
                record = core.set_meta(path.read_text(encoding='utf-8'), {'repo': ''})
                path.write_text(record, encoding='utf-8')
                self.assertEqual(self.lines(), [])

                repo = self.root / label
                seeded_repo(repo, 'main', {'example.txt': 'fixture'})
                path.write_text(core.set_meta(record, {'repo': label}), encoding='utf-8')
                with mock.patch.object(core.Path, 'cwd', return_value=repo):
                    self.assertEqual(self.lines(), ["Last passing check's commit is not in this repo; rerun it."])

    def test_no_evidence_line_prints_nothing(self):
        self.setup_task(evidence=False)
        self.assertEqual(self.lines(), [])
        self.assertNotIn('Last passing check', resume.build(self.root))

    def test_git_failure_is_visible_and_does_not_raise(self):
        self.setup_task()
        for failure in (subprocess.TimeoutExpired('git', 2), OSError('no git')):
            with mock.patch.object(core, 'git_read', side_effect=failure):
                self.assertIn('freshness unknown', self.lines()[0])
                self.assertIn('freshness unknown', resume.build(self.root))

    def test_resume_shows_line_and_budget_drops_it_whole(self):
        repo = self.setup_task()
        self.commit(repo, 'b.py', 'v1\n')
        self.assertIn('Last passing check: python -m unittest at', resume.build(self.root))
        full = resume.build(self.root)
        self.assertIn('Last passing check', full)
        with mock.patch.object(resume, 'MAX_CHARS', len(full) - 20):
            out = resume.build(self.root)
        self.assertNotIn('Last passing check', out)
        self.assertLessEqual(len(out), len(full) - 20)

    def test_brief_stays_in_word_budget(self):
        repo = self.setup_task()
        self.commit(repo, 'b.py', 'v1\n')
        brief = core.brief(self.root)
        self.assertLessEqual(len(brief.split()), core.BRIEF_WORDS)
