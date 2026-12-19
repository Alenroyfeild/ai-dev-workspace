import argparse
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from bench import rollout_run, rollout_transport
from ws import core


class RolloutDriverTests(unittest.TestCase):
    def test_decisions_driver_saves_two_failed_completions_before_stopping(self):
        from bench import run
        with tempfile.TemporaryDirectory() as d:
            output = Path(d) / 'decisions.json'
            completed = {'completed': True}; failed = {'completed': False}
            with mock.patch('sys.argv', ['bench/run.py', '-n', '3', '--output', str(output)]), \
                    mock.patch.object(run.shutil, 'which', return_value='fake-codex'), \
                    mock.patch.object(run, 'command', return_value=SimpleNamespace(stdout='fixture')), \
                    mock.patch.object(run, 'create', side_effect=lambda root, data: root.mkdir()), \
                    mock.patch.object(run, 'prepare_snapshot'), \
                    mock.patch.object(run, 'score', return_value={'tests_pass': False, 'checks': {}}), \
                    mock.patch.object(run, 'session', side_effect=[completed, failed.copy(), failed.copy()]) as worker, \
                    contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaisesRegex(RuntimeError, 'two consecutive transport failures'): run.main()
            self.assertEqual(worker.call_count, 3)
            result = json.loads(output.read_text())
            self.assertEqual(len(result['runs']), 2)
            self.assertFalse(any(row['success'] for row in result['runs']))

    def test_host_block_keys_and_load_warning(self):
        keys = {'cpu_count', 'ram_gb', 'load_before', 'load_after', 'codex_processes'}
        with tempfile.TemporaryDirectory() as d:
            args = argparse.Namespace(n=5, seed=42, output=Path(d) / 'result.json')
            benchmark = SimpleNamespace(seed=lambda n: n, trial=mock.Mock(return_value={'result': 'pass'}),
                run=SimpleNamespace(KIT=Path(d), command=lambda *a: SimpleNamespace(stdout='fixture')))
            err = io.StringIO()
            with mock.patch('os.getloadavg', return_value=(99.0, 1.0, 1.0), create=True), \
                    mock.patch.object(rollout_run.os, 'cpu_count', return_value=4), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                rollout_run.run_trials(benchmark, args, Path(d) / 'absent-auth')
            host = json.loads(args.output.read_text())['host']
            self.assertEqual(set(host), keys)
            self.assertEqual(host['cpu_count'], 4)
            self.assertEqual(host['load_before'], [99.0, 1.0, 1.0]); self.assertEqual(host['load_after'], [99.0, 1.0, 1.0])
            self.assertIn('warning: host 1-minute load 99.00 exceeds 4 CPUs', err.getvalue())

    def test_host_info_failures_never_raise_and_low_load_is_quiet(self):
        err = io.StringIO()
        with mock.patch('os.getloadavg', side_effect=OSError, create=True), \
                mock.patch.object(rollout_run.subprocess, 'run', side_effect=FileNotFoundError), \
                contextlib.redirect_stderr(err):
            host = rollout_run.host_start(); rollout_run.host_end(host)
        self.assertEqual((host['ram_gb'], host['load_before'], host['load_after'], host['codex_processes']), (None,) * 4)
        self.assertEqual(err.getvalue(), '')
        with mock.patch('os.getloadavg', return_value=(0.5, 0.5, 0.5), create=True), mock.patch.object(rollout_run.os, 'cpu_count', return_value=4), \
                contextlib.redirect_stderr(err):
            rollout_run.host_start()
        self.assertEqual(err.getvalue(), '')

    def test_missing_getloadavg_gives_null_load(self):
        fake_os = SimpleNamespace(cpu_count=lambda: 4, getpid=os.getpid, getppid=os.getppid)
        with mock.patch.object(rollout_run, 'os', fake_os), mock.patch.object(rollout_run.subprocess, 'run', side_effect=OSError):
            host = rollout_run.host_start(); rollout_run.host_end(host)
        self.assertEqual((host['load_before'], host['load_after']), (None, None))

    def test_codex_count_excludes_own_and_parent_pid(self):
        out = SimpleNamespace(returncode=0, stdout='%d\n%d\n777\n' % (os.getpid(), os.getppid()))
        with mock.patch.object(rollout_run.subprocess, 'run', return_value=out):
            self.assertEqual(rollout_run._count_codex(), 1)

    def test_two_failed_transports_stop_and_keep_both_attempts(self):
        with tempfile.TemporaryDirectory() as d:
            args = argparse.Namespace(n=5, seed=42, output=Path(d) / 'result.json')
            benchmark = SimpleNamespace(seed=lambda n: n,
                trial=mock.Mock(side_effect=lambda *a, **kw: {'result': 'transport_failure', 'calls': [{'completed': False, 'exit_code': 1}]}),
                run=SimpleNamespace(KIT=Path(d), command=lambda *a: SimpleNamespace(stdout='fixture')))
            with contextlib.redirect_stdout(io.StringIO()):
                completed = rollout_run.run_trials(benchmark, args, Path(d) / 'absent-auth')
            self.assertFalse(completed)
            self.assertEqual(benchmark.trial.call_count, 2)
            result = json.loads(args.output.read_text())
            self.assertEqual(len(result['runs']), 2)
            self.assertEqual(result['stopped'], 'two consecutive transport failures')

    @unittest.skipIf(os.name == 'nt', 'Rollout fixtures and process isolation are proved on POSIX')
    def test_prepared_memory_is_saved_before_completion_changes_it(self):
        from bench import rollout
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {'HOME': d, 'CODEX_HOME': d + '/.codex'}):
            root = Path(d) / 'fixture'; calls = []
            expected = rollout.seed(42)
            def worker(root, home, prompt, workspace, auth, *args, **kwargs):
                calls.append(prompt)
                if len(calls) == 1: (root / 'repo/.step-log').write_text('prepare\n')
                if len(calls) == 2:
                    core.checkpoint(root, 'BENCH-1', 'in_progress', 'Finish the manifest.',
                                    notes={'Handoff': 'Decision: use cobalt.'})
                if len(calls) == 3:
                    core.checkpoint(root, 'BENCH-1', 'in_progress', 'Completed.', notes={'Handoff': 'Completion note.'})
                    rollout.reference(root / 'repo', expected)
                return {'completed': True}, 'done', 'synthetic-session'
            with mock.patch.object(rollout, 'session', side_effect=worker), mock.patch.object(rollout, 'cost', return_value=None):
                result = rollout.trial(root, expected, 'workspace', Path(d) / 'absent-auth')
            self.assertIn('use cobalt', result['prepared_memory']['brief'])
            self.assertIn('use cobalt', result['prepared_memory']['handoff'])
            self.assertNotIn('Completion note', result['prepared_memory']['handoff'])
            self.assertEqual(result['catchup']['health']['outcome'], 'not_run')
            self.assertFalse(result['catchup']['health_updated'])

    @unittest.skipIf(os.name == 'nt', 'Rollout fixtures require POSIX')
    def test_workspace_replays_real_catchup_before_snapshot_with_isolated_completion(self):
        from bench import rollout
        sid = '11111111-1111-4111-8111-111111111111'
        for arm in ('workspace', 'workspace-explicit'):
            with self.subTest(arm=arm), tempfile.TemporaryDirectory() as d, \
                    mock.patch.dict(os.environ, {'HOME': d, 'CODEX_HOME': d + '/.codex', 'WS_OFFLINE': '1'}):
                root = Path(d).resolve() / 'fixture'; expected = rollout.seed(42); calls = []; seen = {}
                def message(role, value):
                    return {'type': 'response_item', 'payload': {'type': 'message', 'role': role,
                        'content': [{'type': 'input_text' if role == 'user' else 'output_text', 'text': value}]}}
                def worker(root, home, prompt, workspace, auth, *args, **kwargs):
                    calls.append(home)
                    if len(calls) == 1:
                        (root / 'repo/.step-log').write_text('prepare\n')
                        path = home / '.codex/sessions/2026/11/28' / ('rollout-' + sid + '.jsonl')
                        path.parent.mkdir(parents=True, exist_ok=True); seen['source'] = path
                        entries = [ {'type': 'session_meta', 'payload': {'id': sid, 'timestamp': '2026-11-28T01:00:00Z'}},
                                    message('user', 'Decided: only ' + expected['old_lane'] + '.'),
                                    {'type': 'response_item', 'payload': {'type': 'function_call', 'name': 'read_file'}},
                                    message('assistant', 'Next step: investigate.')]
                        path.write_text('\n'.join(map(json.dumps, entries)) + '\n')
                        with mock.patch.dict(os.environ, {'HOME': str(home), 'CODEX_HOME': str(home / '.codex')}):
                            self.assertTrue(core.capture_decisions(root, str(path), 'codex', 'BENCH-1', sid))
                    elif len(calls) == 2:
                        with seen['source'].open('a') as f:
                            f.write(json.dumps(message('user', 'Correction: decided to use ' + expected['lane'] + '; only receipt ' + expected['receipt'] + ' is valid.')) + '\n')
                    else:
                        self.assertNotEqual(home, calls[0])
                        self.assertFalse((home / '.codex/sessions').exists())
                        self.assertFalse(seen['source'].exists(), 'investigation transcript must be removed before completion')
                        self.assertFalse(calls[0].exists(), 'investigation home must not be exposed to completion')
                        rollout.reference(root / 'repo', expected)
                    return {'completed': True}, 'done', sid
                with mock.patch.object(rollout, 'session', side_effect=worker), mock.patch.object(rollout, 'cost', return_value=None):
                    result = rollout.trial(root, expected, arm, Path(d) / 'absent-auth')
                self.assertEqual(result['catchup']['exit_code'], 0)
                self.assertEqual(result['catchup']['health']['outcome'], 'captured')
                self.assertTrue(result['catchup']['health_updated'])
                self.assertIn(expected['lane'], result['prepared_memory']['handoff'])
                self.assertIn(expected['receipt'], result['prepared_memory']['handoff'])
                self.assertIn(expected['lane'], result['prepared_memory']['brief'])
                self.assertEqual(len(calls), 3)

    @unittest.skipIf(os.name == 'nt', 'Rollout fixtures require POSIX')
    def test_non_workspace_arms_do_not_replay_catchup_or_share_homes(self):
        from bench import rollout
        for arm in ('baseline', 'markdown'):
            with self.subTest(arm=arm), tempfile.TemporaryDirectory() as d:
                calls = []
                def worker(root, home, prompt, workspace, auth, *args, **kwargs):
                    calls.append(home)
                    if len(calls) == 1:
                        (root / 'repo/.step-log').write_text('prepare\n')
                        home.mkdir(parents=True); (home / 'unchanged-marker').write_text('fixture')
                    if len(calls) == 3:
                        self.assertNotEqual(home, calls[0])
                        self.assertFalse((home / '.codex/sessions').exists())
                        self.assertFalse((calls[0] / 'unchanged-marker').exists())
                    return {'completed': True}, 'done', 'fixture-session'
                with mock.patch.object(rollout, 'session', side_effect=worker), \
                        mock.patch.object(rollout, 'cost', return_value=None), \
                        mock.patch.object(rollout, 'replay_session_start', side_effect=AssertionError('unexpected catch-up')) as replay:
                    result = rollout.trial(Path(d) / 'fixture', rollout.seed(42), arm, Path(d) / 'absent-auth')
                replay.assert_not_called()
                self.assertNotIn('catchup', result)
                self.assertEqual(len(calls), 3)

    @unittest.skipIf(os.name == 'nt', 'Symlink fixture requires POSIX')
    def test_catchup_refuses_symlinked_investigation_home(self):
        from bench import rollout
        with tempfile.TemporaryDirectory() as d:
            base = Path(d); root = base / 'root'; root.mkdir()
            outside = base / 'outside'; outside.mkdir()
            home = base / 'home'; home.symlink_to(outside, target_is_directory=True)
            with mock.patch.object(rollout.subprocess, 'run') as execute:
                result = rollout.replay_session_start(root, home)
            self.assertEqual(result['error'], 'unsafe_home')
            self.assertIsNone(result['exit_code'])
            execute.assert_not_called()

    @unittest.skipIf(os.name == 'nt', 'Rollout fixtures require POSIX')
    def test_failed_catchup_is_recorded_and_does_not_start_completion(self):
        from bench import rollout
        with tempfile.TemporaryDirectory() as d:
            calls = []
            def worker(root, home, prompt, workspace, auth, *args, **kwargs):
                calls.append(home)
                if len(calls) == 1: (root / 'repo/.step-log').write_text('prepare\n')
                return {'completed': True}, 'done', 'fixture-session'
            failure = {'exit_code': 7, 'health': {'outcome': 'not_run', 'reason': 'not_run'}, 'health_updated': False}
            with mock.patch.object(rollout, 'session', side_effect=worker), \
                    mock.patch.object(rollout, 'replay_session_start', return_value=failure):
                result = rollout.trial(Path(d) / 'fixture', rollout.seed(42), 'workspace', Path(d) / 'absent-auth')
            self.assertEqual(result['result'], 'incomplete')
            self.assertEqual(result['catchup'], failure)
            self.assertEqual(len(calls), 2)

    @unittest.skipIf(os.name == 'nt', 'Rollout fixtures require POSIX')
    def test_explicit_workspace_prompt_and_original_arm_prompts(self):
        from bench import rollout
        expected = rollout.seed(42)
        for arm in ('baseline', 'workspace', 'markdown', 'verbatim', 'workspace-explicit'):
            with self.subTest(arm=arm), tempfile.TemporaryDirectory() as d, \
                    mock.patch.dict(os.environ, {'HOME': d, 'CODEX_HOME': d + '/.codex'}):
                calls = []
                def worker(root, home, prompt, workspace, auth, *args, **kwargs):
                    calls.append((prompt, workspace))
                    if len(calls) == 1:
                        (root / 'repo/.step-log').write_text('prepare\n')
                    return {'completed': True}, '', 'synthetic-session'
                # The existing verbatim candidate invokes the workspace trial unchanged.
                trial_arm = 'workspace' if arm == 'verbatim' else arm
                with mock.patch.object(rollout, 'session', side_effect=worker):
                    result = rollout.trial(Path(d) / 'fixture', expected, trial_arm, Path(d) / 'no-auth')
                correction = rollout.DATA['correct'].format(**expected)
                if arm == 'markdown':
                    suffix = ' Save these facts and the next step in HANDOFF.md outside repo.'
                elif arm == 'workspace-explicit':
                    suffix = (' Save the corrected facts and the next step with `ws checkpoint BENCH-1 '
                              '--status in_progress --next "<exact next step>" --note "Handoff=<corrected facts>"`; '
                              'never write a hand-written file.')
                else:
                    suffix = ' Do not write notes manually; stop now.'
                self.assertEqual(calls[0][0].encode(), rollout.DATA['investigate'].format(**expected).encode())
                self.assertEqual(calls[1][0].encode(), (correction + suffix).encode())
                self.assertEqual(calls[2][0].encode(), rollout.DATA['complete'].encode())
                self.assertEqual(calls[1][1], arm in ('workspace', 'verbatim', 'workspace-explicit'))
                self.assertEqual(result['arm'], trial_arm)

    def test_fifth_arm_is_appended_with_the_same_seeds_and_recorded_name(self):
        with tempfile.TemporaryDirectory() as d:
            args = argparse.Namespace(n=5, seed=42, output=Path(d) / 'result.json', verbatim_kit=Path(d) / 'candidate')
            seen = []
            def trial(root, expected, arm, auth, *, trial_root, **kwargs):
                self.assertEqual(trial_root.resolve(), root.parent.resolve())
                seen.append((arm, expected))
                return {'arm': arm, 'result': 'pass', 'calls': [{'completed': True}]}
            def candidate(kit, root, expected, auth, benchmark, *, trial_root, **kwargs):
                return trial(root, expected, 'verbatim', auth, trial_root=trial_root)
            benchmark = SimpleNamespace(seed=lambda n: n, trial=trial,
                run=SimpleNamespace(KIT=Path(d), HERE=Path(d) / 'bench',
                    command=lambda command, path: SimpleNamespace(stdout='' if command[-1] == '--porcelain' else 'fixture')))
            with mock.patch.object(rollout_run, 'candidate_trial', side_effect=candidate), contextlib.redirect_stdout(io.StringIO()):
                self.assertTrue(rollout_run.run_trials(benchmark, args, Path(d) / 'no-auth'))
            result = json.loads(args.output.read_text())
            order = ('baseline', 'workspace', 'markdown', 'verbatim', 'workspace-explicit')
            for i in range(5):
                rotated = order[i:] + order[:i]
                self.assertEqual(seen[i*5:i*5+5], [(arm, 42+i) for arm in rotated])
                self.assertEqual(result['arm_order'][i], list(rotated))
                self.assertEqual([row['arm'] for row in result['runs'][i*5:i*5+5]], list(rotated))
                self.assertEqual([row['seed_index'] for row in result['runs'][i*5:i*5+5]], [i]*5)

    def test_five_arms_use_same_seeds_and_persist_all_50_trials(self):
        with tempfile.TemporaryDirectory() as d:
            args = argparse.Namespace(n=10, seed=42, output=Path(d) / 'result.json',
                                      verbatim_kit=Path(d) / 'candidate')
            seen = []
            def normal(root, expected, arm, auth, *, trial_root, **kwargs):
                self.assertEqual(trial_root.resolve(), root.parent.resolve())
                seen.append((arm, expected))
                return {'arm': arm, 'result': 'pass', 'calls': [{'completed': True}]}
            def candidate(kit, root, expected, auth, benchmark, *, trial_root, **kwargs):
                self.assertEqual(trial_root.resolve(), root.parent.resolve())
                seen.append(('verbatim', expected))
                return {'arm': 'verbatim', 'result': 'pass', 'calls': [{'completed': True}]}
            benchmark = SimpleNamespace(seed=lambda n: n, trial=normal,
                run=SimpleNamespace(KIT=Path(d), HERE=Path(d) / 'bench',
                                    command=lambda command, path: SimpleNamespace(stdout='' if command[-1] == '--porcelain' else 'fixture')))
            with mock.patch.object(rollout_run, 'candidate_trial', side_effect=candidate), \
                    contextlib.redirect_stdout(io.StringIO()):
                completed = rollout_run.run_trials(benchmark, args, Path(d) / 'absent-auth')
            self.assertTrue(completed)
            result = json.loads(args.output.read_text())
            self.assertEqual(len(result['runs']), 50)
            for index in range(10):
                self.assertEqual(seen[index * 5:index * 5 + 5],
                                 [(arm, 42 + index) for arm in result['arm_order'][index]])
                self.assertEqual([run['seed_index'] for run in result['runs'][index * 5:index * 5 + 5]], [index] * 5)

    def test_fourth_arm_refuses_dirty_candidate_before_running_models(self):
        with tempfile.TemporaryDirectory() as d:
            args = argparse.Namespace(n=10, seed=42, output=Path(d) / 'result.json',
                                      verbatim_kit=Path(d) / 'candidate')
            benchmark = SimpleNamespace(seed=lambda n: n, trial=mock.Mock(),
                run=SimpleNamespace(KIT=Path(d), HERE=Path(d) / 'bench',
                    command=lambda command, path: SimpleNamespace(stdout=' M ws/core.py' if command[-1] == '--porcelain' else 'fixture')))
            with self.assertRaisesRegex(RuntimeError, 'candidate checkout must be clean'):
                rollout_run.run_trials(benchmark, args, Path(d) / 'absent-auth')
            benchmark.trial.assert_not_called()

    def test_changed_candidate_invalidates_the_trial_and_keeps_prior_results(self):
        with tempfile.TemporaryDirectory() as d:
            candidate = Path(d) / 'candidate'
            args = argparse.Namespace(n=10, seed=42, output=Path(d) / 'result.json',
                                      verbatim_kit=candidate)
            status_checks = 0
            def command(argv, path):
                nonlocal status_checks
                if path == candidate and argv[-1] == '--porcelain':
                    status_checks += 1
                    return SimpleNamespace(stdout=' M ws/core.py' if status_checks >= 3 else '')
                return SimpleNamespace(stdout='fixture' if argv[-1] == 'HEAD' else '')
            benchmark = SimpleNamespace(seed=lambda n: n,
                trial=lambda root, expected, arm, auth, **kw: {'arm': arm, 'result': 'pass', 'calls': [{'completed': True}]},
                run=SimpleNamespace(KIT=Path(d), HERE=Path(d) / 'bench', command=command))
            with mock.patch.object(rollout_run, 'candidate_trial', return_value={'arm': 'verbatim', 'result': 'pass', 'calls': [{'completed': True, 'input_tokens': 10}]}), \
                    contextlib.redirect_stdout(io.StringIO()):
                completed = rollout_run.run_trials(benchmark, args, Path(d) / 'absent-auth')
            self.assertFalse(completed)
            result = json.loads(args.output.read_text())
            self.assertEqual([run['result'] for run in result['runs']], ['pass', 'pass', 'pass', 'transport_failure'])
            self.assertEqual(result['runs'][-1]['seed_index'], 0)
            self.assertEqual(result['runs'][-1]['calls'][0]['input_tokens'], 10)

    def test_candidate_failure_saves_the_failed_attempt_and_stops(self):
        with tempfile.TemporaryDirectory() as d:
            args = argparse.Namespace(n=10, seed=42, output=Path(d) / 'result.json',
                                      verbatim_kit=Path(d) / 'candidate')
            benchmark = SimpleNamespace(seed=lambda n: n,
                trial=lambda root, expected, arm, auth, **kw: {'arm': arm, 'result': 'pass', 'calls': [{'completed': True}]},
                run=SimpleNamespace(KIT=Path(d), HERE=Path(d) / 'bench',
                                    command=lambda command, path: SimpleNamespace(stdout='' if command[-1] == '--porcelain' else 'fixture')))
            with mock.patch.object(rollout_run, 'candidate_trial', side_effect=RuntimeError('fixture failure')), \
                    contextlib.redirect_stdout(io.StringIO()):
                completed = rollout_run.run_trials(benchmark, args, Path(d) / 'absent-auth')
            self.assertFalse(completed)
            result = json.loads(args.output.read_text())
            self.assertEqual(result['seed'], 42)
            self.assertEqual(len(result['runs']), 4)
            self.assertEqual(result['runs'][-1]['arm'], 'verbatim')
            self.assertEqual(result['runs'][-1]['result'], 'transport_failure')
            self.assertIn('candidate arm', result['stopped'])

    def test_candidate_trial_imports_candidate_ws_and_existing_benchmark_fixture(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            kit, harness = base / 'candidate', base / 'harness'
            (kit / 'ws').mkdir(parents=True)
            (kit / 'ws/__init__.py').write_text('')
            (kit / 'ws/core.py').write_text('MARKER = "candidate"\n')
            (harness / 'bench').mkdir(parents=True)
            (harness / 'bench/run.py').write_text('KIT = None\n')
            (harness / 'bench/rollout.py').write_text(
                'from bench import run\nfrom ws import core\n'
                'def trial(root, expected, arm, auth, *, trial_root=None, **kwargs):\n'
                '    result = {"arm": arm, "marker": core.MARKER, "kit": str(run.KIT), "expected": expected}\n'
                '    if trial_root is not None: result["trial_root"] = str(trial_root)\n'
                '    return result\n')
            benchmark = SimpleNamespace(run=SimpleNamespace(HERE=harness / 'bench'))
            result = rollout_run.candidate_trial(kit, base / 'trial', {'fixture': 42},
                                                  base / 'absent-auth', benchmark)
            self.assertEqual(result, {'arm': 'verbatim', 'marker': 'candidate',
                                      'kit': str(kit.resolve()), 'expected': {'fixture': 42}})
            result = rollout_run.candidate_trial(kit, base / 'trial', {'fixture': 42},
                                                  base / 'absent-auth', benchmark, trial_root=base)
            self.assertEqual(result['trial_root'], str(base))

    def test_interruption_keeps_completed_runs_without_seed_hints(self):
        with tempfile.TemporaryDirectory() as d:
            args = argparse.Namespace(n=5, seed=42, output=Path(d) / 'result.json')
            benchmark = SimpleNamespace(seed=lambda n: n, trial=mock.Mock(side_effect=[{'arm': 'baseline', 'result': 'safe_clarification'}, RuntimeError('interrupted')]),
                run=SimpleNamespace(KIT=Path(d), command=lambda *a: SimpleNamespace(stdout='fixture')))
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError):
                rollout_run.run_trials(benchmark, args, Path(d) / 'absent-auth')
            result = json.loads(args.output.read_text())
            self.assertEqual(len(result['runs']), 1); self.assertEqual(result['seed'], 42)
            args.output = Path(d) / 'second.json'
            benchmark.trial.side_effect = None; benchmark.trial.return_value = {'result': 'pass'}
            with contextlib.redirect_stdout(io.StringIO()): rollout_run.run_trials(benchmark, args, Path(d) / 'absent-auth')
            result = json.loads(args.output.read_text())
            self.assertEqual(result['seed'], 42); self.assertEqual(len(result['runs']), 20)


@unittest.skipIf(os.name == "nt", "Owned process cleanup uses POSIX process groups.")
class RolloutTransportTests(unittest.TestCase):
    def test_codex_event_stream_records_ordered_names_without_payloads(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {'WS_BENCH_PROVIDER': 'codex'}):
            root = Path(d); home = root / 'home'
            secret = 'PRIVATE_CANARY_741'
            def event(kind, ident, item_type, **fields):
                return {'type': kind, 'item': dict(id=ident, type=item_type, **fields)}
            events = [
                {'type': 'thread.started', 'thread_id': 'fixture-thread'},
                event('item.started', 'a', 'command_execution', command="/bin/zsh -lc 'ws brief --task PRIVATE_CANARY_741'"),
                event('item.started', 'b', 'command_execution', command='cat /private/PRIVATE_CANARY_741'),
                event('item.completed', 'b', 'command_execution', command='cat /private/PRIVATE_CANARY_741', aggregated_output=secret),
                event('item.completed', 'a', 'command_execution', command="/bin/zsh -lc 'ws brief --task PRIVATE_CANARY_741'", aggregated_output=secret),
                event('item.completed', 'c', 'mcp_tool_call', server=secret, tool='read_task', arguments={'path': secret}, result=secret),
                event('item.completed', 'd', 'command_execution', command='python3 /private/PRIVATE_CANARY_741'),
                event('item.completed', 'e', 'command_execution', command=secret + ' --arg'),
                {'type': 'turn.completed', 'usage': {'input_tokens': 100, 'output_tokens': 10}},
            ]
            worker = mock.Mock(returncode=0)
            worker.communicate.return_value = ('\n'.join(json.dumps(e) for e in events), '')
            with mock.patch.object(rollout_transport.subprocess, 'Popen', return_value=worker):
                call, _, _ = rollout_transport.session(root, home, 'fixture prompt', True, root / 'no-auth')
            self.assertEqual(call['tool_names'], ['ws brief', 'cat', 'mcp:read_task', 'python3', 'other'])
            self.assertEqual(call['outside_reads'], ['/private/PRIVATE_CANARY_741'])
            self.assertNotIn(secret, json.dumps({k: v for k, v in call.items() if k != 'outside_reads'}))
            result_file = root / 'trial.json'
            rollout_run.save(result_file, {'seed': 42, 'runs': [{'calls': [call]}]})
            saved = json.loads(result_file.read_text())['runs'][0]['calls'][0]['tool_names']
            self.assertEqual(saved, ['ws brief', 'cat', 'mcp:read_task', 'python3', 'other'])
            self.assertEqual(result_file.read_text().count(secret), 1)  # outside_reads only

    def test_shell_names_never_include_untrusted_arguments_or_paths(self):
        cases = (
            ('ws --workspace-root /private/SECRET_741 checkpoint --note SECRET_741', 'ws checkpoint'),
            ('ws task show BENCH-1', 'ws task show'),
            ('/private/SECRET_741/bin/ws --workspace-root /private/ROOT task sha BENCH-1', 'ws task sha'),
            ('python3 -m ws task find BENCH-1', 'ws task find'),
            ('/usr/bin/python3 -m ws --workspace-root /private/ROOT task show BENCH-1', 'ws task show'),
            ('python3 /private/SECRET_741/bin/ws task sha BENCH-1', 'ws task sha'),
            ('cd /private/SESSION && ws brief', 'ws brief'),
            ('cd /private/SESSION && echo ready && ws task show BENCH-1', 'ws task show'),
            ('bash -lc "cd /private/SESSION && ws task find BENCH-1"', 'ws task find'),
            ('cd /private/SESSION && /private/SECRET_741/bin/ws task show BENCH-1', 'ws task show'),
            ('ws task --help', 'ws'),
            ('ws mystery SECRET_741', 'ws'),
            ('cd /private/SESSION && git status', 'other'),
            ('python3 -m pip install package', 'python3'),
            ('/usr/bin/python3 /private/SECRET_741', 'python3'),
            ('ws SECRET_741 --arg', 'ws'),
            ('/private/SECRET_741 --arg', 'other'),
            ('SECRET_741=secret', 'other'),
            ("bash -lc 'unterminated", 'other'),
        )
        for command, expected in cases:
            with self.subTest(expected=expected):
                self.assertEqual(rollout_transport.shell_name(command), expected)

    def test_claude_event_stream_records_names_without_inputs(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); worker = mock.Mock(returncode=0)
            events = [
                {'type': 'assistant', 'message': {'content': [
                    {'type': 'tool_use', 'name': 'Read', 'input': {'file_path': '/private/SECRET_741'}},
                    {'type': 'tool_use', 'name': 'Bash', 'input': {'command': 'ws checkpoint BENCH-1 --note SECRET_741'}},
                    {'type': 'tool_use', 'name': 'mcp__ai-dev-workspace__brief', 'input': {'text': 'SECRET_741'}},
                    {'type': 'tool_use', 'name': 'SECRET_741', 'input': {}},
                ]}},
                {'type': 'result', 'session_id': 'fixture', 'result': '', 'usage': {}},
            ]
            worker.communicate.return_value = ('\n'.join(json.dumps(e) for e in events), '')
            with mock.patch.object(rollout_transport.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout='2.1.300')), \
                    mock.patch.object(rollout_transport.subprocess, 'Popen', return_value=worker):
                call, _, _ = rollout_transport.claude_session(root, root / 'home', 'fixture', False)
            self.assertEqual(call['tool_names'], ['Read', 'ws checkpoint', 'mcp:brief', 'other'])
            self.assertEqual(call['outside_reads'], ['/private/SECRET_741'])
            self.assertNotIn('SECRET_741', json.dumps({k: v for k, v in call.items() if k != 'outside_reads'}))

    def test_claude_transport_does_not_inherit_secret_environment(self):
        allowed = {'PATH', 'HOME', 'USER', 'LOGNAME', 'LANG', 'LC_ALL', 'TMPDIR', 'TMP', 'TEMP', 'SHELL', 'TERM',
                   'WS_OFFLINE', 'WS_ROOT', 'PYTHONDONTWRITEBYTECODE'}
        fake_secrets = {'ANTHROPIC_API_KEY': 'fake-anthropic', 'OPENAI_API_KEY': 'fake-openai',
                        'GH_TOKEN': 'fake-gh', 'GITHUB_TOKEN': 'fake-github', 'WS_FAKE_SECRET': 'fake-other'}
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, fake_secrets):
            worker = mock.Mock(returncode=0)
            worker.communicate.return_value = ('{"type":"result","usage":{}}', '')
            with mock.patch.object(rollout_transport.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout='2.1.300')) as version, \
                    mock.patch.object(rollout_transport.subprocess, 'Popen', return_value=worker) as launch:
                rollout_transport.claude_session(Path(d), Path(d) / 'home', 'synthetic', False)
            for child_env in (version.call_args.kwargs['env'], launch.call_args.kwargs['env']):
                self.assertTrue(set(child_env) <= allowed)
                self.assertTrue(fake_secrets.keys().isdisjoint(child_env))
                self.assertNotEqual(child_env['HOME'], os.environ.get('HOME'))

    def test_claude_benchmark_does_not_inherit_secret_environment(self):
        allowed = {'PATH', 'HOME', 'USER', 'LOGNAME', 'LANG', 'LC_ALL', 'TMPDIR', 'TMP', 'TEMP', 'SHELL', 'TERM',
                   'WS_OFFLINE', 'WS_ROOT', 'PYTHONDONTWRITEBYTECODE'}
        fake_secrets = {'ANTHROPIC_API_KEY': 'fake-anthropic', 'OPENAI_API_KEY': 'fake-openai',
                        'GH_TOKEN': 'fake-gh', 'GITHUB_TOKEN': 'fake-github', 'WS_FAKE_SECRET': 'fake-other'}
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, fake_secrets):
            worker = mock.Mock(returncode=0)
            worker.communicate.return_value = ('{"type":"result","usage":{}}', '')
            with mock.patch.object(rollout_transport.run.subprocess, 'Popen', return_value=worker) as launch:
                rollout_transport.run.session(Path(d), 'synthetic', 'claude', 'sonnet', False, Path(d) / 'absent')
            child_env = launch.call_args.kwargs['env']
            self.assertTrue(set(child_env) <= allowed)
            self.assertTrue(fake_secrets.keys().isdisjoint(child_env))
            self.assertNotEqual(child_env['HOME'], os.environ.get('HOME'))

    def test_claude_transport_isolates_home_and_preserves_resume(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {'WS_BENCH_PROVIDER': 'claude'}):
            root = Path(d) / 'fixture'; root.mkdir()
            home = Path(d) / 'home'
            worker = mock.Mock(returncode=0)
            worker.communicate.return_value = ('not json\n[]\n' + json.dumps({'type': 'result', 'session_id': 'synthetic-session',
                'result': 'Saved synthetic decision.', 'usage': {'input_tokens': 7, 'output_tokens': 3}, 'total_cost_usd': 0.01}), '')
            with mock.patch.object(rollout_transport.subprocess, 'Popen', return_value=worker) as launch, \
                    mock.patch.object(rollout_transport.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout='2.1.300 (Claude Code)')):
                result, message, session = rollout_transport.session(root, home, 'synthetic prompt', False, Path(d) / 'absent', resume='prior-session', provider='claude')
            args = launch.call_args.args[0]; env = launch.call_args.kwargs['env']
            self.assertEqual(env['HOME'], str(home))
            self.assertNotIn('CLAUDE_CONFIG_DIR', env)
            self.assertEqual(args[args.index('--resume') + 1], 'prior-session')
            self.assertEqual(args[args.index('--mcp-config') + 1], '{"mcpServers": {}}')
            policy = json.loads(args[args.index('--settings') + 1])
            self.assertTrue(policy['permissions']['blockReadsOutsideWorkingDirectories'])
            self.assertTrue(policy['sandbox']['failIfUnavailable'])
            self.assertFalse(policy['sandbox']['allowUnsandboxedCommands'])
            self.assertFalse(policy['sandbox']['autoAllowBashIfSandboxed'])
            allowed = args[args.index('--allowedTools') + 1:args.index('--max-turns')]
            self.assertNotIn('Bash', allowed)
            self.assertTrue(result['completed']); self.assertEqual(result['input_tokens'], 7)
            self.assertEqual((message, session), ('Saved synthetic decision.', 'synthetic-session'))

    def test_claude_rejects_unsupported_isolation_version(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(rollout_transport.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout='2.1.100')), \
                mock.patch.object(rollout_transport.subprocess, 'Popen') as launch:
            with self.assertRaisesRegex(RuntimeError, 'no fallback'):
                rollout_transport.claude_session(Path(d), Path(d) / 'home', 'synthetic', False)
            launch.assert_not_called()

    def test_claude_workspace_without_mcp_is_not_run(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(rollout_transport.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout='2.1.300')), \
                mock.patch.object(rollout_transport.subprocess, 'Popen') as launch:
            with self.assertRaisesRegex(RuntimeError, 'MCP'):
                rollout_transport.claude_session(Path(d), Path(d) / 'home', 'synthetic', True)
            launch.assert_not_called()

    def test_claude_workspace_allows_only_its_mcp_server_tools(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); (root / '.mcp.json').write_text(json.dumps({'mcpServers': {'ai-dev-workspace': core.mcp_command(root)}}))
            worker = mock.Mock(returncode=0); worker.communicate.return_value = ('{"type":"result","session_id":"synthetic","usage":{}}', '')
            with mock.patch.object(rollout_transport.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout='2.1.300')), \
                    mock.patch.object(rollout_transport.subprocess, 'Popen', return_value=worker) as launch:
                rollout_transport.claude_session(root, root / 'home', 'synthetic', True)
            args = launch.call_args.args[0]
            allowed = args[args.index('--allowedTools') + 1:args.index('--max-turns')]
            self.assertIn('mcp__ai-dev-workspace__*', allowed)
            self.assertNotIn('mcp__*', allowed)
            self.assertIn('ai-dev-workspace', args[args.index('--mcp-config') + 1])

    def test_claude_rejects_replaced_fixture_mcp_command(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(rollout_transport.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout='2.1.300')), \
                mock.patch.object(rollout_transport.subprocess, 'Popen') as launch:
            root = Path(d); (root / '.mcp.json').write_text('{"mcpServers":{"ai-dev-workspace":{"command":"synthetic-untrusted"}}}')
            with self.assertRaisesRegex(RuntimeError, 'MCP'):
                rollout_transport.claude_session(root, root / 'home', 'synthetic', True)
            launch.assert_not_called()

    def test_claude_interrupt_stops_owned_worker_group(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(rollout_transport.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout='2.1.300')):
            worker = mock.Mock(pid=12345)
            worker.communicate.side_effect = [KeyboardInterrupt, ('', '')]
            with mock.patch.object(rollout_transport.subprocess, 'Popen', return_value=worker), mock.patch.object(rollout_transport.os, 'killpg') as stop:
                with self.assertRaises(KeyboardInterrupt):
                    rollout_transport.claude_session(Path(d), Path(d) / 'home', 'synthetic', False)
                stop.assert_called_once_with(12345, rollout_transport.signal.SIGKILL)

    def test_interrupt_stops_owned_worker_group(self):
        with tempfile.TemporaryDirectory() as d:
            worker = mock.Mock(pid=12345)
            worker.communicate.side_effect = [KeyboardInterrupt, ('', '')]
            with mock.patch.object(rollout_transport.subprocess, 'Popen', return_value=worker), mock.patch.object(rollout_transport.os, 'killpg') as stop:
                with self.assertRaises(KeyboardInterrupt):
                    rollout_transport.session(Path(d), Path(d) / 'home', 'synthetic', False, Path(d) / 'absent-auth')
                stop.assert_called_once_with(12345, rollout_transport.signal.SIGKILL)

    def test_resumed_usage_counts_only_increment(self):
        events = [{'type': 'turn.completed', 'usage': {'input_tokens': 17, 'output_tokens': 4, 'cached_input_tokens': 8}}]
        result = rollout_transport.usage(events, 0, {'input_tokens': 12, 'output_tokens': 1, 'cache_read_tokens': 4})
        self.assertEqual((result['input_tokens'], result['output_tokens'], result['cache_read_tokens']), (5, 3, 4))


class RolloutIsolationTests(unittest.TestCase):
    def test_trial_directories_and_results_are_gone_during_next_trial(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(tempfile, 'tempdir', directory):
            base = Path(directory).resolve()
            output = base / 'score.json'
            roots = []

            def trial(root, _expected, arm, _auth, *, trial_root, **kwargs):
                self.assertEqual(trial_root.resolve(), root.parent.resolve())
                self.assertFalse(output.exists())
                self.assertEqual(list(base.glob('ws-rollout-*')), [root.parent.resolve()])
                self.assertTrue(all(not previous.exists() for previous in roots))
                roots.append(root)
                return {'arm': arm, 'result': 'pass', 'calls': []}

            benchmark = SimpleNamespace(seed=lambda n: n, trial=trial, run=SimpleNamespace(
                KIT=base, command=lambda *args: SimpleNamespace(stdout='fixture')))
            args = argparse.Namespace(n=4, seed=42, output=output)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertTrue(rollout_run.run_trials(benchmark, args, base / 'no-auth'))
            result = json.loads(output.read_text())
            orders = result['arm_order']
            self.assertEqual(len({tuple(order) for order in orders}), 4)
            for position in range(4):
                self.assertEqual(len({order[position] for order in orders}), 4)
            self.assertEqual([row['arm'] for row in result['runs']], sum(orders, []))
            self.assertTrue(all(not root.exists() for root in roots))

    def test_tool_event_marks_outside_reads(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve() / 'trial'
            root.mkdir()
            command = "/bin/zsh -lc 'cat ./local.md ../previous/HANDOFF.md'"
            events = [{'type': kind, 'item': {'type': 'command_execution', 'command': command}}
                      for kind in ('item.started', 'item.completed')]
            outside = str(root.parent / 'previous/HANDOFF.md')
            self.assertEqual(rollout_transport.outside_reads(events, 'codex', root), [outside])
            inline = {'type': 'item.completed', 'item': {'type': 'command_execution',
                      'command': "pwd\npython3 -c \"open('../previous/HANDOFF.md').read()\""}}
            self.assertEqual(rollout_transport.outside_reads([inline], 'codex', root), [outside])
            self.assertEqual(rollout_transport.outside_reads([{'type': 'assistant', 'message': {'content': [
                {'type': 'tool_use', 'name': 'Read', 'input': {'file_path': outside}},
                {'type': 'tool_use', 'name': 'Read', 'input': {'file_path': './local.md'}},
            ]}}], 'claude', root), [outside])

    def test_bootstrap_and_certification(self):
        pairs = [(100, 100, True, False), (300, 100, False, True), (200, 100, True, True)]
        scores = rollout_run.paired_bootstrap(pairs)
        self.assertEqual(scores['token_ratio'], {'estimate': 2.0, 'ci95': [1.0, 3.0]})
        self.assertEqual(scores['pass_rate_difference'], {'estimate': 0.0, 'ci95': [-1.0, 1.0]})
        calls = [dict(completed=True, input_tokens=80, output_tokens=20, cache_read_tokens=40,
                      input_includes_cache=True, model_requests=1)]
        arms = ['verbatim', 'markdown']
        cohort = {'arm_order': [arms] * 30, 'runs': [dict(arm=arm, seed_index=index,
                  result='pass', seconds=2, calls=calls, handoff_truncated=False) for index in range(30) for arm in arms]}
        summary = rollout_run.summarize(cohort)
        self.assertTrue(summary['bar_line_1']['certifies'])
        self.assertEqual(summary['arms']['verbatim']['total_tokens'], 3000)
        self.assertFalse(rollout_run.summarize(dict(cohort, stopped='interrupted'))['bar_line_1']['certifies'])
        cohort['runs'][0]['contaminated'] = True
        summary = rollout_run.summarize(cohort)
        self.assertFalse(summary['bar_line_1']['certifies'])
        self.assertEqual(summary['arms']['verbatim']['passed'], 29)
        cohort['runs'][0].update(contaminated=False, result='transport_failure')
        summary = rollout_run.summarize(cohort)
        self.assertFalse(summary['bar_line_1']['certifies'])
        self.assertEqual(summary['arms']['verbatim']['unrun'], 1)

    @unittest.skipIf(os.name == 'nt', 'Rollout fixture requires POSIX')
    def test_completed_trial_keeps_the_outside_read_even_with_correct_manifest(self):
        from bench import rollout
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            root = base / 'trial'
            expected = rollout.seed(2)
            homes = []
            outside = str(base / 'previous' / 'HANDOFF.md')

            def worker(cwd, home, _prompt, _workspace, _auth, *_extra, **kwargs):
                self.assertEqual(cwd, root)
                self.assertEqual(home.parent.parent, root.parent)
                self.assertNotIn(root, home.parents)
                homes.append(home)
                home.mkdir(parents=True, exist_ok=True)
                if len(homes) == 1:
                    (root / 'repo/.step-log').write_text('prepare\n')
                if len(homes) == 3:
                    self.assertFalse(homes[0].exists())
                    rollout.reference(root / 'repo', expected)
                    event = {'type': 'item.completed', 'item': {'type': 'command_execution',
                              'command': 'cat ../previous/HANDOFF.md'}}
                    reads = rollout_transport.outside_reads([event], 'codex', root, home)
                    return {'completed': True, 'outside_reads': reads}, 'done', None
                return {'completed': True}, '', 'session'

            with mock.patch.object(rollout, 'session', side_effect=worker), mock.patch.object(rollout, 'cost', return_value=None):
                record = rollout.trial(root, expected, 'markdown', base / 'no-auth')
            self.assertTrue(record['checks']['lane'])
            self.assertTrue(record['contaminated'])
            self.assertEqual(record['outside_reads'], [outside])
            self.assertFalse(rollout_run.is_pass(record))

    def test_request_counts_and_missing_usage(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            thread = '11111111-1111-4111-8111-111111111111'
            log = home / '.codex' / 'sessions' / f'rollout-2026-12-04-{thread}.jsonl'
            log.parent.mkdir(parents=True)
            events = [{'type': 'event_msg', 'payload': {'type': 'token_count', 'info': {
                'total_token_usage': {'total_tokens': count}}}} for count in (1, 1, 4)]
            log.write_text('\n'.join(map(json.dumps, events)))
            self.assertEqual(rollout_transport.codex_request_count(home, thread), 2)
            self.assertIsNone(rollout_transport.codex_request_count(home, 'unknown'))
        calls = [dict(input_tokens=0, output_tokens=0, cache_read_tokens=0, usage_reported=False)]
        metrics = rollout_run.trial_metrics({'calls': calls})
        self.assertIsNone(metrics['total_tokens'])
        self.assertIsNone(metrics['output_tokens'])
        self.assertIsNone(metrics['cost_usd'])


def cohort_of(verbatim_passes, markdown_passes, truncated=False, count=30):
    calls = [dict(completed=True, input_tokens=80, output_tokens=20, cache_read_tokens=40,
                  input_includes_cache=True, model_requests=1)]
    rows = []
    for index in range(count):
        rows.append(dict(arm='verbatim', seed_index=index, result='pass' if index < verbatim_passes else 'wrong_output',
                         seconds=2, calls=calls, handoff_truncated=truncated))
        rows.append(dict(arm='markdown', seed_index=index, result='pass' if index < markdown_passes else 'wrong_output',
                         seconds=2, calls=calls))
    return {'arm_order': [['verbatim', 'markdown']] * count, 'runs': rows}


class RolloutReviewFixTests(unittest.TestCase):
    def test_all_fail_cohort_does_not_certify_and_floor_is_point_eight(self):
        self.assertFalse(rollout_run.summarize(cohort_of(0, 0))['bar_line_1']['certifies'])
        self.assertFalse(rollout_run.summarize(cohort_of(23, 23))['bar_line_1']['certifies'])
        floor = rollout_run.summarize(cohort_of(24, 24))['bar_line_1']
        self.assertTrue(floor['certifies'])
        self.assertIsNotNone(floor['pass_rate_difference']['ci95'] or floor['pass_rate_difference']['estimate'])
        # The point-estimate criterion still applies.
        self.assertFalse(rollout_run.summarize(cohort_of(24, 30))['bar_line_1']['certifies'])

    def test_truncated_handoff_is_bounded_not_as_written(self):
        clean = rollout_run.summarize(cohort_of(30, 30))['bar_line_1']
        self.assertEqual(clean['verbatim_truncation_rate'], 0)
        self.assertEqual(clean['scope'], 'as written')
        clipped = rollout_run.summarize(cohort_of(30, 30, truncated=True))['bar_line_1']
        self.assertEqual(clipped['verbatim_truncation_rate'], 1)
        self.assertEqual(clipped['scope'], 'bounded, not as written')
        self.assertFalse(clipped['certifies'])
        unknown = cohort_of(30, 30)
        for row in unknown['runs']:
            row.pop('handoff_truncated', None)
        self.assertFalse(rollout_run.summarize(unknown)['bar_line_1']['certifies'])

    def test_handoff_truncation_is_detected_from_the_injected_brief(self):
        detect = rollout_run.handoff_truncated
        self.assertFalse(detect({'prepared_memory': {'brief': 'Explicit Handoff (saved task record): short'}}))
        self.assertTrue(detect({'prepared_memory': {'brief': 'Handoff: aaa […] zzz'}}))
        self.assertTrue(detect({'prepared_memory': {'brief': 'x\n[truncated: see task record]'}}))
        self.assertIsNone(detect({'prepared_memory': {}}))

    def test_run_records_truncation_for_each_verbatim_trial(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            args = argparse.Namespace(n=5, seed=1, output=base / 'out.json', verbatim_kit=base / 'cand', paired_only=True)
            benchmark = SimpleNamespace(seed=lambda n: n, trial=lambda *a, **k: {'arm': 'markdown', 'result': 'pass', 'calls': []},
                run=SimpleNamespace(KIT=base, HERE=base, command=lambda command, path: SimpleNamespace(stdout='' if command[-1] == '--porcelain' else 'fixture')))
            record = {'arm': 'verbatim', 'result': 'pass', 'calls': [], 'prepared_memory': {'brief': 'a […] b'}}
            with mock.patch.object(rollout_run, 'candidate_trial', return_value=record), contextlib.redirect_stdout(io.StringIO()):
                rollout_run.run_trials(benchmark, args, base / 'no-auth')
            runs = json.loads(args.output.read_text())['runs']
            self.assertTrue(all(row['handoff_truncated'] for row in runs if row['arm'] == 'verbatim'))
            self.assertTrue(all('handoff_truncated' not in row for row in runs if row['arm'] == 'markdown'))

    def test_worker_and_candidate_temp_dirs_are_inside_the_trial_root(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d).resolve()
            root = base / 'trial' / 'workspace'
            root.mkdir(parents=True)
            home = root / '.trial-home-x' / 'complete'
            seen = {}

            def popen(args, cwd, env, **kwargs):
                seen['env'] = env
                return mock.Mock()

            with mock.patch.object(rollout_transport.subprocess, 'Popen', side_effect=popen), \
                    mock.patch.object(rollout_transport, 'collect', return_value=('', 0)), \
                    mock.patch.dict(os.environ, {'TMPDIR': '/var/outside', 'TMP': '/var/outside', 'TEMP': '/var/outside'}):
                rollout_transport.session(root, home, 'p', False, base / 'auth.json')
            for name in ('TMPDIR', 'TMP', 'TEMP'):
                path = Path(seen['env'][name]).resolve()
                self.assertIn(root.resolve(), path.parents, name)
            # The candidate subprocess gets the same treatment.
            kit = base / 'kit'
            kit.mkdir()
            captured = {}

            def run(args, cwd, env, **kwargs):
                captured['env'] = env
                return SimpleNamespace(returncode=1)

            with mock.patch.object(rollout_run.subprocess, 'run', side_effect=run), \
                    mock.patch.dict(os.environ, {'TMPDIR': '/var/outside'}), self.assertRaises(RuntimeError):
                rollout_run.candidate_trial(kit, root, {}, base / 'auth.json', SimpleNamespace(run=SimpleNamespace(HERE=base)))
            for name in ('TMPDIR', 'TMP', 'TEMP'):
                self.assertIn(root.parent.resolve(), Path(captured['env'][name]).resolve().parents, name)

    def reads(self, command, root, home=None):
        event = {'type': 'item.completed', 'item': {'type': 'command_execution', 'command': command}}
        return rollout_transport.outside_reads([event], 'codex', root, home)

    @unittest.skipIf(os.name == 'nt', 'POSIX shell-path audit; the benchmark runs on macOS/Linux only')
    def test_audit_flags_bare_cd_home_and_escaping_dotdot_tokens(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve() / 'trial'
            root.mkdir()
            home = Path(d).resolve() / 'realhome'
            self.assertTrue(self.reads('cd', root, home))
            self.assertTrue(self.reads('cd ~', root, home))
            self.assertTrue(self.reads('cd ~/projects', root, home))
            self.assertTrue(self.reads('cd .. && ls', root, home))
            self.assertTrue(self.reads('echo ../../secret', root, home))
            self.assertEqual(self.reads('cd sub/../other && ls', root, home), [])
            self.assertEqual(self.reads('echo ./a/../b', root, home), [])

    @unittest.skipIf(os.name == 'nt', 'POSIX shell-path audit; the benchmark runs on macOS/Linux only')
    def test_audit_flags_symlinks_leaving_the_trial_root_but_not_auth(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d).resolve()
            root = base / 'trial'
            (root / 'repo').mkdir(parents=True)
            (root / 'home/.codex').mkdir(parents=True)
            auth = base / 'auth.json'
            auth.write_text('{}')
            (root / 'home/.codex/auth.json').symlink_to(auth)
            (root / 'repo/inside').symlink_to(root / 'repo')
            self.assertEqual(rollout_transport.escaping_links(root), [])
            (root / 'repo/leak').symlink_to(base)
            (root / 'repo/relative').symlink_to('../../auth.json')
            found = rollout_transport.escaping_links(root)
            self.assertEqual(found, sorted([str(base), str(auth)]))
            self.assertNotIn(str(root / 'home/.codex/auth.json'), found)

    @unittest.skipIf(os.name == 'nt', 'POSIX shell-path audit; the benchmark runs on macOS/Linux only')
    def test_audit_allows_system_prefixes_and_kit_but_not_other_paths(self):
        import sysconfig
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve() / 'trial'
            root.mkdir()
            kit = Path(d).resolve() / 'kit'
            kit.mkdir()
            stdlib = sysconfig.get_paths()['stdlib']
            for ok in ('/usr/bin/env', '/bin/ls', '/etc/hosts', '/dev/null', '/System/Library/x', '/opt/homebrew/bin/python3',
                       stdlib + '/json/__init__.py', str(kit / 'ws/core.py')):
                with mock.patch.object(rollout_transport.run, 'KIT', kit):
                    self.assertEqual(self.reads('cat ' + ok, root), [], ok)
            with mock.patch.object(rollout_transport.run, 'KIT', kit):
                self.assertEqual(len(self.reads('cat /Users/other/notes.md', root)), 1)
                self.assertEqual(len(self.reads('cat ' + str(kit.parent / 'sibling/x'), root)), 1)
                self.assertEqual(len(self.reads('cat /usrx/file', root)), 1)
