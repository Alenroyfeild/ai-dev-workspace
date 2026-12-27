"""Ordinary terminal setup copy is different; script and full diff formats stay intact."""
import contextlib
import io
import json
import os
import subprocess
import unittest
from unittest import mock

import test_start
from ws import cli, core


class Terminal(io.StringIO):
    def isatty(self):
        return True


class SetupTerminalCopyTests(unittest.TestCase):
    setUp = test_start.StartTests.setUp
    start = test_start.StartTests.start

    def invoke(self, *args, answer='n', terminals=True, found=None):
        out, err = (Terminal(), Terminal()) if terminals else (io.StringIO(), io.StringIO())
        found = found if found is not None else {'claude': False, 'codex': False}
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), mock.patch('builtins.input', return_value=answer), mock.patch.object(core, 'cli_found', return_value=found):
            code = cli.main(list(args))
        return code, out.getvalue(), err.getvalue().replace(os.sep, '/')

    def _first(self, selected):
        flags = ('start', '--assistants', selected, '--no-import')
        base = {p.relative_to(self.repo).as_posix(): p.read_bytes()
                for p in self.repo.rglob('*') if p.is_file() and ('.git' not in p.relative_to(self.repo).parts or p.relative_to(self.repo).as_posix() == '.git/info/exclude')}
        code, _, preview = self.invoke(*flags, '--dry-run')
        self.assertEqual(code, 0, preview)
        self.assertIn('Private files (', preview)
        for line in ('Repo files:', 'Diff, no writes:', '--dry-run --diff', 'unverified', '--no-import', 'assistant provider', '"capture": false'):
            self.assertIn(line, preview)
        self.assertNotIn('lists them)', preview)
        code, _, refused = self.invoke(*flags)
        self.assertEqual(code, 0, refused)
        self.assertIn('Apply this setup? [y/N]', refused)
        self.assertFalse((self.home / '.ai-dev-workspace').exists())
        self.assertFalse((self.repo / '.ws-start.json').exists())
        for name, prior in base.items():
            self.assertEqual((self.repo / name).read_bytes(), prior)
        code, out, approved = self.invoke(*flags, answer='y')
        self.assertEqual(code, 0, approved)
        self.assertIn('Apply this setup? [y/N]', approved)
        self.assertIn('setup files saved; CLI not found on PATH', out)
        self.assertIn('ws brief now', out)
        self.assertNotIn('Open this repo in', out)
        self.assertIn('Next: task ', out)
        root = core.find_root(self.repo)
        actual = {p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()}
        names = approved.split('relative to workspace):\n', 1)[1].split('Diff, no writes:', 1)[0]
        listed = {n.strip() for n in names.replace('\n', ',').split(',') if n.strip()}
        self.assertEqual(actual, listed)
        after = {p.relative_to(self.repo).as_posix(): p.read_bytes()
                 for p in self.repo.rglob('*') if p.is_file() and ('.git' not in p.relative_to(self.repo).parts or p.relative_to(self.repo).as_posix() == '.git/info/exclude')}
        changed = {n for n, content in after.items() if base.get(n) != content}
        listed_repo = approved.split('Repo files: ', 1)[1].split('\n', 1)[0].replace(' (local exclusions)', '')
        self.assertEqual(changed, set(listed_repo.split(', ')))

    def test_claude_fresh_inventory_and_missing_cli(self):
        self._first('claude')

    def test_codex_fresh_inventory_and_missing_cli(self):
        self._first('codex')

    def test_both_fresh_inventory_and_missing_cli(self):
        self._first('claude,codex')

    def test_mixed_cli_open_only_available_client(self):
        code, out, err = self.invoke('start', '--assistants', 'claude,codex', '--no-import', answer='y', found={'claude': False, 'codex': True})
        self.assertEqual(code, 0, err)
        self.assertIn('Open this repo in Codex, trust the folder, type /hooks once', out)
        self.assertNotIn('Open this repo in Claude', out)
        self.assertIn('Claude: CLI not found on PATH', out)

    def test_imports_and_full_diff_keep_detailed_preview(self):
        for flags in ((), ('--no-import', '--diff')):
            code, _, err = self.invoke('start', '--assistants', 'claude', '--dry-run', *flags)
            self.assertEqual(code, 0, err)
            self.assertNotIn('Private files (', err)
            if '--diff' in flags:
                self.assertIn('@@', err)
            else:
                self.assertIn('Import to private knowledge (unverified): AGENTS.md', err)
        self.assertFalse((self.repo / '.ws-start.json').exists())

    def test_non_terminal_status_and_preview_unchanged_contract(self):
        code, out, err = self.invoke('start', '--assistants', 'codex', '--no-import', terminals=False, answer='y')
        self.assertEqual(code, 0, err)
        self.assertIn('Codex: configured (CLI not found)', out)
        self.assertIn('Open this repo in Codex, trust the folder, type /hooks once', out)
        self.assertNotIn('setup files saved;', out)
        self.assertIn('plus 26 private workspace files', err)
        self.assertIn('Changed lines:', err)
        self.assertNotIn('Private files (', err)

    def test_upgrade_last_line_after_migration_and_no_change(self):
        self.assertEqual(self.invoke('start', '--assistants', 'codex', '--no-import', answer='y')[0], 0)
        root = core.find_root(self.repo)
        for path in (root / 'workspace.json', self.repo / '.ws-start.json'):
            data = json.loads(path.read_text())
            data['kit_version'] = '0.4.2'
            path.write_text(json.dumps(data))
        for _ in range(2):
            code, out, err = self.invoke('upgrade', '--yes')
            self.assertEqual(code, 0, err)
            self.assertIn('Repo wiring for ', err)
            self.assertIn('  ws start', err)
            self.assertEqual(err.splitlines()[-1], 'Next: follow the repo wiring steps above, then start a new assistant session or reload MCP connections.')
        code, _, err = self.invoke('upgrade', '--yes', terminals=False)
        self.assertEqual(code, 0, err)
        self.assertNotIn('Next: follow the repo wiring', err)

    def test_ws_json_uses_script_copy_even_with_terminal(self):
        with mock.patch.dict(os.environ, WS_JSON='1'):
            code, out, err = self.invoke('start', '--assistants', 'codex', '--no-import', answer='y')
        self.assertEqual(code, 0, err)
        self.assertIn('Codex: configured (CLI not found)', out)
        self.assertNotIn('Private files (', err)

    def test_finished_branch_start_matches_brief_without_writes(self):
        self.assertEqual(self.invoke('start', '--assistants', 'codex', '--no-import', answer='y')[0], 0)
        root = core.find_root(self.repo)
        task = 'feature-synthetic'
        code, _, err = self.invoke('checkpoint', task, '--status', 'done')
        self.assertEqual(code, 0, err)
        original = core.task_path(root, task).read_bytes()
        code, brief, err = self.invoke('brief')
        self.assertEqual(code, 0, err)
        expected = 'Task feature-synthetic for branch feature/synthetic is done. To reopen it: ws checkpoint feature-synthetic --status in_progress --next "<next step>"; for new work, create a branch. To read what it saved: ws task show feature-synthetic.'
        self.assertIn(expected, brief)
        code, out, err = self.invoke('start', answer='y')
        self.assertEqual(code, 0, err)
        self.assertIn('Next: ' + expected, out)
        self.assertNotIn('work normally', out)
        self.assertIn('CLI not found on PATH', out)
        self.assertEqual(core.task_path(root, task).read_bytes(), original)
        code, piped, err = self.invoke('start', answer='y', terminals=False)
        self.assertEqual(code, 0, err)
        self.assertIn('Next: task feature-synthetic (feature/synthetic); work normally and save a checkpoint before stopping.', piped)
        with mock.patch.dict(os.environ, WS_JSON='1'):
            code, json_mode, err = self.invoke('start', answer='y')
        self.assertEqual(code, 0, err)
        self.assertEqual(json_mode, piped)
        self.assertEqual(core.task_path(root, task).read_bytes(), original)
        code, _, err = self.invoke('checkpoint', task, '--status', 'in_progress', '--next', 'Write a new test.')
        self.assertEqual(code, 0, err)
        code, out, err = self.invoke('start', answer='y')
        self.assertEqual(code, 0, err)
        self.assertIn('Next: task feature-synthetic (feature/synthetic); work normally and save a checkpoint before stopping.', out)
        self.assertNotIn(' is done.', out)

    def test_start_names_open_claimed_task_instead_of_finished_branch_record(self):
        self.assertEqual(self.invoke('start', '--assistants', 'codex', '--no-import', answer='y')[0], 0)
        root = core.find_root(self.repo)
        task = 'feature-synthetic'
        for args in (('remember', 'Use integer totals'),
                     ('task', 'new', 'DEMO-1', 'Demo'),
                     ('claim', 'DEMO-1'),
                     ('checkpoint', 'DEMO-1', '--status', 'in_progress', '--next', 'Write a demo test'),
                     ('checkpoint', task, '--status', 'done')):
            code, _, err = self.invoke(*args)
            self.assertEqual(code, 0, err)
        original = {p: core.task_path(root, p).read_bytes() for p in (task, 'DEMO-1')}
        code, brief, err = self.invoke('brief')
        self.assertEqual(code, 0, err)
        self.assertIn('Task DEMO-1:', brief)
        self.assertIn('Write a demo test', brief)
        for terminal in (True, False):
            with self.subTest(terminal=terminal):
                code, out, err = self.invoke('start', '--yes', '--no-import', terminals=terminal)
                self.assertEqual(code, 0, err)
                self.assertIn('Next: task DEMO-1 (selected by ws brief); name it when saving a checkpoint.', out)
                self.assertNotIn('Next: task feature-synthetic', out)
                self.assertNotIn('Next: Task feature-synthetic', out)
                self.assertNotIn('mention task feature-synthetic', out)
        with mock.patch.dict(os.environ, WS_JSON='1'):
            code, json_mode, err = self.invoke('start', '--yes', '--no-import')
            self.assertEqual(code, 0, err)
            self.assertEqual(json_mode, out)  # the last output above was piped
        for p, before in original.items():
            self.assertEqual(core.task_path(root, p).read_bytes(), before)
        code, _, err = self.invoke('checkpoint', 'DEMO-1', '--status', 'done')
        self.assertEqual(code, 0, err)
        code, brief, err = self.invoke('brief')
        self.assertEqual(code, 0, err)
        self.assertNotIn('Task DEMO-1:', brief)
        code, out, err = self.invoke('start', '--yes', '--no-import')
        self.assertEqual(code, 0, err)
        self.assertIn('Next: Task feature-synthetic for branch feature/synthetic is done.', out)

    def test_new_branch_without_task_points_to_the_brief_only_in_terminal(self):
        self.assertEqual(self.invoke('start', '--assistants', 'codex', '--no-import', answer='y')[0], 0)
        subprocess.run(['git', 'switch', '-q', '-c', 'feature/receipts'], check=True)
        code, out, err = self.invoke('start', answer='y')
        self.assertEqual(code, 0, err)
        self.assertIn('Next: no saved task (feature/receipts); run ws brief here for the next save step.', out)
        self.assertNotIn(' is done.', out)
        code, brief, err = self.invoke('brief')
        self.assertEqual(code, 0, err)
        self.assertIn('the first ws remember or ws checkpoint creates and claims it', brief)

        old = 'Next: no saved task (feature/receipts); work normally and save a checkpoint before stopping.'
        code, piped, err = self.invoke('start', answer='y', terminals=False)
        self.assertEqual(code, 0, err)
        self.assertIn(old, piped)
        with mock.patch.dict(os.environ, WS_JSON='1'):
            code, json_mode, err = self.invoke('start', answer='y')
        self.assertEqual(code, 0, err)
        self.assertEqual(json_mode, piped)
        code, preview, err = self.invoke('start', '--dry-run')
        self.assertEqual(code, 0, err)
        self.assertIn(old, preview)

    def test_new_branch_partial_result_keeps_repair_guidance(self):
        self.assertEqual(self.invoke('start', '--assistants', 'codex', '--no-import', answer='y')[0], 0)
        subprocess.run(['git', 'switch', '-q', '-c', 'feature/receipts'], check=True)
        from ws import repo
        saved = {}
        real_start = repo.start

        def record(*args, **kwargs):
            result = real_start(*args, **kwargs)
            saved.update(result)
            return result

        with mock.patch.object(repo, 'start', side_effect=record):
            self.assertEqual(self.invoke('start', answer='y')[0], 0)
        self.assertFalse(saved['task'])
        for flag, expected in (
                ('several', 'Next: several open tasks (feature/receipts); `ws task list` shows them. Name one by its ID when you save.'),
                ('finished', 'Next: all tasks found for branch feature/receipts are done; `ws task list` shows every task.')):
            with self.subTest(flag=flag), mock.patch.object(repo, 'start', return_value=dict(saved, **{flag: True})):
                code, out, err = self.invoke('start', answer='y')
                self.assertEqual(code, 0, out + err)
                self.assertIn(expected, out)
                self.assertNotIn('run ws brief here for the next save step', out)
        saved.update(partial=True, unconfigured={'codex': '.codex/hooks.json'})
        with mock.patch.object(repo, 'start', return_value=saved):
            code, out, err = self.invoke('start', answer='y')
        self.assertEqual(code, 2, out + err)
        self.assertIn('Next: fix Codex (.codex/hooks.json), then run ws start --yes; no saved task (feature/receipts); work normally and save a checkpoint before stopping.', out)
        self.assertNotIn('run ws brief here for the next save step', out)

    def test_partial_finished_setup_keeps_existing_repair_guidance(self):
        # Exercise the footer only with a normal synthetic partial result.
        # Do not alter or simulate any actual client configuration file.
        self.assertEqual(self.invoke('start', '--assistants', 'claude,codex', '--no-import', answer='y')[0], 0)
        self.assertEqual(self.invoke('checkpoint', 'feature-synthetic', '--status', 'done')[0], 0)
        from ws import repo
        saved = {}
        real_start = repo.start

        def record(*args, **kwargs):
            result = real_start(*args, **kwargs)
            saved.update(result)
            return result

        with mock.patch.object(repo, 'start', side_effect=record):
            code, _, err = self.invoke('start', answer='y')
            self.assertEqual(code, 0, err)
        self.assertEqual(saved['task'], 'feature-synthetic')
        saved.update(partial=True, unconfigured={'codex': '.codex/hooks.json'})
        with mock.patch.object(repo, 'start', return_value=saved):
            code, out, err = self.invoke('start', answer='y')
        self.assertEqual(code, 2, out + err)
        self.assertIn('Next: fix Codex (.codex/hooks.json), then run ws start --yes;', out)
        self.assertNotIn(' is done.', out)
