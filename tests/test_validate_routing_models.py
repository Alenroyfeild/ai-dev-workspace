import json
import os
import tempfile
from unittest import mock
from test_ws import Base
from ws import core, orchestration


class ValidateRoutingModelTests(Base):
    def setUp(self):
        home = tempfile.TemporaryDirectory(); self.addCleanup(home.cleanup)
        env = mock.patch.dict(os.environ, {'HOME': home.name, 'CODEX_HOME': home.name + '/.codex'})
        env.start(); self.addCleanup(env.stop); super().setUp()

    def write(self, checked='2026-12-18', models=None):
        data = json.loads(orchestration.routing_template()); managed = data['_ws_managed']
        if checked is None: managed.pop('models_checked', None)
        else: managed['models_checked'] = checked
        if models: managed['providers']['codex']['models'].update(models)
        (self.root / 'routing.json').write_text(json.dumps(data))

    def warnings(self):
        return orchestration.routing_model_warnings(self.root)

    def kit(self): return json.loads(orchestration.routing_template())['_ws_managed']['models_checked']

    def test_equal_and_newer_dates_are_quiet(self):
        self.write(self.kit()); self.assertEqual(self.warnings(), [])
        self.write('2099-01-01'); self.assertEqual(self.warnings(), [])

    def test_shipped_template_is_quiet(self):
        (self.root / 'routing.json').write_text(orchestration.routing_template()); self.assertEqual(self.warnings(), [])

    def test_older_date_warns_with_file_field_and_fix(self):
        self.write('2026-01-01'); [warning] = self.warnings()
        for part in ('routing.json', 'models_checked', '2026-01-01', self.kit(), 'ws upgrade'): self.assertIn(part, warning)

    def test_missing_or_bad_date_warns(self):
        self.write(None); self.assertIn('is missing', self.warnings()[0])
        self.write('soon'); self.assertIn('is soon', self.warnings()[0])
        data = json.loads((self.root / 'routing.json').read_text()); data['_ws_managed']['models_checked'] = 5
        (self.root / 'routing.json').write_text(json.dumps(data)); self.assertEqual(len(self.warnings()), 1)

    def test_unknown_model_id_warns(self):
        self.write(models={'luna': 'gpt-4o-mini'}); [warning] = self.warnings()
        for part in ('routing.json', 'codex', 'gpt-4o-mini'): self.assertIn(part, warning)

    def test_no_routing_file_is_quiet(self):
        (self.root / 'routing.json').unlink(missing_ok=True); self.assertEqual(self.warnings(), [])

    def test_validate_warns_but_stays_valid(self):
        self.write('2026-01-01', {'luna': 'gpt-4o-mini'})
        result = core.validate(self.root)
        self.assertTrue(result['valid']); self.assertEqual(result['errors'], [])
        self.assertTrue(any('models_checked' in w for w in result['warnings']))
        self.assertTrue(any('gpt-4o-mini' in w for w in result['warnings']))
