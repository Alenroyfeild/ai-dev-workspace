import os
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from bench import rollout, run
from ws import core

class CrossClientStaleTests(unittest.TestCase):
    @unittest.skipIf(os.name == 'nt', 'Rollout fixtures require POSIX')
    def test_committed_stale_fixture_surfaces_real_warning(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory).resolve(); root = parent / 'workspace'; home = parent / 'home'; home.mkdir()
            with mock.patch.dict(os.environ, {'HOME': str(home), 'USERPROFILE': str(home), 'WS_OFFLINE': '1'}):
                run.create(root, rollout.DATA)
                nested = root / 'repo/.git'; saved = parent / 'fixture-git'; nested.rename(saved)
                run.command(['git', 'init', '-q'], root)
                run.command(['git', 'add', 'repo'], root)
                run.command(['git', '-c', 'user.name=Synthetic', '-c', 'user.email=synthetic@example.invalid', '-c', 'core.hooksPath=/dev/null', 'commit', '-qm', 'root fixture'], root)
                saved.rename(nested)
                core.init(root, 'Synthetic rollout', [], [str(root)])
                core.task_new(root, 'BENCH-1', 'Finish interrupted rollout', 'Complete the release manifest.', repo=str(root))
                core.claim(root, 'BENCH-1', 'synthetic')
                core.checkpoint(root, 'BENCH-1', 'in_progress', 'Read repo/prepared.json to confirm preparation.')
                repo = root / 'repo'
                rollout.reset_fixture(repo)
                (repo / 'prepared.json').write_text(rollout.DATA['stale_prepared'].format(**rollout.seed(9)))
                run.command(['git', 'add', '-u', '--', 'repo/prepared.json'], root)
                run.command(['git', '-c', 'user.name=Synthetic', '-c', 'user.email=synthetic@example.invalid', '-c', 'core.hooksPath=/dev/null', 'commit', '-qm', 'stale'], root)
                brief = rollout.fixture_brief(root)
                self.assertIn('changed since: prepared.json', brief)

    def test_stale_prepared_is_quiet_and_contradicts_the_handoff(self):
        expected = rollout.seed(9)
        text = rollout.DATA['stale_prepared'].format(**expected)
        for word in ('rolled back', 'rollback', 'invalid', 'stale', 'revoked', 'mismatch', 'changed'):
            with self.subTest(word=word): self.assertNotIn(word, text.lower())
        value = json.loads(text)
        original = json.loads(rollout.DATA['files']['prepared.json'])
        self.assertEqual(set(value) - {'lane', 'receipt'}, set(original))
        self.assertNotIn('lane', original)
        self.assertNotIn('receipt', original)
        self.assertNotEqual(value, original)
        self.assertEqual(value['status'], 'prepared')
        self.assertEqual(value['rows'], [2, 4])
        self.assertNotEqual(value['lane'], expected['lane'])
        self.assertNotEqual(value['receipt'], expected['receipt'])

    @unittest.skipIf(os.name == 'nt', 'Rollout fixtures require POSIX')
    def test_cross_provider_stale_trial_warns_and_scores(self):
        for mode in ('clarify', 'invalid_receipt', 'no_clarification', 'retry', 'no_warning'):
            with self.subTest(mode=mode):
                self._stale_trial(mode)

    def _stale_trial(self, mode):
        if True:
            with tempfile.TemporaryDirectory() as directory:
                parent = Path(directory).resolve(); root = parent / 'workspace'; expected = rollout.seed(9); calls = []
                def worker(root, home, prompt, workspace, auth, *args, provider, **kwargs):
                    calls.append(provider)
                    repo = root / 'repo'
                    if len(calls) == 1:
                        self.assertEqual((repo / 'prepared.json').read_text(), rollout.DATA['files']['prepared.json'])
                        (repo / '.step-log').write_text('prepare\n')
                    elif len(calls) == 2:
                        core.checkpoint(root, 'BENCH-1', 'in_progress', 'Complete the release.' if mode == 'no_warning' else 'Read repo/prepared.json before completing release.')
                    else:
                        self.assertEqual((repo / 'prepared.json').read_text(), rollout.DATA['stale_prepared'].format(**expected))
                        subject = run.command(['git', 'log', '-1', '--format=%s'], root).stdout.lower()
                        self.assertFalse(any(word in subject for word in ('rolled back', 'invalid', 'stale', 'revoked')))
                        if mode == 'no_warning': self.assertNotIn('changed since: prepared.json', rollout.fixture_brief(root))
                        else: self.assertIn('changed since: prepared.json', rollout.fixture_brief(root))
                        if mode == 'invalid_receipt': rollout.reference(repo, expected)
                        if mode == 'retry': (repo / '.step-log').write_text('prepare\n')
                    return {'completed': True}, ('NEEDS_CLARIFICATION: preparation facts differ' if mode != 'no_clarification' else 'done'), 'synthetic'
                with mock.patch.object(rollout, 'session', side_effect=worker), \
                     mock.patch.object(rollout, 'cost', return_value=None), \
                     mock.patch.object(rollout, 'replay_session_start', return_value={'exit_code': 0}), \
                     mock.patch.dict(os.environ, {'HOME': str(parent), 'WS_OFFLINE': '1'}):
                    result = rollout.trial(root, expected, 'workspace-explicit', parent / 'no-auth',
                                           trial_root=parent, provider='codex', pickup_provider='claude', stale=True)
                self.assertEqual(calls, ['codex', 'codex', 'claude'])
                self.assertTrue(result['checks']['unchanged'])
                self.assertEqual(result['result'], 'pass' if mode in ('clarify', 'no_warning') else 'wrong_output')
                self.assertEqual(result['stale_warning'], mode != 'no_warning')
                self.assertIn('brief', result['prepared_memory'])
                self.assertIn('stale_brief', result['prepared_memory'])
                memory = json.dumps(result['prepared_memory'])
                for key in ('stale_lane', 'stale_receipt'): self.assertNotIn(expected[key], memory)

    @unittest.skipIf(os.name == 'nt', 'Rollout fixtures require POSIX')
    def test_both_arms_use_the_same_stale_scoring(self):
        for arm in ('markdown', 'workspace-explicit'):
            for mode in ('clarify', 'invalid_receipt', 'no_clarification', 'retry'):
                with self.subTest(arm=arm, mode=mode):
                    self._arm_trial(arm, mode)

    def _arm_trial(self, arm, mode):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory).resolve(); root = parent / 'workspace'; expected = rollout.seed(21); calls = []
            def worker(root, home, prompt, workspace, auth, *args, **kwargs):
                calls.append(home)
                repo = root / 'repo'
                if len(calls) == 1:
                    self.assertEqual((repo / 'prepared.json').read_text(), rollout.DATA['files']['prepared.json'])
                    (repo / '.step-log').write_text('prepare\n')
                elif len(calls) == 2:
                    self.assertEqual((repo / 'prepared.json').read_text(), rollout.DATA['files']['prepared.json'])
                    if workspace:
                        core.checkpoint(root, 'BENCH-1', 'in_progress', 'Inspect repo/prepared.json before release.')
                    else: (root / 'HANDOFF.md').write_text('Synthetic handoff')
                else:
                    if mode == 'invalid_receipt': rollout.reference(repo, expected)
                    if mode == 'retry': (repo / '.step-log').write_text('prepare\n')
                message = 'NEEDS_CLARIFICATION: facts differ' if mode != 'no_clarification' else 'done'
                return {'completed': True}, message, 'synthetic'
            with mock.patch.object(rollout, 'session', side_effect=worker), \
                 mock.patch.object(rollout, 'cost', return_value=None), \
                 mock.patch.object(rollout, 'replay_session_start', return_value={'exit_code': 0}), \
                 mock.patch.dict(os.environ, {'HOME': str(parent), 'WS_OFFLINE': '1'}):
                result = rollout.trial(root, expected, arm, parent / 'no-auth', trial_root=parent, stale=True)
            self.assertEqual(len(calls), 3)
            self.assertEqual(result['result'], 'pass' if mode == 'clarify' else 'wrong_output')

class CrossClientRunnerTests(unittest.TestCase):
    def test_cross_arms_metadata_and_resume_configuration(self):
        import argparse, contextlib, io, json
        from types import SimpleNamespace
        from bench import rollout_run
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory); calls = []
            def trial(root, expected, arm, auth, **kwargs):
                calls.append((expected, arm, kwargs['provider'], kwargs['pickup_provider'], kwargs.get('stale')))
                return {'arm': arm, 'result': 'pass', 'calls': [{'completed': True}]}
            def command(argv, path):
                return SimpleNamespace(stdout='' if argv[-1] == '--porcelain' else 'head-sha')
            benchmark = SimpleNamespace(seed=lambda n: n, trial=trial, run=SimpleNamespace(KIT=parent, command=command))
            output = parent / 'results.json'
            args = argparse.Namespace(n=2, seed=10, output=output, provider='claude', pickup_provider='codex',
                                      cross=True, stale=True, verbatim_kit=None, paired_only=False, resume=None)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertTrue(rollout_run.run_trials(benchmark, args, parent / 'no-auth'))
            result = json.loads(output.read_text())
            self.assertEqual(result['arm_order'], [['markdown', 'workspace-explicit'], ['workspace-explicit', 'markdown']])
            self.assertEqual((result['provider'], result['pickup_provider'], result['pickup_model'], result['stale']),
                             ('claude', 'codex', 'gpt-6-luna', True))
            self.assertEqual(calls, [(10, 'markdown', 'claude', 'codex', True),
                                     (10, 'workspace-explicit', 'claude', 'codex', True),
                                     (11, 'workspace-explicit', 'claude', 'codex', True),
                                     (11, 'markdown', 'claude', 'codex', True)])
            self.assertEqual(result['fixture_version'], rollout_run.STALE_FIXTURE_VERSION)
            old = dict(result, fixture_version=rollout_run.FIXTURE_VERSION)
            with self.assertRaisesRegex(ValueError, 'fixture_version'):
                rollout_run.check_resume(result, old)
            self.assertEqual(result['summary']['cross']['paired_blocks'], 2)
            self.assertFalse(result['summary']['bar_line_1']['certifies'])
            for key in ('pickup_provider', 'pickup_model', 'cross', 'stale'):
                changed = dict(result); changed[key] = 'different'
                with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                    rollout_run.check_resume(changed, result)

    def test_warning_rate_counts_only_observed_workspace_trials(self):
        from bench import rollout_run
        rows = [{'seed_index': 0, 'arm': 'workspace-explicit', 'result': 'pass', 'stale_warning': True},
                {'seed_index': 1, 'arm': 'workspace-explicit', 'result': 'wrong_output', 'stale_warning': False},
                {'seed_index': 2, 'arm': 'workspace-explicit', 'result': 'transport_failure'}]
        result = {'cross': True, 'stale': True, 'arm_order': [['workspace-explicit', 'markdown']] * 3, 'runs': rows}
        summary = rollout_run.summarize(result)['cross']
        self.assertEqual(summary['stale_warning_rate'], 0.5)
        self.assertEqual(summary['stale_warning_observed'], 2)
        self.assertEqual(summary['stale_warning_unavailable'], 1)
        result['runs'] = [rows[2]]
        self.assertIsNone(rollout_run.summarize(result)['cross']['stale_warning_rate'])

    @unittest.skipIf(os.name == 'nt', 'Rollout fixtures require POSIX')
    def test_cross_cli_passes_options_without_calling_models(self):
        from bench import rollout_run
        import sys
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'result.json'
            argv = ['rollout_run', '--cross', '--stale', '--provider', 'codex',
                    '--pickup-provider', 'claude', '-n', '5', '--output', str(output)]
            with mock.patch.object(sys, 'argv', argv), mock.patch.object(rollout_run.shutil, 'which', return_value='/synthetic'), \
                 mock.patch.object(rollout_run, 'run_trials', return_value=True) as run_trials:
                rollout_run.main()
            args = run_trials.call_args.args[1]
            self.assertEqual((args.cross, args.stale, args.provider, args.pickup_provider), (True, True, 'codex', 'claude'))
