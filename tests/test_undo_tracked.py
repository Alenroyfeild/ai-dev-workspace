"""ws start --undo never deletes a file that Git tracks."""
import subprocess
import unittest

from test_doctor_instruction_files import Case, POSIX, RULE
from testutil import seeded_repo
from ws import codex_rules, core

COPILOT = '.github/copilot-instructions.md'


def git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), '-c', 'user.name=Fixture', '-c', 'user.email=f@example.invalid', *args],
                          check=True, capture_output=True, encoding='utf-8').stdout


class UndoTrackedTests(Case):
    def undo(self, repo):
        run = self.ws(repo, 'start', '--undo')
        self.assertFalse((repo / '.ws-start.json').exists(), run.stderr)
        return run

    def left(self, run, name):
        self.assertIn(f'Kept {name} because Git tracks it, so ws left it unchanged.', run.stderr)

    def trimmed(self, run, name):
        self.assertIn(f'Kept {name} because Git tracks it, and took only the ws part out of it.', run.stderr)

    def test_an_unchanged_file_ws_created_stays_and_a_later_start_and_undo_work(self):
        for label, commit in (('staged', False), ('committed', True)):
            with self.subTest(label):
                repo = self.start(label, clients='claude,copilot')
                names = (COPILOT, RULE, '.vscode/mcp.json', '.github/hooks/ws.json')
                before = {n: (repo / n).read_bytes() for n in names}
                git(repo, 'add', '-f', COPILOT, RULE)
                if commit: git(repo, 'commit', '-qm', 'track')
                run = self.undo(repo)
                for name in (COPILOT, RULE):
                    self.assertEqual((repo / name).read_bytes(), before[name])
                    self.left(run, name)
                self.assertFalse((repo / '.vscode/mcp.json').exists())
                self.assertEqual(git(repo, 'status', '--porcelain', '--', COPILOT, RULE).count(' D'), 0)
                self.ws(repo, 'start', '--yes', '--workspace', str(self.root), '--assistants', 'claude,copilot', '--no-import')
                self.assertEqual((repo / COPILOT).read_bytes(), before[COPILOT])
                self.undo(repo)
                self.assertEqual((repo / COPILOT).read_bytes(), before[COPILOT])

    def test_an_edited_file_is_left_unchanged(self):
        repo = self.start(clients='claude,copilot')
        git(repo, 'add', '-f', COPILOT)
        (repo / COPILOT).write_bytes((repo / COPILOT).read_bytes() + b'mine\n')
        text = (repo / COPILOT).read_bytes()
        self.left(self.undo(repo), COPILOT)
        self.assertEqual((repo / COPILOT).read_bytes(), text)

    @unittest.skipUnless(POSIX, 'needs symlinks')
    def test_a_tracked_symlink_in_place_of_the_claude_rule_does_not_stop_undo(self):
        repo = self.start(clients='claude')
        (repo / RULE).unlink()
        (repo / RULE).symlink_to(repo / 'README.md')
        git(repo, 'add', '-f', RULE)
        self.left(self.undo(repo), RULE)
        self.assertTrue((repo / RULE).is_symlink())
        self.assertEqual((repo / 'README.md').read_bytes(), b'fixture\n')

    def test_json_files_ws_created_stay_as_they_are(self):
        repo = self.start(clients='claude')
        names = ('.mcp.json', '.claude/settings.local.json')
        before = {n: (repo / n).read_bytes() for n in names}
        git(repo, 'add', '-f', *names)
        run = self.undo(repo)
        for name in names:
            self.assertEqual((repo / name).read_bytes(), before[name])
            self.left(run, name)

    def test_shared_files_lose_only_the_ws_part(self):
        repo = self.base / 'shared'
        seeded_repo(repo, 'feature/shared', {'README.md': 'x\n'})
        (repo / '.github').mkdir()
        (repo / COPILOT).write_bytes(b'team text\n')
        (repo / '.mcp.json').write_bytes(b'{"mcpServers": {"mine": {"command": "x"}}}\n')
        core.init(self.root, 'fixture', repos=[str(repo)], clients=[])
        self.ws(repo, 'start', '--yes', '--workspace', str(self.root), '--assistants', 'claude,copilot', '--no-import')
        git(repo, 'add', '-f', COPILOT, '.mcp.json')
        run = self.undo(repo)
        self.assertEqual((repo / COPILOT).read_bytes(), b'team text\n')
        self.assertEqual((repo / '.mcp.json').read_bytes(), b'{"mcpServers": {"mine": {"command": "x"}}}\n')
        self.trimmed(run, COPILOT); self.trimmed(run, '.mcp.json')

    def test_a_tracked_codex_rules_file_stays(self):
        repo = self.start(clients='codex', guards=True)
        git(repo, 'add', '-f', codex_rules.NAME)
        text = (repo / codex_rules.NAME).read_bytes()
        self.left(self.undo(repo), codex_rules.NAME)
        self.assertEqual((repo / codex_rules.NAME).read_bytes(), text)

    def test_a_second_worktree_keeps_its_tracked_file(self):
        main = self.start('main', clients='claude,copilot')
        other = self.base / 'second tree'
        git(main, 'worktree', 'add', '-q', '-b', 'feature/second', str(other))
        self.ws(other, 'start', '--yes', '--assistants', 'claude,copilot', '--no-import')
        git(other, 'add', '-f', COPILOT)
        text = (other / COPILOT).read_bytes()
        run = self.ws(other, 'start', '--undo')
        self.assertFalse((other / '.ws-start.json').exists())
        self.assertEqual((other / COPILOT).read_bytes(), text)
        self.left(run, COPILOT)
        self.assertTrue((main / COPILOT).is_file() and (main / '.ws-start.json').is_file())
        self.ws(other, 'start', '--yes', '--workspace', str(self.root), '--assistants', 'claude,copilot', '--no-import')

    def test_a_tracked_setup_record_stops_undo_before_anything_is_removed(self):
        repo = self.start(clients='claude')
        git(repo, 'add', '-f', '.ws-start.json')
        run = self.ws(repo, 'start', '--undo', code=2)
        self.assertIn('git rm --cached .ws-start.json', run.stderr)
        self.assertTrue((repo / RULE).is_file() and (repo / '.ws-start.json').is_file())
        git(repo, 'rm', '-q', '--cached', '.ws-start.json')
        self.undo(repo)


if __name__ == '__main__':
    unittest.main()
