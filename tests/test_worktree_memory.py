"""All worktrees of one repository share one private workspace, and nothing else does."""
import json
import os
import shlex
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from ws import core
import test_start
import test_worktree_branch
git = test_worktree_branch.git


class SharedMemory(unittest.TestCase):
    setUp = test_start.StartTests.setUp

    def ws_proc(self, cwd, *args):
        env = dict(os.environ, WS_OFFLINE='1')
        env.pop('WS_ROOT', None)
        r = subprocess.run([sys.executable, str(core.KIT / 'bin/ws'), *args], cwd=cwd, env=env, capture_output=True,
                           encoding='utf-8', stdin=subprocess.DEVNULL)
        return r.returncode, r.stdout, r.stderr

    def ok(self, cwd, *args):
        code, out, err = self.ws_proc(cwd, *args)
        self.assertEqual(code, 0, f'{args}: {out}{err}')
        return out + err

    def started(self):
        self.ok(self.repo, 'start', '--yes', '--no-import')
        self.ok(self.repo, 'remember', 'Main decision: use sqlite')
        self.root = Path(json.loads((self.repo / '.ws-start.json').read_text(encoding='utf-8'))['workspace'])
        self.main = git(self.repo, 'symbolic-ref', '--short', 'HEAD').strip()
        return Path(self.tmp.name).resolve() / 'side wt'

    def worktree(self, path, branch='feature-b'):
        git(self.repo, 'worktree', 'add', '-q', str(path), '-b', branch)
        return path

    def task(self, branch):
        return [t for t in core.task_list(self.root) if t['branch'] == branch]

    def text(self, task_id):
        return core.task_path(self.root, task_id).read_text(encoding='utf-8')

    def workspaces(self):
        return sorted(p.name for p in (Path.home() / '.ai-dev-workspace').iterdir())

    def refused(self, cwd):
        before = {p.name: p.read_bytes() for p in (self.root / 'vault/Tasks').glob('*.md')}
        for args in (['brief'], ['remember', 'forged'], ['resume']):
            code, out, err = self.ws_proc(cwd, *args)
            self.assertNotEqual(code, 0, f'{args}: {out}')
            self.assertNotIn('use sqlite', out + err)
        self.assertEqual({p.name: p.read_bytes() for p in (self.root / 'vault/Tasks').glob('*.md')}, before)

    # reading and saving
    def test_unstarted_sibling_reads_and_saves_on_its_own_branch(self):
        wt = self.worktree(self.started())
        for args in (['brief'], ['status'], ['doctor'], ['resume']):
            self.ok(wt, *args)
        self.ok(wt, 'remember', 'Side decision')
        self.ok(wt, 'checkpoint', '--status', 'in_progress', '--next', 'side next')
        side, main = self.task('feature-b'), self.task(self.main)
        self.assertEqual((len(side), len(main)), (1, 1))
        self.assertIn('Side decision', self.text(side[0]['id']))
        self.assertNotIn('Side', self.text(main[0]['id']))
        out = self.ok(wt, 'brief')
        self.assertIn('side next', out)
        self.assertNotIn('use sqlite', out)
        self.assertIn('use sqlite', self.ok(self.repo, 'brief'))
        self.assertEqual(self.workspaces(), [self.repo.name])

    def test_setup_made_in_a_worktree_serves_the_main_checkout(self):
        wt = self.worktree(Path(self.tmp.name).resolve() / 'first')
        self.ok(wt, 'start', '--yes', '--no-import')
        self.ok(wt, 'brief')
        self.ok(self.repo, 'brief')

    def test_symlinked_parent_and_subfolder(self):
        if os.name == 'nt': self.skipTest('symlinks need a privilege on Windows')
        wt = self.worktree(self.started())
        (wt / 'sub dir').mkdir()
        link = Path(self.tmp.name) / 'alias'
        link.symlink_to(wt)
        self.ok(link / 'sub dir', 'brief')

    # start and undo
    def test_start_joins_the_same_workspace_and_undo_removes_only_that_folder(self):
        wt = self.worktree(self.started())
        preview = self.ok(wt, 'start', '--dry-run', '--no-import')
        self.assertIn(f'private workspace {self.root}', preview)
        self.assertIn(f'({self.repo.resolve()}) uses this workspace', preview)
        self.assertNotIn(str(wt), core.config(self.root)['repos'])
        self.ok(wt, 'start', '--yes', '--no-import')
        self.assertEqual(json.loads((wt / '.ws-start.json').read_text(encoding='utf-8'))['workspace'], str(self.root))
        self.assertEqual(self.workspaces(), [self.repo.name])
        for name in ('.claude/rules/ai-dev-workspace.md', '.claude/settings.local.json', '.codex/hooks.json'):
            self.assertEqual((wt / name).is_file(), (self.repo / name).is_file(), name)
        self.assertTrue((wt / '.claude/rules/ai-dev-workspace.md').is_file())
        self.assertFalse((wt / 'CLAUDE.local.md').exists())
        self.assertIn('Already set up', self.ok(wt, 'start', '--yes'))
        for folder, other in ((wt, self.repo), (self.repo, wt)):
            code, out, err = self.ws_proc(folder, 'start', '--undo', '--delete-memory', '--yes')
            self.assertNotEqual(code, 0)
            self.assertIn('Another repo is still wired', err)
        self.ok(wt, 'start', '--undo')
        self.assertFalse((wt / '.ws-start.json').exists())
        self.assertTrue((self.repo / '.ws-start.json').exists())
        self.assertEqual(git(self.repo, 'status', '--porcelain'), '')
        self.assertEqual(git(wt, 'status', '--porcelain'), '')
        self.ok(self.repo, 'brief')
        self.ok(wt, 'brief')
        self.ok(wt, 'start', '--workspace', str(self.root), '--yes', '--no-import')  # the printed reconnect command
        self.ok(self.repo, 'start', '--undo')
        self.ok(wt, 'remember', 'still works')
        self.assertIn('use sqlite', self.ok(wt, 'search', 'sqlite'))

    def test_older_separate_workspace_is_kept_and_named(self):
        wt = self.worktree(self.started())
        own = Path.home() / '.ai-dev-workspace' / 'old-side'
        core.init(own, 'old-side', repos=[str(wt)], clients=[])  # what 0.4.1 left behind
        os.rename(own, own.parent / wt.name)
        own = (own.parent / wt.name).resolve()
        first = self.ok(wt, 'start', '--yes', '--no-import')
        second = self.ok(wt, 'start', '--yes')
        for out in (first, second):
            line = [l for l in out.splitlines() if 'keeps its own memory' in l]
            self.assertEqual(len(line), 1, out)
            self.assertIn(str(own), line[0])
            self.assertIn(str(self.root), line[0])
            self.assertIn('  ws start --workspace ', out)
        self.assertIn('  ws start --undo\n', second)
        self.ok(wt, 'start', '--undo')
        self.ok(wt, 'start', '--workspace', str(self.root), '--yes', '--no-import')
        self.assertTrue((own / 'workspace.json').is_file())
        self.assertEqual(json.loads((wt / '.ws-start.json').read_text(encoding='utf-8'))['workspace'], str(self.root))

    def test_another_explicit_workspace_is_still_refused_or_separate(self):
        wt = self.worktree(self.started())
        other = Path(self.tmp.name) / 'foreign'
        core.init(other, 'foreign', clients=[])
        code, _, err = self.ws_proc(wt, 'start', '--workspace', str(other), '--yes', '--no-import')
        self.assertNotEqual(code, 0)
        self.assertIn('belongs elsewhere', err)

    # trust
    def test_handmade_git_file_and_copied_folder_are_refused(self):
        wt = self.worktree(self.started())
        fake = Path(self.tmp.name) / 'fake'
        fake.mkdir()
        (fake / '.git').write_text(f'gitdir: {self.repo.resolve() / ".git"}\n', encoding='utf-8')
        self.refused(fake)
        copy = Path(self.tmp.name) / 'copy'
        copy.mkdir()
        shutil.copy(wt / '.git', copy / '.git')
        self.refused(copy)
        code, _, _ = self.ws_proc(copy, 'start', '--yes', '--no-import', '--workspace', str(self.root))
        self.assertNotEqual(code, 0)

    def test_repository_claiming_a_shared_common_dir_is_refused(self):
        wt = self.worktree(self.started())
        for where in (Path(self.tmp.name) / 'claims', wt / 'claims'):
            subprocess.run(['git', 'init', '-q', str(where)], check=True)
            (where / '.git' / 'commondir').write_text(str(self.repo.resolve() / '.git') + '\n', encoding='utf-8')
            self.refused(where)

    def test_nested_repository_and_submodule_outside_the_main_checkout_are_refused(self):
        wt = self.worktree(self.started())
        nested = wt / 'nested'
        subprocess.run(['git', 'init', '-q', str(nested)], check=True)
        self.refused(nested)
        source = Path(self.tmp.name) / 'library'
        subprocess.run(['git', 'init', '-q', str(source)], check=True)
        git(source, '-c', 'user.name=t', '-c', 'user.email=t@example.com', 'commit', '-q', '--allow-empty', '-m', 'x')
        git(wt, '-c', 'protocol.file.allow=always', 'submodule', 'add', '-q', str(source), 'module')
        self.refused(wt / 'module')

    def test_removed_worktree_path_reused_by_another_repository_is_refused(self):
        wt = self.worktree(self.started())
        shutil.rmtree(wt, onerror=_writable)  # registration stays behind
        subprocess.run(['git', 'init', '-q', str(wt)], check=True)
        self.refused(wt)

    # two sessions
    def test_claims_on_one_branch_do_not_block_the_other(self):
        wt = self.worktree(self.started())
        a = subprocess.Popen([sys.executable, str(core.KIT / 'bin/ws'), 'remember', 'parallel main'], cwd=self.repo, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        b = subprocess.Popen([sys.executable, str(core.KIT / 'bin/ws'), 'remember', 'parallel side'], cwd=wt, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        for p in (a, b):
            _, err = p.communicate(timeout=60)
            self.assertEqual(p.returncode, 0, err)
        self.assertIn('parallel side', self.text(self.task('feature-b')[0]['id']))
        self.assertIn('parallel main', self.text(self.task(self.main)[0]['id']))

    def test_branchless_work_on_the_main_checkout_does_not_block_a_worktree(self):
        wt = self.worktree(self.started())
        core.task_new(self.root, 'open-main', 'open work', repo=str(self.repo.resolve()))
        path = core.task_path(self.root, 'open-main')
        core.atomic_write(path, core.set_meta(core.read_exact(path), {'status': 'in_progress'}))
        self.ok(wt, 'checkpoint', '--status', 'in_progress', '--next', 'side next')

    # edge cases
    def test_branch_task_follows_its_branch_into_a_worktree_and_back(self):
        wt = self.started()
        git(self.repo, 'switch', '-q', '-c', 'feature-b')
        self.ok(self.repo, 'remember', 'Begun in main checkout')
        task = self.task('feature-b')[0]['id']
        git(self.repo, 'switch', '-q', self.main)
        git(self.repo, 'worktree', 'add', '-q', str(wt), 'feature-b')
        self.assertIn('Begun in main checkout', self.ok(wt, 'brief'))
        self.ok(wt, 'remember', 'Continued in worktree')
        self.assertEqual([t['id'] for t in self.task('feature-b')], [task])
        for again in (wt, wt.parent / 'moved here'):
            git(self.repo, 'worktree', 'remove', '--force', str(wt))
            self.assertIn('use sqlite', self.ok(self.repo, 'brief'))  # the removed worktree's task stays off this branch
            git(self.repo, 'worktree', 'add', '-q', str(again), 'feature-b')
            self.assertIn('Continued in worktree', self.ok(again, 'brief'))
            self.ok(again, 'remember', 'again in ' + again.name)
            self.assertEqual([t['id'] for t in self.task('feature-b')], [task])

    def test_detached_head(self):
        wt = self.started()
        git(self.repo, 'worktree', 'add', '-q', '--detach', str(wt))
        out = self.ok(wt, 'brief')
        self.assertNotIn('use sqlite', out)
        code, _, err = self.ws_proc(wt, 'start', '--yes')
        self.assertNotEqual(code, 0)
        self.assertIn('detached HEAD', err)

    def test_bare_repository(self):
        base = Path(self.tmp.name).resolve()
        bare = base / 'bare.git'
        git(self.repo, '-c', 'user.name=t', '-c', 'user.email=t@example.com', 'commit', '-q', '--allow-empty', '-m', 'x')
        subprocess.run(['git', 'clone', '-q', '--bare', str(self.repo), str(bare)], check=True)
        one, two = base / 'one', base / 'two'
        git(bare, 'worktree', 'add', '-q', '-b', 'one', str(one))
        git(bare, 'worktree', 'add', '-q', '-b', 'two', str(two))
        self.ok(one, 'start', '--yes', '--no-import')
        self.ok(two, 'brief')
        self.ok(two, 'start', '--yes', '--no-import')
        self.assertEqual(self.workspaces(), ['one'])

    def test_moved_main_checkout_is_named_not_replaced(self):
        wt = self.worktree(self.started())
        moved = self.repo.parent / 'moved main'
        os.chdir(self.tmp.name)
        os.rename(self.repo, moved)
        git(moved, 'worktree', 'repair', str(wt))
        for args in (['brief'], ['start', '--yes', '--no-import']):
            code, _, err = self.ws_proc(wt, *args)
            self.assertNotEqual(code, 0)
            self.assertIn(str(moved.resolve()), err)
        self.assertEqual(len(self.workspaces()), 1)
        self.ok(moved, 'start', '--yes', '--no-import')
        self.ok(wt, 'brief')

    def test_git_missing(self):
        wt = self.worktree(self.started())
        empty = Path(self.tmp.name) / 'nobin'
        empty.mkdir()
        old = os.environ['PATH']
        os.environ['PATH'] = str(empty)
        try: code, _, err = self.ws_proc(wt, 'brief')
        finally: os.environ['PATH'] = old
        self.assertEqual(code, 2)
        self.assertIn('No workspace.json', err)

    # one branch is one task, however many folders hold it
    def test_same_branch_checked_out_twice_keeps_one_task(self):
        self.started()
        git(self.repo, '-c', 'user.name=t', '-c', 'user.email=t@example.com', 'commit', '-q', '--allow-empty', '-m', 'x')
        same = Path(self.tmp.name).resolve() / 'same'
        git(self.repo, 'worktree', 'add', '-q', '--force', str(same), self.main)
        self.assertIn('use sqlite', self.ok(same, 'brief'))
        self.ok(same, 'start', '--yes', '--no-import')
        self.assertIn('use sqlite', self.ok(same, 'brief'))
        self.ok(same, 'remember', 'from the second folder')
        self.assertEqual(len(self.task(self.main)), 1)
        self.assertEqual(len(core.task_list(self.root)), 1)
        self.assertIn('from the second folder', self.ok(self.repo, 'brief'))
        self.ok(self.repo, 'check', '--next', 'ship', '--', sys.executable, '-c', 'pass')
        self.assertIn('still current', self.ok(self.repo, 'brief'))
        out = self.ok(same, 'brief')
        self.assertNotIn('still current', out)
        self.assertIn('another checkout', out)

    def test_switch_commands_are_one_per_line_and_work(self):
        if os.name == 'nt': self.skipTest('the printed commands are PowerShell there')
        wt = self.worktree(self.started())
        own = Path.home() / '.ai-dev-workspace' / wt.name
        core.init(own, 'old', repos=[str(wt)], clients=[])
        out = self.ok(wt, 'start', '--yes', '--no-import')
        self.assertNotIn('&&', out)
        lines = out.splitlines()
        first = next(n for n, line in enumerate(lines) if 'To switch' in line) + 1
        commands = [shlex.split(line) for line in lines[first:first + 3]]
        self.assertEqual([c[:2] for c in commands], [['cd', str(wt)], ['ws', 'start'], ['ws', 'start']])
        self.assertEqual(commands[1], ['ws', 'start', '--undo'])
        for command in commands[1:]:
            self.ok(wt, *command[1:], '--yes')
        self.assertEqual(json.loads((wt / '.ws-start.json').read_text(encoding='utf-8'))['workspace'], str(self.root))

    def test_removed_worktree_blocks_deletion_and_names_the_next_step(self):
        wt = self.worktree(self.started())
        self.ok(wt, 'start', '--yes', '--no-import')
        git(self.repo, 'worktree', 'remove', '--force', str(wt))
        code, _, err = self.ws_proc(self.repo, 'start', '--undo', '--delete-memory', '--yes')
        self.assertNotEqual(code, 0)
        for part in ('cannot be inspected', str(wt), str(self.root / 'workspace.json'), '"repos"', 'ws start --undo --delete-memory'):
            self.assertIn(part, err)
        cfg = core.config(self.root)
        cfg['repos'] = [r for r in cfg['repos'] if r != str(wt)]
        core.atomic_write(self.root / 'workspace.json', json.dumps(cfg) + '\n')
        self.ok(self.repo, 'start', '--undo', '--delete-memory', '--yes')

    def test_worktree_never_starts_an_empty_folder_as_new_memory(self):
        wt = self.worktree(self.started())
        empty = Path(self.tmp.name).resolve() / 'empty'
        empty.mkdir()
        code, _, err = self.ws_proc(wt, 'start', '--workspace', str(empty), '--yes', '--no-import')
        self.assertNotEqual(code, 0)
        self.assertIn(str(self.root), err)
        self.assertIn('was not set up', err)
        self.assertEqual(list(empty.iterdir()), [])
        (Path.home() / '.ai-dev-workspace' / wt.name).mkdir()
        self.ok(wt, 'start', '--yes', '--no-import')  # an empty default folder is passed over
        self.assertEqual(json.loads((wt / '.ws-start.json').read_text(encoding='utf-8'))['workspace'], str(self.root))

    # freshness
    def test_a_pass_in_one_worktree_is_not_current_in_another(self):
        wt = self.started()
        git(self.repo, 'switch', '-q', '-c', 'feature-b')
        git(self.repo, '-c', 'user.name=t', '-c', 'user.email=t@example.com', 'commit', '-q', '--allow-empty', '-m', 'x')
        self.ok(self.repo, 'remember', 'checked work')
        self.ok(self.repo, 'check', '--', sys.executable, '-c', 'pass')
        self.assertIn('still current', self.ok(self.repo, 'brief'))
        git(self.repo, 'switch', '-q', self.main)
        git(self.repo, 'worktree', 'add', '-q', str(wt), 'feature-b')
        (wt / 'change.txt').write_text('different', encoding='utf-8')
        out = self.ok(wt, 'brief')
        self.assertNotIn('still current', out)
        self.assertIn('another checkout', out)


def _writable(function, path, _):
    os.chmod(path, 0o700)
    function(path)


if __name__ == '__main__':
    unittest.main()
