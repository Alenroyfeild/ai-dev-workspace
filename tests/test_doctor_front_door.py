"""Ordinary human-facing doctor output and the opt-in catalog."""
import json
import unittest
from pathlib import Path
from ws import cli


class DoctorFrontDoorTests(unittest.TestCase):
    def setUp(self):
        self.report = {
            'core': {'python3': True, 'git': True},
            'workspace': 'example', 'valid': True,
            'configured_clients': {'claude': False, 'codex': True},
            'claude_settings': {'worktree': 'main checkout', 'files': [
                {'scope': 'user', 'file': 'settings.json', 'state': 'missing'}],
                'note': 'Effective hook state is unknown.'},
            'brief_handovers': {'codex': {'state': 'none'}},
            'toolbox': [{'name': 'codeburn'}, {'name': 'graphify'}],
        }

    def test_default_text_does_not_recommend_optional_products(self):
        text = cli.text_doctor(self.report)
        self.assertNotIn('Missing recommended tools:', text)
        self.assertNotIn('Optional tools (ws works without them):', text)
        self.assertNotIn('codeburn', text)
        self.assertNotIn('graphify', text)
        self.assertEqual(len(self.report['toolbox']), 2)

    def test_codex_handover_precedes_unselected_claude_observations(self):
        text = cli.text_doctor(self.report)
        self.assertLess(text.index('Codex:'), text.index('Claude settings files'))
        self.assertIn('Effective hook state is unknown.', text)

    def test_selected_claude_observations_remain_visible(self):
        self.report['claude_selected'] = True
        text = cli.text_doctor(self.report)
        self.assertLess(text.index('Claude settings files'), text.index('Codex:'))

    def test_catalog_uses_project_pages_for_two_optional_installers(self):
        catalog = json.loads((Path(__file__).resolve().parents[1] / 'tools.json').read_text(encoding='utf-8'))
        for row in catalog:
            if row['name'] in ('ollama', 'flujo'):
                with self.subTest(tool=row['name']):
                    for instruction in row['install'].values():
                        self.assertIn(row['url'], instruction)
                        self.assertNotIn(' | ', instruction)
