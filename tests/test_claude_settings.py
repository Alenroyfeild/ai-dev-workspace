import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from ws import claude_settings, cli


@unittest.skipUnless(shutil.which('git'), 'Git required')
class ClaudeSettingsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.repo = self.root / 'main checkout'
        self.repo.mkdir()
        self.user = self.root / 'config'
        self.user.mkdir()
        env = patch.dict(os.environ, {'CLAUDE_CONFIG_DIR': str(self.user)})
        env.start()
        self.addCleanup(env.stop)
        self.git('init', '-q', '--template=')
        self.git('-c', 'user.email=test@example.invalid', '-c', 'user.name=Test',
                 'commit', '-qm', 'fixture', '--allow-empty')

    def git(self, *args):
        subprocess.run(['git', '-C', str(self.repo), *args], check=True, capture_output=True)

    @staticmethod
    def put(file, value):
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(value), encoding='utf-8')

    def assert_attention(self, result):
        report = {'workspace': 'synthetic', 'valid': True, 'configured_clients': {'claude': True},
                  'claude_settings': result}
        verdict = cli.doctor_verdict(report)
        self.assertTrue(verdict.startswith('Needs attention: Claude settings files:'), verdict)
        self.assertIn('Effective hook state is unknown', verdict)
        self.assertIn(': ' + result['files'][0]['file'], cli.text_doctor(report))

    def test_linked_checkout_preserves_both_local_observations(self):
        linked = self.root / 'linked checkout'
        self.git('worktree', 'add', '--detach', str(linked))
        current_file = linked / '.claude/settings.local.json'
        main_file = self.repo / '.claude/settings.local.json'
        for main, local in ((True, None), (True, False), (False, True)):
            with self.subTest(main=main, local=local):
                self.put(main_file, {'disableAllHooks': main})
                if local is not None:
                    self.put(current_file, {'disableAllHooks': local})
                before = {f: f.read_bytes() for f in (main_file, current_file) if f.exists()}
                result = claude_settings.observe(linked)
                self.assertEqual(result['worktree'], 'linked checkout')
                self.assertEqual(result['files'][2:], [
                    {'scope': 'current checkout local', 'file': str(current_file),
                     'state': 'missing' if local is None else str(local).lower()},
                    {'scope': 'main checkout local', 'file': str(main_file), 'state': str(main).lower()},
                ])
                self.assert_attention(result)
                self.assertEqual({f: f.read_bytes() for f in (main_file, current_file) if f.exists()}, before)

    def test_conflicting_project_and_user_never_picks_a_version(self):
        for user in (True, False):
            with self.subTest(user=user):
                self.put(self.user / 'settings.json', {'disableAllHooks': user})
                self.put(self.repo / '.claude/settings.json', {'disableAllHooks': not user})
                result = claude_settings.observe(self.repo)
                self.assertEqual(result['worktree'], 'main checkout')
                self.assertEqual([r['state'] for r in result['files']],
                                 [str(user).lower(), str(not user).lower(), 'missing'])
                self.assertIn('conflicting', result['attention'])
                for qualifier in ('2.1.353', 'managed policy', 'session options'):
                    self.assertIn(qualifier, result['note'])
                self.assert_attention(result)

    def test_invalid_files_are_not_a_boolean_and_contents_do_not_leak(self):
        file = self.user / 'settings.json'
        for content in ('{', '[]', '{"disableAllHooks": 1}', '{"disableAllHooks": false, "disableAllHooks": true}',
                        '{"disableAllHooks": true, "cleanupPeriodDays": "sentinel"}',
                        '{"disableAllHooks": false, "cleanupPeriodDays": "sentinel"}',
                        '{"disableAllHooks": false, "cleanupPeriodDays": NaN}'):
            with self.subTest(content=content):
                file.write_text(content, encoding='utf-8')
                result = claude_settings.observe(self.repo)
                self.assertEqual(result['files'][0]['state'], 'invalid')
                self.assertNotIn('sentinel', json.dumps(result))
                self.assert_attention(result)

    def test_the_settings_of_the_folder_doctor_runs_from_are_inspected(self):
        inner = self.repo / 'services' / 'api'
        self.put(inner / '.claude/settings.json', {'disableAllHooks': True})
        result = claude_settings.observe(inner)
        self.assertIn({'scope': 'current folder project', 'file': str(inner / '.claude/settings.json'), 'state': 'true'},
                      result['files'])
        self.assertEqual(result['attention'], 'disableAllHooks=true observed')
        for top in (self.repo, self.root):  # the repo root and a folder outside any repo add no row
            self.assertNotIn('current folder project', [r['scope'] for r in claude_settings.observe(top)['files']])

    def test_damaged_settings_are_a_note_unless_claude_is_connected(self):
        (self.user / 'settings.json').write_text('{', encoding='utf-8')
        observed = claude_settings.observe(self.repo)
        report = {'workspace': 'synthetic', 'valid': True, 'claude_settings': observed,
                  'configured_clients': {'claude': False, 'codex': True}}
        self.assertTrue(cli.doctor_verdict(report).startswith('OK:'), cli.doctor_verdict(report))
        text = cli.text_doctor(report)
        self.assertIn('Note: Claude settings files: invalid or unreadable settings files.', text)
        for connected in ({'configured_clients': {'claude': True}}, {'claude_selected': True}):  # plugin mode writes no hook file
            with self.subTest(connected=connected):
                verdict = cli.doctor_verdict({**report, **connected})
                self.assertTrue(verdict.startswith('Needs attention: Claude settings files:'), verdict)
                self.assertNotIn('Note: Claude settings', cli.text_doctor({**report, **connected}))

    def test_doctor_after_ws_start_judges_settings_by_the_chosen_assistants(self):
        (self.user / 'settings.json').write_text('{', encoding='utf-8')
        env = {**os.environ, 'PYTHONPATH': str(Path(__file__).resolve().parents[1]), 'HOME': str(self.root),
               'USERPROFILE': str(self.root), 'CODEX_HOME': str(self.root / '.codex'), 'WS_OFFLINE': '1'}
        env.pop('WS_ROOT', None)

        def ws(*args):
            proc = subprocess.run([sys.executable, '-B', '-m', 'ws.cli', *args], cwd=self.repo,
                                  capture_output=True, text=True, env=env)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            return proc.stdout

        for assistants, first in (('codex', 'OK:'), ('claude', 'Needs attention: Claude settings files:')):
            with self.subTest(assistants=assistants):
                ws('start', '--yes', '--assistants', assistants, '--workspace', str(self.root / ('memory-' + assistants)))
                self.assertTrue(ws('doctor', '--text').startswith(first), ws('doctor', '--text'))
                ws('start', '--undo', '--yes')

    def test_doctor_counts_a_repo_where_the_plugin_feeds_claude(self):
        env = {**os.environ, 'PYTHONPATH': str(Path(__file__).resolve().parents[1]), 'HOME': str(self.root),
               'USERPROFILE': str(self.root), 'CODEX_HOME': str(self.root / '.codex'), 'WS_OFFLINE': '1'}
        env.pop('WS_ROOT', None)

        def ws(*args):
            proc = subprocess.run([sys.executable, '-B', '-m', 'ws.cli', *args], cwd=self.repo,
                                  capture_output=True, text=True, env=env)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            return proc.stdout

        ws('start', '--yes', '--assistants', 'codex', '--workspace', str(self.root / 'memory'))
        self.put(self.user / 'settings.json', {'enabledPlugins': {'ai-dev-workspace@ai-dev-workspace': True},
                                               'disableAllHooks': True})
        text = ws('doctor', '--text')
        self.assertTrue(text.startswith('Needs attention: Claude settings files: disableAllHooks=true observed.'), text)
        self.assertNotIn('Claude is not connected', text)

    def test_actual_doctor_json_names_only_observed_settings(self):
        self.put(self.user / 'settings.json', {'disableAllHooks': False, 'other': 'sentinel'})
        proc = subprocess.run([sys.executable, '-m', 'ws.cli', 'doctor', '--json'],
                              cwd=self.repo, capture_output=True, text=True, check=True,
                              env={**os.environ, 'PYTHONPATH': str(Path(__file__).resolve().parents[1]),
                                   'HOME': str(self.root), 'USERPROFILE': str(self.root), 'WS_OFFLINE': '1'})
        settings = json.loads(proc.stdout)['claude_settings']
        self.assertEqual(settings['files'][0], {
            'scope': 'user', 'file': str(self.user / 'settings.json'), 'state': 'false',
        })
        self.assertEqual(settings['worktree'], 'main checkout')
        self.assertIsNone(settings['attention'])
        self.assertNotIn('sentinel', proc.stdout)
