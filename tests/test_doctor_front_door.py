"""Ordinary human-facing doctor output and the opt-in catalog."""
import contextlib
import io
import json
import unittest
from pathlib import Path
from unittest import mock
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

    def test_json_doctor_and_tools_keep_optional_catalog(self):
        catalog = [{'name': 'optional-example', 'install': {'claude': 'example install'}}]
        report = dict(self.report, recommended=catalog, toolbox=catalog, tools=catalog,
                      tool_profile='standard')
        with mock.patch('ws.core.find_root', return_value=Path('example')), \
             mock.patch('ws.core.doctor', return_value=report), \
             mock.patch('ws.claude_settings.observe', return_value={}), \
             mock.patch('ws.rules_audit.broad_allows', return_value=[]), \
             mock.patch('ws.cli.human', return_value=False), \
             mock.patch('ws.core.tools', return_value=catalog):
            for args in (['doctor'], ['doctor', '--json']):
                with self.subTest(args=args), contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(cli.main(args), 0)
                    result = json.loads(out.getvalue())
                    self.assertTrue(result['valid'])
                    self.assertEqual(result['tool_profile'], 'standard')
                    for key in ('recommended', 'toolbox', 'tools'):
                        self.assertIn(key, result)
                        self.assertEqual(result[key], catalog)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(cli.main(['doctor', '--text']), 0)
                self.assertNotIn('optional-example', out.getvalue())
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(cli.main(['tools']), 0)
                self.assertEqual(json.loads(out.getvalue()), catalog)
        self.assertEqual(report['tools'], catalog)
