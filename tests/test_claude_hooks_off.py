import contextlib
import io
import json
import os
import subprocess
from pathlib import Path
from unittest import mock

from test_ws import Base
from ws import cli, core, repo as repo_setup


class ClaudeHooksOffTests(Base):
    def started_repo(self, assistants=None):
        repo = self.root.parent / 'app'; repo.mkdir()
        subprocess.run(['git', 'init', '-q', '-b', 'main'], cwd=repo, check=True)
        subprocess.run(['git', '-c', 'user.name=F', '-c', 'user.email=f@example.invalid', 'commit', '-q', '--allow-empty', '-m', 'i'], cwd=repo, check=True)
        cwd = os.getcwd(); os.chdir(repo)
        try:
            with mock.patch('ws.setup.detect', return_value=[]), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                repo_setup.start(yes=True, assistants=assistants)
        finally: os.chdir(cwd)  # Windows cannot delete the current directory
        return repo, core.find_root(repo)

    def put(self, path, value, raw=None):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw if raw is not None else json.dumps({'disableAllHooks': value}).encode())
        return str(path)

    def user(self):
        return Path.home() / '.claude/settings.json'

    def test_no_setting_reports_nothing(self):
        repo, root = self.started_repo()
        self.assertEqual(repo_setup.claude_hooks_off(root), [])
        report = core.doctor(root)
        self.assertEqual(report['claude_hooks_off'], [])
        self.assertNotIn('Claude hooks are switched off', cli.doctor_verdict(report))
        self.assertNotIn('hooks are off', cli.text_doctor(report))

    def test_user_setting_is_reported_in_verdict_and_text(self):
        repo, root = self.started_repo()
        file = self.put(self.user(), True)
        report = core.doctor(root)
        self.assertEqual(report['claude_hooks_off'], [{'repo': str(repo.resolve()), 'file': file}])
        self.assertTrue(cli.doctor_verdict(report).startswith('Needs attention: Claude hooks are switched off'))
        self.assertIn(file, cli.doctor_verdict(report))
        self.assertIn('hooks are off', cli.text_doctor(report))

    def test_repo_without_claude_wiring_is_not_reported(self):
        repo, root = self.started_repo(assistants='codex')
        self.assertNotIn('.claude/settings.local.json', repo_setup.load(repo)['files'])
        self.put(self.user(), True)
        self.assertEqual(repo_setup.claude_hooks_off(root), [])

    def test_plugin_mode_repo_is_reported(self):
        repo, root = self.started_repo(assistants='codex')
        record = repo / repo_setup.LINK
        state = json.loads(record.read_text()); state['plugin'] = True
        record.write_text(json.dumps(state))
        self.assertEqual(repo_setup.claude_hooks_off(root), [], 'no setting yet')
        file = self.put(self.user(), True)
        self.assertEqual(repo_setup.claude_hooks_off(root), [{'repo': str(repo.resolve()), 'file': file}])

    def test_corrupt_start_record_does_not_crash_doctor(self):
        repo, root = self.started_repo()
        self.put(self.user(), True)
        (repo / repo_setup.LINK).write_text('{')
        self.assertEqual(repo_setup.claude_hooks_off(root), [])
        self.assertEqual(core.doctor(root)['claude_hooks_off'], [])

    def test_local_false_overrides_user_true(self):
        repo, root = self.started_repo()
        self.put(self.user(), True); self.put(repo / '.claude/settings.local.json', False)
        self.assertEqual(repo_setup.claude_hooks_off(root), [])

    def test_user_false_overrides_project_true(self):
        repo, root = self.started_repo()
        self.put(repo / '.claude/settings.json', True); self.put(self.user(), False)
        self.assertEqual(repo_setup.claude_hooks_off(root), [])

    def test_project_true_alone_is_reported(self):
        repo, root = self.started_repo()
        self.put(repo / '.claude/settings.json', True)
        file = str(repo.resolve() / '.claude/settings.json')  # doctor walks resolved roots (macOS: /var -> /private/var)
        self.assertEqual(repo_setup.claude_hooks_off(root), [{'repo': str(repo.resolve()), 'file': file}])

    def test_local_true_beats_user_false(self):
        repo, root = self.started_repo()
        self.put(self.user(), False); file = self.put(repo / '.claude/settings.local.json', True)
        self.assertEqual(repo_setup.claude_hooks_off_file(repo), file)

    def test_claude_config_dir_is_honoured(self):
        repo, root = self.started_repo()
        elsewhere = Path(self.tmp.name) / 'claude-config'
        file = self.put(elsewhere / 'settings.json', True)
        self.assertEqual(repo_setup.claude_hooks_off(root), [])
        with mock.patch.dict(os.environ, CLAUDE_CONFIG_DIR=str(elsewhere)):
            self.assertEqual(repo_setup.claude_hooks_off(root), [{'repo': str(repo.resolve()), 'file': file}])

    def test_recorded_config_dir_is_used_when_the_variable_is_unset(self):
        repo, root = self.started_repo()
        elsewhere = Path(self.tmp.name) / 'claude-config'
        file = self.put(elsewhere / 'settings.json', True)
        record = repo / '.ws-start.json'; state = json.loads(record.read_text())
        state['claude_config_dir'] = str(elsewhere); record.write_text(json.dumps(state))
        self.assertEqual(repo_setup.claude_hooks_off(root), [{'repo': str(repo.resolve()), 'file': file}])

    def test_invalid_json_does_not_crash(self):
        repo, root = self.started_repo()
        self.put(self.user(), None, raw=b'{not json')
        self.put(repo / '.claude/settings.json', None, raw=b'[]')
        self.assertEqual(repo_setup.claude_hooks_off(root), [])

    def test_bom_does_not_hide_the_setting(self):
        repo, root = self.started_repo()
        file = self.put(self.user(), None, raw=b'\xef\xbb\xbf' + json.dumps({'disableAllHooks': True}).encode())
        self.assertEqual(repo_setup.claude_hooks_off_file(repo), file)

    def test_non_bool_values_are_ignored(self):
        repo, root = self.started_repo()
        self.put(self.user(), 'true'); self.put(repo / '.claude/settings.json', 1)
        self.assertEqual(repo_setup.claude_hooks_off(root), [])
        file = self.put(repo / '.claude/settings.json', True)
        self.put(self.user(), 'false')  # a non-bool later value does not override the earlier true
        self.assertEqual(repo_setup.claude_hooks_off_file(repo), file)

    def test_support_card_counts_the_finding(self):
        from ws import support
        repo, root = self.started_repo()
        self.put(self.user(), True)
        card, _ = support.snapshot(root)
        self.assertEqual(card['counts']['doctor_findings']['claude_hooks_off'], 1)
        self.assertNotIn(str(repo.resolve()), json.dumps(card))
