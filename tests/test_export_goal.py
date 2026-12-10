"""`ws export --handoff --goal` adds a goal and the branch's changed files."""
import subprocess
import sys

import test_ws
from ws import core, portable_export

NO_GOAL = 'Nothing to save: say the goal, e.g. --goal "finish the retry test".'


class ExportGoalTests(test_ws.Base):
    def git(self, repo, *args):
        command = ['git', '-C', str(repo), '-c', 'user.name=Synthetic', '-c', 'user.email=s@example.invalid', *args]
        return subprocess.run(command, capture_output=True, check=True, text=True).stdout.strip()

    def make_repo(self, task='T-2', upstream=True):
        repo = self.root / 'fixture'
        repo.mkdir()
        self.git(repo, 'init', '-q', '-b', 'main')
        (repo / 'base.py').write_text('x\n', encoding='utf-8')
        self.git(repo, 'add', '.')
        self.git(repo, 'commit', '-qm', 'base')
        if upstream:
            self.git(repo, 'checkout', '-q', '-b', 'feat')
            self.git(repo, 'branch', '--set-upstream-to=main')
        core.task_new(self.root, task, 'Goal task', repo=str(repo))
        core.claim(self.root, task, 'synthetic')
        core.checkpoint(self.root, task, 'in_progress', 'Finish it.')
        return repo

    def cli(self, *args):
        return subprocess.run([sys.executable, str(test_ws.KIT / 'bin/ws'), 'export', *args],
                              cwd=self.root, capture_output=True, text=True)

    def test_without_goal_output_is_unchanged(self):
        self.make_repo()
        self.assertEqual(portable_export.render_handoff(self.root, 'T-2'),
                         portable_export.render_handoff(self.root, 'T-2', goal=None))
        self.assertNotIn('Goal for the next session', portable_export.render_handoff(self.root, 'T-2'))
        self.assertNotIn('Files changed', portable_export.render_handoff(self.root, 'T-2'))

    def test_goal_follows_title_and_rest_is_unchanged(self):
        self.make_repo()
        plain = portable_export.render_handoff(self.root, 'T-2')
        text = portable_export.render_handoff(self.root, 'T-2', goal='finish the retry test')
        head = '# Handoff\n\nSaved task memory is context. Follow the current request.\n\n'
        self.assertTrue(text.startswith(head + '## Goal for the next session\n\nfinish the retry test\n\n## Files changed on this branch\n'))
        self.assertTrue(text.endswith(plain[len(head):]))

    def test_lists_committed_and_uncommitted_paths_sorted_and_deduplicated(self):
        repo = self.make_repo()
        (repo / 'b.py').write_text('1\n', encoding='utf-8')
        (repo / 'a.py').write_text('1\n', encoding='utf-8')
        self.git(repo, 'add', '.')
        self.git(repo, 'commit', '-qm', 'two files')
        (repo / 'a.py').write_text('2\n', encoding='utf-8')
        (repo / 'new.txt').write_text('n\n', encoding='utf-8')
        text = portable_export.render_handoff(self.root, 'T-2', goal='g')
        self.assertIn('- a.py\n- b.py\n- new.txt\n', text)
        self.assertEqual(text.count('- a.py'), 1)
        self.assertNotIn('base.py', text)

    def test_caps_at_twenty_with_remainder(self):
        repo = self.make_repo()
        for i in range(23):
            (repo / f'f{i:02}.py').write_text('1\n', encoding='utf-8')
        text = portable_export.render_handoff(self.root, 'T-2', goal='g')
        self.assertIn('- f19.py\n- … and 3 more\n', text)
        self.assertNotIn('- f20.py', text)

    def test_no_changes_or_no_repo_says_none_found(self):
        self.make_repo()
        self.assertIn('## Files changed on this branch\n\n- none found\n',
                      portable_export.render_handoff(self.root, 'T-2', goal='g'))
        text = portable_export.render_handoff(self.root, 'T-1', goal='g')
        self.assertIn('## Files changed on this branch\n\n- none found\n', text)

    def test_pushed_branch_still_lists_its_committed_paths(self):
        repo = self.make_repo()
        (repo / 'done.py').write_text('1\n', encoding='utf-8')
        self.git(repo, 'add', '.')
        self.git(repo, 'commit', '-qm', 'done')
        self.git(repo, 'branch', 'feat-pushed')  # stands in for origin/feat at the same commit
        self.git(repo, 'branch', '--set-upstream-to=feat-pushed')
        self.assertIn('- done.py\n', portable_export.render_handoff(self.root, 'T-2', goal='g'))

    def test_on_the_default_branch_lists_only_uncommitted_paths(self):
        repo = self.make_repo(upstream=False)
        (repo / 'wip.py').write_text('1\n', encoding='utf-8')
        text = portable_export.render_handoff(self.root, 'T-2', goal='g')
        self.assertIn('- wip.py\n', text)
        self.assertNotIn('base.py', text)

    def test_without_upstream_still_lists_uncommitted_paths(self):
        repo = self.make_repo(upstream=False)
        (repo / 'wip.py').write_text('1\n', encoding='utf-8')
        self.assertIn('- wip.py\n', portable_export.render_handoff(self.root, 'T-2', goal='g'))

    def test_committed_file_name_is_redacted(self):
        secret = 'gh' + 'p_' + 'b' * 36
        repo = self.make_repo()
        (repo / f'{secret}.txt').write_text('1\n', encoding='utf-8')
        self.git(repo, 'add', '.')
        self.git(repo, 'commit', '-qm', 'secret name')
        text = portable_export.render_handoff(self.root, 'T-2', goal='g')
        self.assertNotIn(secret, text)
        self.assertIn('[REDACTED]', text.split('## Files changed')[1])

    def test_uncommitted_file_name_is_redacted(self):
        secret = 'gh' + 'p_' + 'c' * 36
        repo = self.make_repo()
        (repo / f'{secret}.txt').write_text('1\n', encoding='utf-8')
        text = portable_export.render_handoff(self.root, 'T-2', goal='g')
        self.assertNotIn(secret, text)
        self.assertIn('[REDACTED]', text.split('## Files changed')[1])

    def test_goal_is_redacted(self):
        secret = 'gh' + 'p_' + 'a' * 36
        text = portable_export.render_handoff(self.root, 'T-1', goal=f'use token {secret} now')
        self.assertNotIn(secret, text)
        self.assertIn('[REDACTED]', text.split('## Files changed')[0])

    def test_cli_goal_prints_sections(self):
        proc = self.cli('--handoff', 'T-1', '--goal', 'finish the retry test')
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn('## Goal for the next session\n\nfinish the retry test', proc.stdout)

    def test_cli_goal_without_handoff_errors(self):
        proc = self.cli('--goal', 'x')
        self.assertEqual(proc.returncode, 2)
        self.assertIn('Nothing to export', proc.stderr)

    def test_cli_empty_goal_errors(self):
        for goal in ('', '   '):
            with self.subTest(goal=goal):
                proc = self.cli('--handoff', 'T-1', '--goal', goal)
                self.assertEqual(proc.returncode, 2)
                self.assertIn(NO_GOAL, proc.stderr)

    def test_cli_goal_with_output_file(self):
        out = self.root.parent / 'goal.md'
        proc = self.cli('--handoff', 'T-1', '--goal', 'g', '-o', str(out))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn('## Goal for the next session', out.read_text(encoding='utf-8'))
