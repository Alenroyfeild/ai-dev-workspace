"""Printed setup advice: commands run as pasted, and the replaced-edits warning appears only for real edits."""
import contextlib
import hashlib
import io
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from testutil import seeded_repo
from ws import cli, core

KIT = Path(__file__).resolve().parents[1]
WARNING = 'Local edits will be replaced'


class SetupAdviceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.home = base / 'my home'; self.home.mkdir()
        self.repo = base / 'my projects' / 'the repo'; self.repo.mkdir(parents=True)
        self.elsewhere = base / 'some other folder'; self.elsewhere.mkdir()
        patch = mock.patch.dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home), CODEX_HOME=str(self.home / '.codex'), WS_OFFLINE='1')
        patch.start(); self.addCleanup(patch.stop)
        seeded_repo(self.repo, 'feature/synthetic', {'AGENTS.md': 'User rules remain.\n'})
        old = Path.cwd(); os.chdir(self.repo); self.addCleanup(os.chdir, old)
        detection = mock.patch('ws.setup.detect', return_value=[]); detection.start(); self.addCleanup(detection.stop)

    def ws(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): code = cli.main(list(args))
        self.assertEqual(code, 0, out.getvalue() + err.getvalue())
        return out.getvalue() + err.getvalue()

    def edit_json(self, name, change, recorded=False, legacy=False):
        """Rewrite one wiring file; recorded=True means an older kit wrote these bytes (they match its record)."""
        target = self.repo / name
        data = json.loads(target.read_text(encoding='utf-8'))
        change(data)
        target.write_text(json.dumps(data), encoding='utf-8')
        record = self.repo / '.ws-start.json'
        state = json.loads(record.read_text(encoding='utf-8'))
        state['kit_version'] = '0.0.1'
        if recorded: state['files'][name]['sha'] = hashlib.sha256(target.read_bytes()).hexdigest()
        if recorded or legacy: state['files'][name].pop('owned', None)  # 0.4.0 and 0.4.1 did not record it
        record.write_text(json.dumps(state), encoding='utf-8')

    @unittest.skipIf(core.WINDOWS, 'POSIX shell')
    def test_printed_status_commands_run_line_by_line(self):
        memory = self.home / 'my mem'
        self.ws('start', '--yes', '--workspace', str(memory), '--assistants', 'claude', '--no-import')
        shim = self.home / 'shim'; shim.mkdir()
        (shim / 'ws').write_text('#!/bin/sh\nexec ' + shlex.join([sys.executable, str(KIT / 'bin/ws')]) + ' "$@"\n', encoding='utf-8')
        (shim / 'ws').chmod(0o755)
        (self.repo / '.claude/settings.local.json').unlink()
        os.chdir(memory)
        text = self.ws('status', '--versions', '--text')
        self.assertIn('missing: .claude/settings.local.json', text)
        commands = [line for line in text.splitlines() if line.startswith('  ')]
        self.assertEqual(len(commands), 3, text)
        env = dict(os.environ, PATH=str(shim) + os.pathsep + '/usr/bin:/bin')
        done = subprocess.run(['/bin/sh', '-e', '-c', '\n'.join(commands)], cwd=self.elsewhere, env=env, input='y\ny\n', capture_output=True, encoding='utf-8')
        self.assertEqual(done.returncode, 0, text + done.stdout + done.stderr)
        self.assertNotIn('not found', done.stderr)
        self.assertTrue((self.repo / '.claude/settings.local.json').is_file())
        os.chdir(self.repo)
        self.assertIn('Local version records match.', self.ws('status', '--versions', '--text'))

    def test_next_command_and_reason_never_share_a_line(self):
        from ws import versions
        report = {'cli': {'version': '1.0.0', 'source': 'x'}, 'records_match': False, 'repo_status': 'inspected',
                  'workspace': {'state': 'newer', 'version': '2.0.0', 'next': 'ws update', 'reason': 'Why.'},
                  'repos': [], 'scope': 's', 'reload_note': 'r'}
        self.assertIn('Template version: 2.0.0 (newer); Why.\n  ws update\n', versions.text(report))

    def test_first_setup_merging_user_files_and_ordinary_upgrade_do_not_warn(self):
        (self.repo / '.claude').mkdir()
        (self.repo / '.claude/settings.local.json').write_text('{"permissions": {"allow": []}}', encoding='utf-8')
        (self.repo / '.mcp.json').write_text('{"mcpServers": {"mine": {"command": "fixture"}}}', encoding='utf-8')
        self.assertNotIn('Local edits', self.ws('start', '--yes', '--no-import'))
        # An older kit wrote different hooks, MCP entry and rules text; nothing was edited since.
        self.edit_json('.claude/settings.local.json', lambda d: d['hooks']['Stop'][0]['hooks'][0].update(timeout=5), recorded=True)
        self.edit_json('.mcp.json', lambda d: d['mcpServers']['ai-dev-workspace']['args'].append('--old-flag'), recorded=True)
        record = self.repo / '.ws-start.json'
        state = json.loads(record.read_text(encoding='utf-8'))
        for name in ('CLAUDE.local.md', 'AGENTS.override.md'):
            if name not in state['files']: continue
            (self.repo / name).write_bytes(b'old instruction\n')
            state['files'][name]['sha'] = hashlib.sha256(b'old instruction\n').hexdigest()
        record.write_text(json.dumps(state), encoding='utf-8')
        output = self.ws('start', '--yes')
        self.assertIn('Refresh repo setup', output)
        self.assertNotIn('Local edits', output)

    def test_users_own_keys_beside_the_ws_entry_do_not_warn(self):
        self.ws('start', '--yes', '--no-import')
        for legacy in (False, True):
            with self.subTest(legacy=legacy):
                self.edit_json('.claude/settings.local.json', lambda d, mark=str(legacy): d.setdefault('permissions', {'allow': [mark]}), legacy=legacy)
                self.edit_json('.mcp.json', lambda d, mark=str(legacy): d['mcpServers'].update(mine={'command': mark}), legacy=legacy)
                self.assertNotIn('Local edits', self.ws('start', '--yes'))
                self.assertIn('mine', (self.repo / '.mcp.json').read_text(encoding='utf-8'))

    def test_user_edit_inside_a_ws_entry_names_what_is_replaced(self):
        self.ws('start', '--yes', '--no-import')
        for legacy in (False, True):
            with self.subTest(legacy=legacy):
                self.edit_json('.mcp.json', lambda d: d['mcpServers']['ai-dev-workspace'].update(env={'MINE': '1'}), legacy=legacy)
                self.edit_json('.claude/settings.local.json', lambda d: d['hooks']['Stop'][0]['hooks'][0].update(timeout=99), legacy=legacy)
                output = self.ws('start', '--yes')
                self.assertIn(WARNING + ' in .mcp.json: the ai-dev-workspace MCP entry (env). Compare with ws start --diff', output)
                self.assertIn(WARNING + ' in .claude/settings.local.json: the ai-dev-workspace Stop nudge hook (timeout).', output)
                self.assertNotIn('MINE', (self.repo / '.mcp.json').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
