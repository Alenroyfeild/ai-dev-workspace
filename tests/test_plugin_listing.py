import json
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

EXPECTED_KEYWORDS = [
    'memory',
    'session-memory',
    'handoff',
    'decisions',
    'claude-code',
    'codex',
    'cursor',
    'mcp',
    'markdown',
    'guards',
]

SHARED_DISPLAY_NAME = 'AI Dev Workspace'
SHARED_SHORT_DESC = 'Resume the right Git task'
DEVELOPER_NAME = 'Alenroyfeild'
CATEGORY = 'Productivity'
BRAND_COLOR = '#4F46E5'
BRAND_COLOR_DARK = '#6366F1'

CLAUDE_CODEX_LONG_DESC = 'Recover your saved Git task decisions and next step after restarting Claude Code, from local Markdown. Keep saved dead ends too. Repo-marketplace Preview; requires the ws CLI and ws start.'
CODEX_LONG_DESC = 'Recover decisions, the next step, and rejected approaches when you reopen a Git task in Codex. Local marketplace Preview; install the ws CLI, run ws start, and review hooks. Use repo setup for MCP.'

CURSOR_LONG_DESC = 'Recover Git task decisions, next steps, and dead ends from local Markdown. Cursor adapter Preview; fixture-tested only. Requires the ws CLI and ws start.'

SERVER_JSON_DESC = 'Local stdio MCP for Git task notes: saved decisions, next steps, and dead ends.'


def load(rel):
    return json.loads((ROOT / rel).read_text(encoding='utf-8'))


class PluginListingTests(unittest.TestCase):
    def test_claude_manifest_and_marketplace(self):
        manifest = load('.claude-plugin/plugin.json')
        self.assertEqual(manifest['displayName'], SHARED_DISPLAY_NAME)
        self.assertEqual(manifest['description'], CLAUDE_CODEX_LONG_DESC)
        self.assertEqual(manifest['keywords'], EXPECTED_KEYWORDS)
        self.assertEqual(manifest['author']['name'], DEVELOPER_NAME)
        self.assertEqual(manifest['icon'], './assets/icon.png')
        self.assertTrue((ROOT / manifest['icon']).is_file())

        entry = load('.claude-plugin/marketplace.json')['plugins'][0]
        self.assertEqual(entry['description'], CLAUDE_CODEX_LONG_DESC)
        self.assertEqual(entry['category'], CATEGORY)
        self.assertEqual(entry['tags'], EXPECTED_KEYWORDS)

    def test_codex_manifest_and_interface(self):
        manifest = load('.codex-plugin/plugin.json')
        self.assertEqual(manifest['description'], CODEX_LONG_DESC)
        self.assertEqual(manifest['author']['name'], DEVELOPER_NAME)

        interface = manifest['interface']
        self.assertEqual(interface['displayName'], SHARED_DISPLAY_NAME)
        self.assertEqual(interface['shortDescription'], SHARED_SHORT_DESC)
        self.assertEqual(interface['longDescription'], CODEX_LONG_DESC +
                         ' The brief contains saved decisions and next steps, not full chat history.')
        self.assertEqual(interface['developerName'], DEVELOPER_NAME)
        self.assertEqual(interface['category'], CATEGORY)
        self.assertEqual(interface['capabilities'], [])
        self.assertEqual(interface['websiteURL'], 'https://github.com/Alenroyfeild/ai-dev-workspace')
        self.assertEqual(interface['supportURL'], 'https://github.com/Alenroyfeild/ai-dev-workspace/issues')
        self.assertEqual(interface['brandColor'], BRAND_COLOR)
        self.assertEqual(interface['brandColorDark'], BRAND_COLOR_DARK)
        self.assertEqual(interface['logo'], './assets/mark-square.svg')
        self.assertEqual(interface['logoDark'], './assets/mark-square-dark.svg')
        self.assertEqual(interface['composerIcon'], './assets/icon.svg')

        for field in ('logo', 'logoDark', 'composerIcon'):
            rel_path = interface[field]
            self.assertTrue(rel_path.startswith('./'), f'{field} must be a relative ./ path')
            self.assertTrue((ROOT / rel_path).is_file(), f'{field} file must exist: {rel_path}')

    def test_cursor_manifest_and_marketplace(self):
        manifest = load('.cursor-plugin/plugin.json')
        self.assertNotIn('displayName', manifest)
        self.assertEqual(manifest['description'], CURSOR_LONG_DESC)
        self.assertEqual(manifest['keywords'], EXPECTED_KEYWORDS)
        self.assertEqual(manifest['author']['name'], DEVELOPER_NAME)
        self.assertEqual(manifest['logo'], './assets/mark-square.svg')
        self.assertTrue((ROOT / manifest['logo']).is_file())

        entry = load('.cursor-plugin/marketplace.json')['plugins'][0]
        self.assertEqual(entry['description'], CURSOR_LONG_DESC)
        self.assertEqual(entry['category'], CATEGORY)
        self.assertEqual(entry['tags'], EXPECTED_KEYWORDS)

    def test_server_json_description(self):
        server = load('server.json')
        self.assertEqual(server['name'], 'io.github.Alenroyfeild/ai-dev-workspace')
        self.assertEqual(server['description'], SERVER_JSON_DESC)

    def test_setup_py_listing_metadata(self):
        import ast
        tree = ast.parse((ROOT / 'setup.py').read_text(encoding='utf-8'))
        call = next(n for n in ast.walk(tree) if isinstance(n, ast.Call)
                    and isinstance(n.func, ast.Name) and n.func.id == 'setup')
        meta = {kw.arg: kw.value for kw in call.keywords}
        self.assertEqual(ast.literal_eval(meta['description']), 'Local Markdown handoffs for Claude Code and Codex: resume the right Git task with decisions, the next step, and what not to retry.')
        keywords = set(ast.literal_eval(meta['keywords']).split())
        self.assertTrue({'session-memory', 'decisions', 'dead-ends', 'markdown', 'guards',
                         'session-handoff', 'context-loss'} <= keywords)

    def test_all_referenced_assets_exist_and_open_cleanly(self):
        assets_dir = ROOT / 'assets'
        self.assertTrue(assets_dir.is_dir(), 'assets directory must exist')
        for asset in assets_dir.iterdir():
            if asset.suffix == '.png':
                data = asset.read_bytes()
                self.assertTrue(data.startswith(b'\x89PNG\r\n\x1a\n'), f'{asset.name} invalid PNG signature')
            elif asset.suffix == '.svg':
                tree = ET.parse(asset)
                self.assertIsNotNone(tree.getroot(), f'{asset.name} failed to parse SVG XML')


if __name__ == '__main__':
    unittest.main()
