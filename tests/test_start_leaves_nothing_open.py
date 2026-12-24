"""After `ws start`, a stop in the middle of it, a move or an undo: Git sees no setup file, and the notes stay with the project that made them."""
import os
import shlex
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

import test_start_repair
from testutil import rmtree_owned, seeded_repo
from ws import memory_import

KIT = Path(__file__).resolve().parents[1]
STOPPED = """import os, sys
sys.path.insert(0, sys.argv[1])
from ws import cli, core
real, name = core.replace_file, sys.argv[2]
core.replace_file = lambda new, old: os._exit(9) if str(old).replace(os.sep, '/').endswith(name) else real(new, old)
sys.exit(cli.main(sys.argv[3:]))"""


class NothingOpenTests(unittest.TestCase):
    run_ws, start, verdict = (getattr(test_start_repair.StartRepairTests, name) for name in ('run_ws', 'start', 'verdict'))

    def setUp(self): test_start_repair.StartRepairTests.setUp(self); self.repo = self.repo.resolve()

    def git(self, *args, cwd=None):
        return subprocess.run(['git', '-c', 'user.name=fixture', '-c', 'user.email=fixture@example.invalid', *args], cwd=cwd or os.getcwd(), check=True, capture_output=True, encoding='utf-8').stdout

    def open_files(self): return self.git('status', '--short', '-uall').splitlines()
    def good(self, *args): code, out, err = self.run_ws(*args); self.assertEqual(code, 0, out + err); return out + err
    def printed(self, text, start): return [shlex.split(line)[1:] for line in text.splitlines() if line.strip().startswith(start)]

    def go(self, folder): os.chdir(folder); return Path(folder).resolve()

    # ---- two at once
    def test_a_second_first_start_at_the_same_time_does_not_open_the_files_of_the_first(self):
        real, verify, first, late = subprocess.run, memory_import.verify, [], []
        def run(command, *args, **more):  # at its last question to Git before it writes, the other one runs completely
            if late and not first and 'ls-files' in command: first.append(None); first.append(self.start('--no-import', '--assistants', 'claude,codex')[0])
            return real(command, *args, **more)
        with mock.patch.object(memory_import, 'verify', lambda rows: late.append(verify(rows))), mock.patch.object(subprocess, 'run', run): code, out, err = self.start('--no-import', '--assistants', 'claude,codex')
        self.assertEqual((first, code), ([None, 0], 2), out + err); self.assertEqual(self.open_files(), []); self.assertTrue(self.verdict().startswith('OK'), self.verdict())

    # ---- commands that are printed
    def test_the_way_to_notes_of_its_own_works_as_it_is_printed(self):
        for answer in ('yes', 'no'):
            with self.subTest(answer):
                folder = self.repo.parent / ('place-' + answer); folder.mkdir(); self.go(folder); self.git('init', '-q'); self.good('start', '--yes', '--no-import', '--assistants', 'claude'); self.good('remember', 'the first project')
                os.chdir(self.repo); rmtree_owned(folder, folder); folder.mkdir(); seeded_repo(folder, 'main', {'a.txt': 'another\n'}); os.chdir(folder)
                if answer == 'yes': said = self.good('start', '--yes', '--no-import', '--assistants', 'claude')
                else:
                    with mock.patch('builtins.input', return_value='n'): said = ''.join(self.run_ws('start', '--no-import', '--assistants', 'claude')[1:])
                self.assertIn('Notes from before are taken over', said); ways = self.printed(said[said.index('Notes from before'):], 'ws start')
                self.assertEqual([way[:2] for way in ways][:-1], [['start', '--undo']] if answer == 'yes' else [])
                for way in ways: self.good(*way, *(() if '--undo' in way else ('--yes',)))
                self.assertNotIn('the first project', self.good('brief'))

    def test_the_command_for_a_tracked_record_works_in_a_subfolder(self):
        self.good('start', '--yes', '--no-import', '--assistants', 'claude'); self.git('add', '-f', '.ws-start.json'); (self.repo / 'src').mkdir(); self.go('src')
        code, _, err = self.run_ws('start', '--undo'); self.assertEqual(code, 2, err); command = err.split('`')[1]; self.assertIn('--cached', command)
        subprocess.run(shlex.split(command), check=True, capture_output=True); self.assertIn('Removed repo wiring', self.good('start', '--undo'))

    def test_a_repair_that_imports_nothing_keeps_the_chosen_folder_in_its_way_back(self):
        chosen = self.repo.parent / 'chosen notes'; (self.repo / 'CLAUDE.md').write_text('# use tabs\n', encoding='utf-8'); self.git('add', '.'); self.git('commit', '-qm', 'rules')
        self.good('start', '--yes', '--assistants', 'claude', '--workspace', str(chosen)); self.good('remember', 'kept in the chosen folder')
        record = self.repo / '.ws-start.json'; record.write_text(record.read_text(encoding='utf-8').replace('"complete": true', '"complete": false'), encoding='utf-8')
        said = self.good('start', '--yes'); self.assertIn('imports no memory', said); ways = [shlex.split(part)[1:] for part in said[said.index('imports no memory'):].split('`')[1::2]][:2]
        self.assertEqual(ways[0], ['start', '--undo'])
        for way in ways: self.good(*way, *(() if '--undo' in way else ('--yes',)))
        self.assertIn('kept in the chosen folder', self.good('brief'))

    # ---- Codex
    def codex(self): return self.repo / '.codex/config.toml'

    def test_without_its_record_the_codex_file_of_ws_is_hidden_again(self):
        for committed in (False, True):
            with self.subTest(committed=committed):
                self.good('start', '--yes', '--no-import', '--assistants', 'claude,codex'); (self.repo / '.ws-start.json').unlink(); (self.repo / '.mcp.json').unlink()
                if committed: self.git('add', '-f', '.codex/config.toml'); self.git('commit', '-qm', 'codex')
                said = self.good('start', '--yes', '--no-import', '--assistants', 'claude,codex'); self.assertEqual(self.open_files(), []); self.assertNotIn('paste this block', said)
                if not committed: self.good('start', '--undo'); self.assertFalse(self.codex().exists()); shutil.rmtree(self.repo / '.claude', ignore_errors=True); shutil.rmtree(self.repo / '.codex', ignore_errors=True)
        self.assertTrue(self.codex().is_file()); self.good('start', '--undo'); self.assertTrue(self.codex().is_file())  # in Git: it stays

    def test_a_pasted_codex_block_ends_the_manual_step(self):
        self.codex().parent.mkdir(); self.codex().write_text('model = "x"\n', encoding='utf-8')
        said = self.good('start', '--yes', '--no-import', '--assistants', 'claude,codex'); self.assertIn('manual step pending', said); self.assertIn('manual step', self.verdict())
        block = said[said.index('[mcp_servers.ai-dev-workspace]'):].split('\n'); block = '\n'.join(block[:4]) + '\n'
        self.codex().write_text('model = "x"\n# ' + block, encoding='utf-8'); self.assertIn('manual step', self.verdict())  # not as it was printed
        for newline in ('\r\n', '\n'):
            self.codex().write_bytes(('model = "x"\n\n' + block + '\n[tui]\n').replace('\n', newline).encode('utf-8')); before = self.codex().read_bytes()
            self.assertTrue(self.verdict().startswith('OK'), self.verdict()); said = self.good('start', '--yes', '--no-import'); self.assertNotIn('paste this block', said); self.assertNotIn('manual step', said); self.assertEqual(self.codex().read_bytes(), before)
        self.good('start', '--undo'); self.assertEqual(self.codex().read_bytes(), before)

    # ---- a project that moved
    def test_the_notes_go_with_a_renamed_project_when_it_is_cloned_again_at_the_old_place(self):
        source = self.repo.parent / 'source'; self.git('clone', '-q', str(self.repo), str(source)); app = self.repo.parent / 'app'; self.git('clone', '-q', str(source), str(app)); self.go(app)
        self.good('start', '--yes', '--no-import', '--assistants', 'claude'); self.good('remember', 'amounts are cents')
        os.chdir(self.repo); renamed = app.with_name('app-old'); app.rename(renamed); self.git('clone', '-q', str(source), str(app)); self.go(renamed)
        self.good('start', '--yes', '--no-import'); self.assertIn('amounts are cents', self.good('brief'))
        self.go(app); code, _, err = self.start('--no-import', '--assistants', 'claude'); self.assertEqual(code, 2, err); self.assertEqual(self.open_files(), [])
        self.go(renamed); self.assertIn('amounts are cents', self.good('brief')); rmtree_owned(app, app); self.assertIn('amounts are cents', self.good('brief'))

    def test_a_copy_does_not_take_the_notes_of_the_original(self):
        self.good('start', '--yes', '--no-import', '--assistants', 'claude'); self.good('remember', 'amounts are cents'); copy = self.repo.with_name('copy'); shutil.copytree(self.repo, copy, symlinks=True)
        self.go(copy); self.start('--no-import'); self.go(self.repo); self.assertIn('amounts are cents', self.good('brief')); self.good('start', '--yes', '--no-import'); self.assertIn('amounts are cents', self.good('brief'))

    def test_the_notes_of_a_removed_worktree_follow_a_renamed_project(self):
        self.good('start', '--yes', '--no-import', '--assistants', 'claude'); tree = self.repo.with_name('tree'); self.git('worktree', 'add', '-q', '-b', 'feat/x', str(tree)); self.go(tree)
        self.good('start', '--yes', '--no-import', '--assistants', 'claude'); self.good('remember', 'saved in the worktree'); self.go(self.repo); self.git('worktree', 'remove', '--force', str(tree)); self.git('switch', '-q', 'feat/x')
        self.assertIn('saved in the worktree', self.good('brief')); os.chdir(self.repo.parent); renamed = self.repo.rename(self.repo.with_name('renamed')); self.go(renamed)
        self.good('start', '--yes', '--no-import'); self.assertIn('saved in the worktree', self.good('brief'))

    # ---- Git still sees a file
    def test_a_stopped_start_leaves_no_file_that_git_sees(self):
        (self.repo / '.gitignore').write_text('.claude/settings.local.json\n', encoding='utf-8'); self.git('add', '.gitignore'); self.git('commit', '-qm', 'ignore')
        for name, undo in (('.ws-start.json', False), ('.claude/settings.local.json', False), ('.claude/settings.local.json', True), ('.mcp.json', True)):
            with self.subTest(name=name, undo=undo):
                own = self.repo / '.claude/settings.local.json'; own.parent.mkdir(exist_ok=True); own.write_text('{"env": {"MY_KEY": "own-secret"}}', encoding='utf-8')
                run = subprocess.run([sys.executable, '-c', STOPPED, str(KIT), name, 'start', '--yes', '--no-import', '--assistants', 'claude'], cwd=self.repo, capture_output=True, text=True, env=dict(os.environ))
                self.assertEqual(run.returncode, 9, run.stderr); left = [p for p in self.repo.rglob('.ws-tmp-*')]; self.assertEqual(len(left), 1)
                if not undo:
                    self.good('start', '--yes', '--no-import', '--assistants', 'claude'); self.assertEqual(self.open_files(), [])
                    if left[0].exists(): self.good('start', '--yes', '--no-import'); self.assertTrue(left[0].exists()); os.utime(left[0], (1, 1)); self.good('start', '--yes', '--no-import')  # a new one could belong to another run of this moment
                    self.assertFalse(left[0].exists())
                self.good('start', '--undo', '--yes'); self.assertEqual((list(self.repo.rglob('.ws-tmp-*')), self.open_files()), ([], [])); self.assertIn('own-secret', own.read_text(encoding='utf-8'))

    def test_it_says_which_files_the_gitignore_of_the_team_takes_back_in(self):
        (self.repo / '.gitignore').write_text('.claude/*\n!.claude/rules/\n!.claude/rules/**\n!.mcp.json\n', encoding='utf-8'); self.git('add', '.gitignore'); self.git('commit', '-qm', 'ignore')
        said = self.good('start', '--yes', '--no-import', '--assistants', 'claude'); seen = [line[3:] for line in self.open_files()]; self.assertIn('.mcp.json', seen); self.assertNotIn('Git-excluded', said)
        self.assertIn(f"Git will see {', '.join(sorted(seen))}: your .gitignore takes them back in. Keep them out of your commits.", said)
        self.good('start', '--undo'); (self.repo / '.gitignore').write_text('*.log\n!keep.log\n', encoding='utf-8'); said = self.good('start', '--yes', '--no-import', '--assistants', 'claude'); self.assertIn('(Git-excluded)', said); self.assertNotIn('will see', said)
