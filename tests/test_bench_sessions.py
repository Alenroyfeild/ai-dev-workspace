"""Offline synthetic session retention and request inspection."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from bench import keep_sessions, inspect_sessions, rollout


class SessionRetentionTests(unittest.TestCase):
    @unittest.skipIf(__import__('os').name == 'nt', 'Safe retention requires POSIX directory descriptors')
    def test_snapshot_only_copies_trial_logs_never_auth_or_symlinks(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); home = root / 'trial-home'; codex = home / '.codex'
            sessions = codex / 'sessions/2026/11/30'; sessions.mkdir(parents=True)
            (sessions / 'rollout.jsonl').write_text('{"type":"session_meta"}\n')
            (sessions / 'notes.txt').write_text('MUST_NOT_COPY')
            (sessions / 'events.log').write_text('synthetic event log')
            (sessions / 'data.json').write_text('{}')
            (sessions / 'auth.json').write_text('SECRET_AUTH')
            (codex / 'auth.json').write_text('SECRET_AUTH')
            request_dir = codex / 'logs'; request_dir.mkdir()
            (request_dir / 'requests.jsonl').write_text('{"type":"request"}\n')
            (request_dir / 'unrelated.log').write_text('SECRET_OTHER')
            (codex / 'per-turn-request.json').write_text('{"input":[]}')
            outside = root / 'outside.jsonl'; outside.write_text('SECRET_OUTSIDE')
            try: (sessions / 'escaped.jsonl').symlink_to(outside)
            except (OSError, NotImplementedError): pass
            try: __import__('os').link(outside, sessions / 'hardlink.jsonl')
            except (OSError, NotImplementedError): pass
            dest = root / 'retained'
            keep_sessions.snapshot(home, dest)
            self.assertEqual((dest / 'sessions/2026/11/30/rollout.jsonl').read_text(), '{"type":"session_meta"}\n')
            self.assertTrue((dest / 'logs/requests.jsonl').is_file())
            self.assertEqual((dest / 'logs/requests.jsonl').stat().st_mode & 0o077, 0)
            self.assertTrue((dest / 'codex/per-turn-request.json').is_file())
            self.assertFalse((dest / 'sessions/2026/11/30/notes.txt').exists())
            self.assertEqual((dest / 'sessions/2026/11/30/events.log').read_text(), 'synthetic event log')
            self.assertEqual((dest / 'sessions/2026/11/30/data.json').read_text(), '{}')
            combined = ''.join(p.read_text() for p in dest.rglob('*') if p.is_file())
            self.assertNotIn('SECRET_', combined)
            self.assertFalse((dest / 'sessions/2026/11/30/escaped.jsonl').exists())

    @unittest.skipIf(__import__('os').name == 'nt', 'Rollout fixture needs POSIX')
    def test_trial_snapshots_each_call_before_home_cleanup(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d); calls = []
            def fake_session(root, home, prompt, workspace, auth, *args, **kwargs):
                index = len(calls); calls.append(home)
                path = home / '.codex/sessions/rollout.jsonl'; path.parent.mkdir(parents=True, exist_ok=True)
                with path.open('a') as f: f.write(json.dumps({'call': index}) + '\n')
                if index == 0: (root / 'repo/.step-log').write_text('prepare\n')
                return {'completed': True}, 'synthetic', 'thread'
            with mock.patch.object(rollout, 'session', side_effect=fake_session), \
                 mock.patch.object(rollout, 'replay_session_start', return_value={'exit_code': 0}), \
                 mock.patch.object(rollout, 'cost', return_value=None), \
                 mock.patch.dict('os.environ', {'HOME': d, 'XDG_CONFIG_HOME': d + '/config', 'WS_OFFLINE': '1'}):
                rollout.trial(base / 'trial', rollout.seed(123), 'workspace', base / 'no-auth',
                              keep_sessions=base / 'kept', trial_seed=123)
            for call, count in ((0, 1), (1, 2), (2, 1)):
                path = base / 'kept/workspace/123' / str(call) / 'sessions/rollout.jsonl'
                self.assertEqual(len(path.read_text().splitlines()), count)
            self.assertFalse(calls[0].exists())


class SessionInspectorTests(unittest.TestCase):
    def test_reports_request_item_sizes_and_tool_result_sequence(self):
        with tempfile.TemporaryDirectory() as d:
            call = Path(d) / 'workspace/123/0/sessions'; call.mkdir(parents=True)
            events = [
                {'type': 'request', 'payload': {'input': [
                    {'role': 'system', 'type': 'message', 'content': 'system text'},
                    {'role': 'developer', 'type': 'message', 'content': 'AGENTS instructions',
                     'internal_chat_message_metadata_passthrough': {'content_item_kinds': ['agents_md.instructions']}},
                    {'role': 'user', 'type': 'message', 'content': 'hookSpecificOutput: brief'},
                    {'type': 'function_call_output', 'call_id': 'older', 'output': 'earlier result'},
                ], 'tools': [{'type': 'function', 'name': 'shell'}]}},
                {'type': 'response_item', 'payload': {'type': 'function_call', 'name': 'shell', 'call_id': 'x'}},
                {'type': 'response_item', 'payload': {'type': 'function_call_output', 'call_id': 'x', 'output': '12345678'}},
            ]
            (call / 'rollout.jsonl').write_text('\n'.join(map(json.dumps, events)) + '\n')
            out = io.StringIO()
            with contextlib.redirect_stdout(out): inspect_sessions.inspect(Path(d))
            text = out.getvalue()
            for value in ('workspace', '123', 'requests: 1', 'system', 'developer/AGENTS/instruction', 'user/hook/brief', 'unknown/tool_result', 'tool', 'shell', '8 chars'):
                self.assertIn(value, text)

    def test_rollout_without_requests_is_reported_as_unavailable(self):
        with tempfile.TemporaryDirectory() as d:
            call = Path(d) / 'markdown/7/0/sessions'; call.mkdir(parents=True)
            (call / 'rollout.jsonl').write_text(json.dumps({'type': 'turn_context', 'payload': {}}) + '\n')
            out = io.StringIO()
            with contextlib.redirect_stdout(out): inspect_sessions.inspect(Path(d))
            self.assertIn('requests: unavailable', out.getvalue())

    def test_resumed_call_counts_only_appended_requests(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / 'workspace/8'
            first = root / '0/sessions'; second = root / '1/sessions'; first.mkdir(parents=True); second.mkdir(parents=True)
            request = {'type': 'request', 'payload': {'input': [{'role': 'user', 'content': 'first'}]}}
            next_request = {'type': 'request', 'payload': {'input': [{'role': 'user', 'content': 'second'}]}}
            original = json.dumps(request) + '\n'
            (first / 'rollout.jsonl').write_text(original)
            (second / 'rollout.jsonl').write_text(original + json.dumps(next_request) + '\n')
            out = io.StringIO()
            with contextlib.redirect_stdout(out): inspect_sessions.inspect(Path(d))
            self.assertEqual(out.getvalue().count('requests: 1'), 2, out.getvalue())
            self.assertNotIn('requests: 2', out.getvalue())

    def test_completion_is_not_differenced_against_previous_home(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / 'workspace/8'
            second = root / '1/sessions'; third = root / '2/sessions'; second.mkdir(parents=True); third.mkdir(parents=True)
            request = json.dumps({'type': 'request', 'payload': {'input': [{'role': 'user', 'content': 'same'}]}}) + '\n'
            (second / 'rollout.jsonl').write_text(request)
            (third / 'rollout.jsonl').write_text(request)
            out = io.StringIO()
            with contextlib.redirect_stdout(out): inspect_sessions.inspect(Path(d))
            self.assertEqual(out.getvalue().count('requests: 1'), 2, out.getvalue())

    def test_request_input_tool_sequence_and_individual_schemas(self):
        with tempfile.TemporaryDirectory() as d:
            call = Path(d) / 'markdown/4/0/requests'; call.mkdir(parents=True)
            request = {'type': 'request', 'payload': {'input': [
                {'type': 'function_call', 'name': 'shell', 'call_id': 'c1'},
                {'type': 'function_call_output', 'call_id': 'c1', 'output': 'abcdefgh'},
            ], 'tools': [{'name': 'shell'}, {'name': 'read_file'}]}}
            (call / 'request.jsonl').write_text(json.dumps(request) + '\n')
            out = io.StringIO()
            with contextlib.redirect_stdout(out): inspect_sessions.inspect(Path(d))
            text = out.getvalue()
            self.assertIn('shell: 8 chars output', text)
            self.assertIn('tool schema shell', text)
            self.assertIn('tool schema read_file', text)

    def test_unrecognized_session_data_does_not_invent_request_contents(self):
        with tempfile.TemporaryDirectory() as d:
            call = Path(d) / 'baseline/4/0/sessions'; call.mkdir(parents=True)
            (call / 'rollout.jsonl').write_text(json.dumps({'type': 'response_item', 'payload': {'type': 'message', 'role': 'user', 'content': 'hello'}}) + '\n')
            out = io.StringIO()
            with contextlib.redirect_stdout(out): inspect_sessions.inspect(Path(d))
            self.assertIn('requests: unavailable', out.getvalue())


class DriverRetentionTests(unittest.TestCase):
    def test_runner_passes_real_seed_and_arm_to_each_trial(self):
        from types import SimpleNamespace
        from bench import rollout_run
        with tempfile.TemporaryDirectory() as d:
            base = Path(d); observed = []
            def trial(root, expected, arm, auth, **options):
                self.assertFalse((base / 'retained').exists())
                self.assertTrue(options['defer_sessions'])
                observed.append((arm, options))
                return {'arm': arm, 'result': 'pass', 'calls': [{'completed': True}],
                        '_session_files': {f"{arm}/{options['trial_seed']}/0/sample.json": 'e30='}}
            benchmark = SimpleNamespace(seed=lambda n: {'n': n}, trial=trial,
                run=SimpleNamespace(KIT=base, command=lambda *args: SimpleNamespace(stdout='synthetic-head')))
            args = SimpleNamespace(seed=123, n=2, output=base / 'results.json',
                                   verbatim_kit=None, keep_sessions=base / 'retained')
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertTrue(rollout_run.run_trials(benchmark, args, base / 'no-auth'))
            self.assertEqual([v[1]['trial_seed'] for v in observed], [123] * 4 + [124] * 4)
            self.assertEqual([v[0] for v in observed[:4]], ['baseline', 'workspace', 'markdown', 'workspace-explicit'])
            self.assertTrue(all(v[1]['keep_sessions'] == (base / 'retained').resolve() for v in observed))
            self.assertEqual((base / 'retained/baseline/123/0/sample.json').read_text(), '{}')
            self.assertNotIn('_session_files', args.output.read_text())

    @unittest.skipIf(__import__('os').name == 'nt', 'Safe retention requires POSIX directory descriptors')
    def test_retention_refuses_destination_inside_trial_home(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / 'home'; (home / '.codex/sessions').mkdir(parents=True)
            (home / '.codex/sessions/rollout.jsonl').write_text('{}\n')
            with self.assertRaises(ValueError): keep_sessions.snapshot(home, home / 'copied')
            self.assertFalse((home / 'copied').exists())

    @unittest.skipIf(__import__('os').name == 'nt', 'Safe retention requires POSIX directory descriptors')
    def test_retention_ignores_symlinked_sessions_directory(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d); home = base / 'home'; (home / '.codex').mkdir(parents=True)
            outside = base / 'outside'; outside.mkdir(); (outside / 'rollout.jsonl').write_text('EXTERNAL')
            (home / '.codex/sessions').symlink_to(outside, target_is_directory=True)
            dest = base / 'saved'; keep_sessions.snapshot(home, dest)
            self.assertFalse(any(dest.rglob('rollout.jsonl')))

    @unittest.skipIf(__import__('os').name == 'nt', 'Rollout fixture needs POSIX')
    def test_failed_call_still_captures_logs_before_cleanup(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            def fake_session(root, home, prompt, workspace, auth, *args, **kwargs):
                path = home / '.codex/sessions/failed.jsonl'; path.parent.mkdir(parents=True)
                path.write_text('{"type":"session_meta"}\n')
                return {'completed': False}, '', None
            with mock.patch.object(rollout, 'session', side_effect=fake_session):
                result = rollout.trial(base / 'trial', rollout.seed(10), 'baseline', base / 'no-auth',
                                       keep_sessions=base / 'kept', trial_seed=10)
            self.assertEqual(result['result'], 'transport_failure')
            self.assertTrue((base / 'kept/baseline/10/0/sessions/failed.jsonl').is_file())
            self.assertFalse((base / 'kept/baseline/10/1').exists())

    @unittest.skipIf(__import__('os').name == 'nt', 'Rollout CLI requires POSIX')
    def test_cli_exposes_opt_in_without_model_call(self):
        from bench import rollout_run
        import sys
        with tempfile.TemporaryDirectory() as d:
            saved = Path(d) / 'retained'; output = Path(d) / 'results.json'
            args = ['rollout_run.py', '-n', '5', '--output', str(output), '--keep-sessions', str(saved)]
            with mock.patch.object(sys, 'argv', args), mock.patch.object(rollout_run.shutil, 'which', return_value='fake'), \
                    mock.patch.object(rollout_run, 'run_trials', return_value=True) as run:
                rollout_run.main()
            self.assertEqual(run.call_args.args[1].keep_sessions, saved.resolve())

    @unittest.skipIf(__import__('os').name == 'nt', 'Rollout CLI requires POSIX')
    def test_default_cli_does_not_enable_retention(self):
        from bench import rollout_run
        import sys
        with tempfile.TemporaryDirectory() as d:
            args = ['rollout_run.py', '-n', '5', '--output', str(Path(d) / 'results.json')]
            with mock.patch.object(sys, 'argv', args), mock.patch.object(rollout_run.shutil, 'which', return_value='fake'), \
                    mock.patch.object(rollout_run, 'run_trials', return_value=True) as run:
                rollout_run.main()
            self.assertIsNone(run.call_args.args[1].keep_sessions)

    def test_duplicate_request_ids_across_logs_count_once(self):
        with tempfile.TemporaryDirectory() as d:
            call = Path(d) / 'workspace/5/0'; (call / 'sessions').mkdir(parents=True); (call / 'requests').mkdir()
            request = {'type': 'request', 'request_id': 'synthetic-1', 'payload': {'input': [{'role': 'user', 'content': 'hello'}]}}
            (call / 'sessions/events.jsonl').write_text(json.dumps(request) + '\n')
            (call / 'requests/events.jsonl').write_text(json.dumps(request) + '\n')
            out = io.StringIO()
            with contextlib.redirect_stdout(out): inspect_sessions.inspect(Path(d))
            self.assertIn('requests: 1', out.getvalue())

    def test_unknown_cross_file_duplicates_are_reported_as_uncertain(self):
        with tempfile.TemporaryDirectory() as d:
            call = Path(d) / 'workspace/5/0'; (call / 'sessions').mkdir(parents=True); (call / 'requests').mkdir()
            request = {'type': 'request', 'payload': {'input': [{'role': 'user', 'content': 'hello'}]}}
            (call / 'sessions/events.jsonl').write_text(json.dumps(request) + '\n')
            (call / 'requests/events.jsonl').write_text(json.dumps(request) + '\n')
            out = io.StringIO()
            with contextlib.redirect_stdout(out): inspect_sessions.inspect(Path(d))
            self.assertIn('requests: unavailable', out.getvalue())
            self.assertIn('possible duplicate', out.getvalue())

    @unittest.skipIf(__import__('os').name == 'nt', 'Safe retention requires POSIX directory descriptors')
    def test_pinned_trial_home_cannot_be_redirected_by_parent_swap(self):
        import os
        with tempfile.TemporaryDirectory() as d:
            base = Path(d); trial_root = base / 'trial-home'; home = trial_root / 'investigate'
            (home / '.codex/sessions').mkdir(parents=True)
            (home / '.codex/sessions/rollout.jsonl').write_text('SYNTHETIC')
            outside = base / 'outside'; (outside / 'investigate/.codex/sessions').mkdir(parents=True)
            (outside / 'investigate/.codex/sessions/rollout.jsonl').write_text('PRIVATE_OUTSIDE')
            parent_fd = os.open(trial_root, os.O_RDONLY | os.O_DIRECTORY)
            self.addCleanup(os.close, parent_fd)
            trial_root.rename(base / 'renamed-original')
            trial_root.symlink_to(outside, target_is_directory=True)
            destination = base / 'kept'
            keep_sessions.snapshot(home, destination, parent_fd=parent_fd)
            self.assertEqual((destination / 'sessions/rollout.jsonl').read_text(), 'SYNTHETIC')

    def test_tool_sequence_prefers_session_chronology_over_request_filename_order(self):
        with tempfile.TemporaryDirectory() as d:
            call = Path(d) / 'workspace/3/0'; (call / 'requests').mkdir(parents=True); (call / 'sessions').mkdir()
            request = {'type': 'request', 'payload': {'input': [
                {'type': 'function_call', 'name': 'second', 'call_id': 'b'},
                {'type': 'function_call_output', 'call_id': 'b', 'output': '22'}]}}
            (call / 'requests/request.jsonl').write_text(json.dumps(request) + '\n')
            events = [{'type': 'response_item', 'payload': item} for item in [
                {'type': 'function_call', 'name': 'first', 'call_id': 'a'},
                {'type': 'function_call_output', 'call_id': 'a', 'output': '1'},
                {'type': 'function_call', 'name': 'second', 'call_id': 'b'},
                {'type': 'function_call_output', 'call_id': 'b', 'output': '22'}]]
            (call / 'sessions/rollout.jsonl').write_text('\n'.join(map(json.dumps, events)) + '\n')
            out = io.StringIO()
            with contextlib.redirect_stdout(out): inspect_sessions.inspect(Path(d))
            self.assertLess(out.getvalue().index('first: 1 chars output'), out.getvalue().index('second: 2 chars output'))
            self.assertEqual(out.getvalue().count('second: 2 chars output'), 1)

    def test_candidate_arm_receives_its_own_retention_label_and_seed(self):
        from types import SimpleNamespace
        from bench import rollout_run
        with tempfile.TemporaryDirectory() as d:
            base = Path(d); kit = base / 'candidate'; harness = base / 'harness'
            (kit / 'ws').mkdir(parents=True); (kit / 'ws/__init__.py').write_text('')
            (kit / 'ws/core.py').write_text('MARKER = "candidate"\n')
            (harness / 'bench').mkdir(parents=True); (harness / 'bench/run.py').write_text('KIT = None\n')
            (harness / 'bench/rollout.py').write_text(
                'def trial(root, expected, arm, auth, **kwargs):\n'
                '    return {"arm": arm, "options": kwargs}\n')
            benchmark = SimpleNamespace(run=SimpleNamespace(HERE=harness / 'bench'))
            result = rollout_run.candidate_trial(kit, base / 'trial', {}, base / 'no-auth', benchmark,
                                                  keep_sessions=base / 'saved', trial_seed=71)
            self.assertEqual(result['arm'], 'verbatim')
            self.assertEqual(result['options'], {'keep_sessions': str(base / 'saved'), 'trial_seed': 71, 'retention_arm': 'verbatim', 'provider': 'codex', 'pickup_provider': 'codex'})

    @unittest.skipIf(__import__('os').name == 'nt', 'Direct executable entrypoint is POSIX')
    def test_inspector_executable_runs_offline(self):
        import subprocess
        from bench import run
        with tempfile.TemporaryDirectory() as d:
            call = Path(d) / 'baseline/4/0/sessions'; call.mkdir(parents=True)
            (call / 'rollout.jsonl').write_text(json.dumps({'type': 'turn_context', 'payload': {}}) + '\n')
            result = subprocess.run([str(run.KIT / 'bench/inspect_sessions.py'), d], text=True, capture_output=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('baseline/4/0', result.stdout)
            self.assertIn('requests: unavailable', result.stdout)


    @unittest.skipIf(__import__('os').name == 'nt', 'Rollout CLI requires POSIX')
    def test_cli_refuses_git_ancestors_before_running_trials(self):
        import sys
        from bench import rollout_run
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            for marker_kind in ('directory', 'gitfile', 'dangling-link'):
                with self.subTest(marker=marker_kind):
                    repo = base / marker_kind; repo.mkdir()
                    marker = repo / '.git'
                    if marker_kind == 'directory': marker.mkdir()
                    elif marker_kind == 'gitfile': marker.write_text('gitdir: elsewhere\n')
                    else:
                        try: marker.symlink_to(repo / 'missing')
                        except (OSError, NotImplementedError): continue
                    dest = repo / 'not-created' / 'sessions'
                    args = ['rollout_run.py', '-n', '5', '--output', str(base / 'out.json'), '--keep-sessions', str(dest)]
                    errors = io.StringIO()
                    with mock.patch.object(sys, 'argv', args), mock.patch.object(rollout_run.shutil, 'which', return_value='fake'), \
                            mock.patch.object(rollout_run, 'run_trials') as run, contextlib.redirect_stderr(errors):
                        with self.assertRaises(SystemExit) as exit_code: rollout_run.main()
                    self.assertEqual(exit_code.exception.code, 2)
                    self.assertIn('.git', errors.getvalue())
                    run.assert_not_called()
                    self.assertFalse(dest.exists())

    @unittest.skipIf(__import__('os').name == 'nt', 'Safe retention requires POSIX directory descriptors')
    def test_snapshot_refuses_destination_under_git_even_without_cli(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d); home = base / 'home'; (home / '.codex/sessions').mkdir(parents=True)
            (home / '.codex/sessions/rollout.jsonl').write_text('{}\n')
            repo = base / 'repo'; repo.mkdir(); (repo / '.git').mkdir()
            dest = repo / 'nested/copy'
            with self.assertRaisesRegex(ValueError, r'\.git'): keep_sessions.snapshot(home, dest)
            self.assertFalse(dest.exists())

    @unittest.skipIf(__import__('os').name == 'nt', 'Rollout CLI requires POSIX')
    def test_cli_rejects_both_lexical_and_resolved_git_ancestors(self):
        import sys
        from bench import rollout_run
        with tempfile.TemporaryDirectory() as d:
            base = Path(d); repo = base / 'repo'; repo.mkdir(); (repo / '.git').mkdir()
            safe = base / 'safe'; safe.mkdir()
            try:
                (repo / 'outside-link').symlink_to(safe, target_is_directory=True)
                (base / 'repo-link').symlink_to(repo, target_is_directory=True)
            except (OSError, NotImplementedError): self.skipTest('symlinks unavailable')
            for dest in (repo / 'outside-link/logs', base / 'repo-link/logs'):
                with self.subTest(destination=str(dest)):
                    args = ['rollout_run.py', '-n', '5', '--output', str(base / 'out.json'), '--keep-sessions', str(dest)]
                    errors = io.StringIO()
                    with mock.patch.object(sys, 'argv', args), mock.patch.object(rollout_run.shutil, 'which', return_value='fake'), \
                            mock.patch.object(rollout_run, 'run_trials') as run, contextlib.redirect_stderr(errors):
                        with self.assertRaises(SystemExit) as exit_code: rollout_run.main()
                    self.assertEqual(exit_code.exception.code, 2)
                    self.assertIn('.git', errors.getvalue())
                    run.assert_not_called()

    def test_programmatic_runner_rejects_git_destination_before_setup(self):
        from types import SimpleNamespace
        from bench import rollout_run
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); repo = root / 'repo'; repo.mkdir(); (repo / '.git').mkdir()
            run = SimpleNamespace(KIT=root, command=mock.Mock())
            benchmark = SimpleNamespace(run=run, trial=mock.Mock(), seed=mock.Mock())
            args = SimpleNamespace(seed=1, n=1, output=root / 'out.json', keep_sessions=repo / 'logs')
            with self.assertRaisesRegex(ValueError, r'\.git'):
                rollout_run.run_trials(benchmark, args, root / 'no-auth')
            run.command.assert_not_called(); benchmark.trial.assert_not_called()

    @unittest.skipIf(__import__('os').name == 'nt', 'Rollout CLI requires POSIX')
    def test_cli_reports_destination_becoming_a_git_repo_during_run_as_exit_two(self):
        import sys
        from bench import rollout_run
        with tempfile.TemporaryDirectory() as d:
            base = Path(d); dest = base / 'saved'
            args = ['rollout_run.py', '-n', '5', '--output', str(base / 'out.json'), '--keep-sessions', str(dest)]
            def become_git(*_args):
                base.joinpath('.git').mkdir()
                keep_sessions.validate_destination(dest)
            errors = io.StringIO()
            with mock.patch.object(sys, 'argv', args), mock.patch.object(rollout_run.shutil, 'which', return_value='fake'), \
                    mock.patch.object(rollout_run, 'run_trials', side_effect=become_git), contextlib.redirect_stderr(errors):
                with self.assertRaises(SystemExit) as exit_code: rollout_run.main()
            self.assertEqual(exit_code.exception.code, 2)
            self.assertIn('.git', errors.getvalue())


@unittest.skipIf(__import__('os').name == 'nt', 'Rollout fixture requires POSIX')
class LaunchParityTests(unittest.TestCase):
    def test_codex_launch_and_open_fd_table_match_with_retention(self):
        import os
        import shutil
        import stat
        import subprocess
        from bench import rollout_transport

        with tempfile.TemporaryDirectory() as d:
            base = Path(d).resolve(); trial_root = base / 'trial'; stable_home = trial_root / 'fixed-home'
            launches = []
            real_temporary = tempfile.TemporaryDirectory
            real_popen = subprocess.Popen

            @contextlib.contextmanager
            def stable_temporary(*args, **kwargs):
                if kwargs.get('prefix') == '.trial-home-':
                    stable_home.mkdir()
                    try: yield str(stable_home)
                    finally: shutil.rmtree(stable_home)
                else:
                    with real_temporary(*args, **kwargs) as temp:
                        yield temp

            class FakeProcess:
                returncode = 0
                def communicate(self, **kwargs):
                    return ('{"type":"thread.started","thread_id":"synthetic"}\n'
                            '{"type":"turn.completed","usage":{}}\n'), ''

            def popen(args, *extra, **kwargs):
                if args[0] != 'codex': return real_popen(args, *extra, **kwargs)
                if len(launches) % 3 == 0:
                    (trial_root / 'repo/.step-log').write_text('prepare\n')
                home_stat = stable_home.stat()
                audit_stat = (trial_root / 'repo/.step-log').stat()
                descriptors = []
                for entry in __import__('os').listdir('/dev/fd'):
                    try:
                        fd = int(entry); info = os.fstat(fd)
                        identity = (info.st_dev, info.st_ino)
                        target = ('trial-home' if identity == (home_stat.st_dev, home_stat.st_ino) else
                                  'audit-file' if identity == (audit_stat.st_dev, audit_stat.st_ino) else identity)
                        descriptors.append((fd, stat.S_IFMT(info.st_mode), os.get_inheritable(fd), target))
                    except (ValueError, OSError): pass
                launches.append({'args': args, 'extra_positional': extra, 'all_kwargs': dict(kwargs),
                    'cwd': kwargs.get('cwd'), 'env': kwargs.get('env'),
                    'stdin': kwargs.get('stdin'), 'stdout': kwargs.get('stdout'), 'stderr': kwargs.get('stderr'),
                    'close_fds': kwargs.get('close_fds', True), 'pass_fds': kwargs.get('pass_fds', ()),
                    'text': kwargs.get('text'), 'start_new_session': kwargs.get('start_new_session'),
                    'fds': sorted(descriptors)})
                return FakeProcess()

            environment = {'PATH': os.environ.get('PATH', ''), 'HOME': str(base / 'parent-home'),
                'USERPROFILE': str(base / 'parent-home'), 'XDG_CONFIG_HOME': str(base / 'config'),
                'WS_OFFLINE': '1', 'PYTHONDONTWRITEBYTECODE': '1', 'GIT_CONFIG_NOSYSTEM': '1',
                'GIT_CONFIG_GLOBAL': os.devnull}
            with mock.patch.dict(os.environ, environment, clear=True), \
                    mock.patch.object(rollout.tempfile, 'TemporaryDirectory', side_effect=stable_temporary), \
                    mock.patch.object(rollout_transport.subprocess, 'Popen', side_effect=popen), \
                    mock.patch.object(rollout, 'checks', return_value={'manifest_attempted': False}), \
                    mock.patch.object(rollout, 'cost', return_value=None):
                for retain in (False, True):
                    if trial_root.exists(): shutil.rmtree(trial_root)
                    kwargs = {'keep_sessions': base / 'saved', 'trial_seed': 42} if retain else {}
                    result = rollout.trial(trial_root, rollout.seed(42), 'baseline', base / 'no-auth', **kwargs)
                    self.assertEqual(len(result['calls']), 3)
            self.assertEqual(len(launches), 6)
            for index in range(3):
                plain, retained = launches[index], launches[index + 3]
                self.assertEqual({k: v for k, v in plain.items() if k != 'fds'},
                                 {k: v for k, v in retained.items() if k != 'fds'})
                self.assertEqual(plain['fds'], retained['fds'], 'retention must not hold extra descriptors at launch')

    def test_snapshot_rejects_replaced_parent_using_prelaunch_identity(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d); trial_root = base / 'trial-home'; home = trial_root / 'investigate'
            (home / '.codex/sessions').mkdir(parents=True)
            info = trial_root.stat(); identity = (info.st_dev, info.st_ino)
            trial_root.rename(base / 'original')
            trial_root.mkdir(); (trial_root / 'investigate/.codex/sessions').mkdir(parents=True)
            (trial_root / 'investigate/.codex/sessions/rollout.jsonl').write_text('OUTSIDE_REPLACEMENT')
            with self.assertRaisesRegex(ValueError, 'trial home'):
                keep_sessions.snapshot(home, base / 'kept', expected_parent_identity=identity)
            self.assertFalse((base / 'kept/sessions/rollout.jsonl').exists())

    def test_snapshot_rejects_symlinked_parent_after_call(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d); trial_root = base / 'trial-home'; home = trial_root / 'investigate'
            (home / '.codex/sessions').mkdir(parents=True)
            info = trial_root.stat(); identity = (info.st_dev, info.st_ino)
            trial_root.rename(base / 'original')
            outside = base / 'outside'; (outside / 'investigate/.codex/sessions').mkdir(parents=True)
            (outside / 'investigate/.codex/sessions/rollout.jsonl').write_text('OUTSIDE')
            trial_root.symlink_to(outside, target_is_directory=True)
            with self.assertRaisesRegex(ValueError, 'trial home'):
                keep_sessions.snapshot(home, base / 'kept', expected_parent_identity=identity)
            self.assertFalse((base / 'kept/sessions/rollout.jsonl').exists())
