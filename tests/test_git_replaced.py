"""`.git` was deleted or replaced after `ws start`: the lines that hide the setup files from Git went with it."""
import base64
import json
import os
import shlex
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock
from test_start_repair import StartRepairTests as Setup
from testutil import rmtree_owned, seeded_repo
from ws import core, repo as repo_module

WS = Path(__file__).resolve().parents[1] / 'bin/ws'


class GitReplacedTests(Setup):
    def git(self, *args):
        return subprocess.run(['git', '-c', 'user.name=fixture', '-c', 'user.email=fixture@example.invalid', *args], cwd=self.repo,
                              check=True, capture_output=True, encoding='utf-8').stdout

    def open_files(self):
        """Files of the setup that `git add -A` would take."""
        return [name for name in self.git('ls-files', '--others', '--exclude-standard').splitlines() if name != 'AGENTS.md']

    @property
    def exclude(self): return self.repo / '.git/info/exclude'

    def drop_git(self): rmtree_owned(self.repo / '.git', self.repo)

    def replace_git(self):
        self.assertEqual(self.start('--assistants', 'claude,codex')[0], 0)
        self.assertEqual(self.open_files(), [])
        self.drop_git()
        seeded_repo(self.repo, 'feature/synthetic', {'AGENTS.md': 'User rules remain.\n'})
        self.assertIn('.ws-start.json', self.open_files())

    def printed(self, err):
        """The command that `ws start` prints for files Git tracks, as a shell reads it."""
        return shlex.split(next(line for line in err.splitlines() if ' --cached ' in line))

    def test_start_hides_the_setup_files_again_and_says_so_once(self):
        self.replace_git()
        before = self.exclude.read_bytes()
        code, out, err = self.start()
        self.assertEqual((code, self.open_files()), (0, []), out + err)
        self.assertEqual(sum('Git no longer hides' in line for line in err.splitlines()), 1, err)
        self.assertNotIn('--cached', err)
        self.assertTrue(self.exclude.read_bytes().startswith(before))
        after = self.exclude.read_bytes()
        self.assertEqual(after.count(b'# ws:start:'), 1)
        code, out, err = self.start()
        self.assertEqual((code, self.exclude.read_bytes()), (0, after))
        self.assertNotIn('Git no longer hides', err)

    def test_a_git_folder_without_an_exclude_file_gets_one(self):
        self.replace_git()
        shutil.rmtree(self.repo / '.git/info')
        code, out, err = self.start()
        self.assertEqual((code, self.open_files()), (0, []), out + err)

    def test_another_assistant_can_be_added_afterwards(self):
        self.replace_git()
        code, out, err = self.start('--assistants', 'claude,codex,cursor')
        self.assertEqual((code, self.open_files()), (0, []), out + err)

    def test_undo_takes_the_setup_out_and_leaves_the_new_exclude_file_alone(self):
        self.replace_git()
        before = self.exclude.read_bytes()
        code, out, err = self.run_ws('start', '--undo', '--yes')
        self.assertEqual((code, self.open_files(), self.exclude.read_bytes()), (0, [], before), out + err)
        self.assertFalse((self.repo / '.ws-start.json').exists())

    def test_undo_after_start_has_put_the_block_back(self):
        self.replace_git()
        before = self.exclude.read_bytes()
        self.assertEqual(self.start()[0], 0)
        code, out, err = self.run_ws('start', '--undo', '--yes')
        self.assertEqual((code, self.open_files(), self.exclude.read_bytes()), (0, [], before), out + err)

    def test_a_preview_and_a_no_write_nothing(self):
        self.replace_git()
        before, names = self.exclude.read_bytes(), self.open_files()
        code, out, err = self.run_ws('start', '--dry-run')
        self.assertIn('Git no longer hides', err)
        self.assertIn('Already set up', out)  # the rest of the preview still comes
        with mock.patch('builtins.input', return_value='n'), mock.patch('sys.stdin.isatty', return_value=True): self.run_ws('start')
        self.assertEqual((self.exclude.read_bytes(), self.open_files()), (before, names))

    def test_an_interrupted_setup_is_finished_there_with_one_plan(self):
        self.replace_git()
        link = self.repo / '.ws-start.json'
        link.write_text(json.dumps({**json.loads(link.read_text(encoding='utf-8')), 'complete': False}), encoding='utf-8')
        code, out, err = self.start()
        self.assertEqual((code, self.open_files(), self.exclude.read_bytes().count(b'# ws:start:')), (0, [], 1), out + err)
        self.assertIn('Setup was interrupted', err)
        self.assertNotIn('Git no longer hides', err)

    def test_a_block_that_somebody_changed_stays_as_it_is(self):
        self.assertEqual(self.start('--assistants', 'claude')[0], 0)
        changed = self.exclude.read_bytes().replace(b'/.mcp.json\n', b'')
        self.exclude.write_bytes(changed)
        self.start()
        self.assertEqual(self.exclude.read_bytes(), changed)

    def test_files_in_a_commit_stay_there_and_the_printed_command_takes_them_out_from_any_folder(self):
        self.addCleanup(os.chdir, self.repo)
        self.repo = self.repo.with_name('my project'); below = self.repo / 'sub'; below.mkdir(parents=True); os.chdir(below)
        seeded_repo(self.repo, 'feature/synthetic', {'AGENTS.md': 'User rules remain.\n'})
        self.replace_git()
        self.git('add', '-A'); self.git('commit', '-qm', 'everything')
        tracked = set(self.git('ls-files').splitlines())
        code, out, err = self.start()
        self.assertEqual((code, set(self.git('ls-files').splitlines())), (0, tracked), out + err)
        subprocess.run(self.printed(err), cwd=below, check=True, capture_output=True)
        self.assertEqual((self.git('ls-files').split(), self.open_files()), (['AGENTS.md'], []))
        self.assertTrue(all((self.repo / name).is_file() for name in tracked))
        self.git('commit', '-qm', 'without them')
        self.assertNotIn('--cached', self.start()[2])

    def test_a_file_you_had_before_is_named_too_because_our_entry_is_in_it(self):
        (self.repo / '.mcp.json').write_text('{"mcpServers": {"mine": {"command": "mine"}}}\n', encoding='utf-8')
        self.replace_git()
        self.git('add', '-A'); self.git('commit', '-qm', 'everything')
        self.assertIn('.mcp.json', self.printed(self.start()[2]))
        self.assertIn('mine', (self.repo / '.mcp.json').read_text(encoding='utf-8'))

    def test_a_no_says_nothing_about_a_finished_setup(self):
        self.replace_git()
        with mock.patch('builtins.input', return_value='n'), mock.patch('sys.stdin.isatty', return_value=True):
            self.assertNotIn('Already set up', self.run_ws('start')[1])

    def test_doctor_names_the_project_and_ws_start(self):
        self.replace_git()
        code, out, err = self.run_ws('doctor', '--text')
        first = out.splitlines()[0]
        self.assertIn(f'Git no longer hides the setup files of ws in {self.repo.resolve()}', first)
        self.assertIn('`ws start`', first)
        self.start()
        self.assertNotIn('Git no longer hides', self.run_ws('doctor', '--text')[1])

    def test_doctor_is_quiet_while_a_project_has_no_git_folder(self):
        self.assertEqual(self.start('--assistants', 'claude')[0], 0)
        root = self.home / '.ai-dev-workspace/repo'
        self.drop_git()
        code, out, err = self.run_ws('--workspace-root', str(root), 'doctor', '--text')
        self.assertNotIn('Git no longer hides', out)
        self.assertNotIn('Traceback', err)

    def test_a_linked_worktree_gets_its_own_lines_back_in_the_shared_file(self):
        self.assertEqual(self.start('--assistants', 'claude')[0], 0)
        main, shared, clean = self.repo, self.exclude, b'# my own line\n'
        linked = main.with_name('linked')
        self.git('worktree', 'add', '-q', '-b', 'side', str(linked))
        self.addCleanup(os.chdir, main)
        self.repo = linked; os.chdir(linked)
        self.assertEqual(self.start('--assistants', 'claude')[0], 0)
        both = shared.read_bytes()
        shared.write_bytes(clean)
        self.assertIn('.ws-start.json', self.open_files())
        code, out, err = self.start()
        self.assertEqual((code, self.open_files()), (0, []), out + err)
        self.repo = main; os.chdir(main)
        code, out, err = self.start()
        self.assertEqual((code, self.open_files()), (0, []), out + err)
        self.assertEqual((shared.read_bytes().count(b'# ws:start:'), both.count(b'# ws:start:')), (2, 2))
        self.assertTrue(shared.read_bytes().startswith(clean))

    def test_doctor_stays_clean_with_a_worktree_that_points_to_nothing(self):
        self.assertEqual(self.start('--assistants', 'claude')[0], 0)
        main = self.repo; self.repo = main.with_name('linked'); self.addCleanup(os.chdir, main)
        subprocess.run(['git', 'worktree', 'add', '-q', '-b', 'side', str(self.repo)], cwd=main, check=True)
        os.chdir(self.repo); self.assertEqual(self.start('--assistants', 'claude')[0], 0)
        self.repo = main; os.chdir(main); self.drop_git()
        seeded_repo(main, 'feature/synthetic', {'b.py': 'b = 1\n'})
        done = subprocess.run([sys.executable, str(WS), 'doctor', '--text'], cwd=main, capture_output=True, encoding='utf-8')  # with the errors of Git itself
        self.assertIn(f'the setup files of ws in {main.resolve()}. Next', done.stdout.splitlines()[0])
        self.assertEqual((done.returncode, done.stderr), (0, ''))

    def test_a_submodule_gets_them_back_in_its_own_place(self):
        parent = self.repo
        inner = parent.with_name('inner'); seeded_repo(inner, 'main', {'i.py': 'i = 1\n'})
        self.git('-c', 'protocol.file.allow=always', 'submodule', '--quiet', 'add', str(inner), 'part')
        self.repo = parent / 'part'; self.addCleanup(os.chdir, parent); os.chdir(self.repo)
        self.assertEqual(self.start('--assistants', 'claude')[0], 0)
        own = parent / '.git/modules/part/info/exclude'
        self.assertIn(b'# ws:start:', own.read_bytes())
        own.write_bytes(b''); outer = (parent / '.git/info/exclude').read_bytes()
        code, out, err = self.start()
        self.assertEqual((code, self.open_files()), (0, []), out + err)
        self.assertEqual((own.read_bytes().count(b'# ws:start:'), (parent / '.git/info/exclude').read_bytes()), (1, outer))
        # As a repository of its own it has another exclude file. `ws start` does not repair that, so doctor does not send anybody there.
        (self.repo / '.git').unlink(); seeded_repo(self.repo, 'main', {'i.py': 'i = 2\n'})
        self.assertNotIn('Git no longer hides', self.run_ws('doctor', '--text')[1])
        self.assertNotIn('moved or copied', self.start()[2])  # it was neither, and undo does not work there

    @unittest.skipIf(os.name == 'nt' or not hasattr(os, 'geteuid') or os.geteuid() == 0, 'needs a folder this user cannot write')
    def test_a_read_only_info_folder_ends_with_a_message(self):
        self.replace_git()
        before, info = self.exclude.read_bytes(), self.exclude.parent
        info.chmod(0o500); self.addCleanup(info.chmod, 0o700)
        code, out, err = self.start()
        self.assertNotEqual(code, 0, out + err)
        self.assertNotIn('Traceback', err)
        self.assertIn('info', err.splitlines()[-1])
        self.assertEqual(self.exclude.read_bytes(), before)

    def test_a_copy_with_a_new_history_never_gets_the_notes_of_the_first_project(self):
        self.assertEqual(self.start('--assistants', 'claude')[0], 0)
        self.assertEqual(self.run_ws('remember', 'Old project: prices are cents')[0], 0)
        listed = (self.home / '.ai-dev-workspace/repo/workspace.json').read_bytes()
        first, self.repo = self.repo, self.repo.with_name('next')
        shutil.copytree(first, self.repo); self.drop_git(); os.chdir(self.repo); self.addCleanup(os.chdir, first)
        seeded_repo(self.repo, 'feature/synthetic', {'b.py': 'next = 1\n'})
        for how in ('--dry-run', '--yes'):
            code, out, err = self.run_ws('start', how)
            self.assertEqual(code, 2, out + err)
            self.assertIn('moved or copied and has a new .git', err)
        self.assertEqual((self.home / '.ai-dev-workspace/repo/workspace.json').read_bytes(), listed)
        self.assertEqual(self.run_ws('start', '--undo', '--yes')[0], 0)
        self.assertEqual(self.start('--assistants', 'claude')[0], 0)
        self.assertNotIn('Old project', self.run_ws('brief')[1])
        os.chdir(first)
        self.assertIn('Old project', self.run_ws('brief')[1])

    def test_a_renamed_folder_with_a_new_history_gets_a_way_out_that_works(self):
        self.assertEqual(self.start('--assistants', 'claude')[0], 0)
        self.assertEqual(self.run_ws('remember', 'Old project: prices are cents')[0], 0)
        root = self.home / '.ai-dev-workspace/repo'; notes = sorted((p, p.read_bytes()) for p in (root / 'vault/Tasks').glob('*.md'))
        os.chdir(self.home); self.addCleanup(os.chdir, self.home)
        old, self.repo = self.repo, self.repo.with_name('renamed'); old.rename(self.repo); os.chdir(self.repo)
        self.drop_git(); seeded_repo(self.repo, 'feature/synthetic', {'b.py': 'next = 1\n'})
        code, out, err = self.start()
        self.assertEqual(code, 2, out + err)
        self.assertNotIn('restore the recorded block', err)
        self.assertIn('`ws start --undo`, then `ws start`', err)
        self.assertIn(str(root.resolve()), err)
        self.assertEqual(self.run_ws('start', '--undo', '--yes')[0], 0)
        self.assertEqual((self.start('--assistants', 'claude')[0], self.open_files()), (0, []))
        self.assertNotIn('Old project', self.run_ws('brief')[1])
        self.assertEqual(sorted((p, p.read_bytes()) for p in (root / 'vault/Tasks').glob('*.md')), notes)

    def test_a_setup_stopped_before_it_wrote_the_block_is_finished_after_a_rename(self):
        self.assertEqual(self.start('--assistants', 'claude')[0], 0)
        link = self.repo / '.ws-start.json'; state = json.loads(link.read_text(encoding='utf-8'))
        before = self.exclude.read_bytes().replace(base64.b64decode(state['exclude_block']), b'')
        self.exclude.write_bytes(before)
        link.write_text(json.dumps({**state, 'complete': False, 'exclude_before': base64.b64encode(before).decode()}), encoding='utf-8')
        os.chdir(self.home); self.addCleanup(os.chdir, self.home)
        self.repo = self.repo.rename(self.repo.with_name('renamed')); os.chdir(self.repo)
        code, out, err = self.start()
        self.assertEqual((code, self.open_files()), (0, []), out + err)

    def test_only_undo_goes_on_without_the_block(self):
        self.replace_git()
        state = repo_module.load(self.repo)
        self.assertEqual(repo_module.exclusions(self.repo, state, gone_ok=True)[1], b'')
        with self.assertRaisesRegex(core.WsError, 'exclude block changed'): repo_module.exclusions(self.repo, state)

    def test_doctor_reads_a_damaged_record_as_before(self):
        self.assertEqual(self.start('--assistants', 'claude')[0], 0)
        link = self.repo / '.ws-start.json'; state = json.loads(link.read_text(encoding='utf-8'))
        for broken in (None, '', 'no base64!'):
            with self.subTest(block=broken):
                link.write_text(json.dumps({**state, 'exclude_block': broken}), encoding='utf-8')
                code, out, err = self.run_ws('doctor', '--text')
                self.assertEqual((code, 'Git no longer hides' in out), (0, False), out + err)


for name in [n for n in dir(Setup) if n.startswith('test_')]: setattr(GitReplacedTests, name, None)  # their own file runs those
del Setup
