"""A task is shown, saved to or checked only where the repository is proven: by its `ws start` link, or as a
worktree of one that is. A new clone at an old path, a broken link, a detached HEAD and several claims get IDs
or a reconnect step, never the task's text."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
TEXT = 'Alpha next step'
RUNS = [sys.executable, '-c', "open('ran', 'w').close()"]


class TaskProofTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(('GIT_', 'WS_'))}
        self.env.update(HOME=str(self.tmp / 'home'), USERPROFILE=str(self.tmp / 'home'), WS_OFFLINE='1',
                        GIT_CONFIG_GLOBAL=os.devnull, PYTHONDONTWRITEBYTECODE='1', PYTHONPATH=str(KIT))
        for who in ('AUTHOR', 'COMMITTER'):
            self.env.update({f'GIT_{who}_NAME': 'Synthetic', f'GIT_{who}_EMAIL': 'synthetic@example.invalid'})
        (self.tmp / 'home').mkdir()
        self.a, self.mem = self.repo('a'), self.tmp / 'mem'
        self.ok(self.ws(self.a, 'start', '--yes', '--no-import', '--workspace', str(self.mem)))
        self.env['WS_ROOT'] = str(self.mem)
        self.ok(self.ws(self.a, 'remember', 'Alpha only rule'))
        self.ok(self.ws(self.a, 'checkpoint', '--status', 'in_progress', '--next', TEXT))
        self.task = next(p.stem for p in (self.mem / 'vault' / 'Tasks').glob('*.md') if p.stem.lower() != 'readme')

    def git(self, repo, *args, check=True):
        return subprocess.run(['git', '-C', str(repo), *args], env=self.env, check=check, capture_output=True, text=True)

    def repo(self, name):
        path = self.tmp / name
        path.mkdir()
        self.git(path, 'init', '-q', '-b', 'main')
        for number in ('1', '2', '3'):
            (path / 'f').write_text(number + '\n')
            self.git(path, 'add', 'f')
            self.git(path, 'commit', '-qm', number)
        self.git(path, 'switch', '-qc', 'fix')
        return path

    def run_at(self, cwd, argv, stdin=''):
        return subprocess.run(argv, cwd=cwd, env=self.env, input=stdin, capture_output=True, text=True, encoding='utf-8')

    def ws(self, cwd, *args, stdin=''):
        return self.run_at(cwd, [sys.executable, str(KIT / 'bin' / 'ws'), *args], stdin)

    def ok(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout + result.stderr

    def records(self):
        return {p.name: p.read_bytes() for p in (self.mem / 'vault' / 'Tasks').glob('*.md')}

    def mcp(self, cwd, name, arguments):
        calls = [{'jsonrpc': '2.0', 'id': 0, 'method': 'initialize',
                  'params': {'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 't', 'version': '1'}}},
                 {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': name, 'arguments': arguments}}]
        lines = ''.join(json.dumps(call) + '\n' for call in calls)
        return self.ok(self.run_at(cwd, [sys.executable, str(KIT / 'mcp' / 'server.py'), '--root', str(self.mem)], lines)).splitlines()[-1]

    def hook(self, cwd, command, event):
        transcript = self.tmp / 'transcript.jsonl'
        said = {'type': 'user', 'message': {'role': 'user', 'content': 'We decided: always use Foreign words.'}}
        transcript.write_text(json.dumps(said) + '\n', encoding='utf-8')
        payload = {'hook_event_name': event, 'source': 'startup', 'session_id': 's1', 'cwd': str(cwd), 'transcript_path': str(transcript)}
        return self.ok(self.ws(cwd, command, '--hook', stdin=json.dumps(payload)))

    def refused(self, folder, says):
        """No text, no save and no command start from folder; the message says `says`."""
        before = self.records()
        brief = self.ok(self.ws(folder, 'brief'))
        self.assertIn(says, brief)
        self.assertNotIn(TEXT, brief)
        for output in (self.hook(folder, 'brief', 'SessionStart'), self.ok(self.ws(folder, 'resume')),
                       self.mcp(folder, 'brief', {}), self.mcp(folder, 'remember', {'text': 'mcp words'})):
            self.assertNotIn(TEXT, output)
        for args in (('remember', 'words'), ('checkpoint', '--status', 'in_progress', '--next', 'n'),
                     ('check', '--', *RUNS), ('pr-notes',)):
            result = self.ws(folder, *args)
            self.assertEqual(result.returncode, 2, (args, result.stdout, result.stderr))
            self.assertNotIn(TEXT, result.stdout + result.stderr)
        self.hook(folder, 'nudge', 'Stop')
        self.hook(folder, 'nudge', 'PreCompact')
        self.assertEqual(self.records(), before)
        self.assertFalse((folder / 'ran').exists())
        return brief

    def check(self, folder, runs):
        before = self.records()
        result = self.ws(folder, 'check', '--task', self.task, '--', *RUNS)
        self.assertEqual((result.returncode == 0, (folder / 'ran').exists()), (runs, runs), result.stderr)
        if runs:
            (folder / 'ran').unlink()
        else:
            self.assertEqual(self.records(), before)

    def new_clone(self):
        self.a.rename(self.tmp / 'original')
        self.git(self.tmp, 'clone', '-q', str(self.tmp / 'original'), str(self.a))
        self.git(self.a, 'switch', '-q', 'fix')

    def test_start_notes_the_checkout_and_undo_forgets_it(self):
        notes = self.mem / '.ws' / 'linked-repos.json'
        self.assertEqual(json.loads(notes.read_text(encoding='utf-8')), [str(self.a)])
        self.ok(self.ws(self.a, 'start', '--undo', '--yes'))
        self.assertEqual(json.loads(notes.read_text(encoding='utf-8')), [])
        self.assertIn(TEXT, self.ok(self.ws(self.a, 'brief')))  # without a note: as before

    def test_a_new_clone_at_the_old_path_is_refused_until_ws_start_runs_there(self):
        self.new_clone()
        brief = self.refused(self.a, 'is missing')
        self.assertIn('Run `ws start` in', brief)
        self.check(self.a, False)
        named = self.ok(self.ws(self.a, 'resume', self.task))
        self.assertIn(TEXT, named)
        self.assertIn('Note: task', self.ok(self.ws(self.a, 'remember', '--task', self.task, 'named on purpose')))
        self.ok(self.ws(self.a, 'start', '--yes', '--no-import', '--workspace', str(self.mem)))
        self.assertIn(TEXT, self.ok(self.ws(self.a, 'brief')))

    def test_a_moved_workspace_keeps_working_and_a_link_to_another_one_does_not(self):
        moved = self.tmp / 'mem-moved'
        self.mem.rename(moved)
        self.mem, self.env['WS_ROOT'] = moved, str(moved)
        self.assertIn(TEXT, self.ok(self.ws(self.a, 'brief')))
        self.ok(self.ws(self.a, 'remember', 'After the move'))
        self.check(self.a, True)
        self.refused(self.repo('b'), 'is not in the workspace')
        (self.tmp / 'mem').mkdir()  # a folder at the linked place again: this checkout belongs to that one
        self.refused(self.a, 'is missing')

    def test_a_broken_link_is_refused_and_named(self):
        link = self.a / '.ws-start.json'
        link.write_text('{', encoding='utf-8')
        self.refused(self.a, '.ws-start.json')
        self.check(self.a, False)
        link.unlink()
        link.mkdir()
        self.refused(self.a, '.ws-start.json')

    def test_a_listed_repository_that_was_never_linked_works_as_before(self):
        (self.mem / '.ws' / 'linked-repos.json').unlink()
        self.new_clone()
        self.assertIn(TEXT, self.ok(self.ws(self.a, 'brief')))

    def test_a_path_listed_in_other_letters_is_the_same_repository(self):
        listed = self.tmp / 'A'
        if not listed.exists(): self.skipTest('this disk tells upper and lower case apart')
        config = self.mem / 'workspace.json'
        data = json.loads(config.read_text(encoding='utf-8'))
        config.write_text(json.dumps(dict(data, repos=[str(listed)])), encoding='utf-8')
        record = self.mem / 'vault' / 'Tasks' / f'{self.task}.md'
        record.write_text(record.read_text(encoding='utf-8').replace(str(self.a), str(listed)), encoding='utf-8')
        self.git(self.a, 'worktree', 'add', '-q', '--detach', str(self.tmp / 'wt'))
        self.assertIn(TEXT, self.ok(self.ws(self.a, 'brief')))
        self.ok(self.ws(self.a, 'remember', 'Other letters'))
        for folder in (self.a, self.tmp / 'wt'): self.check(folder, True)
        self.refused(self.repo('b'), 'is not in the workspace')

    def test_two_repositories_listed_in_other_letters_keep_their_own_tasks(self):
        listed, b = [self.tmp / 'A', self.tmp / 'B'], self.repo('b')
        if not listed[0].exists(): self.skipTest('this disk tells upper and lower case apart')
        config = self.mem / 'workspace.json'
        data = json.loads(config.read_text(encoding='utf-8'))
        config.write_text(json.dumps(dict(data, repos=[str(path) for path in listed])), encoding='utf-8')
        record = self.mem / 'vault' / 'Tasks' / f'{self.task}.md'
        record.write_text(record.read_text(encoding='utf-8').replace(str(self.a), str(listed[0])), encoding='utf-8')
        self.git(b, 'worktree', 'add', '-q', '-b', 'side', str(self.tmp / 'wt-b'))
        before = record.read_bytes()
        for folder in (b, self.tmp / 'wt-b', listed[1]):
            self.assertNotIn(TEXT, self.ok(self.ws(folder, 'brief')))
            self.ok(self.ws(folder, 'remember', f'Only for {folder.name}'))
            self.assertEqual(record.read_bytes(), before)
        self.git(self.a, 'worktree', 'add', '-q', '--detach', str(self.tmp / 'wt-a'))
        for folder in (self.a, listed[0]): self.assertIn(TEXT, self.ok(self.ws(folder, 'brief')))

    def test_a_new_clone_in_other_letters_is_refused_too(self):
        self.a.rename(self.tmp / 'original')
        self.git(self.tmp, 'clone', '-q', str(self.tmp / 'original'), str(self.tmp / 'A'))
        if not self.a.exists(): self.skipTest('this disk tells upper and lower case apart')
        self.git(self.a, 'switch', '-q', 'fix')
        self.refused(self.tmp / 'A', 'is missing')

    def test_a_detached_head_names_ids_only(self):
        self.git(self.a, 'switch', '-q', '--detach')
        brief = self.refused(self.a, 'HEAD is detached')
        self.assertIn(f'Claimed tasks of this repository: {self.task}.', brief)
        self.check(self.a, True)  # named, in the task's own repository

    def test_a_rebase_keeps_the_branch_git_records(self):
        for branch, words in (('main', 'theirs'), ('fix', 'mine')):
            self.git(self.a, 'switch', '-q', branch)
            (self.a / 'f').write_text(words + '\n')
            self.git(self.a, 'commit', '-qam', words)
        self.assertNotEqual(self.git(self.a, 'rebase', 'main', check=False).returncode, 0)
        self.assertIn(TEXT, self.ok(self.ws(self.a, 'brief')))
        self.ok(self.ws(self.a, 'remember', 'during the rebase'))
        self.assertEqual(len(self.records()), 1 + (self.mem / 'vault' / 'Tasks' / 'README.md').exists())

    def test_a_bisect_keeps_the_branch_git_records(self):
        self.git(self.a, 'bisect', 'start')
        self.git(self.a, 'bisect', 'bad')
        self.git(self.a, 'bisect', 'good', 'HEAD~2')
        self.assertIn(TEXT, self.ok(self.ws(self.a, 'brief')))
        self.ok(self.ws(self.a, 'remember', 'during the bisect'))

    def test_two_claims_on_one_branch_show_ids_only(self):
        self.ok(self.ws(self.a, 'task', 'new', 'BETA-2', 'Beta title', '--branch', 'fix', '--repo', str(self.a)))
        self.ok(self.ws(self.a, 'claim', 'BETA-2'))
        before = self.records()
        brief = self.ok(self.ws(self.a, 'brief'))
        resume = self.ok(self.ws(self.a, 'resume'))
        for output in (brief, resume, self.hook(self.a, 'brief', 'SessionStart')):
            self.assertIn('2 claimed tasks', output)
            self.assertNotIn(TEXT, output)
            self.assertNotIn('Beta title', output)
        for args in (('remember', 'words'), ('checkpoint', '--status', 'in_progress', '--next', 'n'), ('check', '--', *RUNS)):
            self.assertEqual(self.ws(self.a, *args).returncode, 2, args)
        self.assertEqual(self.records(), before)
        self.assertFalse((self.a / 'ran').exists())

    def test_check_runs_in_the_tasks_repository_its_worktrees_and_plain_folders_only(self):
        other = self.repo('z')
        self.check(other, False)
        result = self.ws(other, 'check', '--task', self.task, '--', *RUNS)
        self.assertIn('Run it there', result.stderr)
        plain = self.tmp / 'plain'
        plain.mkdir()
        nested = self.a / 'nested'
        self.git(self.tmp, 'clone', '-q', str(other), str(nested))
        for folder in (self.a, nested, plain, self.mem):
            self.check(folder, True)
        self.git(nested, 'switch', '-q', '--detach')  # as a submodule is: a repository of its own, so no task is picked there
        said = self.ok(self.ws(nested, 'brief')); self.assertNotIn(TEXT, said); self.assertIn('of its own inside', said)
        self.git(self.a, 'switch', '-q', 'main')
        self.git(self.a, 'worktree', 'add', '-q', str(self.tmp / 'wt'), 'fix')
        self.check(self.tmp / 'wt', True)
        self.assertIn(TEXT, self.ok(self.ws(self.tmp / 'wt', 'brief')))

    def test_a_worktree_of_a_replaced_clone_is_not_proven(self):
        self.new_clone()
        self.git(self.a, 'switch', '-q', 'main')
        self.git(self.a, 'worktree', 'add', '-q', str(self.tmp / 'wt'), 'fix')
        self.refused(self.tmp / 'wt', 'is missing')

    def test_without_git_an_unlisted_repository_is_still_refused(self):
        b = self.repo('b'); before = self.records()
        for name, folder in (('unlisted', b), ('own', self.a)):
            with self.subTest(name), unittest.mock.patch.dict(self.env, PATH=str(self.tmp / 'home')):
                brief, save = self.ws(folder, 'brief'), self.ws(folder, 'remember', 'Wrong place')
                if name == 'own': self.assertIn(TEXT, brief.stdout); continue
                self.assertNotIn(TEXT, brief.stdout + brief.stderr)
                self.assertNotEqual(save.returncode, 0)
                self.assertIn('is not in the workspace', save.stderr)
                self.assertEqual(self.records(), before)

    def test_a_deleted_listed_folder_does_not_open_other_repositories(self):
        config = self.mem / 'workspace.json'
        data = json.loads(config.read_text(encoding='utf-8'))
        gone, other, linked = self.repo('gone'), self.repo('other'), self.repo('linked')
        data['repos'] += [str(gone), str(linked)]
        config.write_text(json.dumps(data), encoding='utf-8')
        (linked / '.ws-start.json').write_text(json.dumps({'workspace': str(self.mem)}), encoding='utf-8')
        gone.rename(self.tmp / 'gone-away')  # not deleted: Git's files are read-only on Windows
        before = self.records()
        self.assertNotIn(TEXT, self.ok(self.ws(other, 'brief')))
        self.assertEqual(self.ws(other, 'remember', 'Other rule').returncode, 2)
        self.a.rename(self.tmp / 'a-moved')  # the task's own folder is gone too: a listed repository is still not it
        for place in (other, linked):
            self.assertEqual(self.ws(place, 'check', '--task', self.task, '--', *RUNS).returncode, 2)
            self.assertFalse((place / 'ran').exists())
        self.assertEqual(self.records(), before)
        self.assertIn(TEXT, self.ok(self.ws(self.tmp / 'a-moved', 'brief')))


    def outer(self):
        """Everything lies inside one more repository, like a home folder kept in Git."""
        self.git(self.tmp, 'init', '-q', '-b', 'fix')
        (self.tmp / 'seed').write_text('seed\n')
        self.git(self.tmp, 'add', 'seed')
        self.git(self.tmp, 'commit', '-qm', 'seed')

    def nothing_at(self, folder):
        before = self.records()
        self.assertNotIn(TEXT, self.ok(self.ws(folder, 'brief')))
        self.assertEqual(self.ws(folder, 'remember', 'Wrong place').returncode, 2)
        self.assertEqual(self.ws(folder, 'check', '--task', self.task, '--', *RUNS).returncode, 2)
        self.assertFalse((folder / 'ran').exists())
        self.assertEqual(self.records(), before)

    def test_a_repository_above_a_deleted_listed_folder_opens_nothing(self):
        self.outer()
        other = self.repo('other')
        self.assertIn(TEXT, self.ok(self.ws(self.a, 'brief')))
        self.a.rename(self.tmp / 'a-moved')
        self.assertIn(TEXT, self.ok(self.ws(self.tmp / 'a-moved', 'brief')))
        for folder in (other, self.tmp): self.nothing_at(folder)
        shutil.move(str(self.tmp / 'a-moved' / '.ws-start.json'), str(self.tmp / 'link'))  # as if it was deleted
        for folder in (other, self.tmp): self.nothing_at(folder)

    def test_a_git_hook_of_another_repository_opens_nothing(self):
        """Git sets GIT_DIR for the hooks of a linked worktree, and `git -C <any folder>` obeys it."""
        other = self.repo('other')
        self.git(self.a, 'checkout', '-q', '-b', 'aside')
        self.git(other, 'checkout', '-q', '-b', 'aside')
        for repo, name in ((other, 'theirs'), (self.a, 'ours')):
            self.git(repo, 'worktree', 'add', '-q', str(self.tmp / name), 'fix')
        def from_hook(folder): self.env['GIT_DIR'] = self.git(folder, 'rev-parse', '--absolute-git-dir').stdout.strip()
        from_hook(self.tmp / 'theirs')
        self.nothing_at(self.tmp / 'theirs')
        self.assertNotIn(TEXT, self.mcp(self.tmp / 'theirs', 'brief', {}))
        del self.env['GIT_DIR']
        from_hook(self.tmp / 'ours')
        self.assertIn(TEXT, self.ok(self.ws(self.tmp / 'ours', 'brief')))
        shown = self.ok(self.ws(self.tmp / 'ours', 'check', '--task', self.task, '--', sys.executable, '-c', "import os; print('sees', os.environ['GIT_DIR'])"))
        self.assertIn('sees ' + self.env['GIT_DIR'], shown)  # the command itself is still called from the hook

    def test_git_names_do_not_change_a_folder_outside_git(self):
        """A hook may enter a plain folder: there, ws answers as it does without Git's names."""
        plain = self.tmp / 'plain'; plain.mkdir()
        self.assertIn(TEXT, self.ok(self.ws(plain, 'brief')))
        for names in ({'GIT_DIR': str(self.a / '.git')}, {'GIT_DIR': str(self.a / '.git'), 'GIT_WORK_TREE': str(self.a)}):
            with self.subTest(names):
                self.env.update(names)
                self.assertIn(TEXT, self.ok(self.ws(plain, 'brief')))
                self.assertNotIn('not in the workspace', self.ok(self.ws(plain, 'resume')))

    def test_a_plugin_hook_started_with_the_git_names_of_another_repository_loads_its_own_task(self):
        other = self.repo('other')
        (self.a / '.claude' / 'settings.local.json').unlink()  # the plugin's hook runs only where ws start's own does not
        self.env.update(GIT_DIR=str(other / '.git'), GIT_WORK_TREE=str(other))
        payload = json.dumps({'hook_event_name': 'SessionStart', 'source': 'startup', 'session_id': 's1', 'cwd': str(self.a)})
        for folder in (self.a, other):
            self.assertIn(TEXT, self.ok(self.run_at(folder, [sys.executable, str(KIT / 'bin' / 'ws-plugin'), '--client', 'claude'], payload)))

    def test_a_home_folder_kept_as_a_bare_repository_opens_nothing(self):
        home = self.tmp / 'dotfiles'
        home.mkdir()
        self.git(self.tmp, 'init', '-q', '--bare', 'bare.git')
        self.assertIn(TEXT, self.ok(self.ws(home, 'brief')))  # a plain folder, as before
        self.env.update(GIT_DIR=str(self.tmp / 'bare.git'), GIT_WORK_TREE=str(home))
        before = self.records()
        self.assertNotIn(TEXT, self.ok(self.ws(home, 'brief')))
        self.assertEqual(self.ws(home, 'remember', 'Wrong place').returncode, 2)
        self.assertEqual(self.records(), before)
        self.assertIn(TEXT, self.ok(self.ws(self.a, 'brief')))  # the folder decides, not the name

    def test_a_listed_home_folder_kept_as_a_bare_repository_keeps_working(self):
        home = self.tmp / 'dotfiles'
        home.mkdir()
        self.git(self.tmp, 'init', '-q', '--bare', '-b', 'fix', 'bare.git')  # a branch of the same name as in `a`
        self.env.update(GIT_DIR=str(self.tmp / 'bare.git'), GIT_WORK_TREE=str(home))
        manifest = self.mem / 'workspace.json'
        data = json.loads(manifest.read_text(encoding='utf-8'))
        manifest.write_text(json.dumps(dict(data, repos=[*data['repos'], str(home)])), encoding='utf-8')
        before = self.records()
        self.ok(self.ws(home, 'remember', 'Home only rule'))
        brief = self.ok(self.ws(home, 'brief'))
        self.assertIn('Home only rule', brief)
        self.assertNotIn(TEXT, brief)
        self.assertEqual({name: self.records()[name] for name in before}, before)
        payload = json.dumps({'hook_event_name': 'SessionStart', 'source': 'startup', 'session_id': 's1', 'cwd': str(self.a)})
        self.assertIn(TEXT, self.ok(self.ws(home, 'brief', '--hook', stdin=payload)))  # started here for another folder
        del self.env['WS_ROOT']
        self.ok(self.ws(home, 'start', '--yes', '--no-import', '--workspace', str(self.tmp / 'mem2')))
        self.ok(self.ws(home, 'brief'))
        self.ok(self.ws(home, 'start', '--undo'))
        self.assertFalse((home / '.ws-start.json').exists())

    def test_a_home_folder_kept_as_a_bare_repository_inside_another_repository_stays_itself(self):
        """Every branch has its own name here: with one name for all, a wrong task looks right."""
        outer = self.repo('outer')
        self.git(outer, 'checkout', '-q', '-b', 'outer-branch')
        home = outer / 'home'
        (home / 'deep').mkdir(parents=True)
        self.git(self.tmp, 'init', '-q', '--bare', '-b', 'home-branch', 'bare.git')
        del self.env['WS_ROOT']
        self.ok(self.ws(outer, 'start', '--yes', '--no-import', '--workspace', str(self.tmp / 'mem-outer')))
        self.ok(self.ws(outer, 'remember', 'Outer only rule'))
        tasks = self.tmp / 'mem-outer' / 'vault' / 'Tasks'
        before = {path.name: path.read_bytes() for path in tasks.iterdir()}
        self.env.update(GIT_DIR=str(self.tmp / 'bare.git'), GIT_WORK_TREE=str(home))
        self.ok(self.ws(home, 'start', '--yes', '--no-import', '--workspace', str(self.tmp / 'mem-home')))
        self.ok(self.ws(home, 'remember', 'Home only rule'))
        self.assertEqual([path.stem for path in (self.tmp / 'mem-home' / 'vault' / 'Tasks').glob('*.md')], ['home-branch'])
        for folder in (home, home / 'deep'):
            brief = self.ok(self.ws(folder, 'brief'))
            self.assertIn('Home only rule', brief)
            self.assertNotIn('Outer only rule', brief)
        self.ok(self.ws(home, 'start', '--undo'))
        self.env['WS_ROOT'] = str(self.tmp / 'mem-outer')  # the workspace of the repository around it
        self.assertNotIn('Outer only rule', self.ok(self.ws(home, 'brief')))
        self.assertEqual(self.ws(home, 'remember', 'Wrong place').returncode, 2)
        self.assertEqual({path.name: path.read_bytes() for path in tasks.iterdir()}, before)

    def test_a_hook_of_a_bare_home_folder_that_moved_into_another_repository_opens_nothing(self):
        """Git hands such a hook GIT_WORK_TREE=. , which then names whatever folder the hook goes to."""
        home, sub = self.tmp / 'dotfiles', self.a / 'sub'
        home.mkdir()
        sub.mkdir()
        self.git(self.tmp, 'init', '-q', '--bare', '-b', 'home-branch', 'bare.git')
        hook, seen = self.tmp / 'bare.git' / 'hooks' / 'post-commit', self.tmp / 'seen'
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(f'#!/bin/sh\nprintf %s "$GIT_WORK_TREE" > "{seen}"\n')
        hook.chmod(0o755)
        self.env.update(GIT_DIR=str(self.tmp / 'bare.git'), GIT_WORK_TREE=str(home))
        self.git(home, 'commit', '--allow-empty', '-qm', 'x')
        self.env['GIT_WORK_TREE'] = seen.read_text()  # what Git really sets
        before = self.records()
        self.assertIn('Set it to the full path', self.ok(self.ws(sub, 'brief')))
        self.assertEqual(self.ws(sub, 'remember', 'Wrong place').returncode, 2)
        self.assertEqual(self.ws(sub, 'start', '--yes', '--no-import').returncode, 2)
        self.assertEqual(self.records(), before)
        self.assertIn(TEXT, self.ok(self.ws(self.a, 'brief')))

    def test_a_hook_of_a_bare_home_folder_may_enter_a_subfolder(self):
        home, deep = self.tmp / 'dotfiles', self.tmp / 'dotfiles' / 'deep' / 'er'
        deep.mkdir(parents=True)
        self.git(self.tmp, 'init', '-q', '--bare', '-b', 'home-branch', 'bare.git')
        del self.env['WS_ROOT']
        self.env.update(GIT_DIR=str(self.tmp / 'bare.git'), GIT_WORK_TREE=str(home))
        self.ok(self.ws(home, 'start', '--yes', '--no-import', '--workspace', str(self.tmp / 'mem-home')))
        self.ok(self.ws(home, 'remember', 'Home only rule'))
        self.env['GIT_WORK_TREE'] = '.'  # what Git gives a hook, see the test above
        for folder in (home, deep.parent, deep):
            self.assertIn('Home only rule', self.ok(self.ws(folder, 'brief')), folder)
            self.ok(self.ws(folder, 'remember', f'Said in {folder.name}'))
        self.assertEqual([path.stem for path in (self.tmp / 'mem-home' / 'vault' / 'Tasks').glob('*.md')], ['home-branch'])
        self.assertIn(TEXT, self.ok(self.ws(self.a, 'brief')))  # a repository of its own is not taken for the home folder
        before = self.records(), {path: path.read_bytes() for path in (self.tmp / 'mem-home' / 'vault' / 'Tasks').iterdir()}
        setup = json.loads((self.a / '.ws-start.json').read_text(encoding='utf-8'))
        others = [json.dumps(dict(setup, exclude=made_for)) for made_for in (setup['exclude'], str(self.tmp / 'nowhere' / 'info' / 'exclude'), 7)]
        for text in (*others, '[]', '{'):  # a setup somebody else put into a subfolder
            (deep.parent / '.ws-start.json').write_text(text, encoding='utf-8')
            for folder in (deep.parent, deep):
                told = self.ws(folder, 'brief')
                self.assertNotIn(TEXT, told.stdout, folder)
                self.assertNotIn('Home only rule', told.stdout, folder)
                self.assertNotIn('Traceback', told.stderr)
                self.assertEqual(self.ws(folder, 'remember', 'Wrong place').returncode, 2)
        self.assertEqual(({path: path.read_bytes() for path in (self.tmp / 'mem-home' / 'vault' / 'Tasks').iterdir()}), before[1])
        self.assertEqual(self.records(), before[0])

    def test_git_names_that_do_not_belong_together_open_nothing(self):
        """Left over from `a`: its GIT_DIR, and a GIT_WORK_TREE that is not its folder."""
        other, notes = self.repo('other'), self.tmp / 'notes'
        self.git(other, 'checkout', '-q', '-b', 'aside')
        (other / 'sub').mkdir()
        notes.mkdir()
        manifest = self.mem / 'workspace.json'
        data = json.loads(manifest.read_text(encoding='utf-8'))
        manifest.write_text(json.dumps(dict(data, repos=[*data['repos'], str(other), str(notes)])), encoding='utf-8')
        before = self.records()
        for folder in (other / 'sub', notes):
            self.env.update(GIT_DIR=str(self.a / '.git'), GIT_WORK_TREE=str(folder))
            brief = self.ok(self.ws(folder, 'brief'))
            self.assertNotIn(TEXT, brief)
            self.assertIn('env -u GIT_DIR', brief)
            self.assertEqual(self.ws(folder, 'remember', 'Wrong place').returncode, 2)
            self.assertEqual(self.ws(folder, 'start', '--yes', '--no-import').returncode, 2)
            self.assertEqual(self.records(), before)
            self.assertFalse((folder / '.ws-start.json').exists())
        self.env.update(GIT_WORK_TREE=str(self.a))
        self.assertIn(TEXT, self.ok(self.ws(self.a, 'brief')))  # these two do
        del self.env['GIT_DIR'], self.env['GIT_WORK_TREE']
        store = self.repo('store')  # a home folder kept in an ordinary clone: core.worktree says so
        self.git(self.tmp, '--git-dir', str(store / '.git'), 'config', 'core.worktree', str(notes))
        self.env.update(GIT_DIR=str(store / '.git'), GIT_WORK_TREE=str(notes))
        self.ok(self.ws(notes, 'remember', 'Notes only rule'))
        self.assertIn('Notes only rule', self.ok(self.ws(notes, 'brief')))

    def test_a_repository_above_a_listed_plain_folder_opens_only_that_folder(self):
        self.outer()
        notes, other = self.tmp / 'notes', self.repo('other')
        notes.mkdir()
        config = self.mem / 'workspace.json'
        data = json.loads(config.read_text(encoding='utf-8'))
        config.write_text(json.dumps(dict(data, repos=[str(notes)])), encoding='utf-8')
        record = self.mem / 'vault' / 'Tasks' / f'{self.task}.md'
        record.write_text(record.read_text(encoding='utf-8').replace(str(self.a), str(notes)), encoding='utf-8')
        nested = notes / 'inner'
        self.git(self.tmp, 'clone', '-q', str(other), str(nested))
        for folder in (notes, nested):
            self.assertIn(TEXT, self.ok(self.ws(folder, 'brief')))
            self.check(folder, True)
        self.nothing_at(other)


if __name__ == '__main__':
    unittest.main()
