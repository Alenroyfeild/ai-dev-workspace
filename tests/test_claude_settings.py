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
