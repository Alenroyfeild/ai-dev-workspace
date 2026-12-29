"""After `ws start`, a stop in the middle of it, a move or an undo: Git sees no setup file, and the notes stay with the project that made them."""
import base64
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

import test_start_repair
from testutil import rmtree_owned, seeded_repo
from ws import core, memory_import, repo as repo_module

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
        subprocess.run(shlex.split(command), check=True, capture_output=True); self.assertIn('Removed the ws setup.', self.good('start', '--undo'))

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

    def test_a_block_beside_an_older_one_does_not_end_the_manual_step(self):
        self.codex().parent.mkdir(); self.codex().write_text('model = "x"\n\n[mcp_servers.ai-dev-workspace]\ncommand = "/gone/python3"\n', encoding='utf-8')
        said = self.good('start', '--yes', '--no-import', '--assistants', 'claude,codex'); block = '\n'.join(said[said.index('[mcp_servers.ai-dev-workspace]'):].split('\n')[:4]) + '\n'
        with self.codex().open('a', encoding='utf-8') as file: file.write('\n' + block)  # two tables of one name: Codex cannot read that file
        self.assertIn('manual step', self.verdict()); self.assertIn('manual step', self.good('start', '--yes', '--no-import', '--assistants', 'claude,codex'))

    # ---- a project that moved
    def test_the_notes_go_with_a_renamed_project_when_it_is_cloned_again_at_the_old_place(self):
        source = self.repo.parent / 'source'; self.git('clone', '-q', str(self.repo), str(source)); app = self.repo.parent / 'app'
        with mock.patch.dict(os.environ, GIT_COMMITTER_DATE='2026-01-05T10:00:00+0000'): self.git('clone', '-q', str(source), str(app))  # not in the same second as the second clone
        self.go(app); self.good('start', '--yes', '--no-import', '--assistants', 'claude'); self.good('remember', 'amounts are cents')
        os.chdir(self.repo); renamed = app.with_name('app-old'); app.rename(renamed); self.git('clone', '-q', str(source), str(app)); self.go(renamed)
        self.good('start', '--yes', '--no-import'); self.assertIn('amounts are cents', self.good('brief'))
        self.go(app); code, _, err = self.start('--no-import', '--assistants', 'claude'); self.assertEqual(code, 2, err); self.assertEqual(self.open_files(), [])
        self.go(renamed); self.assertIn('amounts are cents', self.good('brief')); rmtree_owned(app, app); self.assertIn('amounts are cents', self.good('brief'))

    def test_a_copy_does_not_take_the_notes_of_the_original(self):
        self.good('start', '--yes', '--no-import', '--assistants', 'claude'); self.good('remember', 'amounts are cents'); copy = self.repo.with_name('copy'); shutil.copytree(self.repo, copy, symlinks=True)
        self.go(copy); self.start('--no-import'); self.go(self.repo); self.assertIn('amounts are cents', self.good('brief')); self.good('start', '--yes', '--no-import'); self.assertIn('amounts are cents', self.good('brief'))

    def test_a_copy_with_a_first_commit_of_its_own_does_not_take_them(self):
        app = self.repo.parent / 'fresh'; app.mkdir(); self.go(app); self.git('init', '-q'); self.good('start', '--yes', '--no-import', '--assistants', 'claude'); self.good('remember', 'amounts are cents')
        copy = app.with_name('fresh-copy'); shutil.copytree(app, copy, symlinks=True)
        for folder in (app, copy): (folder / f'{folder.name}.txt').write_text('x\n'); self.git('add', f'{folder.name}.txt', cwd=folder); self.git('commit', '-qm', folder.name, cwd=folder)
        self.go(copy); self.start('--no-import'); self.go(app); self.good('start', '--yes', '--no-import'); self.assertIn('amounts are cents', self.good('brief'))

    def test_a_copy_made_before_the_first_commit_does_not_take_them_from_an_original_without_a_setup(self):
        for early in ('app', 'copy'):  # which one gets its first commit first
            with self.subTest(early):
                app = self.repo.parent / f'{early}-first'; app.mkdir(); self.go(app); self.git('init', '-q'); self.good('start', '--yes', '--no-import', '--assistants', 'claude'); self.good('remember', 'amounts are cents')
                copy = app.with_name(f'{early}-first-copy'); shutil.copytree(app, copy, symlinks=True); self.good('start', '--undo')
                for n, folder in enumerate((app, copy) if early == 'app' else (copy, app)):
                    with mock.patch.dict(os.environ, GIT_COMMITTER_DATE=f'2098-01-05T1{n}:00:00+0000'): (folder / f'{folder.name}.txt').write_text('x\n'); self.git('add', f'{folder.name}.txt', cwd=folder); self.git('commit', '-qm', folder.name, cwd=folder)
                self.go(copy); self.start('--no-import'); self.go(app); self.good('start', '--yes', '--no-import', '--assistants', 'claude'); self.assertIn('amounts are cents', self.good('brief'))

    def test_a_clone_at_the_old_place_that_was_used_keeps_the_notes_also_without_a_setup(self):
        source = self.repo.parent / 'source'; self.git('clone', '-q', str(self.repo), str(source)); app = self.repo.parent / 'app'
        with mock.patch.dict(os.environ, GIT_COMMITTER_DATE='2026-01-05T10:00:00+0000'): self.git('clone', '-q', str(source), str(app))
        self.go(app); self.good('start', '--yes', '--no-import', '--assistants', 'claude'); self.good('remember', 'amounts are cents'); os.chdir(self.repo); renamed = app.rename(app.with_name('renamed')); self.git('clone', '-q', str(source), str(app))
        self.go(app); self.good('start', '--yes', '--no-import', '--assistants', 'claude'); time.sleep(1.1); self.good('remember', 'the export is CSV'); self.good('start', '--undo'); self.go(renamed); self.start('--no-import')
        self.go(app); self.good('start', '--yes', '--no-import', '--assistants', 'claude'); text = self.good('brief'); self.assertIn('amounts are cents', text); self.assertIn('the export is CSV', text)

    def test_a_copy_of_a_project_that_was_cloned_again_does_not_take_them(self):
        source = self.repo.parent / 'source'; self.git('clone', '-q', str(self.repo), str(source)); app = self.repo.parent / 'app'
        with mock.patch.dict(os.environ, GIT_COMMITTER_DATE='2026-01-05T10:00:00+0000'): self.git('clone', '-q', str(source), str(app))
        self.go(app); self.good('start', '--yes', '--no-import', '--assistants', 'claude'); self.good('remember', 'amounts are cents'); os.chdir(self.repo); app.rename(app.with_name('gone')); self.git('clone', '-q', str(source), str(app))
        self.go(app); self.good('start', '--yes', '--no-import', '--assistants', 'claude'); self.assertIn('amounts are cents', self.good('brief')); copy = app.with_name('app-copy'); shutil.copytree(app, copy, symlinks=True); self.good('start', '--undo')
        with mock.patch.dict(os.environ, GIT_COMMITTER_DATE='2098-01-05T10:00:00+0000'): (copy / 'b.txt').write_text('b\n'); self.git('add', 'b.txt', cwd=copy); self.git('commit', '-qm', 'two', cwd=copy)
        log = copy / '.git/logs/HEAD'; log.write_text(log.read_text(encoding='utf-8').splitlines(True)[-1], encoding='utf-8')  # as `git gc` leaves it after three months
        self.go(copy); self.start('--no-import'); self.go(app); self.good('start', '--yes', '--no-import', '--assistants', 'claude'); self.assertIn('amounts are cents', self.good('brief'))

    def test_a_copy_does_not_take_them_when_the_original_has_no_setup_at_the_moment(self):
        for way in ('undo', 'clean'):
            for cloned in (False, True):
                with self.subTest(way=way, cloned=cloned):
                    app = self.repo.parent / f'app-{way}-{cloned}'; os.chdir(self.repo)
                    if cloned: self.git('clone', '-q', str(self.repo), str(app))
                    else: app.mkdir(); seeded_repo(app, 'main', {'a.txt': 'one\n'})
                    self.go(app); self.good('start', '--yes', '--no-import', '--assistants', 'claude'); self.good('remember', 'amounts are cents'); copy = app.with_name(app.name + '-copy'); shutil.copytree(app, copy, symlinks=True)
                    self.good('start', '--undo') if way == 'undo' else self.git('clean', '-fdxq')
                    self.go(copy); self.start('--no-import'); self.assertNotIn('amounts are cents', ''.join(self.run_ws('brief')[1:]))
                    self.go(app); self.good('start', '--yes', '--no-import', '--assistants', 'claude'); self.assertIn('amounts are cents', self.good('brief'))

    def test_the_notes_of_a_removed_worktree_follow_a_renamed_project(self):
        self.good('start', '--yes', '--no-import', '--assistants', 'claude'); tree = self.repo.with_name('tree'); self.git('worktree', 'add', '-q', '-b', 'feat/x', str(tree)); self.go(tree)
        self.good('start', '--yes', '--no-import', '--assistants', 'claude'); self.good('remember', 'saved in the worktree'); self.go(self.repo); self.git('worktree', 'remove', '--force', str(tree)); self.git('switch', '-q', 'feat/x')
        self.assertIn('saved in the worktree', self.good('brief')); os.chdir(self.repo.parent); renamed = self.repo.rename(self.repo.with_name('renamed')); self.go(renamed)
        self.good('start', '--yes', '--no-import'); self.assertIn('saved in the worktree', self.good('brief'))

    # ---- Git still sees a file
    def test_neither_a_shorter_log_nor_another_first_commit_makes_the_copy_the_original(self):
        """`git gc` drops old lines from Git's log of the copy, and an amended first commit is not in the original; the original was there before the notes."""
        for way in ('shorter log', 'amended'):
            with self.subTest(way):
                app = self.repo.parent / f'old-{way[:3]}'; os.chdir(self.repo)
                with mock.patch.dict(os.environ, GIT_COMMITTER_DATE='2026-01-05T10:00:00+0000'): self.git('clone', '-q', str(self.repo), str(app))
                self.go(app); self.good('start', '--yes', '--no-import', '--assistants', 'claude'); self.good('remember', 'amounts are cents'); copy = app.with_name(app.name + '-copy'); shutil.copytree(app, copy, symlinks=True)
                task = next(path for path in core.vault(repo_module._named_workspace(app)).glob('Tasks/*.md') if 'amounts are cents' in path.read_text(encoding='utf-8')); text = re.sub(r'(?m)^(claimed_at|updated): .*', r'\1: 2025-01-05T10:00:00+00:00', task.read_text(encoding='utf-8'))
                task.with_name('older.md').write_text(re.sub(r'(?m)^id: .*', 'id: older', re.sub(r'(?m)^repo: .*', 'repo: /srv/another', text)).replace('amounts are cents', 'the shop is blue'), encoding='utf-8')  # a note of another place says nothing about this one
                self.good('start', '--undo'); self.go(copy); (copy / 'b.txt').write_text('b\n'); self.git('add', 'b.txt')
                if way == 'amended': self.git('commit', '-q', '--amend', '-m', 'one, better')
                else: self.git('commit', '-qm', 'two'); self.git('reflog', 'expire', '--expire=2026-06-01', '--all'); self.assertEqual(self.git('log', '-g', '--oneline').count('\n'), 1)
                self.start('--no-import'); self.assertNotIn('amounts are cents', ''.join(self.run_ws('brief')[1:]))
                self.go(app); self.good('start', '--yes', '--no-import', '--assistants', 'claude'); self.assertIn('amounts are cents', self.good('brief'))

    def test_a_renamed_project_keeps_its_notes_when_the_old_place_gets_them_by_git_pull(self):
        source, app = self.repo, self.repo.parent / 'app'; self.git('clone', '-q', str(source), str(app)); self.go(app); self.good('start', '--yes', '--no-import', '--assistants', 'claude'); self.good('remember', 'amounts are cents')
        os.chdir(source); renamed = app.rename(app.with_name('renamed')); app.mkdir(); self.go(app); self.git('init', '-q'); self.git('pull', '-q', str(source), 'HEAD')
        self.go(renamed); self.good('start', '--yes', '--no-import'); self.assertIn('amounts are cents', self.good('brief'))
        self.go(app); self.assertEqual(self.start('--no-import', '--assistants', 'claude')[0], 2); self.assertEqual(self.open_files(), []); self.go(renamed); self.assertIn('amounts are cents', self.good('brief'))

    def test_a_decision_saved_after_the_first_commit_names_it(self):
        """`ws start` ran before that commit, so its claim names none; a renamed project is known by the commits in its notes."""
        for later in (True, False):
            with self.subTest(saved_after_the_commit=later):
                app = self.repo.parent / f'app-{later}'; app.mkdir(); self.go(app); self.git('init', '-q'); self.good('start', '--yes', '--no-import', '--assistants', 'claude'); self.good('remember', 'amounts are cents')
                claim = next((Path.home() / '.ai-dev-workspace' / app.name / '.ws/claims').glob('*.json')); self.assertNotIn('git_head', json.loads(claim.read_text(encoding='utf-8')))
                (app / 'one.txt').write_text('1\n'); self.git('add', 'one.txt', cwd=app); self.git('commit', '-qm', 'one', cwd=app); first = self.git('rev-parse', 'HEAD', cwd=app).strip()
                if later:
                    self.good('remember', 'the export is CSV'); self.assertEqual(json.loads(claim.read_text(encoding='utf-8'))['git_head'], first)
                    self.git('commit', '-q', '--allow-empty', '-m', 'two', cwd=app); self.good('remember', 'dates are UTC'); self.assertEqual(json.loads(claim.read_text(encoding='utf-8'))['git_head'], first)  # the one of the claim stays
                os.chdir(self.repo); renamed = app.rename(app.with_name(app.name + '-renamed')); app.mkdir(); self.git('init', '-q', cwd=app); (app / 'x.txt').write_text('x\n'); self.git('add', 'x.txt', cwd=app); self.git('commit', '-qm', 'another project', cwd=app)
                self.go(renamed); self.good('start', '--yes', '--no-import'); (self.assertIn if later else self.assertNotIn)('amounts are cents', self.good('brief'))

    def test_a_clone_at_the_old_place_that_was_connected_first_keeps_the_notes(self):
        source = self.repo.parent / 'source'; self.git('clone', '-q', str(self.repo), str(source)); app = self.repo.parent / 'app'
        with mock.patch.dict(os.environ, GIT_COMMITTER_DATE='2026-01-05T10:00:00+0000'): self.git('clone', '-q', str(source), str(app))
        self.go(app); self.good('start', '--yes', '--no-import', '--assistants', 'claude'); self.good('remember', 'amounts are cents'); os.chdir(self.repo); renamed = app.rename(app.with_name('renamed')); self.git('clone', '-q', str(source), str(app))
        self.go(app); self.good('start', '--yes', '--no-import', '--assistants', 'claude'); self.assertIn('amounts are cents', self.good('brief')); self.go(renamed); self.start('--no-import'); self.go(app); self.assertIn('amounts are cents', self.good('brief')); self.good('start', '--yes', '--no-import')

    def test_every_start_says_which_files_a_gitignore_takes_back_in(self):
        ignore = self.repo / '.gitignore'; self.good('start', '--yes', '--no-import', '--assistants', 'claude'); ignore.write_text('!.mcp.json\n!.codex/*\n', encoding='utf-8'); said = 'Git will see .mcp.json: your .gitignore takes it back in.'
        self.assertIn('?? .mcp.json', self.open_files()); self.assertIn(said, self.good('start', '--yes', '--no-import')); self.assertIn('Git will see .codex/', self.good('start', '--yes', '--no-import', '--assistants', 'claude,codex'))
        ignore.unlink(); everywhere = self.repo.parent / '.gitignore'; everywhere.write_text('!.mcp.json\n', encoding='utf-8'); self.git('config', 'core.excludesFile', str(everywhere))
        self.assertEqual(self.open_files(), []); self.assertNotIn('Git will see', self.good('start', '--yes', '--no-import'))  # the local list counts more than that file

    @unittest.skipIf(os.name == 'nt' or getattr(os, 'geteuid', lambda: 1)() == 0, 'needs a folder that cannot be written')
    def test_an_older_setup_is_renewed_when_the_exclude_file_cannot_be_written(self):
        self.good('start', '--yes', '--no-import', '--assistants', 'claude'); record, exclude = self.repo / '.ws-start.json', self.repo / '.git/info/exclude'; line = '/' + repo_module.TEMPORARY + '\n'
        state = json.loads(record.read_text(encoding='utf-8')); block = base64.b64decode(state['exclude_block']).decode(); state.update(kit_version='0.4.2', exclude_block=base64.b64encode(block.replace(line, '').encode()).decode())
        record.write_text(json.dumps(state), encoding='utf-8'); exclude.write_text(exclude.read_text(encoding='utf-8').replace(line, ''), encoding='utf-8'); exclude.parent.chmod(0o555)
        try: self.good('start', '--yes', '--no-import')
        finally: exclude.parent.chmod(0o755)
        self.assertEqual(self.open_files(), []); self.assertTrue(self.verdict().startswith('OK'), self.verdict()); self.good('start', '--yes', '--no-import'); self.good('start', '--undo'); self.assertEqual(self.open_files(), [])

    def test_a_list_that_somebody_edited_is_called_what_it_is(self):
        """Only the marks are gone: Git hides everything still. All lines are gone: they are missing, and nobody knows of a new `.git`."""
        self.good('start', '--yes', '--no-import', '--assistants', 'claude'); exclude = self.repo / '.git/info/exclude'; whole = exclude.read_text(encoding='utf-8')
        for marks in (('# ws:start',), ('# ws:start', '# /ws:start')):
            exclude.write_text(''.join(line for line in whole.splitlines(True) if not line.startswith(marks)), encoding='utf-8'); before = exclude.read_bytes()
            self.assertNotIn('are missing', self.run_ws('doctor', '--text')[1]); said = self.good('start', '--yes', '--no-import')
            self.assertNotIn('are missing', said); self.assertEqual(exclude.read_bytes(), before); self.assertEqual(self.open_files(), [])
        exclude.write_text('', encoding='utf-8'); said = self.good('start', '--yes', '--no-import'); self.assertIn(f'The lines that hide the setup files of ws are missing from {exclude}', said); self.assertNotIn('git init', said); self.assertEqual(self.open_files(), [])
        exclude.write_text('', encoding='utf-8'); os.chdir(self.repo.parent); renamed = self.repo.rename(self.repo.with_name('renamed')); self.go(renamed); code, out, err = self.run_ws('start', '--yes', '--no-import')
        self.assertEqual(code, 2, out + err); self.assertNotIn('has a new .git', err); self.assertIn(f'moved or copied, and the lines that hide the setup files of ws are missing from {renamed / ".git/info/exclude"}', err)

    def test_an_undo_that_kept_a_file_hides_it_again_after_a_new_git(self):
        self.good('start', '--yes', '--no-import', '--assistants', 'claude'); rule = self.repo / '.claude/rules/ai-dev-workspace.md'; whole = rule.read_bytes(); rule.write_bytes(whole + b'mine\n')
        code, _, err = self.run_ws('start', '--undo'); self.assertEqual(code, 2, err); self.assertEqual(self.open_files(), [])
        own = self.git('ls-files').split(); rmtree_owned(self.repo / '.git', self.repo); self.git('init', '-q'); self.git('add', *own); self.git('commit', '-qm', 'anew'); self.assertEqual(len(self.open_files()), 2)
        for _ in range(2):  # the step that `ws doctor` names
            code, _, err = self.run_ws('start', '--undo'); self.assertEqual(code, 2, err); self.assertEqual(self.open_files(), []); self.assertEqual((self.repo / '.git/info/exclude').read_text(encoding='utf-8').count('# ws:start:'), 1)
        rule.write_bytes(whole); self.good('start', '--undo'); self.assertEqual(self.open_files(), []); self.assertNotIn('ws:start', (self.repo / '.git/info/exclude').read_text(encoding='utf-8')); self.assertFalse(rule.exists())

    def test_own_files_with_such_a_name_stay(self):
        own = [self.repo / '.ws-tmp-notes.txt', self.repo / '.claude/.ws-tmp-settings.local.json']; own[1].parent.mkdir(); [p.write_text('mine', encoding='utf-8') for p in own]
        self.good('start', '--yes', '--no-import', '--assistants', 'claude'); [os.utime(p, (1, 1)) for p in own]; self.good('start', '--yes', '--no-import'); self.good('start', '--undo'); self.assertEqual([p.read_text(encoding='utf-8') for p in own], ['mine', 'mine'])

    def test_an_undo_after_a_stop_at_the_very_first_file_removes_what_is_left(self):
        run = subprocess.run([sys.executable, '-c', STOPPED, str(KIT), '.ws-start.json', 'start', '--yes', '--no-import', '--assistants', 'claude'], cwd=self.repo, capture_output=True, text=True, env=dict(os.environ)); self.assertEqual(run.returncode, 9, run.stderr)
        self.assertEqual(len(list(self.repo.rglob('.ws-tmp-*'))), 1); self.assertEqual(self.run_ws('start', '--undo')[0], 2); self.assertEqual((list(self.repo.rglob('.ws-tmp-*')), self.open_files()), ([], []))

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
