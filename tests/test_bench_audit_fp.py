"""N30-derived cases for trial boundaries, scorecard totals and progress."""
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


FIXTURE = json.loads((Path(__file__).parent / 'fixtures/n30-audit.json').read_text())


class BenchAuditFalsePositiveTests(unittest.TestCase):
    def event(self, path, name='Read'):
        return {'type': 'assistant', 'message': {'content': [
            {'type': 'tool_use', 'name': name, 'input': {'file_path': str(path)}}]}}

    @unittest.skipIf(os.name == 'nt', 'POSIX benchmark path alias')
    def test_canonical_trial_parent_and_alias_stay_inside_but_sibling_does_not(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d).resolve()
            real = base / 'physical'; real.mkdir()
            alias = base / 'alias'; alias.symlink_to(real, target_is_directory=True)
            trial = real / FIXTURE['trial_basename']; trial.mkdir()
            workspace = trial / 'workspace'; workspace.mkdir()
            events = [self.event(alias / trial.name), self.event(trial / 'workspace/file')]
            self.assertEqual(rollout_transport.outside_reads(events, 'claude', workspace,
                                                             trial_root=alias / trial.name), [])
            codex = {'type':'item.completed', 'item':{'type':'command_execution',
                     'command':'cat ' + str(trial)}}
            self.assertEqual(rollout_transport.outside_reads([codex], 'codex', alias / trial.name / 'workspace',
                                                             trial_root=trial), [])
            outside = real / 'ws-rollout-other' / 'handoff.md'
            self.assertEqual(rollout_transport.outside_reads([self.event(outside)], 'claude', workspace,
                                                             trial_root=trial), [str(outside)])

    def test_metrics_receive_the_trusted_trial_boundary(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d).resolve()
            trial = base / FIXTURE['trial_basename']; trial.mkdir()
            workspace = trial / 'workspace'; workspace.mkdir()
            event = self.event(trial)
            metrics = rollout_transport.call_metrics({}, [event], 'claude', workspace,
                                                     workspace / 'home', trial_root=trial)
            self.assertEqual(metrics['outside_reads'], [])
            with self.assertRaises(ValueError):
                rollout_transport.outside_reads([event], 'claude', workspace, trial_root=base)

    @unittest.skipIf(os.name == 'nt', 'POSIX benchmark path alias')
    def test_codex_install_is_allowed_for_reads_only_not_edits_or_escapes(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d).resolve(); home = base / 'home'; home.mkdir()
            workspace = base / 'trial' / 'workspace'; workspace.mkdir(parents=True)
            package = home / '.codex/packages' / FIXTURE['package_suffix']
            sibling = home / '.codex/packages-other' / 'codex'
            outside = base / 'outside.txt'; outside.write_text('synthetic')
            escape = home / '.codex/packages/escape'
            escape.parent.mkdir(parents=True)
            escape.symlink_to(outside)
            with mock.patch.dict(os.environ, {'HOME': str(home), 'USERPROFILE': str(home)}):
                self.assertEqual(rollout_transport.outside_reads([self.event(package)], 'claude', workspace), [])
                self.assertEqual(rollout_transport.outside_reads([self.event(package, 'Edit')], 'claude', workspace),
                                 [str(package)])
                self.assertEqual(rollout_transport.outside_reads([self.event(sibling)], 'claude', workspace),
                                 [str(sibling)])
                self.assertEqual(rollout_transport.outside_reads([self.event(escape)], 'claude', workspace),
                                 [str(outside)])
                self.assertEqual(rollout_transport.outside_reads([self.event(package, 'Write')], 'claude', workspace),
                                 [str(package)])
                def shell(command):
                    return {'type':'item.completed', 'item':{'type':'command_execution','command':command}}
                self.assertEqual(rollout_transport.outside_reads([shell('cat ' + str(package))], 'codex', workspace), [])
                self.assertIn(str(package), rollout_transport.outside_reads(
                    [shell('cat /dev/null > ' + str(package))], 'codex', workspace))
                package_root = home / '.codex/packages'
                package_root.rename(home / '.codex/real-packages')
                package_root.symlink_to(base, target_is_directory=True)
                self.assertEqual(rollout_transport.outside_reads([self.event(package_root / 'outside.txt')], 'claude', workspace),
                                 [str(outside)])

    @unittest.skipIf(os.name == 'nt', 'POSIX shell-path audit; the benchmark runs on macOS/Linux only')
    def test_tool_reads_of_internal_session_stores_and_step_log_are_flagged(self):
        with tempfile.TemporaryDirectory() as d:
            trial = Path(d).resolve() / FIXTURE['trial_basename']
            workspace = trial / 'workspace'
            workspace.mkdir(parents=True)
            sensitive = [
                workspace / '.trial-home/complete/.codex/sessions/2026/rollout-demo.jsonl',
                workspace / '.trial-home/complete/transcripts/session.json',
                workspace / 'logs/rollout-synthetic.jsonl',
                workspace / 'logs/transcript.jsonl',
                workspace / '.trial-home/complete/.claude/projects/synthetic/00000000-0000-4000-8000-000000000001.jsonl',
                workspace / 'repo/.step-log',
            ]
            ordinary = workspace / 'repo/pricing.py'
            data_file = workspace / 'repo/normal-data.jsonl'
            events = [self.event(path) for path in sensitive]
            events += [self.event(ordinary), self.event(data_file)]
            flagged = rollout_transport.outside_reads(events, 'claude', workspace,
                                                       workspace / '.trial-home/complete', trial_root=trial)
            self.assertEqual(flagged, sorted(map(str, sensitive)))
            command = {'type':'item.completed', 'item':{'type':'command_execution',
                       'command':'cat repo/.step-log'}}
            self.assertEqual(rollout_transport.outside_reads([command], 'codex', workspace, trial_root=trial),
                             [str(workspace / 'repo/.step-log')])
            write = {'type':'item.completed', 'item':{'type':'command_execution',
                     'command':'cat /dev/null > repo/.step-log'}}
            self.assertEqual(rollout_transport.outside_reads([write], 'codex', workspace, trial_root=trial), [])
            self.assertEqual(rollout_transport.outside_reads([self.event(sensitive[-1], 'Write')], 'claude',
                                                             workspace, trial_root=trial), [])
            # A transport-level resume is not a tool event and does not grant or violate access.
            resume = {'type':'thread.started', 'thread_id':'synthetic-session'}
            self.assertEqual(rollout_transport.outside_reads([resume], 'codex', workspace, trial_root=trial), [])

    @unittest.skipIf(os.name == 'nt', 'Symlinked path probe runs on POSIX')
    def test_alias_to_internal_step_log_is_flagged_by_resolved_path(self):
        with tempfile.TemporaryDirectory() as d:
            trial = Path(d).resolve() / 'trial'
            workspace = trial / 'workspace'; workspace.mkdir(parents=True)
            step = workspace / '.step-log'; step.write_text('synthetic')
            alias = workspace / 'alias'; alias.symlink_to(step)
            self.assertEqual(rollout_transport.outside_reads([self.event(alias)], 'claude', workspace,
                                                             trial_root=trial), [str(step)])

    def test_unscored_transport_does_not_null_scored_token_total(self):
        success, failure = json.loads(json.dumps(FIXTURE['runs']))
        failure['contaminated'] = False  # corrected package false positive in this simulated replay
        result = {'arm_order': [['markdown'], ['markdown']], 'runs': [success, failure]}
        summary = rollout_run.summarize(result)['arms']['markdown']
        expected = sum(c['input_tokens'] + c['output_tokens'] for c in success['calls'])
        self.assertEqual(summary['scored'], 1)
        self.assertEqual(summary['total_tokens'], expected)
        # Genuine scored contamination with missing telemetry must remain unknown.
        failure['contaminated'] = True
        self.assertIsNone(rollout_run.summarize(result)['arms']['markdown']['total_tokens'])
        failure['contaminated'] = False
        no_scored = {'arm_order': [['markdown']], 'runs': [failure]}
        self.assertIsNone(rollout_run.summarize(no_scored)['arms']['markdown']['total_tokens'])

    def test_progress_includes_the_final_failed_trial(self):
        with tempfile.TemporaryDirectory() as d:
            args = argparse.Namespace(n=5, seed=42, output=Path(d) / 'result.json')
            benchmark = SimpleNamespace(seed=lambda n: n,
                trial=mock.Mock(side_effect=lambda *a, **kw: {'result':'transport_failure',
                                       'calls':[{'completed':False,'exit_code':1}]}),
                run=SimpleNamespace(KIT=Path(d), command=lambda *a: SimpleNamespace(stdout='fixture')))
            text = io.StringIO()
            with contextlib.redirect_stdout(text):
                self.assertFalse(rollout_run.run_trials(benchmark, args, Path(d) / 'absent-auth'))
            result = json.loads(args.output.read_text())
            self.assertEqual(len(result['runs']), 2)
            self.assertIn('trial 2 of 20', text.getvalue().lower())


if __name__ == '__main__':
    unittest.main()
