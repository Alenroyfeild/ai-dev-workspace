"""Plugin entrypoints, only fixture homes and stdio subprocesses."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from ws import core
from testutil import isolate_home

KIT = Path(__file__).resolve().parents[1]


class PluginRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()
        isolate_home(self, self.base)
        self.repo = self.base / 'repo'
        self.repo.mkdir()
        subprocess.run(['git', 'init', '-q', str(self.repo)], check=True, capture_output=True)
        self.root = self.base / 'memory'
        core.init(self.root, 'synthetic', clients=[])
        cfg = core.config(self.root); cfg['repos'] = [str(self.repo)]
        (self.root / 'workspace.json').write_text(json.dumps(cfg))
        (self.repo / '.ws-start.json').write_text(json.dumps({'workspace': str(self.root), 'files': {}}))
        core.task_new(self.root, 'T1', 'Synthetic memory')
        core.claim(self.root, 'T1', 'fixture')
        core.remember(self.root, 'Store totals as integer cents.')
        self.env = dict(os.environ, WS_ROOT=str(self.root), WS_OFFLINE='1', PYTHONDONTWRITEBYTECODE='1')

    def wire(self, cwd):
        messages = [dict(jsonrpc='2.0', id=1, method='initialize', params={'protocolVersion': '2025-11-25'}),
                    dict(jsonrpc='2.0', id=2, method='tools/list'),
                    dict(jsonrpc='2.0', id=3, method='tools/call', params={'name': 'brief', 'arguments': {}}),
                    dict(jsonrpc='2.0', id=4, method='resources/list')]
        result = subprocess.run([sys.executable, str(KIT/'mcp/server.py'), '--plugin'], cwd=cwd,
                                env=self.env, input='\n'.join(map(json.dumps, messages))+'\n',
                                text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')
        return [json.loads(line)['result'] for line in result.stdout.splitlines()]

    def hook(self, payload, client='codex', raw=None):
        from ws import plugin_runtime
        output = io.StringIO()
        with mock.patch('sys.stdin', io.StringIO(raw if raw is not None else json.dumps(payload))), contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
            result = plugin_runtime.main(['--client', client])
        self.assertEqual(result, 0)
        return json.loads(output.getvalue())

    def test_outside_repo_ignores_ambient_workspace_and_never_dispatches_hook(self):
        from ws import cli
        with mock.patch.dict(os.environ, self.env), mock.patch.object(cli, 'main', side_effect=AssertionError('must not dispatch')):
            self.assertEqual(self.hook({'cwd': str(self.base), 'hook_event_name': 'SessionStart'}), {})

    def test_linked_hook_reuses_cli_with_bound_root_and_original_payload(self):
        from ws import cli
        payload = {'cwd': str(self.repo), 'hook_event_name': 'Stop', 'session_id': 'fixture'}
        def dispatch(args):
            self.assertEqual(args, ['--workspace-root', str(self.root), 'nudge', '--hook', '--client', 'codex'])
            self.assertEqual(json.load(sys.stdin), payload)
            print('{}')
            return 0
        with mock.patch.object(cli, 'main', side_effect=dispatch) as handler:
            self.assertEqual(self.hook(payload), {})
            handler.assert_called_once()

    def test_mcp_outside_repo_starts_but_does_not_expose_ambient_memory(self):
        before = {p: p.read_bytes() for p in self.base.rglob('*') if p.is_file()}
        replies = self.wire(self.base)
        self.assertEqual([t['name'] for t in replies[1]['tools']], ['brief'])
        self.assertLess(len(json.dumps(replies[1])), 500)
        self.assertTrue(replies[2]['isError'])
        self.assertIn('No ai-dev-workspace here: run `ws start`', replies[2]['content'][0]['text'])
        self.assertEqual(replies[3]['resources'], [])
        self.assertNotIn('integer cents', json.dumps(replies))
        self.assertEqual(before, {p: p.read_bytes() for p in self.base.rglob('*') if p.is_file()})

    def test_mcp_inside_linked_repo_reads_the_bound_memory(self):
        nested = self.repo / 'src'; nested.mkdir()
        replies = self.wire(nested)
        self.assertFalse(replies[2]['isError'])
        self.assertIn('integer cents', replies[2]['content'][0]['text'])

    def test_invalid_repo_link_fails_closed(self):
        cfg = core.config(self.root); cfg['repos'] = []
        (self.root / 'workspace.json').write_text(json.dumps(cfg))
        reply = self.hook({'cwd': str(self.repo), 'hook_event_name': 'SessionStart'})
        self.assertTrue(reply['systemMessage'].startswith('Memory NOT loaded: Repo memory link does not match this repo'))
        self.assertNotIn('integer cents', json.dumps(reply))
        self.assertTrue(self.wire(self.repo)[2]['isError'])

    def test_codex_pretooluse_runs_guard_only_when_the_guards_pack_is_on(self):
        from ws import cli
        payload = {'cwd': str(self.repo), 'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'tool_input': {'command': 'rm -rf ~'}}
        with mock.patch.object(cli, 'main', side_effect=AssertionError('guards pack is off')):
            self.assertEqual(self.hook(payload), {})  # a plugin must not add guards the user never opted into
        core.pack_add(self.root, 'guards')
        output = self.hook(payload)
        self.assertEqual(output['hookSpecificOutput']['permissionDecision'], 'deny')
        self.assertEqual(self.hook(dict(payload, tool_input={'command': 'ls'})), {})

    def test_codex_pretooluse_outside_a_started_repo_allows(self):
        core.pack_add(self.root, 'guards')
        self.assertEqual(self.hook({'cwd': str(self.base), 'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'tool_input': {'command': 'rm -rf ~'}}), {})

    def test_claude_plugin_never_runs_guard(self):
        from ws import plugin_runtime
        core.pack_add(self.root, 'guards')
        payload = {'cwd': str(self.repo), 'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'tool_input': {'command': 'rm -rf ~'}}
        output = io.StringIO()
        with mock.patch('sys.stdin', io.StringIO(json.dumps(payload))), contextlib.redirect_stdout(output):
            self.assertEqual(plugin_runtime.main(['--client', 'claude']), 0)
        self.assertEqual(json.loads(output.getvalue()), {})  # Claude's guard stays a repo hook, as before

    def test_codex_hook_skips_when_ws_start_already_wired_that_event(self):
        from ws import cli
        core.pack_add(self.root, 'guards')
        hooks = self.repo / '.codex/hooks.json'; hooks.parent.mkdir()
        hooks.write_text(json.dumps({'hooks': {'SessionStart': [], 'PreToolUse': []}}))
        (self.repo / '.ws-start.json').write_text(json.dumps({'workspace': str(self.root), 'files': {'.codex/hooks.json': {}}}))
        with mock.patch.object(cli, 'main', side_effect=AssertionError('ws start already runs this hook')):
            for event in ('SessionStart', 'PreToolUse'):
                self.assertEqual(self.hook({'cwd': str(self.repo), 'hook_event_name': event, 'tool_name': 'Bash', 'tool_input': {'command': 'rm -rf ~'}}), {}, event)
        with mock.patch.object(cli, 'main', side_effect=lambda args: print('{}') or 0) as handler:
            self.hook({'cwd': str(self.repo), 'hook_event_name': 'Stop'})  # not wired by ws start, so the plugin still serves it
            handler.assert_called_once()
        (self.repo / '.ws-start.json').write_text(json.dumps({'workspace': str(self.root), 'files': {}}))
        self.assertEqual(self.hook({'cwd': str(self.repo), 'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'tool_input': {'command': 'rm -rf ~'}})['hookSpecificOutput']['permissionDecision'], 'deny')  # a hooks.json ws did not write does not count


    def test_cursor_hooks_find_the_repo_from_workspace_roots_and_speak_cursor(self):
        # Cursor's common hook payload has workspace_roots but no cwd, and its preToolUse treats unreadable output as a block.
        brief = self.hook({'workspace_roots': [str(self.repo)], 'hook_event_name': 'sessionStart'}, 'cursor')
        self.assertIn('Saved task memory', brief['additional_context'])
        allow = {'permission': 'allow'}
        shell = {'hook_event_name': 'preToolUse', 'tool_name': 'Shell', 'tool_input': {'command': 'rm -rf ~'}, 'cwd': str(self.repo)}
        self.assertEqual(self.hook(shell, 'cursor'), allow)  # guards pack off
        self.assertEqual(self.hook(dict(shell, cwd=str(self.base)), 'cursor'), allow)  # outside a started repo
        self.assertEqual(self.hook({}, 'cursor', raw='not json'), allow)  # fail open with output Cursor can read
        core.pack_add(self.root, 'guards')
        self.assertEqual(self.hook(shell, 'cursor')['permission'], 'deny')
        self.assertEqual(self.hook(dict(shell, tool_input={'command': 'ls'}), 'cursor'), allow)
        self.assertEqual(self.hook({'workspace_roots': [str(self.base)], 'hook_event_name': 'sessionStart'}, 'cursor'), {})

    def test_cursor_hook_skips_when_ws_start_already_wired_that_event(self):
        from ws import cli
        core.pack_add(self.root, 'guards')
        hooks = self.repo / '.cursor/hooks.json'; hooks.parent.mkdir()
        hooks.write_text(json.dumps({'version': 1, 'hooks': {'sessionStart': [], 'preToolUse': []}}))
        (self.repo / '.ws-start.json').write_text(json.dumps({'workspace': str(self.root), 'files': {'.cursor/hooks.json': {}}}))
        with mock.patch.object(cli, 'main', side_effect=AssertionError('ws start already runs this hook')):
            self.assertEqual(self.hook({'workspace_roots': [str(self.repo)], 'hook_event_name': 'sessionStart'}, 'cursor'), {})
            self.assertEqual(self.hook({'cwd': str(self.repo), 'hook_event_name': 'preToolUse', 'tool_name': 'Shell', 'tool_input': {'command': 'rm -rf ~'}}, 'cursor'), {'permission': 'allow'})


class DoctorAutoPullTextTests(unittest.TestCase):
    def test_doctor_text_reports_the_saved_auto_pull_state(self):
        from ws.cli import text_doctor
        for consent in (True, False, None):
            with self.subTest(consent=consent):
                line = text_doctor({'team_workspace': {'privacy': 'attested', 'auto_pull': consent}})
                self.assertIn('automatic pulls ' + ('enabled (read-only)' if consent is True else 'off (consent required)'), line)
                self.assertNotIn('not active yet', line)
