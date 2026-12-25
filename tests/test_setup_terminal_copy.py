"""Ordinary terminal setup copy is different; script and full diff formats stay intact."""
import contextlib
import io
import json
import os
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
