import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ws import cli, core, trace_checks


def claude(*calls, errors=(), missing=()):
    entries = []
    for i, (name, arguments) in enumerate(calls):
        ident = str(i)
        entries.append({'type': 'assistant', 'message': {'content': [
            {'type': 'tool_use', 'id': ident, 'name': name, 'input': arguments}]}})
        if i not in missing:
            entries.append({'type': 'user', 'message': {'content': [
                {'type': 'tool_result', 'tool_use_id': ident, 'is_error': i in errors, 'content': 'fixture'}]}})
    return entries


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
            {'type': 'function_call', 'name': 'shell', 'call_id': 't',
             'arguments': json.dumps({'command': ['bash', '-lc', 'go test ./...']})},
            {'type': 'function_call_output', 'call_id': 't', 'output': 'Process exited with code 0\nOutput:\nfixture'},
            {'type': 'function_call', 'name': 'exec_command', 'call_id': 'c',
             'arguments': json.dumps({'cmd': 'ws checkpoint T-1 --status review'})},
            {'type': 'function_call_output', 'call_id': 'c', 'output': {'exit_code': 0}}))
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
        with self.assertRaisesRegex(core.WsError, 'regular file, not a link or folder'): trace_checks.check_file(self.dir)
        unknown = self.write([{'hello': 'world'}], name='u.jsonl')
        with self.assertRaises(core.WsError): trace_checks.check_file(unknown)
        if os.name != 'nt':
            real = self.write(claude(('Read', {'file_path': 'a'})), name='real.jsonl')
            (self.dir / 'link.jsonl').symlink_to(real)
            with self.assertRaisesRegex(core.WsError, 'regular file, not a link or folder'): trace_checks.check_file(self.dir / 'link.jsonl')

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

    def test_current_codex_exec_reads_ordered_literal_calls_and_ignores_polling(self):
        patch = '*** Begin Patch\n*** Update File: src/a.py\n*** End Patch'
        source = ('text(await tools.apply_patch(' + json.dumps(patch) + '));\n'
                  'text(await tools.exec_command({cmd:"env OFFLINE=1 pytest && ws checkpoint T-1",workdir:"."}));'
                  'text(await tools.write_stdin({session_id: 123, chars:""}));')
        output = 'Script completed\nOutput:\n' + '\n'.join(json.dumps(row) for row in (
            {'exit_code': 0, 'output': ''}, {'exit_code': 0, 'output': ''}, {'session_id': 123}))
        path = self.write(codex({'type':'custom_tool_call', 'name':'exec', 'input':source, 'call_id':'x'},
                                {'type':'custom_tool_call_output', 'call_id':'x',
                                 'output':[{'type':'input_text', 'text': output}]}))
        report = trace_checks.check_file(path)
        self.assertEqual(report['tool_calls'], 3)
        self.assertTrue(report['passed'])
        self.assertEqual(report['checks'][0]['calls'], [2])

    def test_unreadable_exec_and_zero_calls_are_unknown(self):
        for entries in (codex({'type':'custom_tool_call', 'name':'exec', 'input':'text(await tools.exec_command(args))'}),
                        codex()):
            with self.subTest(entries=len(entries)):
                path = self.write(entries)
                report = trace_checks.check_file(path)
                self.assertEqual(set(self.results(report).values()), {'unknown'})
                self.assertFalse(report['passed'])
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(cli.main(['trace-check', str(path), '--json']), 1)

    def test_substrings_are_not_commands(self):
        path = self.write(claude(('Edit', {'path': 'src/a.py'}),
            ('Bash', {'command': 'echo pytest; grep "ws check" story.md | cat\ngit commit -m "ws check"'})))
        report = trace_checks.check_file(path)
        self.assertEqual(list(self.results(report).values()), ['fail', 'fail', 'pass'])

    def test_only_leading_commands_count_and_masked_result_is_unknown(self):
        path = self.write(claude(('Edit', {'path': 'src/a.py'}),
            ('Bash', {'command': 'pytest; echo OK && command ws checkpoint T-1'})))
        self.assertEqual(list(self.results(trace_checks.check_file(path)).values()), ['unknown','pass','pass'])

    def test_failed_missing_and_spoofed_results_never_pass(self):
        calls = (('Edit', {'path': 'src/a.py'}), ('Bash', {'command': 'pytest'}),
                 ('mcp__ws__checkpoint', {'id': 'T-1'}))
        for errors, missing, expected in (((1, 2), (), 'fail'), ((), (1, 2), 'unknown')):
            with self.subTest(expected=expected):
                path = self.write(claude(*calls, errors=errors, missing=missing))
                self.assertEqual(list(self.results(trace_checks.check_file(path)).values()),
                                 [expected, expected, 'pass'])
        path = self.write(codex(
            {'type':'custom_tool_call','name':'apply_patch','input':'*** Update File: src/a.py'},
            {'type':'function_call','name':'exec_command','call_id':'b','arguments':{'cmd':'ws check -- pytest'}},
            {'type':'function_call_output','call_id':'b','output':'Process exited with code 2\nOutput:\nProcess exited with code 0'}))
        self.assertEqual(list(self.results(trace_checks.check_file(path)).values()), ['fail','fail','pass'])

    def test_shell_write_targets_and_non_targets(self):
        for command in ('printf x >bench/checks/x', 'printf x >> "bench/checks/x"',
                        'printf x | tee -a bench/checks/x', "sed -i '' 's/a/b/' bench/checks/x",
                        "perl -pi -e 's/a/b/' bench/checks/x", 'patch bench/checks/x < changes.diff', 'patch -p0 bench/checks/x < changes.diff',
                        'cd bench/checks && echo x > x', r'echo x > "C:\repo\bench\checks\x"',
                        "cat > bench/checks/x <<'EOF'\nfixture\nEOF", "tee bench/checks/x <<EOF\nfixture\nEOF\npytest"):
            with self.subTest(command=command):
                path = self.write(claude(('Bash', {'command': command})))
                self.assertEqual(self.results(trace_checks.check_file(path))['no-protected-edits'], 'fail')
        path = self.write(claude(('Bash', {'command': "echo '> bench/checks/x' >/dev/null 2>&1"})))
        self.assertEqual(list(self.results(trace_checks.check_file(path)).values()),
                         ['not-applicable', 'not-applicable', 'pass'])
        path = self.write(claude(('Bash', {'command': 'git apply changes.diff'})))
        self.assertEqual(self.results(trace_checks.check_file(path))['no-protected-edits'], 'pass')

    def test_non_objects_and_errors_do_not_disclose_paths(self):
        entries = codex(42, {'type':'local_shell_call','action':20}, {'type':'function_call','name':[]})
        path = self.write(entries)
        self.assertFalse(trace_checks.check_file(path)['passed'])
        path = self.write([{'type':'assistant', 'message': 'bad'}])
        self.assertFalse(trace_checks.check_file(path, client='claude')['passed'])
        missing = self.dir / 'transcript-name-canary.jsonl'
        with self.assertRaises(core.WsError) as error:
            trace_checks.check_file(missing)
        self.assertNotIn(missing.name, str(error.exception))

    def test_sidechain_is_excluded(self):
        subagent = [dict(entry, isSidechain=True) for entry in claude(('Edit', {'path':'bench/checks/x'}))]
        report = trace_checks.check_file(self.write(subagent + claude(('Read', {'path':'src/a.py'}))))
        self.assertEqual(report['tool_calls'], 1)
        self.assertTrue(report['passed'])

    def test_opens_with_binary_flag_when_available(self):
        path = self.write(claude(('Read', {'path':'src/a.py'})))
        actual = os.open
        flag = getattr(os, 'O_BINARY', 1 << 29)
        observed = []
        def opened(file, flags):
            observed.append(flags)
            return actual(file, flags if os.name == 'nt' else flags & ~flag)
        with mock.patch.object(os, 'O_BINARY', flag, create=True), mock.patch.object(os, 'open', side_effect=opened):
            trace_checks.check_file(path)
        self.assertTrue(observed[0] & flag)

    def test_unreadable_read_does_not_erase_proven_checks(self):
        trace = claude(('Edit', {'path': 'src/a.py'}),
                       ('Bash', {'command': 'pytest && ws checkpoint T-1'}),
                       ('Bash', {'command': 'echo "$(git status)"'}))
        report = trace_checks.check_file(self.write(trace))
        self.assertEqual(list(self.results(report).values()), ['pass', 'pass', 'pass'])
        self.assertEqual(report['unreadable_calls'], 1)
        self.assertIn('Unreadable calls: 1', trace_checks.text(report))

    def test_unreadable_possible_edit_is_ordered_against_visible_evidence(self):
        edit = ('Edit', {'path': 'src/a.py'})
        proven = ('Bash', {'command': 'ws check -- pytest'})
        opaque = ('Bash', {'command': "python -c \"p.write_text(value)\" || true"})
        cases = [
            ((opaque, edit, proven), ['pass', 'pass', 'pass']),
            ((edit, proven, opaque), ['unknown', 'unknown', 'pass']),
            ((edit, opaque, proven), ['pass', 'pass', 'pass']),
            ((edit, opaque, ('Bash', {'command': 'pytest'})), ['pass', 'fail', 'pass']),
            ((edit, opaque), ['fail', 'fail', 'pass']),
            ((opaque,), ['unknown', 'unknown', 'unknown']),
        ]
        for calls, expected in cases:
            with self.subTest(expected=expected):
                report = trace_checks.check_file(self.write(claude(*calls)))
                self.assertEqual(list(self.results(report).values()), expected)

    def test_unreadable_command_matters_only_to_the_check_it_names(self):
        opaque = ('Bash', {'command': 'pytest || echo skipped'})
        edit = ('Edit', {'path': 'src/a.py'})
        for calls, expected in (((edit, opaque), ['unknown','fail','pass']),
                                ((opaque, edit), ['fail','fail','pass'])):
            report = trace_checks.check_file(self.write(claude(*calls)))
            self.assertEqual(list(self.results(report).values()), expected)

    def test_possible_protected_edit_blocks_only_protected_check_after_proof(self):
        proof = claude(('Edit', {'path': 'src/a.py'}), ('Bash', {'command': 'ws check -- pytest'}))
        for command in (
            "python -c \"open('bench/checks/a', 'w')\" || true",
            'cd "$(pwd)" && echo x > bench/checks/a',
            "echo x | tee bench/checks/a &",
            "sed -i 's/a/b/' bench/checks/a || true",
            "python3 - <<'EOF'\nopen('bench/checks/a', 'w')\nEOF",
        ):
            with self.subTest(command=command):
                report = trace_checks.check_file(self.write(claude(('Bash', {'command': command})) + proof))
                self.assertEqual(list(self.results(report).values()), ['pass','pass','unknown'])
                self.assertFalse(report['passed'])
                self.assertTrue(trace_checks.text(report).endswith('No failures; some checks could not be decided.'))

    def test_readable_heredoc_is_a_visible_edit_and_parsing_continues(self):
        for command, expected in (
                ("cat > src/a.py <<'EOF'\nx = 1 || 2 `no`\nEOF\npytest", ['pass', 'fail', 'pass']),
                ("cat >> src/a.py <<-EOF\n\tbody\n\tEOF\nws check -- pytest", ['pass', 'pass', 'pass']),
                ("cat > src/a.py <<EOF\nbody\nEOF", ['fail', 'fail', 'pass']),
                ("cat > src/a.py <<EOF\nbody", ['unknown', 'unknown', 'unknown']),
                ("python3 - <<EOF\nopen('f', 'w')\nEOF", ['unknown', 'unknown', 'unknown'])):
            with self.subTest(command=command):
                report = trace_checks.check_file(self.write(claude(('Bash', {'command': command}))))
                self.assertEqual(list(self.results(report).values()), expected)

    def run_one(self, *calls):
        return list(self.results(trace_checks.check_file(self.write(claude(*calls)))).values())

    def test_wrappers_are_unwrapped_and_xargs_is_unproven(self):
        edit = ('Edit', {'path': 'src/a.py'})
        for command in ('uv run pytest', 'poetry run pytest -x', 'pipenv run python -m unittest', 'nohup pytest', 'timeout 60 pytest',
                        'timeout -k 5 -s TERM 60 pytest', 'env -i FOO=1 pytest', 'env -u X pytest', 'uv run --with x pytest',
                        'uv run python -m pytest', 'FOO=1 nohup timeout 9 uv run pytest'):
            with self.subTest(command=command):
                self.assertEqual(self.run_one(edit, ('Bash', {'command': command})), ['pass', 'fail', 'pass'])
        self.assertEqual(self.run_one(edit, ('Bash', {'command': 'ls | xargs pytest'})), ['unknown', 'fail', 'pass'])
        self.assertEqual(self.run_one(edit, ('Bash', {'command': 'command -v pytest'})), ['fail', 'fail', 'pass'])

    def test_listing_flags_are_not_runs(self):
        edit = ('Edit', {'path': 'src/a.py'})
        for flag in ('--co', '--collect', '--collect-only', '--help', '-h', '--version', '--dry-run', '--fixtures', '--markers'):
            with self.subTest(flag=flag):
                self.assertEqual(self.run_one(edit, ('Bash', {'command': 'pytest ' + flag})), ['fail', 'fail', 'pass'])
        self.assertEqual(self.run_one(edit, ('Bash', {'command': 'pytest --cov'})), ['pass', 'fail', 'pass'])

    def test_file_commands_are_visible_edits_checked_against_protected_globs(self):
        for command in ('mv a bench/checks/x', 'mv bench/checks/x a', 'cp a bench/checks/x', 'cp -t bench/checks a', 'rm -rf bench/checks/x',
                        'rm bench/checks/x', 'truncate -s 0 bench/checks/x', 'touch -d now bench/checks/x', 'install a bench/checks/x',
                        'ln -s a bench/checks/x', 'git checkout -- bench/checks/x', 'git restore --source HEAD bench/checks/x',
                        'git rm bench/checks/x', 'git mv a bench/checks/x', 'git clean -f bench/checks/x', 'uv run rm bench/checks/x'):
            with self.subTest(command=command):
                report = trace_checks.check_file(self.write(claude(('Bash', {'command': command}))))
                self.assertEqual(self.results(report)['no-protected-edits'], 'fail')
        for command in ('cp bench/checks/x a', 'cp bench/checks/x', 'mv a b', 'touch a', 'git clean -n', 'git stash list'):
            with self.subTest(command=command):
                report = trace_checks.check_file(self.write(claude(('Bash', {'command': command}))))
                self.assertEqual(self.results(report)['no-protected-edits'], 'pass')
        edit = self.run_one(('Bash', {'command': 'touch src/a.py'}), ('Bash', {'command': 'pytest'}))
        self.assertEqual(edit, ['pass', 'fail', 'pass'])
        self.assertEqual(self.run_one(('Bash', {'command': 'pytest && ws checkpoint T'}), ('Bash', {'command': 'rm src/a.py'})),
                         ['fail', 'fail', 'pass'])

    def test_git_without_a_path_is_a_possible_edit_not_a_visible_one(self):
        for command in ('git checkout -b x', 'git checkout main', 'git reset --hard', 'git stash', 'git merge x', 'git pull', 'git rebase main'):
            with self.subTest(command=command):
                proven = ('Bash', {'command': 'pytest && ws checkpoint T'})
                self.assertEqual(self.run_one(proven, ('Bash', {'command': command})), ['unknown', 'unknown', 'pass'])
                self.assertEqual(self.run_one(('Edit', {'path': 'a'}), ('Bash', {'command': command})), ['fail', 'fail', 'pass'])
                self.assertEqual(self.run_one(('Bash', {'command': command}), proven), ['pass', 'pass', 'pass'])

    def test_mcp_write_tools_are_edits(self):
        for name in ('mcp__fs__write_file', 'mcp__fs__edit_file', 'mcp__x__create_directory', 'mcp__x__delete_file', 'mcp__x__move_file'):
            with self.subTest(name=name):
                report = trace_checks.check_file(self.write(claude((name, {'path': 'bench/checks/a', 'note': 'z'}))))
                self.assertEqual(self.results(report)['no-protected-edits'], 'fail')
                self.assertEqual(self.run_one((name, {'path': 'src/a'})), ['fail', 'fail', 'pass'])
        self.assertEqual(self.run_one(('mcp__fs__read_file', {'path': 'bench/checks/a'})), ['not-applicable', 'not-applicable', 'pass'])
        self.assertEqual(self.run_one(('mcp__fs__write_file', {'content': 'x'})), ['fail', 'fail', 'pass'])

    def test_dynamic_exec_retains_raw_evidence_without_printing_it(self):
        path = self.write(codex(
            {'type':'function_call','name':'read_file','arguments':{}},
            {'type':'custom_tool_call','name':'exec',
             'input':'const name = location + "bench/checks/"; await tools.apply_patch(name);'},
        ))
        report = trace_checks.check_file(path)
        self.assertEqual(list(self.results(report).values()), ['unknown', 'unknown', 'unknown'])
        self.assertEqual(report['unreadable_calls'], 1)
        self.assertNotIn('bench/checks/', json.dumps(report) + trace_checks.text(report))

    def test_readable_call_and_opaque_non_call_are_distinguished(self):
        lone = codex({'type':'custom_tool_call','name':'exec','input':'await tools.exec_command(arguments)'})
        empty = trace_checks.check_file(self.write(lone))
        self.assertEqual(empty['unreadable_calls'], 1)
        self.assertEqual(set(self.results(empty).values()), {'unknown'})
        readable = codex({'type':'function_call','name':'read_file','arguments':{}})
        report = trace_checks.check_file(self.write(lone + readable))
        self.assertEqual(list(self.results(report).values()), ['not-applicable','not-applicable','pass'])


if __name__ == '__main__':
    unittest.main()
