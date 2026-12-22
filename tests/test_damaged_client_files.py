"""Damaged assistant configuration files produce bounded, file-specific errors."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from testutil import seeded_repo
from ws import core


ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / 'bin' / 'ws'
NESTED_JSON = '[' * 100000 + '0' + ']' * 100000
CAN_TEST_CHMOD = os.name != 'nt' and hasattr(os, 'geteuid') and os.geteuid() != 0


class ClientFilesCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.home = base / 'home'
        self.home.mkdir()
        self.repo = base / 'repo'
        seeded_repo(self.repo, 'feature/damaged-json', {'README.md': 'fixture\n'})
        self.workspace = self.home / 'workspace'
        with mock.patch.dict(os.environ, self.env):
            core.init(self.workspace, 'damaged-client-fixture', repos=[str(self.repo)], clients=[])

    @property
    def env(self):
        return {'HOME': str(self.home), 'USERPROFILE': str(self.home),
                'CODEX_HOME': str(self.home / '.codex'), 'WS_OFFLINE': '1'}

    def ws(self, *args):
        return subprocess.run([sys.executable, '-B', str(BIN), *args], cwd=self.repo,
                              env=dict(os.environ, **self.env), text=True,
                              encoding='utf-8', errors='replace', capture_output=True, timeout=60)

    def snapshot(self):
        found = {}
        for base in (self.repo, self.home):
            for path in base.rglob('*'):
                if path.is_file(): found[(base.name, path.relative_to(base).as_posix())] = path.read_bytes()
        return found


class DamagedClientFilesTests(ClientFilesCase):
    def test_start_with_deep_client_json_is_actionable_exit_two_and_read_only(self):
        path = self.repo / '.mcp.json'
        path.write_text(NESTED_JSON, encoding='utf-8')
        before = self.snapshot()
        cache = self.home / 'Library/Caches/com.apple.python'
        with mock.patch.dict(os.environ, PYTHONPYCACHEPREFIX=str(cache)):
            result = self.ws('start', '--yes', '--assistants', 'claude')
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        message = result.stdout + result.stderr
        self.assertIn('.mcp.json', message)
        self.assertIn('nested too deeply', message.lower())
        self.assertNotIn('RecursionError', message)
        self.assertFalse(cache.exists(), 'the child must not write Python cache files in the fixture home')
        self.assertEqual(self.snapshot(), before)

    def test_undo_with_deep_client_json_is_actionable_exit_two_and_read_only(self):
        started = self.ws('start', '--yes', '--assistants', 'claude')
        self.assertEqual(started.returncode, 0, started.stdout + started.stderr)
        path = self.repo / '.mcp.json'
        path.write_text(NESTED_JSON, encoding='utf-8')
        before = self.snapshot()
        result = self.ws('start', '--undo', '--yes')
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        message = result.stdout + result.stderr
        self.assertIn('.mcp.json', message)
        self.assertIn('nested too deeply', message.lower())
        self.assertNotIn('RecursionError', message)
        self.assertEqual(self.snapshot(), before)

    def test_doctor_does_not_traceback_on_deep_client_json(self):
        path = self.repo / '.mcp.json'
        path.write_text(NESTED_JSON, encoding='utf-8')
        result = self.ws('--workspace-root', str(self.workspace), 'doctor', '--text')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn('Traceback', result.stderr)
        self.assertNotIn('RecursionError', result.stderr)

    @unittest.skipUnless(CAN_TEST_CHMOD, 'permission mode tests require a non-root POSIX user')
    def test_doctor_names_unreadable_codex_config(self):
        path = self.repo / '.codex' / 'config.toml'
        path.parent.mkdir()
        path.write_text('[mcp_servers]\n', encoding='utf-8')
        path.chmod(0)
        try:
            result = self.ws('--workspace-root', str(self.workspace), 'doctor', '--text')
        finally:
            path.chmod(0o600)
        text = result.stdout + result.stderr
        self.assertIn('.codex/config.toml', text)
        self.assertNotIn('workspace.json is unreadable', text)

    def undo_stays_byte_equal(self, body, expect_ok=None):
        started = self.ws('start', '--yes', '--assistants', 'claude')
        self.assertEqual(started.returncode, 0, started.stdout + started.stderr)
        (self.repo / '.mcp.json').write_text(body, encoding='utf-8')
        before = self.snapshot()
        result = self.ws('start', '--undo', '--yes')
        text = result.stdout + result.stderr
        self.assertNotIn('Traceback', text)
        if expect_ok is False:
            self.assertEqual(result.returncode, 2, text)
            self.assertIn('nested too deeply', text.lower())
            self.assertEqual(self.snapshot(), before, 'a refused undo must leave every file byte-identical')
        return result

    def test_undo_refusal_does_not_depend_on_stack_position(self):
        for depth in (150, 199):  # at or below the limit the file is read normally
            with self.subTest(depth=depth):
                self.setUp()
                body = '{"a":' + '[' * depth + ']' * depth + '}'
                result = self.undo_stays_byte_equal(body)
                self.assertNotIn('nested too deeply', (result.stdout + result.stderr).lower())
        for body in ('{"a":' + '[' * 989 + ']' * 989 + '}', '{"a":' + '[' * 201 + ']' * 201 + '}', '[' * 1000 + ']' * 1000):
            with self.subTest(depth=len(body)):
                self.setUp()
                self.undo_stays_byte_equal(body, expect_ok=False)

    def test_depth_scan_ignores_brackets_in_strings(self):
        self.assertEqual(core.json_loads('{"a": "' + '[' * 5000 + '"}'), {'a': '[' * 5000})
        with self.assertRaises(core.JsonTooDeep):
            core.json_loads('[' * 201 + ']' * 201)

    def test_doctor_and_audit_after_start_survive_deep_mcp_json(self):
        started = self.ws('start', '--yes', '--assistants', 'claude')
        self.assertEqual(started.returncode, 0, started.stdout + started.stderr)
        (self.repo / '.mcp.json').write_text(NESTED_JSON, encoding='utf-8')
        for args in (('--workspace-root', str(self.workspace), 'doctor', '--text'), ('audit', '--text')):
            with self.subTest(args=args[-2:]):
                result = self.ws(*args)
                self.assertNotIn('Traceback', result.stderr, result.stderr[-400:])
                self.assertIn(result.returncode, (0, 2), result.stdout + result.stderr)

    def test_guard_entries_treat_deep_settings_as_not_json(self):
        from ws import guards
        self.assertIsNone(guards._guard_entries(NESTED_JSON))
        self.assertEqual(guards._config_reason('{}', NESTED_JSON), '')
        self.assertEqual(guards._config_reason(NESTED_JSON, NESTED_JSON), '')


HOOK_FILES = {'claude': '.claude/settings.local.json', 'codex': '.codex/hooks.json', 'cursor': '.cursor/hooks.json',
              'vscode': '.github/hooks/ws.json', 'gemini': '.gemini/settings.json', 'antigravity': '.agents/hooks.json'}


class WrongTypeHooksTests(ClientFilesCase):
    """`hooks` that is text, or an event that is not a list, is a damaged file: refused, never "Already set up"."""
    def damage(self, assistant, kind):
        started = self.ws('start', '--yes', '--assistants', assistant)
        self.assertEqual(started.returncode, 0, started.stdout + started.stderr)
        path = self.repo / HOOK_FILES[assistant]
        self.assertTrue(path.is_file(), assistant + ' wrote no hook file')
        data = json.loads(path.read_text(encoding='utf-8'))
        if kind == 'text': data['hooks'] = 'text'
        else:
            event = next(iter(data['hooks']))
            data['hooks'][event] = {'command': 'user'}
        path.write_bytes((json.dumps(data) + '\n').encode())  # compact: a reformat shows as a byte change
        return path

    def test_start_refuses_wrong_type_hooks_and_changes_nothing(self):
        for assistant, relative in HOOK_FILES.items():
            for kind in ('text', 'event'):
                with self.subTest(assistant=assistant, kind=kind):
                    self.setUp()
                    path = self.damage(assistant, kind)
                    raw = path.read_bytes()
                    before = self.snapshot()
                    result = self.ws('start', '--yes', '--assistants', assistant)
                    text = result.stdout + result.stderr
                    self.assertEqual(result.returncode, 2, text)
                    self.assertIn('Partial setup', text)
                    self.assertNotIn('Already set up', text)
                    self.assertIn(relative, text)
                    self.assertNotIn('Traceback', text)
                    self.assertEqual(path.read_bytes(), raw)
                    self.assertEqual(self.snapshot(), before)

    def test_undo_keeps_wrong_type_hooks_file_byte_identical(self):
        for assistant, relative in HOOK_FILES.items():
            for kind in ('text', 'event'):
                with self.subTest(assistant=assistant, kind=kind):
                    self.setUp()
                    path = self.damage(assistant, kind)
                    raw = path.read_bytes()
                    result = self.ws('start', '--undo', '--yes')
                    text = result.stdout + result.stderr
                    self.assertNotIn('Traceback', text)
                    self.assertIn(relative, text)
                    self.assertEqual(path.read_bytes(), raw)

    def test_doctor_reports_wrong_type_hooks_file_as_not_wired(self):
        for assistant, relative in HOOK_FILES.items():
            for kind in ('text', 'event'):
                with self.subTest(assistant=assistant, kind=kind):
                    self.setUp()
                    self.damage(assistant, kind)
                    for flag in ('--text', '--json'):
                        result = self.ws('--workspace-root', str(self.home / '.ai-dev-workspace' / self.repo.name), 'doctor', flag)
                        text = result.stdout + result.stderr
                        self.assertNotIn('Traceback', text)
                        self.assertNotIn('OK:', text.split('\n')[0] if flag == '--text' else '')
                        self.assertIn(relative, text)
                        if flag == '--json':
                            self.assertEqual([i['file'] for i in json.loads(result.stdout)['unwired_hooks']], [relative])


class ByteOrderMarkUndoTests(ClientFilesCase):
    """Why undo deletes a BOM-prefixed hook file: without the BOM it is exactly what ws wrote, so removing it is the normal undo."""
    BOM = b'\xef\xbb\xbf'

    def test_bom_on_untouched_ws_file_is_removed_like_the_plain_file(self):
        self.assertEqual(self.ws('start', '--yes', '--assistants', 'claude').returncode, 0)
        path = self.repo / '.claude' / 'settings.local.json'
        plain = path.read_bytes()
        path.write_bytes(self.BOM + plain)
        result = self.ws('start', '--undo', '--yes')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(path.exists())

    def test_bom_with_a_user_key_keeps_the_user_text(self):
        self.assertEqual(self.ws('start', '--yes', '--assistants', 'claude').returncode, 0)
        path = self.repo / '.claude' / 'settings.local.json'
        data = json.loads(path.read_text(encoding='utf-8'))
        data['permissions'] = {'allow': ['Bash(ls)']}
        data['hooks']['Stop'] = [{'hooks': [{'type': 'command', 'command': 'echo mine'}]}]
        path.write_bytes(self.BOM + json.dumps(data).encode())
        result = self.ws('start', '--undo', '--yes')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        kept = json.loads(path.read_text(encoding='utf-8-sig'))
        self.assertEqual(kept['permissions'], {'allow': ['Bash(ls)']})
        self.assertEqual(kept['hooks'], {'Stop': [{'hooks': [{'type': 'command', 'command': 'echo mine'}]}]})


if __name__ == '__main__':
    unittest.main()
