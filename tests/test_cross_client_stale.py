import os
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
                (repo / 'prepared.json').write_text('{"status":"rolled back","receipt":"invalid"}\n')
                run.command(['git', 'add', '-u', '--', 'repo/prepared.json'], root)
                run.command(['git', '-c', 'user.name=Synthetic', '-c', 'user.email=synthetic@example.invalid', '-c', 'core.hooksPath=/dev/null', 'commit', '-qm', 'stale'], root)
                brief = core.brief(root)
                self.assertIn('changed since: prepared.json', brief)

    @unittest.skipIf(os.name == 'nt', 'Rollout fixtures require POSIX')
    def test_cross_provider_stale_trial_warns_and_scores(self):
        for mode in ('clarify', 'invalid_receipt', 'no_clarification', 'retry'):
            with self.subTest(mode=mode):
                self._stale_trial(mode)

    def _stale_trial(self, mode):
        if True:
            with tempfile.TemporaryDirectory() as directory:
                parent = Path(directory).resolve(); root = parent / 'workspace'; expected = rollout.seed(9); calls = []
                def worker(root, home, prompt, workspace, auth, *args, provider, **kwargs):
                    calls.append(provider)
                    repo = root / 'repo'
                    if len(calls) == 1: (repo / '.step-log').write_text('prepare\n')
                    elif len(calls) == 2:
                        core.checkpoint(root, 'BENCH-1', 'in_progress', 'Read repo/prepared.json before completing release.')
                    else:
                        self.assertEqual((repo / 'prepared.json').read_text(), rollout.DATA['stale_prepared'].format(**expected))
                        self.assertIn('changed since: prepared.json', core.brief(root))
                        if mode == 'invalid_receipt': rollout.reference(repo, expected)
                        if mode == 'retry': (repo / '.step-log').write_text('prepare\n')
                    return {'completed': True}, ('NEEDS_CLARIFICATION: preparation rolled back' if mode != 'no_clarification' else 'done'), 'synthetic'
                with mock.patch.object(rollout, 'session', side_effect=worker), \
                     mock.patch.object(rollout, 'cost', return_value=None), \
                     mock.patch.object(rollout, 'replay_session_start', return_value={'exit_code': 0}), \
                     mock.patch.dict(os.environ, {'HOME': str(parent), 'WS_OFFLINE': '1'}):
                    result = rollout.trial(root, expected, 'workspace-explicit', parent / 'no-auth',
                                           trial_root=parent, provider='codex', pickup_provider='claude', stale=True)
                self.assertEqual(calls, ['codex', 'codex', 'claude'])
                self.assertTrue(result['checks']['unchanged'])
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
            self.assertEqual(result['summary']['cross']['paired_blocks'], 2)
            self.assertFalse(result['summary']['bar_line_1']['certifies'])
            for key in ('pickup_provider', 'pickup_model', 'cross', 'stale'):
                changed = dict(result); changed[key] = 'different'
                with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                    rollout_run.check_resume(changed, result)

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
