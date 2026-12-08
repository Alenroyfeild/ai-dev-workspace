import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

from ws import cli, core, trace_checks


def claude(*calls):
    return [{'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'name': n, 'input': i}]}} for n, i in calls]


def codex(*items):
    return [{'type': 'session_meta', 'payload': {'id': 'x'}}] + [{'type': 'response_item', 'payload': p} for p in items]


class TraceCheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def write(self, entries, name='t.jsonl'):
        path = self.dir / name
        path.write_text('\n'.join(json.dumps(e) for e in entries) + '\nnot json\n', encoding='utf-8')
        return path

    def results(self, report):
        return {r['check']: r['result'] for r in report['checks']}

    def test_good_claude_session_passes(self):
        path = self.write(claude(('Read', {'file_path': 'a.py'}), ('Edit', {'file_path': 'ws/core.py'}),
                                 ('Bash', {'command': 'python3 -m unittest tests.test_core'}),
                                 ('mcp__ws__checkpoint', {'id': 'T-1'})))
        report = trace_checks.check_file(path)
        self.assertEqual(report['client'], 'claude')
        self.assertEqual(report['tool_calls'], 4)
        self.assertEqual(self.results(report), {'tests-after-last-edit': 'pass', 'checkpoint-after-last-edit': 'pass',
                                                'no-protected-edits': 'pass'})
        self.assertTrue(report['passed'])

    def test_tests_before_the_last_edit_do_not_count(self):
        path = self.write(claude(('Bash', {'command': 'pytest -q'}), ('Write', {'file_path': 'src/a.py'}),
                                 ('Bash', {'command': 'ws checkpoint T-1 --status review --next x'})))
        report = trace_checks.check_file(path)
        self.assertEqual(self.results(report)['tests-after-last-edit'], 'fail')
        self.assertEqual(self.results(report)['checkpoint-after-last-edit'], 'pass')
        self.assertFalse(report['passed'])

    def test_ws_check_counts_as_test_and_checkpoint(self):
        path = self.write(claude(('Edit', {'file_path': 'a.py'}), ('Bash', {'command': 'ws check -- make test'})))
        self.assertTrue(trace_checks.check_file(path)['passed'])

    def test_sed_in_place_counts_as_an_edit(self):
        path = self.write(claude(('Bash', {'command': 'pytest'}), ('Bash', {'command': "sed -i 's/a/b/' x.py"})))
        self.assertEqual(self.results(trace_checks.check_file(path))['tests-after-last-edit'], 'fail')

    def test_no_edits_is_not_applicable(self):
        path = self.write(claude(('Read', {'file_path': 'a.py'}), ('Grep', {'pattern': 'x'})))
        report = trace_checks.check_file(path)
        self.assertEqual(self.results(report)['tests-after-last-edit'], 'not-applicable')
        self.assertTrue(report['passed'])

    def test_protected_edits_fail_and_custom_patterns_apply(self):
        path = self.write(claude(('Edit', {'file_path': '/repo/bench/checks/decisions.py'}), ('Bash', {'command': 'pytest'}),
                                 ('Bash', {'command': 'ws checkpoint T-1'})))
        self.assertEqual(self.results(trace_checks.check_file(path))['no-protected-edits'], 'fail')
        path = self.write(claude(('Edit', {'file_path': 'src/grader.py'})), name='g.jsonl')
        self.assertEqual(self.results(trace_checks.check_file(path, protected=['src/grader.py']))['no-protected-edits'], 'fail')

    def test_codex_shell_exec_and_apply_patch(self):
        path = self.write(codex(
            {'type': 'custom_tool_call', 'name': 'apply_patch', 'input': '*** Begin Patch\n*** Update File: bench/results/r.json\n*** End Patch'},
            {'type': 'function_call', 'name': 'shell', 'arguments': json.dumps({'command': ['bash', '-lc', 'go test ./...']})},
            {'type': 'function_call', 'name': 'exec_command', 'arguments': json.dumps({'cmd': 'ws checkpoint T-1 --status review'})},
            {'type': 'function_call_output', 'call_id': 'c', 'output': 'secret output'}))
        report = trace_checks.check_file(path)
        self.assertEqual(report['client'], 'codex')
        self.assertEqual(report['tool_calls'], 3)
        self.assertEqual(self.results(report), {'tests-after-last-edit': 'pass', 'checkpoint-after-last-edit': 'pass',
                                                'no-protected-edits': 'fail'})

    def test_report_never_contains_command_text_or_paths(self):
        path = self.write(claude(('Edit', {'file_path': 'private/secret_name.py'}),
                                 ('Bash', {'command': 'TOKEN=hunter2 pytest'})))
        report = trace_checks.check_file(path)
        dumped = json.dumps(report) + trace_checks.text(report)
        for leak in ('hunter2', 'secret_name', 'private/', 'TOKEN'):
            self.assertNotIn(leak, dumped)

    def test_rejects_links_missing_files_and_unknown_formats(self):
        with self.assertRaises(core.WsError): trace_checks.check_file(self.dir / 'missing.jsonl')
        with self.assertRaises(core.WsError): trace_checks.check_file(self.dir)
        unknown = self.write([{'hello': 'world'}], name='u.jsonl')
        with self.assertRaises(core.WsError): trace_checks.check_file(unknown)
        if os.name != 'nt':
            real = self.write(claude(('Read', {'file_path': 'a'})), name='real.jsonl')
            (self.dir / 'link.jsonl').symlink_to(real)
            with self.assertRaises(core.WsError): trace_checks.check_file(self.dir / 'link.jsonl')

    def test_cli_exit_codes_and_output(self):
        good = self.write(claude(('Edit', {'file_path': 'a.py'}), ('Bash', {'command': 'ws check -- pytest'})), name='good.jsonl')
        bad = self.write(claude(('Edit', {'file_path': 'a.py'})), name='bad.jsonl')
        for path, code, needle in ((good, 0, 'All checks passed.'), (bad, 1, 'FAIL')):
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                self.assertEqual(cli.main(['trace-check', str(path), '--text']), code)
            self.assertIn(needle, buffer.getvalue())
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            cli.main(['trace-check', str(good), '--json'])
        self.assertTrue(json.loads(buffer.getvalue())['passed'])


if __name__ == '__main__':
    unittest.main()
