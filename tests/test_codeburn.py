import json
from unittest import mock
from test_ws import Base
from ws import core
from mcp import server


class CodeburnTests(Base):
    def fixture(self):
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Synthetic next')
        data = {'schema': 'codeburn.export.v2', 'records': [dict(project=str(self.root),
            sessionId='synthetic', timestamp=core.now(), provider='codex', model='Sol-synthetic',
            inputTokens=10, outputTokens=3, cacheReadTokens=20, cacheWriteTokens=5)]}
        def export(command, **kwargs):
            self.assertEqual(command[:4], ['codeburn', 'export', '-f', 'json'])
            path = command[command.index('-o') + 1]
            from pathlib import Path
            Path(path).write_text(json.dumps(data))
            return mock.Mock(returncode=0, stderr='')
        return data, export

    def test_import_real_schema_deduplicates_preserves_task_and_guard(self):
        data, export = self.fixture()
        path = core.task_path(self.root, 'T-1'); before = path.read_bytes()
        core.run_log(self.root, 'T-1', 'attempt 1', 'codex', result='failed')
        core.run_log(self.root, 'T-1', 'attempt 2', 'codex', result='failed')
        with mock.patch.object(core.shutil, 'which', return_value='codeburn'), mock.patch.object(core.subprocess, 'run', side_effect=export):
            self.assertEqual(core.import_codeburn(self.root)['imported'], 1)
            self.assertEqual(core.import_codeburn(self.root)['imported'], 0)
            reply = server.handle(self.root, {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                'params': {'name': 'import_usage', 'arguments': {'task': 'T-1'}}})
            self.assertNotIn('error', reply)
            self.assertFalse(reply['result'].get('isError', False), reply)
        entry = core.run_entries(self.root, 'T-1')[-1]
        self.assertEqual((entry['source'], entry['tokens_in'], entry['tokens_out']), ('codeburn', 35, 3))
        self.assertEqual(entry['at'], data['records'][0]['timestamp'])
        self.assertNotIn(str(self.root), json.dumps(entry))
        self.assertEqual(path.read_bytes(), before)
        self.assertIn('stop: two failed attempts', core.brief(self.root))

    def test_import_skips_ambiguous_other_projects_and_invalid_counts(self):
        data, export = self.fixture(); core.task_new(self.root, 'T-2', 'Same-window task')
        with mock.patch.object(core.shutil, 'which', return_value='codeburn'), mock.patch.object(core.subprocess, 'run', side_effect=export):
            self.assertEqual(core.import_codeburn(self.root)['ambiguous'], 1)
            self.assertEqual(core.import_codeburn(self.root, task_id='T-1')['imported'], 1)
            data['records'][0]['project'] = '/tmp/unrelated-synthetic'
            self.assertEqual(core.import_codeburn(self.root, task_id='T-1')['imported'], 0)
            data['records'][0]['inputTokens'] = True
            with self.assertRaises(core.WsError): core.import_codeburn(self.root, task_id='T-1')
        with mock.patch.object(core.shutil, 'which', return_value=None), self.assertRaisesRegex(core.WsError, 'npm install -g codeburn'):
            core.import_codeburn(self.root)
        with self.assertRaises(core.WsError): core.import_codeburn(self.root, since='not-a-date')

    def imported(self, data, export):
        with mock.patch.object(core.shutil, 'which', return_value='codeburn'), mock.patch.object(core.subprocess, 'run', side_effect=export):
            return core.import_codeburn(self.root)

    def test_both_formats_give_the_same_entry(self):
        data, export = self.fixture()
        self.assertEqual(self.imported(data, export), {'imported': 1, 'ambiguous': 0, 'unmatched': 0})
        before = [entry for entry in core.run_entries(self.root, 'T-1') if entry.get('source') == 'codeburn']
        # The fields that v3 adds to a record, as CodeBurn 0.10.1 writes them. The same session again: nothing new to import.
        data['schema'] = 'codeburn.export.v3'
        data['records'][0].update(costBasis='metered', totalOutputTokens=9, reasoningTokens=6, retained=True, listCost=0.5, identity='work')
        self.assertEqual(self.imported(data, export), {'imported': 0, 'ambiguous': 0, 'unmatched': 0})
        self.assertEqual([entry for entry in core.run_entries(self.root, 'T-1') if entry.get('source') == 'codeburn'], before)
        data['records'][0]['sessionId'] = 'synthetic-2'
        self.assertEqual(self.imported(data, export)['imported'], 1)
        entry = core.run_entries(self.root, 'T-1')[-1]
        self.assertEqual((entry['tokens_in'], entry['tokens_out']), (35, 3))

    def test_another_format_is_refused_by_name_and_imports_nothing(self):
        data, export = self.fixture(); runs = core.run_entries(self.root, 'T-1')
        for schema, named in (('codeburn.export.v4', 'codeburn.export.v4'), ('codeburn.export.v3 and /Users/example/private', 'something else'),
                              (None, 'something else'), (['codeburn.export.v3'], 'something else'), (3, 'something else')):
            with self.subTest(schema=schema):
                data['schema'] = schema
                with self.assertRaises(core.WsError) as caught: self.imported(data, export)
                self.assertIn(f'Codeburn wrote {named}; no usage imported', str(caught.exception))
        data.update(schema='codeburn.export.v3', records={'0': data['records'][0]})
        with self.assertRaisesRegex(core.WsError, 'no accounting records'): self.imported(data, export)
        self.assertEqual(core.run_entries(self.root, 'T-1'), runs)

    def test_reimport_updates_the_existing_session_entry(self):
        data, export = self.fixture()
        with mock.patch.object(core.shutil, 'which', return_value='codeburn'), \
                mock.patch.object(core.subprocess, 'run', side_effect=export):
            self.assertEqual(core.import_codeburn(self.root)['imported'], 1)
            data['records'][0].update(inputTokens=40, outputTokens=8, cacheReadTokens=50, cacheWriteTokens=10)
            data['records'][0]['timestamp'] = core.now()
            self.assertEqual(core.import_codeburn(self.root)['imported'], 1)
        entries = [entry for entry in core.run_entries(self.root, 'T-1') if entry.get('source') == 'codeburn']
        self.assertEqual(len(entries), 1)
        self.assertEqual((entries[0]['tokens_in'], entries[0]['tokens_out']), (100, 8))

    def test_session_aggregation_does_not_report_matched_calls_as_unmatched(self):
        data, export = self.fixture()
        data['records'].append(dict(data['records'][0]))
        with mock.patch.object(core.shutil, 'which', return_value='codeburn'), \
                mock.patch.object(core.subprocess, 'run', side_effect=export):
            self.assertEqual(core.import_codeburn(self.root), {'imported': 1, 'ambiguous': 0, 'unmatched': 0})
            self.assertEqual(core.import_codeburn(self.root), {'imported': 0, 'ambiguous': 0, 'unmatched': 0})
        entries = core.run_entries(self.root, 'T-1')
        self.assertEqual(len(entries), 1)
        self.assertEqual((entries[0]['tokens_in'], entries[0]['tokens_out']), (70, 6))

    def test_unmatched_and_ambiguous_counts_are_per_source_record(self):
        data, export = self.fixture()
        row = data['records'][0]
        data['records'] += [dict(row), dict(row, project=str(self.root.parent / 'other-repo')),
                            dict(row, timestamp='1970-01-01T00:00:00Z')]
        with mock.patch.object(core.shutil, 'which', return_value='codeburn'), \
                mock.patch.object(core.subprocess, 'run', side_effect=export):
            result = core.import_codeburn(self.root, since=core.now()[:10])
            self.assertEqual(result, {'imported': 1, 'ambiguous': 0, 'unmatched': 2})
            core.task_new(self.root, 'T-2', 'Overlapping task')
            result = core.import_codeburn(self.root, since=core.now()[:10])
            self.assertEqual(result, {'imported': 0, 'ambiguous': 2, 'unmatched': 2})

    def test_export_nonzero_exit_reports_specific_failure_message(self):
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Synthetic next')
        with mock.patch.object(core.shutil, 'which', return_value='codeburn'), \
                mock.patch.object(core.subprocess, 'run', return_value=mock.Mock(returncode=1)):
            with self.assertRaisesRegex(core.WsError, r'^Codeburn export failed; diagnose locally with codeburn export -f json -o <temporary path>\.$'):
                core.import_codeburn(self.root)
