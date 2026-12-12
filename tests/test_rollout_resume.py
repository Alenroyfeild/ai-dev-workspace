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
from bench import rollout, rollout_run

FAIL = {'result': 'transport_failure', 'calls': [{'completed': False, 'exit_code': 1}]}
PASS = {'result': 'pass', 'calls': [{'completed': True, 'input_tokens': 80, 'output_tokens': 20, 'cache_read_tokens': 40,
                                     'input_includes_cache': True, 'model_requests': 1}]}


class Fixture:
    """Fake transport: outcomes[(seed_index, arm)] is a record or a list used in order; default is a pass."""

    def __init__(self, directory, outcomes=None, kit='kit1', candidate='cand1', dirty=()):
        self.directory, self.calls, self.outcomes = Path(directory), [], dict(outcomes or {})
        def command(argv, path):
            if argv[-1] == '--porcelain':
                return SimpleNamespace(stdout=' M x' if Path(path).name in dirty else '')
            return SimpleNamespace(stdout=candidate if Path(path).name == 'candidate' else kit)
        self.benchmark = SimpleNamespace(seed=lambda n: n, trial=self.trial,
                                         run=SimpleNamespace(KIT=self.directory / 'kit', HERE=self.directory, command=command))

    def trial(self, root, expected, arm, auth, **kw):
        index = expected - 100
        self.calls.append((index, arm))
        outcome = self.outcomes.get((index, arm), PASS)
        outcome = outcome.pop(0) if isinstance(outcome, list) else outcome
        record = dict(outcome, arm=arm)
        return dict(record, prepared_memory={'brief': 'whole handoff'}) if arm == 'verbatim' else record

    def run(self, output, resume=None, n=4, seed=100, **kw):
        args = argparse.Namespace(n=n, seed=seed, output=Path(output), verbatim_kit=self.directory / 'candidate',
                                  paired_only=True, resume=resume)
        candidate = lambda kit, root, expected, auth, benchmark, **options: self.trial(root, expected, 'verbatim', auth)
        with mock.patch.object(rollout_run, 'candidate_trial', side_effect=candidate), \
                mock.patch.dict(os.environ, {'WS_BENCH_PROVIDER': kw.get('provider', 'codex')}), \
                contextlib.redirect_stdout(io.StringIO()):
            return rollout_run.run_trials(self.benchmark, args, self.directory / 'no-auth')


def failed_start(d, link):
    """A real trial record whose first Codex call fails; `link` is made where Codex leaves launcher links."""
    base = Path(d).resolve(); trial = base / 'trial'; trial.mkdir(exist_ok=True)
    binary = base / 'packages/bin/codex'; binary.parent.mkdir(parents=True, exist_ok=True); binary.write_text('x')
    def worker(root, home, prompt, workspace, auth, *args, **kwargs):
        place = link(root, home); place.parent.mkdir(parents=True, exist_ok=True); place.symlink_to(binary)
        return {'completed': False, 'exit_code': 1}, '', None
    with mock.patch.object(rollout, 'session', side_effect=worker), mock.patch.object(rollout, 'cost', return_value=None), \
            mock.patch.object(rollout.shutil, 'which', return_value=str(binary)):
        return rollout.trial(trial / 'workspace', rollout.seed(5), 'markdown', base / 'no-auth', trial_root=trial)


def launcher_place(root, home):
    return home / 'investigate/.codex/tmp/arg0/codex-arg0AbC123/applypatch'


def stopped_partial(test, d):
    """Block 0 scored, block 1 half scored, block 2 failed: the run stops on two consecutive failures."""
    partial = Path(d) / 'partial.json'
    fixture = Fixture(d, {(1, 'markdown'): FAIL, (2, 'markdown'): FAIL})
    test.assertFalse(fixture.run(partial))
    return partial


class ResumeTests(unittest.TestCase):
    def test_partial_from_prior_fixture_cannot_resume(self):
        with tempfile.TemporaryDirectory() as d:
            partial = stopped_partial(self, d)
            before = json.loads(partial.read_text())
            self.assertTrue(before.get('fixture_version'))
            old = dict(before)
            old.pop('fixture_version')
            partial.write_text(json.dumps(old))
            with self.assertRaisesRegex(ValueError, 'fixture_version'):
                Fixture(d).run(Path(d) / 'out.json', resume=partial, n=None, seed=None)
            changed = dict(before, fixture_version='older-fixture')
            partial.write_text(json.dumps(changed))
            with self.assertRaisesRegex(ValueError, 'fixture_version'):
                Fixture(d).run(Path(d) / 'out.json', resume=partial, n=None, seed=None)

    def test_resume_reruns_only_failed_or_missing_trials_in_original_order(self):
        with tempfile.TemporaryDirectory() as d:
            partial = stopped_partial(self, d)
            before = json.loads(partial.read_text())
            self.assertEqual(before['stopped'], 'two consecutive transport failures')
            self.assertEqual(before['provider'], 'codex')
            output = Path(d) / 'resumed.json'
            fixture = Fixture(d)
            self.assertTrue(fixture.run(output, resume=partial, n=None, seed=None))
            self.assertEqual(fixture.calls, [(1, 'markdown'), (2, 'markdown'), (2, 'verbatim'), (3, 'verbatim'), (3, 'markdown')])
            after = json.loads(output.read_text())
            self.assertEqual([(r['seed_index'], r['arm']) for r in after['runs']],
                             [(i, arm) for i in range(4) for arm in after['arm_order'][i]])
            self.assertEqual({r['result'] for r in after['runs']}, {'pass'})
            self.assertNotIn('stopped', after)
            self.assertEqual([(r['seed_index'], r['arm']) for r in after['resumed_attempts']], [(1, 'markdown'), (2, 'markdown')])
            self.assertTrue(all(r['result'] == 'transport_failure' for r in after['resumed_attempts']))
            self.assertEqual([r['first_seed_index'] for r in after['resumes']], [1])
            self.assertEqual(after['resumes'][0]['count'], 1)
            self.assertTrue(after['resumes'][0]['time'])
            self.assertTrue(after['summary']['bar_line_1']['complete'])
            self.assertEqual(json.loads(partial.read_text()), before)
            # Scored records from the first run are carried over unchanged.
            self.assertEqual(after['runs'][0], before['runs'][0])

    def test_scored_trials_are_never_rerun_or_replaced_even_when_scored_badly(self):
        with tempfile.TemporaryDirectory() as d:
            partial = Path(d) / 'partial.json'
            wrong = dict(PASS, result='wrong_output')
            fixture = Fixture(d, {(0, 'markdown'): wrong, (1, 'markdown'): FAIL, (2, 'markdown'): FAIL})
            fixture.run(partial)
            output = Path(d) / 'out.json'
            again = Fixture(d, {(0, 'markdown'): PASS})
            again.run(output, resume=partial, n=None, seed=None)
            self.assertNotIn((0, 'markdown'), again.calls)
            self.assertNotIn((0, 'verbatim'), again.calls)
            self.assertEqual(json.loads(output.read_text())['runs'][0]['result'], 'wrong_output')

    def test_second_resume_appends_and_unrerun_failure_blocks_certification(self):
        with tempfile.TemporaryDirectory() as d:
            partial = stopped_partial(self, d)
            second = Path(d) / 'second.json'
            fixture = Fixture(d, {(1, 'markdown'): FAIL, (2, 'markdown'): FAIL})
            self.assertFalse(fixture.run(second, resume=partial, n=None, seed=None))
            result = json.loads(second.read_text())
            self.assertEqual(result['stopped'], 'two consecutive transport failures')
            self.assertEqual(len(result['resumed_attempts']), 2)
            self.assertFalse(result['summary']['bar_line_1']['complete'])
            third = Path(d) / 'third.json'
            self.assertTrue(Fixture(d).run(third, resume=second, n=None, seed=None))
            result = json.loads(third.read_text())
            self.assertEqual(len(result['resumed_attempts']), 4)
            self.assertEqual([r['count'] for r in result['resumes']], [1, 2])
            self.assertTrue(result['summary']['bar_line_1']['complete'])

    def test_start_failure_with_only_the_codex_launcher_link_is_rerun(self):
        with tempfile.TemporaryDirectory() as d:
            record = failed_start(d, launcher_place)
            self.assertEqual((record['result'], record['contaminated'], record['outside_reads']), ('transport_failure', False, []))
            partial = Path(d) / 'partial.json'
            Fixture(d, {(1, 'markdown'): record, (2, 'markdown'): record}).run(partial)
            self.assertEqual(json.loads(partial.read_text())['stopped'], 'two consecutive transport failures')
            fixture = Fixture(d)
            self.assertTrue(fixture.run(Path(d) / 'out.json', resume=partial, n=None, seed=None))
            self.assertIn((1, 'markdown'), fixture.calls)
            self.assertIn((2, 'markdown'), fixture.calls)

    def test_start_failure_with_a_real_outside_link_is_kept_and_blocks_certification(self):
        with tempfile.TemporaryDirectory() as d:
            places = {'workspace': lambda root, home: root / 'repo/codex-link',
                      'home': lambda root, home: home / 'investigate/notes/codex-link'}
            for name, place in places.items():
                with self.subTest(name), tempfile.TemporaryDirectory(dir=d) as e:
                    record = failed_start(e, place)
                    self.assertEqual((record['result'], record['contaminated']), ('transport_failure', True))
                    partial = Path(e) / 'partial.json'
                    self.assertFalse(Fixture(e, {(1, 'markdown'): record, (2, 'markdown'): FAIL}).run(partial))
                    fixture = Fixture(e)
                    output = Path(e) / 'out.json'
                    fixture.run(output, resume=partial, n=None, seed=None)
                    self.assertNotIn((1, 'markdown'), fixture.calls)
                    result = json.loads(output.read_text())
                    self.assertIn((2, 'markdown'), fixture.calls)
                    kept = next(r for r in result['runs'] if (r['seed_index'], r['arm']) == (1, 'markdown'))
                    self.assertTrue(kept['contaminated'])
                    self.assertFalse(result['summary']['bar_line_1']['certifies'])

    def test_merged_cohort_of_30_certifies(self):
        with tempfile.TemporaryDirectory() as d:
            partial = Path(d) / 'partial.json'
            fixture = Fixture(d, {(7, 'markdown'): FAIL, (8, 'markdown'): FAIL})
            fixture.run(partial, n=30)
            self.assertFalse(json.loads(partial.read_text())['summary']['bar_line_1']['certifies'])
            output = Path(d) / 'out.json'
            self.assertTrue(Fixture(d).run(output, resume=partial, n=None, seed=None))
            self.assertTrue(json.loads(output.read_text())['summary']['bar_line_1']['certifies'])

    def test_config_mismatch_is_refused_and_changes_nothing(self):
        cases = {'seed': dict(seed=7), 'n': dict(n=5), 'provider': dict(provider='claude'),
                 'runner commit': dict(fixture=dict(kit='other')), 'candidate commit': dict(fixture=dict(candidate='other')),
                 'dirty candidate': dict(fixture=dict(dirty=('candidate',))), 'dirty runner': dict(fixture=dict(dirty=('kit',)))}
        for name, case in cases.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as d:
                partial = stopped_partial(self, d)
                saved, listing = partial.read_bytes(), sorted(os.listdir(d))
                fixture = Fixture(d, **case.get('fixture', {}))
                output = Path(d) / 'out.json'
                with self.assertRaises((ValueError, RuntimeError)):
                    fixture.run(output, resume=partial, n=case.get('n'), seed=case.get('seed'), provider=case.get('provider', 'codex'))
                self.assertEqual(fixture.calls, [])
                self.assertEqual(partial.read_bytes(), saved)
                self.assertEqual(sorted(os.listdir(d)), listing)

    def test_corrupt_or_old_partial_files_are_refused_and_change_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            good = json.loads(stopped_partial(self, d).read_text())
            def without(key): return {k: v for k, v in good.items() if k != key}
            duplicate = dict(good, runs=good['runs'] + [good['runs'][0]])
            bogus_arm = dict(good, runs=[dict(good['runs'][0], arm='baseline')])
            broken = [('not json', '{"runs": ['), ('list', '[]'), ('no provider', json.dumps(without('provider'))),
                      ('no dirty flag', json.dumps(without('verbatim_kit_dirty'))), ('duplicate', json.dumps(duplicate)),
                      ('unknown arm', json.dumps(bogus_arm)), ('runs not a list', json.dumps(dict(good, runs={})))]
            for name, text in broken:
                with self.subTest(name):
                    path = Path(d) / 'bad.json'
                    path.write_text(text)
                    listing = sorted(os.listdir(d))
                    fixture = Fixture(d)
                    with self.assertRaises(ValueError):
                        fixture.run(Path(d) / 'out.json', resume=path, n=None, seed=None)
                    self.assertEqual(fixture.calls, [])
                    self.assertEqual(path.read_text(), text)
                    self.assertEqual(sorted(os.listdir(d)), listing)
            with self.assertRaises(ValueError):
                Fixture(d).run(Path(d) / 'out.json', resume=Path(d) / 'missing.json', n=None, seed=None)

    def test_complete_partial_has_nothing_to_resume(self):
        with tempfile.TemporaryDirectory() as d:
            done = Path(d) / 'done.json'
            Fixture(d).run(done)
            saved = done.read_bytes()
            with self.assertRaisesRegex(ValueError, 'nothing left'):
                Fixture(d).run(Path(d) / 'out.json', resume=done, n=None, seed=None)
            self.assertEqual(done.read_bytes(), saved)

    def test_output_rules(self):
        with tempfile.TemporaryDirectory() as d:
            partial = stopped_partial(self, d)
            saved = partial.read_bytes()
            existing = Path(d) / 'existing.json'
            existing.write_text('keep')
            with self.assertRaises(ValueError):
                Fixture(d).run(existing, resume=partial, n=None, seed=None)
            self.assertEqual((existing.read_text(), partial.read_bytes()), ('keep', saved))
            # Same path: the partial is untouched while trials run and replaced only when the run ends.
            fixture = Fixture(d)
            seen = []
            original = fixture.trial
            def watching(*args, **kw):
                seen.append(partial.read_bytes() == saved)
                return original(*args, **kw)
            fixture.trial = watching
            fixture.benchmark.trial = watching
            self.assertTrue(fixture.run(partial, resume=partial, n=None, seed=None))
            self.assertTrue(seen and all(seen))
            self.assertNotEqual(partial.read_bytes(), saved)
            self.assertEqual(json.loads(partial.read_text())['resumes'][0]['count'], 1)
            self.assertEqual([p for p in os.listdir(d) if p.endswith('.tmp')], [])

    def test_partial_inside_a_trial_directory_or_symlinked_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            partial = stopped_partial(self, d)
            inside = Path(d) / 'ws-rollout-abc'
            inside.mkdir()
            moved = inside / 'partial.json'
            moved.write_bytes(partial.read_bytes())
            with self.assertRaisesRegex(ValueError, 'trial directory'):
                Fixture(d).run(Path(d) / 'out.json', resume=moved, n=None, seed=None)
            link = Path(d) / 'link.json'
            try:
                link.symlink_to(partial)
            except (OSError, NotImplementedError):
                self.skipTest('symlinks unavailable')
            with self.assertRaisesRegex(ValueError, 'trial directory'):
                Fixture(d).run(Path(d) / 'out.json', resume=link, n=None, seed=None)

    def test_new_outputs_record_provider_and_empty_resume_lists(self):
        with tempfile.TemporaryDirectory() as d:
            output = Path(d) / 'fresh.json'
            Fixture(d).run(output, provider='claude')
            result = json.loads(output.read_text())
            self.assertEqual((result['provider'], result['resumes'], result['resumed_attempts']), ('claude', [], []))

    @unittest.skipIf(os.name == 'nt', 'rollout_run.main needs POSIX process isolation')
    def test_main_rejects_resume_with_keep_sessions_and_accepts_existing_output(self):
        with tempfile.TemporaryDirectory() as d:
            partial = Path(d) / 'p.json'
            partial.write_text('{}')
            base = ['rollout_run', '--paired-only', '--verbatim-kit', d, '--resume', str(partial), '--output', str(partial)]
            with mock.patch('sys.argv', base + ['--keep-sessions', str(Path(d) / 'k')]), \
                    contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                rollout_run.main()
            seen = {}
            def fake(benchmark, args, auth):
                seen['n'] = args.n
                return True
            (Path(d) / 'ws').mkdir()
            (Path(d) / 'ws/core.py').write_text('')
            with mock.patch('sys.argv', base), mock.patch.object(rollout_run, 'run_trials', side_effect=fake), \
                    mock.patch.object(rollout_run.shutil, 'which', return_value='x'):
                rollout_run.main()
            self.assertIsNone(seen['n'])


if __name__ == '__main__':
    unittest.main()
