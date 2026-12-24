"""A team keeps `.mcp.json` in Git. ws does not edit it, and sets up everything else: the tool server alone is left out."""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from testutil import isolate_home, rmtree_owned
from ws import core, repo as repo_setup

TEAM = '{"mcpServers": {"tickets": {"command": "tickets-server"}}}\n'
LEFT = 'Left out, because ws does not edit files that are in Git: '
FILES = ('.mcp.json', '.cursor/mcp.json', '.vscode/mcp.json', '.agents/mcp_config.json')


class ToolFileInGitTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix='team-')).resolve(); self.addCleanup(rmtree_owned, self.base, self.base); isolate_home(self, self.base)
        self.repo = self.base / 'app'; self.repo.mkdir(); self.git('init', '-q', '-b', 'main'); self.git('config', 'user.name', 'T'); self.git('config', 'user.email', 't@example.invalid')
        self.git('commit', '-q', '--allow-empty', '-m', 'x')

    def git(self, *args): return subprocess.run(['git', '-C', str(self.repo), *args], check=True, capture_output=True, text=True).stdout

    def commit(self, text=TEAM, names=('.mcp.json',)):
        for name in names:
            (self.repo / name).parent.mkdir(exist_ok=True)
            if text is not None: (self.repo / name).write_text(text, encoding='utf-8')
        self.git('add', '-f', *names); self.git('commit', '-q', '-m', 'team file')

    def ws(self, *args, code=0):
        run = subprocess.run([sys.executable, str(core.KIT / 'bin/ws'), *args], cwd=self.repo, input='', capture_output=True, encoding='utf-8')
        self.assertEqual(run.returncode, code, run.stdout + run.stderr); return run.stdout + run.stderr

    def start(self, *args, code=0): return self.ws('start', '--yes', '--no-import', *args, code=code)

    def files(self): return {p.relative_to(self.repo).as_posix(): p.read_bytes() for p in self.repo.rglob('*') if p.is_file() and '.git' not in p.relative_to(self.repo).parts}

    def state(self): return json.loads((self.repo / repo_setup.LINK).read_text(encoding='utf-8'))

    def server(self, name='.mcp.json'): return json.loads((self.repo / name).read_text(encoding='utf-8')).get(core.MCP_LOCATIONS['claude'][1], {}).get('ai-dev-workspace')

    def test_everything_but_the_tool_server_is_set_up(self):
        self.commit(names=FILES); team = self.files(); clients = 'claude,codex,cursor,copilot,antigravity'  # as bytes: Windows writes other line ends
        self.assertEqual(sorted(team), sorted(FILES))
        for args in (('--dry-run',), ('--yes',)):
            said = self.ws('start', '--no-import', '--assistants', clients, *args)
            for name in FILES: self.assertRegex(said, '(?m)^' + LEFT + '.*' + re.escape(name))
        self.assertEqual(said.count(LEFT), 1)
        for name in FILES: self.assertEqual((self.repo / name).read_text(encoding='utf-8'), TEAM)
        self.assertEqual(self.git('status', '--porcelain'), ''); self.assertFalse(set(FILES) & set(self.state()['files']))
        for name in ('.claude/settings.local.json', '.codex/hooks.json', '.cursor/hooks.json', repo_setup.CLAUDE_RULE): self.assertTrue((self.repo / name).is_file(), name)
        self.ws('remember', 'Money is integer cents'); self.assertIn('Money is integer cents', self.ws('brief'))
        self.assertNotIn('Next: ws start', self.ws('doctor', '--text'))
        before = self.files(); self.assertNotIn('Refresh', self.start()); self.assertEqual(self.files(), before)
        self.ws('start', '--undo', '--yes'); self.assertEqual(self.files(), team)

    def test_an_assistant_that_is_added_later_says_it_once(self):
        self.start('--assistants', 'codex'); self.commit(names=('.cursor/mcp.json',)); said = self.start('--assistants', 'codex,cursor')
        self.assertIn(LEFT + '.cursor/mcp.json. Cursor gets no ws tools (MCP)', said); self.assertTrue((self.repo / '.cursor/hooks.json').is_file())
        self.assertNotIn(LEFT, self.start()); self.assertEqual((self.repo / '.cursor/mcp.json').read_text(encoding='utf-8'), TEAM)

    def test_doctor_does_not_send_a_person_round_in_a_circle(self):
        self.commit(); self.start('--assistants', 'claude'); said = self.ws('doctor', '--text'); self.assertTrue(said.startswith('OK: '), said); self.assertIn('Claude', said.splitlines()[0])

    def test_what_the_team_wrote_there_stops_nothing(self):
        for text in ('{ not json', '[]', json.dumps({'mcpServers': {'ai-dev-workspace': {'command': 'python3', 'args': ['/home/colleague/ws/mcp/server.py']}}})):
            with self.subTest(text):
                self.commit(text); self.assertIn(LEFT, self.start()); self.assertEqual((self.repo / '.mcp.json').read_text(encoding='utf-8'), text)
                self.ws('start', '--undo', '--yes'); self.assertEqual((self.repo / '.mcp.json').read_text(encoding='utf-8'), text)

    def test_a_file_that_also_holds_the_hooks_still_stops_the_setup(self):
        for name, client in (('.claude/settings.local.json', 'claude'), ('.gemini/settings.json', 'gemini')):
            with self.subTest(name):
                self.commit('{}\n', (name, '.mcp.json')); before = self.files()
                self.assertIn(f'Start will not change tracked local files: {name}', self.start('--assistants', client, code=2)); self.assertEqual(self.files(), before)
                self.git('rm', '-q', '--cached', name); self.git('commit', '-q', '-m', 'out'); (self.repo / name).unlink()

    def test_our_entry_that_was_committed_does_not_stop_an_update(self):
        self.start('--assistants', 'claude'); self.commit(None)
        self.assertNotIn(LEFT, self.start()); self.assertEqual(self.server(), core.mcp_command(self.state()['workspace']))  # up to date: nothing to say
        data = json.loads((self.repo / '.mcp.json').read_text(encoding='utf-8')); data['mcpServers']['ai-dev-workspace']['args'][0] = '/old/python3.9/site-packages/ws/mcp/server.py'
        self.commit(json.dumps(data, indent=2) + '\n'); old = (self.repo / '.mcp.json').read_bytes()
        rule = self.repo / repo_setup.CLAUDE_RULE; rule.write_text('old', encoding='utf-8'); state = self.state()
        for name in (repo_setup.CLAUDE_RULE, '.mcp.json'): state['files'][name]['sha'] = core.hashlib.sha256((self.repo / name).read_bytes()).hexdigest()
        state['kit_version'] = '0.4.2'; (self.repo / repo_setup.LINK).write_text(json.dumps(state), encoding='utf-8')
        said = self.start(); self.assertIn(LEFT, said); self.assertIn(json.dumps(core.mcp_command(state['workspace'])), said)
        self.assertEqual((self.repo / '.mcp.json').read_bytes(), old); self.assertIn('ai-dev-workspace', rule.read_text(encoding='utf-8')); self.assertEqual(self.state()['kit_version'], core.kit_meta()['version'])

    def test_when_the_file_leaves_git_the_server_is_added(self):
        self.commit(); self.start('--assistants', 'claude'); self.assertIsNone(self.server())
        self.git('rm', '-q', '--cached', '.mcp.json'); self.git('commit', '-q', '-m', 'out'); state = self.state(); state['kit_version'] = '0.4.2'; (self.repo / repo_setup.LINK).write_text(json.dumps(state), encoding='utf-8')
        self.start(); self.assertEqual(self.server(), core.mcp_command(self.state()['workspace'])); self.assertIn('tickets', (self.repo / '.mcp.json').read_text(encoding='utf-8'))
        self.ws('start', '--undo', '--yes'); self.assertEqual(json.loads((self.repo / '.mcp.json').read_text(encoding='utf-8')), json.loads(TEAM))


if __name__ == '__main__':
    unittest.main()
