"""All worktrees of one repository share one private workspace, and nothing else does."""
import json
import os
import shlex
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock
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

    def test_brief_names_the_folder_of_a_moved_worktree(self):
        side = self.worktree(self.started())
        self.ok(side, 'remember', 'Side decision: keep the cache')
        task = self.task('feature-b')[0]['id']
        moved = side.with_name('moved wt')
        git(self.repo, 'worktree', 'move', str(side), str(moved))
        record = core.task_path(self.root, task).read_bytes()

        def repo_line(cwd):
            here = Path.cwd(); os.chdir(cwd)
            try: text = core.brief(self.root, task)
            finally: os.chdir(here)
            return next(line for line in text.splitlines() if line.startswith('Repo:'))

        self.assertTrue(repo_line(moved).endswith('moved wt'), repo_line(moved))
        self.assertTrue(repo_line(self.repo).endswith('side wt'), repo_line(self.repo))  # not used from here: the saved folder stays
        self.assertEqual(core.task_path(self.root, task).read_bytes(), record)

    def alone(self, *names):
        """Worktrees that were each set up by themselves in one workspace, then moved with git; (old, new) paths."""
        base = Path(self.tmp.name).resolve(); pairs = []; root = None
        for name in names:
            side = self.worktree(base / f'{name} old', name)
            self.ok(side, 'start', '--yes', '--no-import', *(['--workspace', str(root)] if root else []))
            root = Path(json.loads((side / '.ws-start.json').read_text(encoding='utf-8'))['workspace'])
            pairs.append((side, base / f'{name} new'))
        self.root = root
        return pairs

    def move(self, old, new):
        git(self.repo, 'worktree', 'move', str(old), str(new))

    def without_place(self, side):
        """The setup record as 0.4.2 and older wrote it: it does not name its own folder."""
        link = side / '.ws-start.json'; record = json.loads(link.read_text(encoding='utf-8'))
        self.assertEqual(record.pop('repo'), str(side))
        link.write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')

    def test_start_connects_a_moved_worktree_that_was_set_up_by_itself(self):
        (old, new), = self.alone('pay')
        self.ok(old, 'remember', 'Totals are integer cents')
        self.move(old, new)
        self.assertNotEqual(self.ws_proc(new, 'brief')[0], 0)
        self.ok(new, 'start', '--yes', '--no-import')
        self.assertIn('Totals are integer cents', self.ok(new, 'brief'))
        self.assertEqual(core.config(self.root)['repos'], [str(new)])
        self.assertEqual([core.parse_meta(self.text(t['id']))['repo'] for t in self.task('pay')], [str(new)])
        self.assertEqual(git(new, 'status', '--short').strip(), '')

    def test_two_moved_worktrees_each_find_their_own_task(self):
        pay, tax = self.alone('pay', 'tax')
        for old, _ in (pay, tax): self.ok(old, 'remember', f'Decision of {old.name}')
        for first in ('tax', 'pay'):
            for old, new in (pay, tax): self.move(old, new)
            for old, new in (tax, pay) if first == 'tax' else (pay, tax):
                self.ok(new, 'start', '--yes', '--no-import')
                text = self.ok(new, 'brief')
                self.assertEqual([f'Decision of {name} old' in text for name in ('pay', 'tax')], [name in old.name + new.name for name in ('pay', 'tax')], text)
            self.assertEqual(sorted(core.config(self.root)['repos']), sorted([str(pay[1]), str(tax[1])]))
            pay, tax = pay[::-1], tax[::-1]  # and back again: the record names the new place by now

    def refuses_start(self, cwd):
        files = (self.root / 'workspace.json', cwd / '.ws-start.json', *(self.root / 'vault/Tasks').glob('*.md'))
        before = [f.read_bytes() for f in files]
        code, out, err = self.ws_proc(cwd, 'start', '--yes', '--no-import')
        self.assertNotEqual(code, 0, out)
        self.assertIn('belongs elsewhere', err)
        self.assertEqual([f.read_bytes() for f in files], before)
        return err

    def test_a_record_without_its_place_connects_only_when_one_folder_is_listed(self):
        (old, new), = self.alone('pay')
        self.ok(old, 'remember', 'Totals are integer cents'); self.without_place(old)
        self.move(old, new)
        self.ok(new, 'start', '--yes', '--no-import')
        self.assertIn('Totals are integer cents', self.ok(new, 'brief'))
        self.assertEqual(json.loads((new / '.ws-start.json').read_text(encoding='utf-8'))['repo'], str(new))

    def test_a_record_without_its_place_is_refused_when_two_folders_are_listed(self):
        pay, tax = self.alone('pay', 'tax')
        self.ok(pay[0], 'remember', 'Decision of pay')
        for old, new in (pay, tax): self.without_place(old); self.move(old, new)
        message = self.refuses_start(pay[1])
        self.refuses_start(tax[1])
        self.assertIn('git worktree move', message)
        # The way that the message names, as a user goes it.
        self.move(pay[1], pay[0]); self.ok(pay[0], 'start', '--yes', '--no-import'); self.move(*pay)
        self.ok(pay[1], 'start', '--yes', '--no-import')
        self.assertIn('Decision of pay', self.ok(pay[1], 'brief'))

    def two_projects(self, front_branch):
        """One notes folder for worktrees of two repositories; the finished one (`back`, branch pay) is removed. (old, new) place of the other."""
        base = Path(self.tmp.name).resolve(); back = base / 'back'; back.mkdir()
        for args in (('init', '-q'), ('config', 'user.name', 'T'), ('config', 'user.email', 't@example.invalid'), ('commit', '-q', '--allow-empty', '-m', 'first')): git(back, *args)
        front, gone = self.worktree(base / 'front wt', front_branch), base / 'back wt'
        git(back, 'worktree', 'add', '-q', str(gone), '-b', 'pay')
        self.root = base / 'notes'
        self.ok(base, 'init', str(self.root), '--repo', str(front), '--repo', str(gone))
        for side, words in ((front, 'FRONT decision'), (gone, 'BACK decision')):
            self.ok(side, 'start', '--yes', '--no-import', '--workspace', str(self.root)); self.ok(side, 'remember', words)
        git(back, 'worktree', 'remove', '--force', str(gone))
        return front, base / 'front new'

    def back_task(self):
        return [core.task_path(self.root, t['id']).read_bytes() for t in core.task_list(self.root) if 'BACK decision' in self.text(t['id'])]

    def test_a_moved_worktree_never_gets_the_notes_of_another_project(self):
        old, new = self.two_projects('old-work')
        git(old, 'switch', '-q', '-c', 'pay')  # the branch name of the other project
        theirs = self.back_task(); self.move(old, new)
        self.ok(new, 'start', '--yes', '--no-import')
        self.assertNotIn('BACK decision', self.ok(new, 'brief'))
        self.assertEqual(self.back_task(), theirs)
        git(new, 'switch', '-q', 'old-work')
        self.assertIn('FRONT decision', self.ok(new, 'brief'))

    def test_a_worktree_whose_old_place_is_taken_gets_its_own_notes_and_no_others(self):
        old, new = self.two_projects('pay')
        theirs = self.back_task(); self.move(old, new); old.mkdir()  # only the place of the other project is missing now
        self.ok(new, 'start', '--yes', '--no-import')
        text = self.ok(new, 'brief'); self.assertIn('FRONT decision', text); self.assertNotIn('BACK decision', text)
        self.assertEqual(self.back_task(), theirs)
        self.assertIn(str(new), core.config(self.root)['repos']); self.assertNotIn(str(old), core.config(self.root)['repos'])

    def test_a_record_without_its_place_never_gets_the_notes_of_another_project(self):
        old, new = self.two_projects('old-work')
        git(old, 'switch', '-q', '-c', 'pay'); self.without_place(old); self.move(old, new)
        self.refuses_start(new)
        old.mkdir()
        self.refuses_start(new)

    def test_a_folder_that_is_a_link_to_its_new_place_is_still_the_same_worktree(self):
        for older in (False, True):  # the projects went to another disk, and a link stayed behind
            with self.subTest(older_record=older):
                base = Path(self.tmp.name).resolve() / ('disk 0.4.2' if older else 'disk'); base.mkdir(); real = base / 'code'; real.mkdir()
                main = real / 'main'; shutil.copytree(self.repo, main, symlinks=True); git(main, 'worktree', 'add', '-q', str(real / 'side'), '-b', 'pay')
                self.ok(real / 'side', 'start', '--yes', '--no-import', '--workspace', str(base / 'notes')); self.ok(real / 'side', 'remember', 'Totals are integer cents')
                if older: self.without_place(real / 'side')
                try: real.rename(base / 'store'); real.symlink_to(base / 'store', target_is_directory=True)
                except OSError: self.skipTest('no right to make links')
                for turn in ('first', 'again'):
                    self.ok(real / 'side', 'start', '--yes', '--no-import')
                    self.assertIn('Totals are integer cents', self.ok(real / 'side', 'brief'), turn)
                    self.assertIn('Totals are integer cents', self.ok(base / 'store/side', 'brief'), turn)

    def test_a_damaged_place_in_the_record_is_refused_in_words(self):
        pay, _ = self.alone('pay', 'tax'); self.move(*pay)
        link = pay[1] / '.ws-start.json'; record = json.loads(link.read_text(encoding='utf-8'))
        for value in (5, True, ['x'], {}, None, '', 'relative/pay old', 'a\0b'):
            with self.subTest(value=value):
                link.write_text(json.dumps({**record, 'repo': value}), encoding='utf-8')
                self.assertNotIn('Traceback', self.refuses_start(pay[1]))

    def test_start_adds_the_place_to_an_older_record(self):
        (old, _), = self.alone('pay'); link = old / '.ws-start.json'; new_style = link.read_bytes()
        self.without_place(old); before = link.read_bytes()
        self.ok(old, 'start', '--dry-run', '--no-import')
        self.assertEqual(link.read_bytes(), before)
        self.ok(old, 'start', '--yes', '--no-import')
        self.assertEqual(json.loads(link.read_bytes()), json.loads(new_style))

    def test_a_copied_record_does_not_take_over_a_living_worktree(self):
        (old, _), = self.alone('pay')
        self.ok(old, 'remember', 'Totals are integer cents')
        other = self.worktree(Path(self.tmp.name).resolve() / 'other', 'other')
        (other / '.ws-start.json').write_bytes((old / '.ws-start.json').read_bytes())
        self.refuses_start(other)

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
    def test_hooks_ask_git_once_for_a_repository_however_many_worktrees(self):
        side = self.started()
        for number in range(6): self.ok(self.worktree(side.with_name(f'wt {number}'), f'b{number}'), 'start', '--yes', '--no-import')
        listed = [Path(r) for r in core.config(self.root)['repos']]
        self.assertEqual(len(listed), 7)
        for memory in (core._COMMON_DIRS, core._SPELLINGS): memory.clear()
        with mock.patch.object(core, 'git_read', wraps=core.git_read) as asked:
            self.assertIsNone(core.several_repositories(self.root))
        self.assertEqual(asked.call_count, 1)

    def test_a_worktree_named_from_its_files_is_what_git_says_or_is_left_to_git(self):
        side = self.started()
        base = side.parent
        def named(path): return core._worktree_home(path)
        def as_git(path): self.assertTrue(core._same_folder(named(path), core._common_dir(path)), path)
        plain = self.worktree(side)
        as_git(plain)
        self.assertEqual(core._repository_of(plain), core._repository_of(self.repo))
        own = Path((plain / '.git').read_text(encoding='utf-8').strip()[len('gitdir: '):])
        relative = self.worktree(base / 'relative', 'relative')  # as `git worktree add --relative-paths` writes it
        inside = Path((relative / '.git').read_text(encoding='utf-8').strip()[len('gitdir: '):])
        (relative / '.git').unlink()  # Git hides this file on Windows, and a hidden file cannot be opened for writing
        (relative / '.git').write_text(f'gitdir: {Path(os.path.relpath(inside, relative)).as_posix()}\n', encoding='utf-8')
        (inside / 'gitdir').write_text(Path(os.path.relpath(relative / '.git', inside)).as_posix() + '\n', encoding='utf-8')
        as_git(relative)
        copy, fake, forged, clone, sub = (base / name for name in ('copy', 'fake', 'forged', 'clone', 'outer'))
        shutil.copytree(plain, copy)  # its files still name the original worktree
        for folder in (fake, forged): folder.mkdir()
        (fake / '.git').write_text(f'gitdir: {self.repo / ".git"}\n', encoding='utf-8')
        (forged / '.git').write_text(f'gitdir: {base / "gone"}\n', encoding='utf-8')
        git(base, 'clone', '-q', str(self.repo), str(clone))
        git(base, 'init', '-q', str(sub))
        git(sub, '-c', 'protocol.file.allow=always', 'submodule', 'add', '-q', str(self.repo), 'inner')
        self.assertTrue((sub / 'inner/.git').is_file())
        for left in (self.repo, copy, fake, forged, clone, sub, sub / 'inner', plain / 'missing', base): self.assertEqual(named(left), '', left)
        if hasattr(os, 'getuid'):
            with mock.patch.object(os, 'getuid', return_value=os.getuid() + 1): self.assertEqual(named(plain), '')
        (own / 'commondir').unlink()
        self.assertEqual(named(plain), '')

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
        self.assertIn('No workspace found here', err)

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

    def test_declined_switch_offers_no_undo_step_and_the_commands_work(self):
        wt = self.worktree(self.started())
        own = Path.home() / '.ai-dev-workspace' / wt.name
        core.init(own, 'old', repos=[str(wt)], clients=[])
        for args, answer in ((['start', '--no-import'], 'n\n'), (['start', '--dry-run', '--no-import'], '')):
            r = subprocess.run([sys.executable, str(core.KIT / 'bin/ws'), *args], cwd=wt, env=dict(os.environ, WS_OFFLINE='1'),
                               input=answer, capture_output=True, encoding='utf-8')
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertFalse((wt / '.ws-start.json').exists())
            self.assertIn('keeps its own memory', r.stderr)
            self.assertIn('  ws start --workspace ', r.stderr)
            self.assertNotIn('  ws start --undo\n', r.stderr)
        self.ok(wt, 'start', '--workspace', str(self.root), '--yes', '--no-import')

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


class SharedWorkspaceOfTwoRepositories(unittest.TestCase):
    """Two unrelated repositories listed in one workspace: a command in one never picks the other's task."""
    setUp = SharedMemory.setUp
    ws_proc = SharedMemory.ws_proc
    ok = SharedMemory.ok
    started = SharedMemory.started
    worktree = SharedMemory.worktree
    text = SharedMemory.text

    def other(self, branch):
        """Repo a is set up with a decision and next step; repo b is listed in the same workspace."""
        self.started()
        self.ok(self.repo, 'checkpoint', '--status', 'in_progress', '--next', 'ALPHA next')
        self.ok(self.repo, 'remember', 'ALPHA decision')
        self.a = core.task_list(self.root)[0]['id']
        b = Path(self.tmp.name).resolve() / 'b'
        subprocess.run(['git', 'init', '-q', str(b)], check=True)
        git(b, 'symbolic-ref', 'HEAD', 'refs/heads/' + (branch or self.main))
        git(b, '-c', 'user.name=t', '-c', 'user.email=t@example.com', 'commit', '-q', '--allow-empty', '-m', 'b')
        cfg = core.config(self.root)
        cfg['repos'].append(str(b))
        core.atomic_write(self.root / 'workspace.json', json.dumps(cfg) + '\n')
        return b

    def in_b(self, b, *args):
        return self.ws_proc(b, '--workspace-root', str(self.root), *args)

    def hook(self, b):
        r = subprocess.run([sys.executable, str(core.KIT / 'bin/ws'), '--workspace-root', str(self.root), 'brief', '--hook'], cwd=b,
                           input=json.dumps({'hook_event_name': 'SessionStart', 'source': 'startup', 'session_id': 's9', 'cwd': str(b)}),
                           capture_output=True, encoding='utf-8', env=dict(os.environ, WS_OFFLINE='1'))
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def check_isolated(self, b, branch):
        before = self.text(self.a)
        path = core.task_path(self.root, self.a)  # make the other task overdue for a save
        core.atomic_write(path, core.set_meta(core.read_exact(path), {'claimed_at': '2020-01-01T00:00:00+00:00', 'checkpoint_at': '2020-01-01T00:00:00+00:00'}))
        before = self.text(self.a)
        for args in (['brief'], ['resume'], ['nudge']):
            code, out, err = self.in_b(b, *args)
            self.assertEqual(code, 0, f'{args}: {err}')
            for word in ('ALPHA', self.a + ' '):
                self.assertNotIn(word, out, args)
        self.assertIn(f'Branch {branch} has no task yet', self.in_b(b, 'brief')[1])
        for args, said in (([], 'Next step: not saved.'), (['--next', 'x'], 'Check passed; task status saved as review.')):
            code, out, err = self.in_b(b, 'check', *args, '--', sys.executable, '-c', 'pass')  # it makes this repository's own task
            self.assertEqual(code, 0, err)
            self.assertIn(said, err)
            for word in ('ALPHA', self.a + ' '):
                self.assertNotIn(word, out + err, args)
            self.assertEqual(self.text(self.a), before)
        code, out, err = self.in_b(b, 'remember', 'BETA decision')
        self.assertEqual(code, 0, err)
        self.assertNotIn(self.a + ' ', out + err)
        self.assertNotIn('also claimed', err)
        code, out, err = self.in_b(b, 'checkpoint', '--status', 'in_progress', '--next', 'BETA next')
        self.assertEqual(code, 0, err)
        self.assertEqual(self.text(self.a), before)
        code, out, _ = self.in_b(b, 'brief')
        self.assertIn('BETA next', out)
        self.assertNotIn('ALPHA', out)
        hooked = self.hook(b)
        self.assertIn('BETA next', hooked)
        self.assertNotIn('ALPHA', hooked)
        mine = self.ok(self.repo, 'brief')
        self.assertIn('ALPHA next', mine)
        self.assertNotIn('BETA', mine)

    def test_different_branch_names(self):
        self.check_isolated(self.other('branch-b'), 'branch-b')

    def test_same_branch_name_in_both(self):
        b = self.other('')
        self.check_isolated(b, self.main)

    def test_second_worktree_beside_an_unrelated_repository(self):
        b = self.other('feature-b')
        wt = self.worktree(Path(self.tmp.name).resolve() / 'a two', 'topic')
        for args in (['brief'], ['resume']):
            # `topic` was made from the branch in the main folder: its decision is shown under that name, its next step never.
            found = [line for line in self.ok(wt, *args).splitlines() if 'ALPHA' in line]
            self.assertEqual(found, [f'From branch {self.main}: ALPHA decision'])
        self.ok(wt, 'remember', 'TOPIC decision')
        self.assertNotIn('ALPHA', self.ok(wt, 'brief'))
        self.check_isolated(b, 'feature-b')
        out = self.ok(wt, 'brief')
        self.assertIn('TOPIC decision', out)
        self.assertNotIn('BETA', out)

    def test_branchless_task_of_the_other_repository_stays_there(self):
        b = self.other('branch-b')
        core.task_new(self.root, 'loose', 'LOOSE work', repo=str(self.repo.resolve()))
        self.ok(self.repo, 'claim', 'loose', '--worker', 'local')
        self.assertNotIn('loose', self.in_b(b, 'brief')[1])
        self.assertEqual(self.in_b(b, 'remember', 'mine')[0], 0)
        self.assertNotIn('mine', self.text('loose'))

    def test_an_explicit_id_of_the_other_repository_names_it(self):
        b = self.other('branch-b')
        note = f'Note: task {self.a} belongs to {self.repo.resolve()}, not to the repository you are in.'
        for args in (['remember', 'x', '--task', self.a], ['checkpoint', self.a, '--status', 'in_progress', '--next', 'ALPHA next'],
                     ['resume', self.a], ['pr-notes', self.a], ['export', self.a, '--handoff'], ['task', 'show', self.a]):
            code, _, err = self.in_b(b, *args)
            self.assertEqual(code, 0, f'{args}: {err}')
            self.assertEqual(err.splitlines().count(note), 1, f'{args}: {err}')
        code, _, err = self.in_b(b, 'check', '--task', self.a, '--next', 'ALPHA next', '--', sys.executable, '-c', 'pass')
        self.assertEqual(code, 2)  # a command starts only in the task's repository
        self.assertIn('did not run the command', err)
        self.assertNotIn('belongs to', self.ok(self.repo, 'resume', self.a))

    def test_a_hook_launched_in_one_repository_answers_for_the_one_it_names(self):
        b = self.other('branch-b')
        self.assertEqual(self.in_b(b, 'remember', 'BETA decision')[0], 0)
        git(self.repo, 'switch', '-q', '-c', 'main')
        core.task_new(self.root, 'open-a', 'ALPHA open work', repo=str(self.repo.resolve()))
        path = core.task_path(self.root, 'open-a')
        core.atomic_write(path, core.set_meta(core.read_exact(path), {'status': 'in_progress'}))
        r = subprocess.run([sys.executable, str(core.KIT / 'bin/ws'), '--workspace-root', str(self.root), 'brief', '--hook'], cwd=self.repo,
                           input=json.dumps({'hook_event_name': 'SessionStart', 'session_id': 's', 'cwd': str(b)}),
                           capture_output=True, encoding='utf-8', env=dict(os.environ, WS_OFFLINE='1'))
        self.assertIn('BETA decision', r.stdout, r.stderr)
        self.assertNotIn('ALPHA', r.stdout)
        git(b, 'checkout', '-q', '--detach')  # no branch task to select: the answer must still be b's
        r = subprocess.run([sys.executable, str(core.KIT / 'bin/ws'), '--workspace-root', str(self.root), 'brief', '--hook'], cwd=self.repo,
                           input=json.dumps({'hook_event_name': 'SessionStart', 'session_id': 't', 'cwd': str(b)}),
                           capture_output=True, encoding='utf-8', env=dict(os.environ, WS_OFFLINE='1'))
        self.assertNotIn('ALPHA', r.stdout, r.stderr)

    def test_a_failing_task_of_the_other_repository_does_not_warn_here(self):
        b = self.other('branch-b')
        for _ in range(2):
            core.run_log(self.root, self.a, 'build', 'codex', result='failed')
        self.assertIn('two failed attempts', self.ok(self.repo, 'brief'))
        self.assertNotIn(self.a, self.in_b(b, 'brief')[1])
        self.assertNotIn('two failed attempts', self.in_b(b, 'nudge')[1])

    def test_an_explicit_task_and_the_workspace_folder_are_unchanged(self):
        b = self.other('branch-b')
        code, _, err = self.in_b(b, 'remember', 'GAMMA decision', '--task', self.a)
        self.assertEqual(code, 0, err)
        self.assertIn('GAMMA', self.text(self.a))
        code, out, err = self.in_b(b, 'resume', self.a)
        self.assertEqual(code, 0, err)
        self.assertIn('ALPHA next', out)
        self.assertIn('ALPHA next', self.ok(self.root, 'brief'))


    def test_task_reads_and_repository_lookups_do_not_grow_with_the_task_count(self):
        b = self.other('feature-z')
        text = self.text(self.a)
        def add(numbers):
            for i in numbers:
                core.atomic_write(core.task_path(self.root, f'bulk-{i:03d}'), core.set_meta(text, {
                    'id': f'bulk-{i:03d}', 'branch': f'other-{i}', 'repo': str(b if i % 2 else self.repo.resolve())}))
        def counted():
            self.addCleanup(os.chdir, os.getcwd())
            found = []
            for folder, call in [(folder, call) for folder in (self.repo, self.root) for call in (
                    lambda: core.current_task(self.root), lambda: core.nudge(self.root),
                    lambda: core.other_task_note(self.root, self.a, 'resume'))]:
                os.chdir(folder)
                with mock.patch.object(core, 'task_read', wraps=core.task_read) as reads, \
                        mock.patch.object(core, 'several_repositories', wraps=core.several_repositories) as listed, \
                        mock.patch.object(core, 'git_read', wraps=core.git_read) as calls:
                    call()
                found.append((reads.call_count, listed.call_count, calls.call_count))
            return found
        add(range(4))
        counted()  # fill the per-process lookups that a path never changes
        few = counted()
        add(range(4, 24))
        self.assertEqual([c[:2] for c in counted()], [c[:2] for c in few])

    def test_a_long_lived_process_follows_a_changed_config_and_folder(self):
        b = self.other('feature-z')
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(b)
        note = lambda: core.other_repository_note(self.root, self.a)
        self.assertIn('belongs to', note())
        cfg = core.config(self.root)
        core.atomic_write(self.root / 'workspace.json', json.dumps(dict(cfg, repos=cfg['repos'][:1])) + '\n')
        self.assertIn('belongs to', note())  # b is no longer listed, so A's task is still another repository's
        core.atomic_write(self.root / 'workspace.json', json.dumps(cfg) + '\n')
        self.assertIn('belongs to', note())
        os.chdir(self.repo)
        self.assertEqual(note(), '')


def _writable(function, path, _):
    os.chmod(path, 0o700)
    function(path)


if __name__ == '__main__':
    unittest.main()
