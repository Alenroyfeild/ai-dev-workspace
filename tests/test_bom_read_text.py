"""A leading UTF-8 BOM (Windows editors, PowerShell Out-File) must not change what ws reads."""
import json
import unittest
from pathlib import Path
from unittest import mock

from test_ws import Base
import test_undo_clean
from ws import core

BOM = b'\xef\xbb\xbf'


class BomReadTests(Base):
    def test_read_text_drops_one_leading_bom_and_keeps_the_file_untouched(self):
        path = self.root / 'note.txt'
        raw = BOM + 'café\r\n'.encode()
        path.write_bytes(raw)
        self.assertEqual(core.read_text(path, [self.root]), 'café\n', 'a leading BOM is an encoding mark, not text')
        self.assertEqual(core.read_text(path, [self.root], preserve_newlines=True), 'café\r\n')
        self.assertEqual(path.read_bytes(), raw, 'reading must not rewrite the file')
        path.write_bytes(BOM + BOM + b'x')
        self.assertEqual(core.read_text(path, [self.root]), '﻿x', 'only the first BOM is an encoding mark')

    def test_upgrade_proposal_keeps_the_preset_of_a_routing_json_saved_with_a_bom(self):
        path = self.root / 'routing.json'
        data = json.loads(path.read_text(encoding='utf-8'))
        other = next(p for p in ('claude-only', 'codex-only', 'mixed') if p != data.get('preset', 'mixed'))
        presets = json.loads((core.KIT / 'template/routing-presets.json').read_text(encoding='utf-8'))
        data.update(preset=other, assistants=presets[other]['assistants'])  # non-default, so a silent fallback shows
        raw = BOM + json.dumps(data, indent=2).encode() + b'\n'
        path.write_bytes(raw)
        core.upgrade_workspace(self.root)
        proposal = json.loads((self.root / 'routing.json.ws-new').read_text(encoding='utf-8'))
        self.assertEqual(proposal.get('preset'), other, 'ws upgrade read a BOM routing.json as empty and proposed the default preset')
        self.assertEqual(path.read_bytes(), raw, 'upgrade must leave the user routing.json byte-equal when it only proposes')

    def test_codex_config_with_a_bom_still_shows_a_first_line_mcp_table(self):
        home = Path(self.tmp.name) / 'home'
        (home / '.codex').mkdir(parents=True)
        block = core.codex_mcp_config(self.root)  # starts with the table header on line 1
        (home / '.codex/config.toml').write_bytes(BOM + block.encode())
        self.assertTrue(block.startswith('[mcp_servers.ai-dev-workspace]'))
        with mock.patch.object(Path, 'home', return_value=home):
            self.assertTrue(core.client_connected(self.root, 'codex', global_only=True),
                            'a BOM before the line-1 [mcp_servers...] table hid it from the scan')

    def test_codebase_map_rewrite_keeps_the_bom_of_a_user_saved_map(self):
        repo = Path(self.tmp.name) / 'repo'
        repo.mkdir()
        (repo / 'README.md').write_text('# Demo\n', encoding='utf-8')
        core.codebase_map(self.root, str(repo), allow_external=True)
        path = core.vault(self.root) / 'Project/Codebase map.md'
        path.write_bytes(BOM + path.read_bytes() + b'\nMy own note.\n')
        core.codebase_map(self.root, str(repo), allow_external=True)
        raw = path.read_bytes()
        self.assertTrue(raw.startswith(BOM), 'the rewrite dropped the BOM of a map the user saved with one')
        self.assertIn(b'My own note.', raw, 'the rewrite lost user text outside the managed block')
        self.assertEqual(raw.count(b'<!-- ws:codebase-map:start -->'), 1, 'the managed block was duplicated')

    def test_connect_gemini_keeps_the_bom_of_a_user_settings_file(self):
        path = self.root / '.gemini/settings.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(BOM + b'{"theme": "dark"}\n')
        result = core._connect_gemini(self.root)
        raw = path.read_bytes()
        self.assertTrue(result['connected'], 'a BOM settings file should be merged, not refused')
        self.assertTrue(raw.startswith(BOM), 'the merge rewrote the file without the BOM the user saved it with')
        self.assertEqual(json.loads(raw.decode('utf-8-sig'))['theme'], 'dark', 'the merge lost a user key')


class BomUndoTests(test_undo_clean.UndoCleanTests):
    def test_undo_restores_a_user_config_toml_with_a_bom_byte_equal(self):
        project = self.make_repo('bom', 'proj')
        config = project / '.codex' / 'config.toml'
        config.parent.mkdir()
        original = BOM + b'[mcp_servers.other]\ncommand = "keep"\n'
        config.write_bytes(original)
        self.started(project)
        run = self.ws(project, 'start', '--undo', '--yes')
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertEqual(config.read_bytes(), original, 'undo must give back the user file with its BOM')


for _name in [n for n in dir(test_undo_clean.UndoCleanTests) if n.startswith('test_')]:
    setattr(BomUndoTests, _name, None)  # run only the new test here; the inherited ones run in their own module

if __name__ == '__main__':
    unittest.main()
