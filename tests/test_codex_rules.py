import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from ws import cli, codex_rules, core, guards, packs, repo as repo_module
from testutil import seeded_repo


class RuleExampleTests(unittest.TestCase):
    def test_every_example_agrees_with_the_guard_hook(self):
        for rule in codex_rules.RULES:
            for command in rule['match']:
                with self.subTest(command=command): self.assertTrue(guards.command_reason(command), command)
            for command in rule['not_match']:
                with self.subTest(command=command): self.assertEqual(guards.command_reason(command), '', command)

    def test_rules_file_is_one_ws_start_tracks(self):
        self.assertIn(codex_rules.NAME, repo_module.FILES)

    def test_parity_table_names_the_rules_file(self):  # the parity test does not check the command-rules row
        table = (Path(__file__).resolve().parents[1] / 'docs' / 'CLIENT-PARITY.md').read_text(encoding='utf-8')
        row = next(line for line in table.splitlines() if line.startswith('| `rules:commands`'))
        self.assertIn(codex_rules.NAME, row)

    @unittest.skipUnless(shutil.which('codex'), 'codex CLI not on PATH')
    def test_codex_loads_the_file_and_forbids_only_the_matches(self):
        with tempfile.TemporaryDirectory() as tmp:
            rules = Path(tmp) / 'ws.rules'; rules.write_bytes(codex_rules.render())
            for rule in codex_rules.RULES:
                for command, forbidden in [(c, True) for c in rule['match']] + [(c, False) for c in rule['not_match']]:
                    with self.subTest(command=command):
                        result = subprocess.run(['codex', 'execpolicy', 'check', '--rules', str(rules), *command.split()], capture_output=True, text=True, timeout=60)
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertEqual('"forbidden"' in result.stdout, forbidden, result.stdout)


class StartRulesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / 'home'; self.home.mkdir()
        self.repo = Path(self.tmp.name) / 'repo'; self.repo.mkdir()
        patch = mock.patch.dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home), CODEX_HOME=str(self.home / '.codex'), WS_OFFLINE='1')
        patch.start(); self.addCleanup(patch.stop)
        seeded_repo(self.repo, 'feature/synthetic', {'README.md': 'Fixture.\n'})
        self.old = Path.cwd(); os.chdir(self.repo); self.addCleanup(os.chdir, self.old)
        detection = mock.patch('ws.setup.detect', return_value=[]); detection.start(); self.addCleanup(detection.stop)
        self.rules = self.repo / codex_rules.NAME

    def start_ok(self, *args):
        output = io.StringIO(); preview = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(preview): code = cli.main(['start', *args])
        self.assertEqual(code, 0, f'ws start {" ".join(args)} exited {code}\nstdout: {output.getvalue()}\nstderr: {preview.getvalue()}')
        return preview.getvalue()

    def test_guards_pack_adds_the_rules_and_removing_it_takes_them_out(self):
        self.start_ok('--yes')
        self.assertFalse(self.rules.exists())
        root = core.find_root(self.repo)
        core.pack_add(root, 'guards')
        self.start_ok('--yes')
        self.assertEqual(self.rules.read_bytes(), codex_rules.render())
        self.assertNotIn(codex_rules.NAME, subprocess.run(['git', 'status', '--porcelain', '--untracked-files=all'], cwd=self.repo, capture_output=True, text=True, check=True).stdout)
        packs.remove(root, 'guards')
        self.start_ok('--yes')
        self.assertFalse(self.rules.exists())
        self.assertNotIn(codex_rules.NAME, json.loads((self.repo / '.ws-start.json').read_text())['files'])
        self.start_ok('--undo', '--yes')
        self.assertFalse((self.repo / '.codex/rules').exists())

    def test_undo_removes_the_rules_and_their_folder(self):
        self.start_ok('--yes')
        core.pack_add(core.find_root(self.repo), 'guards')
        self.start_ok('--yes')
        self.assertTrue(self.rules.is_file())
        self.start_ok('--undo', '--yes')
        self.assertFalse((self.repo / '.codex').exists())

    def test_no_rules_without_codex(self):
        self.start_ok('--yes', '--assistants', 'claude')
        core.pack_add(core.find_root(self.repo), 'guards')
        self.start_ok('--yes')
        self.assertFalse(self.rules.exists())

    def test_users_own_file_of_that_name_is_kept_and_restored(self):
        self.rules.parent.mkdir(parents=True)
        own = b'prefix_rule(pattern = ["npm", "publish"], decision = "prompt")\n'
        self.rules.write_bytes(own)
        self.start_ok('--yes')
        core.pack_add(core.find_root(self.repo), 'guards')
        self.start_ok('--yes')
        self.assertTrue(self.rules.read_bytes().startswith(own))
        self.assertTrue(self.rules.read_bytes().endswith(codex_rules.render()))
        self.start_ok('--undo', '--yes')
        self.assertEqual(self.rules.read_bytes(), own)


if __name__ == '__main__':
    unittest.main()
