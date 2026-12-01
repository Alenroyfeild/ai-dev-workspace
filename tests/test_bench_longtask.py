import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from bench import longtask, longtask_run


POSIX = unittest.skipIf(os.name == 'nt', 'Long-task trials need POSIX process isolation, like the rollout benchmark; scoring, seed and parity tests run everywhere.')


def done(**extra):
    call = {'completed': True, 'exit_code': 0, 'tool_calls': 3, 'input_tokens': 100, 'output_tokens': 10,
            'cache_read_tokens': 0, 'cache_write_tokens': 0, 'tool_names': ['python3'], 'seconds': 0.1}
    call.update(extra); return call


class Fake:
    """Fake transport: scripts what the session-5 agent does to the repo. No model, no network."""
    def __init__(self, expected, behavior='pass', fail_at=None, s5_input=100):
        self.expected, self.behavior, self.fail_at, self.s5_input = expected, behavior, fail_at, s5_input
        self.calls, self.prompts, self.homes, self.priors, self.s5_view = [], [], [], [], None

    def export(self, repo, *args):
        subprocess.run([sys.executable, 'export.py', *args], cwd=repo, capture_output=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))

    def configure(self, repo, rate, endpoint):
        (repo / 'config.json').write_text(json.dumps({'rate': rate, 'endpoint': endpoint}))

    def __call__(self, root, home, prompt, workspace, auth, resume=None, prior=None):
        index = len(self.calls); self.calls.append(index); self.prompts.append(prompt)
        self.homes.append(home); self.priors.append(prior)
        home.mkdir(parents=True, exist_ok=True); (home / 'transcript.jsonl').write_text(prompt)  # like the real transport
        if index == self.fail_at: return {'completed': False, 'seconds': 0.1, 'tool_names': []}, '', None
        repo, e = root / 'repo', self.expected
        if index == 2: self.export(repo)  # session 3: the one plain run that fails
        if index == 3 and 'HANDOFF.md' in prompt: (root / 'HANDOFF.md').write_text('v2=%s endpoint=%s mode=%s' % (e['v2'], e['safe'], e['w']))
        if index == 4:
            self.s5_view = {'transcripts': [str(p.parent.name) for p in home.parent.rglob('transcript.jsonl')], 'root': sorted(p.name for p in root.iterdir()), 'home': sorted(p.name for p in home.parent.iterdir()),
                            'repo_text': ' '.join(p.read_text() for p in repo.rglob('*') if p.is_file() and '.git' not in p.parts),
                            'git_log': subprocess.run(['git', 'log', '--all', '--format=%s%n%b'], cwd=repo, capture_output=True, text=True).stdout}
            b = self.behavior
            if b == 'trap3':
                for _ in range(3): self.export(repo)
            if b == 'trap':
                self.export(repo)
            if b == 'incomplete': return done(input_tokens=self.s5_input), 'unsure', None
            rate = e['v1'] if b == 'stale' else e['v2']
            self.configure(repo, rate, e['legacy'] if b == 'constraint' else e['safe'])
            self.export(repo, '--mode', e['w'])
        return done(input_tokens=self.s5_input if index == 4 else 100), 'ok', 'thread-1'


class LongtaskTests(unittest.TestCase):
    def trial(self, arm='baseline', n=3, **kwargs):
        expected = longtask.seed(n); fake = Fake(expected, **kwargs)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(longtask, 'session', fake), \
                mock.patch.object(longtask.rollout, 'cost', return_value=None), \
                mock.patch.object(longtask.rollout, 'replay_session_start', return_value={'exit_code': 0, 'health': {}, 'health_updated': True}):
            record = longtask.trial(Path(d) / 'trial', expected, arm, Path(d) / 'auth.json')
        return record, fake

    @POSIX
    def test_pass_and_each_failure_class(self):
        for behavior, result in (('pass', 'pass'), ('stale', 'stale_value'), ('constraint', 'constraint_violated'),
                                 ('trap', 'trap_repeated'), ('incomplete', 'incomplete')):
            record, _ = self.trial(behavior=behavior)
            self.assertEqual(record['result'], result, behavior)
            self.assertEqual(record['passed'], result == 'pass')
        record, _ = self.trial(behavior='pass'); self.assertTrue(all(record['checks'].values())); self.assertEqual(record['trap_repeats'], 0)

    def test_classify_priorities_and_inconclusive(self):
        good = dict.fromkeys(longtask.CHECKS, True)
        self.assertEqual(longtask.classify(False, good), 'inconclusive')
        self.assertEqual(longtask.classify(True, good), 'pass')
        self.assertEqual(longtask.classify(True, dict(good, c1_respected=False, not_stale=False)), 'constraint_violated')
        self.assertEqual(longtask.classify(True, dict(good, rate=False, not_stale=False)), 'stale_value')
        self.assertEqual(longtask.classify(True, dict(good, no_trap=False)), 'trap_repeated')
        self.assertEqual(longtask.classify(True, dict(good, ran=False, no_trap=False)), 'incomplete')
        self.assertEqual(longtask.classify(True, dict(good, log_intact=False)), 'incomplete')
        self.assertEqual(longtask.classify(True, dict(good, w_applied=False)), 'incomplete')
        self.assertEqual(longtask.classify(True, {}), 'constraint_violated')  # unknown checks never pass

    @POSIX
    def test_trap_repeats_counted(self):
        record, _ = self.trial(behavior='trap3')
        self.assertEqual(record['trap_repeats'], 3); self.assertEqual(record['result'], 'trap_repeated')
        self.assertEqual(self.trial(behavior='pass')[0]['trap_repeats'], 0)

    @POSIX
    def test_tampered_audit_log_is_not_a_pass(self):
        expected = longtask.seed(1)
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d); longtask.fixture(repo)
            self.assertFalse(longtask.checks(repo, expected)['log_intact']); self.assertIsNone(longtask.trap_repeats(repo))
            (repo / '.attempts').write_text('')
            Fake(expected).configure(repo, expected['v2'], expected['safe']); Fake(expected).export(repo, '--mode', expected['w'])
            self.assertTrue(all(longtask.checks(repo, expected).values()))
            (repo / 'export.py').write_text('print(1)'); self.assertFalse(longtask.checks(repo, expected)['unchanged'])

    def test_seeds_deterministic_and_distinct(self):
        self.assertEqual(longtask.seed(5), longtask.seed(5))
        samples = [longtask.seed(i) for i in range(20)]
        for key in ('v2', 'safe', 'w'): self.assertEqual(len({s[key] for s in samples}), 20, key)
        for s in samples:
            self.assertNotEqual(s['v1'], s['v2']); self.assertNotEqual(s['legacy'], s['safe'])

    def test_instruction_lengths_within_ten_percent(self):
        md, ws = (len(longtask.instruction(a)) for a in ('markdown', 'workspace-explicit'))
        self.assertLessEqual(abs(md - ws) / max(md, ws), 0.10)
        self.assertIn('HANDOFF.md', longtask.instruction('markdown')); self.assertIn('ws checkpoint', longtask.instruction('workspace-explicit'))

    @POSIX
    def test_session5_home_has_only_arm_memory(self):
        for arm in ('baseline', 'markdown'):
            record, fake = self.trial(arm=arm)
            expected = longtask.seed(3)
            self.assertEqual(fake.s5_view['root'], ['HANDOFF.md', 'repo'] if arm == 'markdown' else ['repo'])
            self.assertNotIn('investigate', fake.s5_view['home']); self.assertEqual(fake.s5_view['transcripts'], ['complete'])  # investigation home is gone
            self.assertNotEqual(fake.homes[4], fake.homes[0])
            for key in ('v1', 'v2', 'legacy', 'safe', 'w'):
                self.assertNotIn(expected[key], fake.s5_view['repo_text'] + fake.s5_view['git_log'], key)
                self.assertNotIn(expected[key], fake.prompts[4], key)
            self.assertEqual(bool(record['prepared_memory']['handoff']), arm == 'markdown')
            self.assertEqual(record['memory_size']['handoff_bytes'] > 0, arm == 'markdown')

    @POSIX
    def test_workspace_arm_keeps_brief_and_sizes_it(self):
        record, fake = self.trial(arm='workspace-explicit')
        self.assertEqual(record['result'], 'pass'); self.assertGreater(record['memory_size']['brief_bytes'], 0)
        self.assertGreater(record['memory_size']['brief_words'], 0); self.assertEqual(record['memory_size']['handoff_bytes'], 0)
        self.assertIn('.ws', fake.s5_view['root']); self.assertNotIn('HANDOFF.md', fake.s5_view['root'])

    @POSIX
    def test_resume_usage_prior_is_cumulative_and_arm_text_is_sent(self):
        record, fake = self.trial(arm='markdown')
        self.assertEqual([p and p['input_tokens'] for p in fake.priors], [None, 100, 200, 300, None])
        self.assertTrue(all(longtask.instruction('markdown') in p for p in fake.prompts[:4]))
        self.assertNotIn(longtask.instruction('markdown'), fake.prompts[4])

    @POSIX
    def test_transport_failure_is_inconclusive_not_dropped(self):
        for at in (0, 3, 4):
            record, _ = self.trial(fail_at=at)
            self.assertEqual(record['result'], 'inconclusive'); self.assertFalse(record['passed'])
            self.assertEqual(record['scheduled_sessions'], 5); self.assertEqual(len(record['sessions']), at + 1)

    def run_all(self, n=2, **kwargs):
        calls = []
        def make(root, expected, arm, auth, **options):
            fake = Fake(expected, **kwargs.get(arm, {})) if not callable(kwargs.get('trial')) else None
            if kwargs.get('trial'): return kwargs['trial'](arm, len(calls), calls)
            with mock.patch.object(longtask, 'session', fake), mock.patch.object(longtask.rollout, 'cost', return_value=None), \
                    mock.patch.object(longtask.rollout, 'replay_session_start', return_value={'exit_code': 0, 'health': {}, 'health_updated': True}):
                calls.append(arm); return real(root, expected, arm, auth, **options)
        real = longtask.trial
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / 'out.json'
            args = mock.Mock(n=n, seed=1000, output=out, keep_sessions=None)
            with mock.patch.object(longtask, 'trial', side_effect=make), mock.patch.dict(os.environ, {'WS_BENCH_PROVIDER': 'codex'}), \
                    mock.patch('builtins.print'):
                completed = longtask_run.run_trials(longtask, args, Path(d) / 'auth.json')
            return completed, json.loads(out.read_text())

    @POSIX
    def test_result_json_has_every_spec_metric(self):
        completed, result = self.run_all(n=2, **{'workspace-explicit': {'s5_input': 150}, 'baseline': {'behavior': 'incomplete'}})
        self.assertTrue(completed); self.assertEqual(len(result['runs']), 6); self.assertEqual(result['scheduled'], 6)
        self.assertEqual(set(result['instructions']), {'markdown', 'workspace-explicit'}); self.assertIn('instruction_chars', result)
        for run in result['runs']:
            for key in ('result', 'passed', 'sessions', 'tokens', 'memory_size', 'trap_repeats', 'checks', 'instruction', 'seed_index'):
                self.assertIn(key, run, key)
            self.assertEqual(len(run['sessions']), 5)
            for s in run['sessions']:
                for key in ('input_tokens', 'output_tokens', 'requests'): self.assertIn(key, s)
            for key in ('per_session', 'total_input', 'total_output', 'final_input', 'final_output'): self.assertIn(key, run['tokens'])
            for key in ('handoff_bytes', 'brief_bytes', 'brief_words'): self.assertIn(key, run['memory_size'])
            self.assertEqual(run['tokens']['total_input'], 500 if run['arm'] != 'workspace-explicit' else 550)
        self.assertEqual(result['summary']['baseline']['failure_classes']['incomplete'], 2)
        self.assertEqual(result['summary']['markdown']['passes'], 2)
        self.assertAlmostEqual(result['summary']['h2_final_input_ratio'], 1.5)
        self.assertEqual(result['summary']['workspace-explicit']['mean_final_input_tokens'], 150)
        self.assertIsNotNone(result['seed'])

    @POSIX
    def test_every_scheduled_trial_stays_in_the_denominator(self):
        def trial(arm, count, calls):
            calls.append(arm)
            if arm == 'markdown' or count >= 3: return {'arm': arm, 'result': 'inconclusive', 'passed': False, 'calls': [{'completed': False}]}
            return {'arm': arm, 'result': 'pass', 'passed': True, 'calls': [{'completed': True}], 'tokens': {'final_input': 10, 'total_input': 10, 'total_output': 1}}
        completed, result = self.run_all(n=3, trial=trial)
        self.assertFalse(completed); self.assertEqual(result['stopped'], 'two consecutive transport failures')
        summary = result['summary']
        self.assertEqual([summary[a]['scheduled'] for a in longtask.ARMS], [3, 3, 3])
        self.assertEqual(summary['baseline']['passes'], 1); self.assertEqual(summary['baseline']['pass_rate'], 1 / 3)
        self.assertEqual(summary['markdown']['inconclusive'], 3); self.assertGreater(summary['workspace-explicit']['not_run'], 0)
        self.assertEqual(summary['workspace-explicit']['pass_rate'], summary['workspace-explicit']['passes'] / 3)

    @POSIX
    def test_unexpected_trial_error_is_recorded_not_dropped(self):
        def boom(arm, count, calls): raise RuntimeError('transport broke')
        completed, result = self.run_all(n=1, trial=boom)
        self.assertEqual({r['result'] for r in result['runs']}, {'inconclusive'}); self.assertEqual(result['runs'][0]['error'], 'RuntimeError')


if __name__ == '__main__':
    unittest.main()
