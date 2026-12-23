"""A Git repository of its own inside a connected one. A command goes by the folder it is called in: nothing is read from or saved into the
outer project's task there. A hook goes by the session it belongs to: `cd inner` must not take the outer notes away, also after a compact."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from testutil import isolate_home, rmtree_owned
from ws import core

OWN = 'Money is integer cents in the outer project'
KINDS = ('other branch', 'same branch', 'submodule')


def git(folder, *args):
    return subprocess.run(['git', '-c', 'protocol.file.allow=always', '-C', str(folder), *args], check=True, capture_output=True, text=True).stdout.strip()


class RepositoryInsideAnotherTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix='inner-')).resolve(); self.addCleanup(rmtree_owned, self.base, self.base); isolate_home(self, self.base)
        self.outer = self.project(self.base / 'code' / 'api'); self.notes = Path.home().resolve() / '.ai-dev-workspace'
        self.ws(self.outer, 'start', '--yes', '--no-import'); self.ws(self.outer, 'remember', OWN)
        self.ws(self.outer, 'checkpoint', '--status', 'in_progress', '--next', 'Write the refund test')

    def ws(self, folder, *args, code=0):
        run = subprocess.run([sys.executable, str(core.KIT / 'bin/ws'), *args], cwd=folder, input='', capture_output=True, encoding='utf-8')
        if code is not None: self.assertEqual(run.returncode, code, f'{args}: {run.stdout}{run.stderr}')
        return run.stdout + run.stderr

    def project(self, path, branch='main'):
        path.mkdir(parents=True); git(path, 'init', '-q', '-b', branch); git(path, 'config', 'user.name', 'T'); git(path, 'config', 'user.email', 't@example.invalid')
        (path / 'README.md').write_text(path.name + '\n', encoding='utf-8'); git(path, 'add', '-A'); git(path, 'commit', '-q', '-m', path.name)
        return path

    def inner(self, kind):
        if kind != 'submodule': return self.project(self.outer / kind.replace(' ', '-'), 'other' if kind == 'other branch' else 'main')
        git(self.outer, 'submodule', 'add', '-q', str(self.project(self.base / 'code' / 'lib')), 'lib')
        return self.outer / 'lib'

    def saved(self): return {str(p): p.read_bytes() for p in sorted((self.notes / 'api' / 'vault').rglob('*')) if p.is_file()}

    def hook(self, client, event, session, now, **more):
        """Run the hook line that `ws start` wrote for the outer project: the session began in `session`, the assistant is in `now`."""
        file = '.claude/settings.local.json' if client == 'claude' else '.codex/hooks.json'
        line = json.loads((self.outer / file).read_text(encoding='utf-8'))['hooks'][event][0]['hooks'][0]['command']
        env = {k: v for k, v in os.environ.items() if k != 'CLAUDE_PROJECT_DIR'}
        if client == 'claude': env['CLAUDE_PROJECT_DIR'] = str(session)
        run = subprocess.run(line, shell=True, cwd=now, env=env, capture_output=True, encoding='utf-8',
                             input=json.dumps({'hook_event_name': event, 'session_id': 's-1', 'cwd': str(now), **more}))
        self.assertEqual(run.returncode, 0, run.stderr)
        return run.stdout + run.stderr

    def test_commands_in_the_inner_one_read_and_save_nothing_of_the_outer_one(self):
        for kind in KINDS:
            with self.subTest(kind):
                inner = self.inner(kind); before = self.saved()
                for args in (('brief',), ('resume',)):
                    said = self.ws(inner, *args, code=None)
                    self.assertNotIn(OWN, said, args); self.assertIn('ws start', said, args)
                for args in (('remember', 'Inner decision'), ('checkpoint', '--status', 'in_progress', '--next', 'Inner step'), ('check', '--', sys.executable, '-c', 'pass')):
                    said = self.ws(inner, *args, code=2)  # an assistant notices a refusal by its exit code
                    self.assertEqual(self.saved(), before, f'{args}: {said}'); self.assertNotIn(OWN, said, args)
                    self.assertIn('run `ws start`', said, args); self.assertIn(f'of its own inside {self.outer}', said, args)

    def test_both_ways_on_work(self):
        for kind in KINDS:
            with self.subTest(kind):
                inner = self.inner(kind)
                self.assertIn('pass --task <id>', self.ws(inner, 'remember', 'x', code=2)); self.ws(inner, 'remember', f'By name from {kind}', '--task', 'main')
                self.assertIn('ws checkpoint <id> --status', self.ws(inner, 'checkpoint', '--status', 'in_progress', '--next', 'x', code=2))
                self.ws(inner, 'checkpoint', 'main', '--status', 'in_progress', '--next', f'Step from {kind}')
                self.assertIn('ws check --task <id>', self.ws(inner, 'check', '--', sys.executable, '-c', 'pass', code=2))
                self.ws(inner, 'check', '--task', 'main', '--next', f'Step after {kind}', '--', sys.executable, '-c', 'pass')
                seen = self.ws(self.outer, 'resume'); self.assertIn(f'By name from {kind}', seen); self.assertIn(f'Step after {kind}', seen)
                self.ws(inner, 'start', '--yes', '--no-import'); self.ws(inner, 'remember', 'Inner decision')
                self.assertEqual(core.find_root(inner), self.notes / inner.name)
                self.assertIn('Inner decision', self.ws(inner, 'brief')); self.assertNotIn(OWN, self.ws(inner, 'brief'))
                self.assertNotIn('Inner decision', self.ws(self.outer, 'resume')); self.assertIn(OWN, self.ws(self.outer, 'resume'))

    def test_projects_below_a_connected_home_folder_do_not_get_its_notes(self):
        home = Path.home().resolve(); git(home, 'init', '-q', '-b', 'main'); git(home, 'config', 'user.name', 'T'); git(home, 'config', 'user.email', 't@example.invalid')
        git(home, 'commit', '-q', '--allow-empty', '-m', 'settings'); self.ws(home, 'start', '--yes', '--no-import', '--workspace', str(self.base / 'home-notes'))
        self.ws(home, 'remember', 'The editor is set in one place'); project = self.project(home / 'code' / 'shop')
        self.assertIn('set in one place', self.ws(home, 'brief')); (home / 'plain').mkdir(); self.assertIn('set in one place', self.ws(home / 'plain', 'brief'))
        self.assertNotIn('set in one place', self.ws(project, 'brief')); self.assertIn('run `ws start`', self.ws(project, 'remember', 'x', code=2))

    def test_a_session_of_the_outer_one_keeps_its_notes_after_cd(self):
        for kind in KINDS:
            inner = self.inner(kind)
            for client in ('claude', 'codex'):
                for source in ('startup', 'compact'):
                    with self.subTest(kind, client=client, source=source):
                        self.assertIn(OWN, self.hook(client, 'SessionStart', self.outer, inner, source=source))
                with self.subTest(kind, client=client, event='Stop'):
                    self.assertNotIn('not in the workspace', self.hook(client, 'Stop', self.outer, inner, stop_hook_active=False))

    def test_after_cd_a_new_branch_of_the_outer_one_gets_its_task(self):
        inner = self.inner('same branch'); git(self.outer, 'switch', '-q', '-c', 'refund')
        self.hook('claude', 'SessionStart', self.outer, inner, source='compact')
        tasks = [p.read_text(encoding='utf-8') for p in (self.notes / 'api/vault/Tasks').glob('*.md')]
        self.assertEqual([f'repo: {self.outer}\n' in t for t in tasks if 'branch: refund\n' in t], [True]); self.assertEqual(len(tasks), 2)

    def test_a_session_keeps_its_notes_after_cd_to_another_project_and_saves_nothing_new_there(self):
        other = self.project(self.base / 'code' / 'web'); before = self.saved()
        self.assertIn(OWN, self.hook('claude', 'SessionStart', self.outer, other, source='compact'))
        self.assertEqual({p for p in self.saved() if '/Tasks/' in p and p.endswith('.md')}, {p for p in before if '/Tasks/' in p and p.endswith('.md')})
        self.assertNotIn(OWN, self.hook('claude', 'SessionStart', other, other, source='startup'))
        self.assertNotIn(OWN, self.hook('codex', 'SessionStart', other, other, source='startup'))

    def test_after_cd_the_decision_of_the_session_is_captured_for_the_outer_task(self):
        inner = self.inner('other branch'); log = self.base / 'talk.jsonl'
        log.write_text('\n'.join(json.dumps({'type': who, 'sessionId': 's-1', 'message': {'role': who, 'content': content}}) for who, content in (
            ('user', 'We decided: refunds are rounded down.'), ('assistant', [{'type': 'tool_use', 'name': 'Read'}, {'type': 'text', 'text': 'Noted.'}]))) + '\n', encoding='utf-8')
        self.hook('claude', 'SessionStart', self.outer, self.outer, source='startup')
        self.hook('claude', 'PreCompact', self.outer, inner, transcript_path=str(log), trigger='auto')
        self.assertIn('refunds are rounded down', (self.notes / 'api/vault/Tasks/main.md').read_text(encoding='utf-8'))

    def test_a_session_that_began_in_the_inner_one_gets_the_way_on_and_no_notes(self):
        for kind in KINDS:
            with self.subTest(kind):
                inner = self.inner(kind); said = self.hook('claude', 'SessionStart', inner, inner, source='startup')
                self.assertNotIn(OWN, said); self.assertIn('ws start', said)

    def test_a_hook_that_tells_nothing_is_treated_like_a_command(self):
        inner = self.inner('same branch'); plain = self.outer / 'src'; plain.mkdir()
        for folder, line, shown in ((inner, (), False), (inner, ('--workspace-root', str(self.notes / 'api')), True), (plain, (), True)):
            for client in ('claude', 'codex'):
                with self.subTest(str(folder), line=line, client=client):
                    run = subprocess.run([sys.executable, str(core.KIT / 'bin/ws'), *line, 'brief', '--hook', '--client', client], cwd=folder, capture_output=True, encoding='utf-8',
                                         env={k: v for k, v in os.environ.items() if k != 'CLAUDE_PROJECT_DIR'}, input='{"hook_event_name":"SessionStart","source":"startup"}')
                    self.assertEqual((run.returncode, OWN in run.stdout), (0, shown), run.stdout + run.stderr)
                    if not shown: self.assertIn('ws start', run.stdout)

    def test_the_tool_server_goes_by_the_folder_it_was_started_in(self):
        inner = self.inner('other branch')
        ask = [{'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2024-11-05', 'capabilities': {}, 'clientInfo': {'name': 't', 'version': '1'}}},
               {'jsonrpc': '2.0', 'method': 'notifications/initialized'}, {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call', 'params': {'name': 'brief', 'arguments': {}}}]
        for folder, shown in ((self.outer, True), (inner, False)):
            run = subprocess.run([sys.executable, str(core.KIT / 'mcp/server.py'), '--root', str(self.notes / 'api')], cwd=folder, capture_output=True, encoding='utf-8',
                                 input='\n'.join(map(json.dumps, ask)) + '\n')
            self.assertIn('"id": 2', run.stdout.replace('"id":2', '"id": 2'), run.stderr); self.assertEqual(OWN in run.stdout, shown, run.stdout)

    def test_a_subfolder_and_a_worktree_inside_are_the_same_project(self):
        plain = self.outer / 'src' / 'money'; plain.mkdir(parents=True); self.assertIn(OWN, self.ws(plain, 'brief'))
        tree = self.outer / '.claude' / 'worktrees' / 'side'; git(self.outer, 'worktree', 'add', '-q', '-b', 'side', str(tree))
        self.assertNotIn('not in the workspace', self.ws(tree, 'brief'))
        self.assertNotIn('repository of its own', self.ws(tree, 'brief'))
        self.assertIn(OWN, self.hook('claude', 'SessionStart', self.outer, plain, source='compact'))
        self.ws(tree, 'remember', 'Side decision'); seen = self.hook('claude', 'SessionStart', self.outer, tree, source='compact')
        self.assertIn('Side decision', seen); self.assertNotIn(OWN, seen)

    def test_a_listed_inner_one_and_a_listed_folder_without_git_stay_as_they_are(self):
        inner = self.inner('other branch'); path = self.notes / 'api' / 'workspace.json'; cfg = json.loads(path.read_text(encoding='utf-8'))
        path.write_text(json.dumps({**cfg, 'repos': [*cfg['repos'], str(inner)]}), encoding='utf-8')
        self.assertNotIn('not in the workspace', self.ws(inner, 'brief', code=None))
        folder = self.base / 'many'; one = self.project(folder / 'one'); root = self.base / 'by-hand'
        self.ws(self.base, 'init', str(root)); path = root / 'workspace.json'; cfg = json.loads(path.read_text(encoding='utf-8'))
        path.write_text(json.dumps({**cfg, 'repos': [str(folder)]}), encoding='utf-8')
        for step in (None, ('checkout', '-q', '--detach')):  # also when it is detached, as a submodule normally is
            if step: git(one, *step)
            said = self.ws(one, '--workspace-root', str(root), 'brief', code=None)
            self.assertNotIn('not in the workspace', said); self.assertNotIn('of its own inside', said); self.assertNotIn('detached', said)


if __name__ == '__main__':
    unittest.main()
