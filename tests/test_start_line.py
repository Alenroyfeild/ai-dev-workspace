import contextlib
import io
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from testutil import isolate_home, rmtree_owned, run_ws
from ws import core, handover, plugin_runtime, start_line

LOST = 'Memory NOT loaded: '
HOOK_FILES = {'claude': '.claude/settings.local.json', 'codex': '.codex/hooks.json'}


class StartLineTests(unittest.TestCase):
    """The line a user reads at session start: the last check, and saved notes that were not loaded."""
    ASSISTANTS = 'claude'

    def setUp(self):
        self.base = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(rmtree_owned, self.base, self.base)
        self.home = isolate_home(self, self.base)
        self.before = Path.cwd(); self.addCleanup(os.chdir, self.before)
        self.repo = self.project('shop')

    def git(self, repo, *args):
        cmd = ['git', '-C', str(repo), '-c', 'user.name=Synthetic', '-c', 'user.email=synthetic@example.invalid', '-c', 'core.hooksPath=/dev/null', *args]
        return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()

    def project(self, name, branch='feat'):
        repo = self.base / name; repo.mkdir(parents=True)
        self.git(repo, 'init', '-q', '-b', branch)
        self.git(repo, 'config', 'core.autocrlf', 'false')
        (repo / 'a.py').write_bytes(b'a = 1\n')
        self.git(repo, 'add', 'a.py'); self.git(repo, 'commit', '-qm', 'one')
        self.ws(repo, 'start', '--yes', '--assistants', self.ASSISTANTS)
        return repo

    def ws(self, repo, *args, code=0, **more):
        run = run_ws(*args, cwd=repo, **more)
        self.assertEqual(run.returncode, code, run.stdout + run.stderr)
        return run

    def start(self, repo=None, client='claude'):
        """(what the user reads, what the assistant gets) at a session start."""
        repo = repo or self.repo
        payload = {'hook_event_name': 'SessionStart', 'cwd': str(repo), 'session_id': 's1', 'source': 'startup'}
        reply = json.loads(self.ws(repo, 'brief', '--hook', '--client', client, input=json.dumps(payload)).stdout)
        return reply.get('systemMessage', ''), reply.get('hookSpecificOutput', {}).get('additionalContext', '') or reply.get('additional_context', '')

    def root(self, repo=None):
        return Path(json.loads(((repo or self.repo) / '.ws-start.json').read_text())['workspace'])

    def record(self, repo=None):
        return self.root(repo) / 'vault/Tasks/feat.md'

    def saved(self, repo=None):
        """Three decisions, a next step and one ordinary session start."""
        repo = repo or self.repo
        for number in range(3): self.ws(repo, 'remember', f'Decision number {number}: use the blue form')
        self.ws(repo, 'checkpoint', '--status', 'in_progress', '--next', 'go on with the form')
        said, _ = self.start(repo)
        self.assertEqual(said, 'Remembered: 3 decisions · next: go on with the form')
        return self.record(repo)

    def tasks(self, repo=None):
        return sorted(p.name for p in (self.root(repo) / 'vault/Tasks').glob('*.md'))

    # --- the last check ---

    def test_the_line_says_whether_the_last_check_still_counts(self):
        self.saved()
        self.ws(self.repo, 'check', '--', 'git', '--version')
        for client in ('claude', 'codex'):
            self.assertEqual(self.start(client=client)[0], 'Remembered: 3 decisions · last recorded check still counts · next: go on with the form')
        (self.repo / 'a.py').write_bytes(b'a = 2\n')
        self.assertEqual(self.start()[0], 'Remembered: 3 decisions · last recorded check older than the code · next: go on with the form')
        self.ws(self.repo, 'check', '--', 'git', 'no-such-command', code=1)
        self.assertEqual(self.start()[0], 'Remembered: 3 decisions · last recorded check failed, the last pass is older than the code · next: go on with the form')

    def test_the_line_and_the_brief_judge_once_and_alike(self):
        root = self.root(); self.saved(); os.chdir(self.repo)
        self.ws(self.repo, 'check', '--', 'git', '--version')
        tested = self.git(self.repo, 'rev-parse', 'HEAD')
        def edit(value): (self.repo / 'a.py').write_bytes(value)
        for name, step, own_answer in (('current', lambda: None, True), ('edited', lambda: edit(b'a = 2\n'), True),
                                       ('committed', lambda: self.git(self.repo, 'commit', '-qam', 'two'), True),
                                       ('tested files again', lambda: self.git(self.repo, 'reset', '-q', '--hard', tested), True),
                                       ('other branch', lambda: self.git(self.repo, 'switch', '-qc', 'side'), False)):
            with self.subTest(name):
                step()
                core._brief(root, 'feat')
                full = start_line.CheckAge
                with unittest.mock.patch.object(start_line, 'CheckAge', side_effect=full) as asked:
                    line = start_line.with_check(root, 'feat', 'Remembered: 1 decision')
                self.assertEqual(asked.called, not own_answer)  # the brief compared these files a moment ago
                core._BRIEF_GIT.checked = None
                self.assertEqual(start_line.with_check(root, 'feat', 'Remembered: 1 decision'), line)

    def test_the_words_fit_every_form_of_the_line(self):
        root, record = self.root(), self.saved()
        for line, want in (('Remembered: saved context', 'Remembered: saved context'), ('Remembered: next: go', 'Remembered: next: go'),
                           ('No saved memory yet for feat · next: x', 'No saved memory yet for feat · next: x')):
            self.assertEqual(start_line.with_check(root, 'feat', line), want)  # no check yet: unchanged
        self.ws(self.repo, 'check', '--', 'git', '--version')
        for line, want in (('Remembered: saved context', 'Remembered: saved context · last recorded check still counts'),
                           ('Remembered: next: go', 'Remembered: last recorded check still counts · next: go'),
                           ('Remembered: 1 decision', 'Remembered: 1 decision · last recorded check still counts'),
                           ('', ''), ('No saved memory yet for feat · next: x', 'No decision or next step saved yet for feat · last recorded check still counts · next: x')):
            self.assertEqual(start_line.with_check(root, 'feat', line), want)
        self.assertTrue(record.is_file())

    # --- a record that cannot be loaded ---

    def damaged(self, change, words):
        record = self.saved(); before = self.tasks()
        change(record)
        for client in ('claude', 'codex', 'cursor', 'claude'):  # said at every start until it is repaired
            said, brief = self.start(client=client)
            line = said or brief.splitlines()[0]
            self.assertTrue(line.startswith(LOST), line)
            self.assertIn(words, line)
            self.assertIn('feat.md', line)
            self.assertTrue(brief.startswith(line), brief[:200])
        self.assertEqual([t for t in self.tasks() if t not in before], [])  # no second, empty task covers it up

    def test_an_emptied_record_is_said(self): self.damaged(lambda p: p.write_bytes(b''), 'is empty')
    def test_a_deleted_record_is_said(self): self.damaged(lambda p: p.unlink(), 'is gone')
    def test_zero_bytes_are_said(self): self.damaged(lambda p: p.write_bytes(bytes(900)), 'zero bytes')
    def test_a_lost_header_is_said(self): self.damaged(lambda p: p.write_bytes(p.read_bytes().replace(b'---', b'', 1)), 'lost its header')
    def test_git_conflict_marks_are_said(self):
        self.damaged(lambda p: p.write_bytes(p.read_bytes().replace(b'## Handoff', b'<<<<<<< ours\n## Handoff\n=======\n>>>>>>> theirs', 1)), 'unresolved git conflict markers')
    def test_conflict_marks_are_named_by_every_command_and_nothing_is_saved(self):
        record = self.saved(); good = record.read_bytes()
        record.write_bytes(good.replace(b'## Handoff', b'<<<<<<< ours\n## Handoff\n=======\n>>>>>>> theirs', 1)); marked, before = record.read_bytes(), self.tasks()
        for args in (('brief',), ('remember', 'x'), ('checkpoint', '--status', 'in_progress', '--next', 'x'), ('check', '--next', 'x', '--', 'git', '--version')):
            with self.subTest(args[0]):
                r = subprocess.run([sys.executable, str(core.KIT / 'bin/ws'), *args], cwd=self.repo, capture_output=True, encoding='utf-8')
                self.assertEqual(r.returncode, 0 if args[0] == 'brief' else 2, r.stdout + r.stderr)
                self.assertIn(f'feat has unresolved git conflict markers: open {start_line.shown(record)}, keep one side', r.stdout + r.stderr)  # the whole way: nobody knows `vault`
        self.assertEqual((record.read_bytes(), self.tasks()), (marked, before))
        record.write_bytes(good); self.assertTrue(self.start()[0].startswith('Remembered: 3 decisions'))

    def test_a_header_cut_in_the_middle_is_said(self): self.damaged(lambda p: p.write_bytes(p.read_bytes()[:40]), 'lost its header')

    @unittest.skipIf(os.name == 'nt' or hasattr(os, 'geteuid') and os.geteuid() == 0, 'permissions are not enforced here')
    def test_an_unreadable_record_is_said(self):
        self.addCleanup(lambda: self.record().chmod(0o600))
        self.damaged(lambda p: p.chmod(0), 'cannot be read. Next: check its permissions')

    def test_the_line_ends_when_the_record_is_back(self):
        record = self.saved(); data = record.read_bytes()
        record.write_bytes(b'')
        self.assertTrue(self.start()[0].startswith(LOST))
        record.write_bytes(data)
        self.assertEqual(self.start()[0], 'Remembered: 3 decisions · next: go on with the form')

    def test_a_save_after_the_loss_is_kept_in_a_new_task_and_says_so(self):
        for change in (lambda p: p.write_bytes(b''), lambda p: p.unlink()):
            with self.subTest():
                record = self.record()
                if not record.is_file() or not record.stat().st_size: self.repo = self.project('shop2'); record = self.record()
                self.saved(); change(record)
                run = self.ws(self.repo, 'remember', 'Use the green form')
                self.assertIn(LOST, run.stderr); self.assertIn('Created and claimed task BR-', run.stderr)
                self.assertEqual(self.start()[0], 'Remembered: 1 decision')

    def test_a_damaged_own_branch_task_is_left_alone_by_the_next_save(self):
        self.git(self.repo, 'switch', '-qc', 'other'); self.start()
        own = next(p for p in (self.root() / 'vault/Tasks').glob('BR-*.md'))
        own.write_bytes(b'')
        self.assertTrue(self.start()[0].startswith(LOST))
        self.ws(self.repo, 'remember', 'Use the green form')
        self.assertEqual(own.read_bytes(), b'')
        self.assertEqual(self.start()[0], 'Remembered: 1 decision')

    def test_a_record_that_lost_its_end_is_said_until_it_changes(self):
        record = self.saved(); text = record.read_bytes()
        record.write_bytes(text[:text.index(b'## Handoff') + 14])
        for _ in range(3):
            said, brief = self.start()
            self.assertTrue(said.startswith('Memory only partly loaded: '), said)
            self.assertIn('lost its part Do not redo since the last start. Next: restore it from a backup.', said)
            self.assertIn('Next action: go on with the form', brief)  # what is left is still handed over
        self.ws(self.repo, 'remember', 'Use the green form')
        self.assertTrue(self.start()[0].startswith('Remembered: 1 decision'))
        self.assertTrue(self.start()[0].startswith('Remembered: 1 decision'))

    # --- no false alarm ---

    def test_other_damage_and_other_branches_stay_quiet(self):
        record = self.saved(); good = self.start()[0]
        (record.parent / 'OTHER-1.md').write_bytes(b'')
        self.assertEqual(self.start()[0], good)
        self.git(self.repo, 'switch', '-qc', 'new')
        self.assertTrue(self.start()[0].startswith('No saved memory yet for BR-'))
        self.git(self.repo, 'switch', '-q', 'feat')
        self.assertEqual(self.start()[0], good)

    def test_a_record_moved_to_another_id_or_branch_stays_quiet(self):
        record = self.saved()
        moved = record.with_name('SHOP-1.md'); moved.write_text(record.read_text().replace('id: feat', 'id: SHOP-1')); record.unlink()
        self.assertTrue(self.start()[0].startswith('Remembered: 3 decisions'))
        moved.write_text(core.set_meta(moved.read_text(), {'branch': 'later'}))
        self.assertTrue(self.start()[0].startswith('No saved memory yet for BR-'))

    def test_two_starts_in_the_same_second_are_told_apart(self):
        """Seen on Linux: both receipts had the same whole second, and the folder's order decided which start was the last one."""
        self.saved(); root = self.root(); parts = {'place': 'here', 'parts': []}
        for turn, task in enumerate(('A-1', 'B-1', 'C-1', 'A-1', 'C-1', 'B-1', 'A-1')):
            with unittest.mock.patch.object(handover.time, 'time', return_value=2000000000 + turn / 10): handover.record(root, 'claude', task, parts)
            self.assertEqual(handover.last(root, place='here')['task'], task)
        for damaged in ('"x"', 'NaN', '1e400', '9999999999.5', 'null', '[]'):  # only the finer time is lost, never the answer
            for path in (root / '.ws/handover').glob('*.json'):
                row = json.loads(path.read_text())
                if row.get('place') == 'here': path.write_text(json.dumps({**row, 'exact': 0}).replace('"exact": 0', '"exact": ' + damaged))
            self.assertIn(handover.last(root, place='here')['task'], ('A-1', 'B-1', 'C-1'))

    def test_the_same_branch_name_in_two_repositories(self):
        """One damaged record speaks for its own repository only, also when both share a workspace."""
        other = self.base / 'store'; other.mkdir()
        self.git(other, 'init', '-q', '-b', 'feat'); (other / 'a.py').write_bytes(b'a = 1\n')
        self.git(other, 'add', 'a.py'); self.git(other, 'commit', '-qm', 'one')
        config = self.root() / 'workspace.json'; data = json.loads(config.read_text()); data['repos'].append(str(other)); config.write_text(json.dumps(data))
        link = json.loads((self.repo / '.ws-start.json').read_text()); link['files'] = {}
        (other / '.ws-start.json').write_text(json.dumps(link))
        record = self.saved(); self.start(other); mine = [t for t in self.tasks() if t.startswith('BR-')]
        self.assertEqual(len(mine), 1)
        (record.parent / mine[0]).unlink()
        self.assertTrue(self.start(other)[0].startswith(LOST))
        self.assertTrue(self.start()[0].startswith('Remembered: 3 decisions'))

    def test_receipts_without_the_new_fields_are_no_news(self):
        self.saved()
        for path in (self.root() / '.ws/handover').glob('*.json'):
            row = json.loads(path.read_text()); path.write_text(json.dumps({k: row[k] for k in ('client', 'task', 'at', 'ws')}))
        self.assertEqual(handover.last(self.root(), task='feat'), {})
        self.assertEqual(self.start()[0], 'Remembered: 3 decisions · next: go on with the form')

    # --- the way to the notes is broken ---

    def broken(self, words):
        for client in ('claude', 'codex', 'cursor'):
            said, brief = self.start(client=client)
            self.assertTrue(brief.startswith(LOST), brief[:200]); self.assertIn(words, brief)
            if client != 'cursor': self.assertEqual(said, brief)

    def test_a_damaged_workspace_file(self):
        self.saved(); (self.root() / 'workspace.json').write_text('{')
        self.broken('workspace.json is damaged. Next: restore it from a backup, or fix the JSON by hand.')

    def test_a_private_folder_that_is_gone(self):
        self.saved(); root = self.root(); root.rename(self.base / 'elsewhere')
        self.broken('is gone. Next: if you moved it, run `ws start --workspace "NEW-PLACE"` in this repository')

    def test_a_damaged_link(self):
        self.saved(); (self.repo / '.ws-start.json').write_text('{')
        self.broken('.ws-start.json is damaged. Next: restore it from a backup')

    def test_the_plugin_says_it_too(self):
        self.saved(); (self.root() / 'workspace.json').write_text('{')
        for event, loud in (('SessionStart', True), ('Stop', False)):
            payload = io.StringIO(json.dumps({'hook_event_name': event, 'cwd': str(self.repo)}))
            out = io.StringIO()
            with unittest.mock.patch('sys.stdin', payload), contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(plugin_runtime.main(['--client', 'claude']), 0)
            self.assertEqual(json.loads(out.getvalue()).get('systemMessage', '').startswith(LOST), loud)

    def test_a_folder_without_setup_stays_silent(self):
        plain = self.base / 'plain'; plain.mkdir()
        self.assertEqual(self.ws(plain, 'brief', '--hook', '--client', 'claude', input='{"hook_event_name": "SessionStart"}').stdout.strip(), '{}')

    @unittest.skipIf(os.name == 'nt', 'the printed line is tried in a POSIX shell')
    def test_a_renamed_main_folder_names_a_line_that_repairs_it(self):
        """In the worktree of a renamed repository; the folder names are as hostile as a shell can stand."""
        for number, name in enumerate(("it's here", '$(touch PWNED)', 'w*')):
            with self.subTest(name):
                main = self.project(f'{name}/main{number}', 'trunk'); side = main.parent / 'side'
                self.git(main, 'worktree', 'add', '-q', '-b', 'feat', str(side)); self.ws(side, 'start', '--yes', '--assistants', 'claude')
                self.assertTrue(self.start(side)[0])
                new = main.with_name(f'new{number}'); main.rename(new)
                said, _ = self.start(side)
                self.assertTrue(said.startswith(LOST + 'Git no longer finds the main folder of this worktree.'), said)
                line = said.split('`')[1]
                self.assertEqual(shlex.split(line), ['git', 'worktree', 'repair', str(side)])
                subprocess.run(['/bin/sh', '-c', line], cwd=new, check=True, capture_output=True)
                self.assertFalse(list(self.base.rglob('PWNED')))
                self.assertNotIn(LOST, self.start(side)[0])


class ExactCommandTests(unittest.TestCase):
    def test_a_command_that_cannot_be_shown_exactly_is_not_printed(self):
        # The line joins spaces and has a limit: `git worktree repair '/x/my project'` for "my  project" would name another folder.
        for name, exact in (('my project', True), ("it's $(touch PWNED) w*", True), ('my  project', False), ('a\tb', False), ('a\u202eb', False), ('v' * 120 + '/' + 'w' * 200, False)):
            if os.name == 'nt' and (set(name) & set('*\t') or len(name) > 200): continue  # no such folder there
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temp:
                folder = Path(temp).resolve() / name; folder.mkdir(parents=True)
                (folder / '.git').write_text('gitdir: ' + str(Path(temp).resolve() / 'main/.git/worktrees/x') + '\n', encoding='utf-8')
                said = json.dumps(start_line.failed('claude', core.WsError(start_line.lost_main(folder))), ensure_ascii=False)
                command = json.dumps('`' + core.command_line(['git', 'worktree', 'repair', str(folder)]) + '`', ensure_ascii=False)[1:-1]
                self.assertEqual(command in said, exact, said)
                self.assertIn('then `ws start` there.', said)
                if not exact: self.assertIn('`git worktree repair` followed by the path of this worktree in quotes', said)



@unittest.skipIf(os.name == 'nt', 'the written command is run in a POSIX shell')
class WrittenHookTests(StartLineTests):
    """Every case above once more, with the hook command exactly as `ws start` wrote it.

    That command names the private folder (`--workspace-root`), so the program takes another way than `ws brief --hook` alone."""
    ASSISTANTS = 'claude,codex'

    def start(self, repo=None, client='claude'):
        if client not in HOOK_FILES: return super().start(repo, client)
        repo = repo or self.repo
        name = HOOK_FILES[client]
        source = repo if (repo / name).is_file() else self.repo  # a second folder of the same workspace has no hooks of its own
        hooks = json.loads((source / name).read_text(encoding='utf-8'))['hooks']['SessionStart']
        commands = [h['command'] for group in hooks for h in group['hooks'] if ' brief ' in h['command']]
        self.assertEqual(len(commands), 1, commands)
        self.assertIn('--workspace-root', commands[0])
        payload = {'hook_event_name': 'SessionStart', 'cwd': str(repo), 'session_id': 's1', 'source': 'startup'}
        run = subprocess.run(commands[0], shell=True, cwd=repo, input=json.dumps(payload), capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        reply = json.loads(run.stdout)
        return reply.get('systemMessage', ''), reply.get('hookSpecificOutput', {}).get('additionalContext', '')


if __name__ == '__main__':
    unittest.main()
