"""Recovery commands must reattach existing memory and the original assistant selection."""
import json
import os
import shlex
import unittest
from unittest import mock

import test_start
from testutil import run_ws
from ws import core, repo


class ReconnectAdviceTests(unittest.TestCase):
    setUp = test_start.StartTests.setUp
    start = test_start.StartTests.start

    def setup_custom(self):
        self.memory = (self.home / 'custom memory').resolve()
        code, output, error = self.start('--yes', '--workspace', str(self.memory), '--assistants', 'claude', '--no-import')
        self.assertEqual(code, 0, output + error)
        saved = run_ws('remember', 'Synthetic decision to retain')
        self.assertEqual(saved.returncode, 0, saved.stderr)

    def follow(self, commands):
        for command in commands:
            args = shlex.split(command)
            if args[0] == 'cd':
                os.chdir(args[1])
            else:
                self.assertEqual(args[:2], ['ws', 'start'])
                with mock.patch('builtins.input', return_value='y'):
                    code, out, err = self.start(*args[2:])
                self.assertEqual(code, 0, out + err)

    def assert_reconnected(self):
        state = json.loads((self.repo / '.ws-start.json').read_text(encoding='utf-8'))
        self.assertEqual(state['workspace'], str(self.memory))
        self.assertEqual(state['assistants'], ['claude'])
        self.assertFalse((self.home / '.ai-dev-workspace' / self.repo.name).exists())
        brief = run_ws('brief')
        self.assertEqual(brief.returncode, 0, brief.stderr)
        self.assertIn('Synthetic decision to retain', brief.stdout)

    def test_printed_status_recovery_from_memory_folder(self):
        self.setup_custom()
        target = self.repo / '.claude/rules/ai-dev-workspace.md'
        target.unlink()
        os.chdir(self.memory)
        result = run_ws('status', '--versions', '--json')
        self.assertEqual(result.returncode, 0, result.stderr)
        row = json.loads(result.stdout)['repos'][0]
        self.follow(row['commands'])
        self.assertTrue(target.is_file())
        self.assert_reconnected()

    def test_undo_prints_exact_reconnect_command(self):
        self.setup_custom()
        code, output, error = self.start('--undo')
        self.assertEqual(code, 0, output + error)
        self.assertIn(f'Removed the ws setup. Your saved notes stay in {self.memory}.', output)
        commands = [line.strip() for line in output.splitlines() if line.strip().startswith(('cd ', 'ws start'))]
        self.assertEqual(len(commands), 2, output)
        os.chdir(self.memory)
        self.follow(commands)
        self.assert_reconnected()

    def test_clean_undo_wording_not_used_for_other_outcomes(self):
        base = {'undone': True, 'root': 'synthetic-notes'}
        for flags, expected in (({'partial': True}, 'Kept edited repo wiring'),
                                ({'left': ['example.md']}, 'Removed repo wiring except'),
                                ({'memory_deleted': True}, 'private memory deleted at'),
                                ({'memory_gone': True}, 'private memory folder was already gone')):
            with self.subTest(flags=flags), mock.patch.object(repo, 'start', return_value={**base, **flags}):
                result = run_ws('start', '--undo')
                self.assertIn(expected, result.stdout)
                self.assertNotIn('Your saved notes stay in', result.stdout)

    def test_older_wiring_hint_from_workspace_names_origin_and_selection(self):
        self.setup_custom()
        target = self.repo / '.claude/rules/ai-dev-workspace.md'
        target.unlink()
        record = self.repo / '.ws-start.json'
        data = json.loads(record.read_text(encoding='utf-8'))
        data['kit_version'] = '0.0.1'
        record.write_text(json.dumps(data), encoding='utf-8')
        os.chdir(self.memory)
        hint = '\n'.join(repo.wiring_hints(repo.wiring_status(self.memory)))
        commands = [line.strip() for line in hint.splitlines() if line.strip().startswith(('cd ', 'ws start'))]
        self.assertEqual(len(commands), 3, hint)
        self.follow(commands)
        self.assertTrue(target.is_file())
        self.assert_reconnected()

    def test_local_version_match_does_not_claim_hooks_or_guards_active(self):
        self.setup_custom()
        for scenario in (0, 1, 2):
            result = run_ws('status', '--versions', '--text')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('ws doctor', result.stdout)
            self.assertIn('hook or guard', result.stdout)
            self.assertIn('not verified', result.stdout)
            if scenario == 0:
                path = self.repo / '.claude/settings.local.json'
                path.write_text('{"hooks":{}}', encoding='utf-8')
            elif scenario == 1:
                cfg = core.config(self.memory)
                cfg['packs'] = ['guards']
                (self.memory / 'workspace.json').write_text(json.dumps(cfg), encoding='utf-8')

    def test_preview_warns_that_hooks_run_and_existing_file_changes(self):
        with mock.patch('builtins.input', return_value='n'):
            _, _, first = self.start('--assistants', 'claude')
        self.assertIn('the hooks run by themselves', first)
        self.assertIn('ws start --diff', first)
        self.setup_custom()
        path = self.repo / '.mcp.json'
        data = json.loads(path.read_text(encoding='utf-8'))
        data['mcpServers']['ai-dev-workspace']['command'] = 'unrelated-fixture-command'
        path.write_text(json.dumps(data), encoding='utf-8')
        record = self.repo / '.ws-start.json'
        state = json.loads(record.read_text(encoding='utf-8'))
        state['kit_version'] = '0.0.1'
        record.write_text(json.dumps(state), encoding='utf-8')
        before = path.read_bytes()
        with mock.patch('builtins.input', return_value='n'):
            _, _, preview = self.start()
        self.assertIn('Local edits will be replaced in .mcp.json: the ai-dev-workspace MCP entry (command)', preview)
        self.assertIn('ws start --diff', preview)
        self.assertEqual(path.read_bytes(), before)
