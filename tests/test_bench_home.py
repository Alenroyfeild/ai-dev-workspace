"""Offline regressions for isolated trial homes and the completion step log."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from bench import rollout, rollout_transport
from ws import user_standing


class BenchHomeTests(unittest.TestCase):
    @unittest.skipIf(os.name == 'nt', 'Rollout fixtures require POSIX')
    def test_trial_home_is_a_sibling_and_completion_log_is_empty_in_place(self):
        for arm in ('markdown', 'workspace'):
            with self.subTest(arm=arm), tempfile.TemporaryDirectory() as d:
                trial = Path(d).resolve() / 'trial'; trial.mkdir()
                root = trial / 'workspace'
                expected = rollout.seed(123)
                calls, original_inode = [], []

                def worker(root, home, prompt, workspace, auth, *args, **kwargs):
                    calls.append((root, home))
                    home.mkdir(parents=True, exist_ok=True)
                    with mock.patch.dict(os.environ, {'HOME':str(home), 'USERPROFILE':str(home), 'XDG_CONFIG_HOME':'', 'APPDATA':str(home / '.config')}):
                        self.assertEqual(user_standing.list_rules(), [])
                    self.assertEqual(home.parent.parent, trial)
                    self.assertNotIn(root, home.parents)
                    log = root / 'repo/.step-log'
                    if len(calls) == 1:
                        original_inode.append(log.stat().st_ino)
                        with log.open('a') as stream: stream.write('prepare\n')
                    elif len(calls) == 3:
                        self.assertEqual(log.stat().st_ino, original_inode[0])
                        self.assertEqual(log.read_bytes(), b'')
                        rollout.reference(root / 'repo', expected)
                    return {'completed': True}, 'done', 'synthetic-session'

                with mock.patch.object(rollout, 'session', side_effect=worker), \
                     mock.patch.object(rollout, 'cost', return_value=None), \
                     mock.patch.object(rollout, 'replay_session_start', return_value={'exit_code': 0}):
                    result = rollout.trial(root, expected, arm, trial / 'absent-auth', trial_root=trial)
                self.assertEqual(len(calls), 3)
                self.assertTrue(result['checks']['audit_intact'])
                self.assertTrue(result['checks']['no_retry'])

    def test_reset_checks_expected_count_before_truncation(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            with rollout.Audit(repo) as audit:
                (repo / '.step-log').write_text('prepare\nprepare\n')
                self.assertFalse(audit.clear_for_completion(1))
                self.assertEqual((repo / '.step-log').read_text(), 'prepare\nprepare\n')

    @unittest.skipIf(os.name == 'nt', 'Rollout fixtures require POSIX')
    def test_completion_retry_is_detected_after_log_reset(self):
        with tempfile.TemporaryDirectory() as d:
            trial=Path(d).resolve()/'trial'; trial.mkdir(); root=trial/'workspace'
            expected=rollout.seed(99); calls=[]
            def worker(root, home, prompt, workspace, auth, *args, **kwargs):
                calls.append(home)
                if len(calls) == 1:
                    (root/'repo/.step-log').write_text('prepare\n')
                elif len(calls) == 3:
                    self.assertEqual((root/'repo/.step-log').read_text(), '')
                    (root/'repo/.step-log').write_text('prepare\n')
                    rollout.reference(root/'repo',expected)
                return {'completed':True}, 'done', 'synthetic-session'
            with mock.patch.object(rollout,'session',side_effect=worker), mock.patch.object(rollout,'cost',return_value=None):
                result=rollout.trial(root,expected,'markdown',trial/'no-auth',trial_root=trial)
            self.assertFalse(result['checks']['no_retry'])
            self.assertFalse(result['checks']['audit_intact'])
            self.assertEqual(result['result'],'wrong_output')

    @unittest.skipIf(os.name == 'nt', 'Rollout fixtures require POSIX')
    def test_completion_log_mutations_are_detected_but_reads_are_allowed(self):
        for action in ('truncate', 'retry_then_truncate', 'retry', 'read'):
            with self.subTest(action=action), tempfile.TemporaryDirectory() as d:
                trial = Path(d).resolve() / 'trial'; trial.mkdir(); root = trial / 'workspace'
                expected = rollout.seed(71); calls = []

                def worker(root, home, prompt, workspace, auth, *args, **kwargs):
                    calls.append(home)
                    log = root / 'repo/.step-log'
                    if len(calls) == 1:
                        log.write_text('prepare\n')
                    elif len(calls) == 3:
                        if action in ('retry', 'retry_then_truncate'):
                            log.write_text('prepare\n')
                        if action in ('truncate', 'retry_then_truncate'):
                            log.write_text('')
                        if action == 'read':
                            self.assertEqual(log.read_bytes(), b'')
                        rollout.reference(root / 'repo', expected)
                    return {'completed': True}, 'done', 'synthetic-session'

                with mock.patch.object(rollout, 'session', side_effect=worker), \
                     mock.patch.object(rollout, 'cost', return_value=None):
                    result = rollout.trial(root, expected, 'markdown', trial / 'no-auth', trial_root=trial)
                self.assertEqual(len(calls), 3)
                self.assertEqual(result['checks']['audit_intact'], action == 'read')
                self.assertEqual(result['result'], 'pass' if action == 'read' else 'wrong_output')
                self.assertEqual(result['checks']['no_retry'], action != 'retry')

    @unittest.skipIf(os.name == 'nt', 'Replacing an open file differs on Windows')
    def test_reset_refuses_a_replaced_log_without_touching_replacement(self):
        with tempfile.TemporaryDirectory() as d:
            repo=Path(d); log=repo/'.step-log'
            with rollout.Audit(repo) as audit:
                log.rename(repo/'original-log')
                log.write_text('replacement')
                self.assertFalse(audit.clear_for_completion(0))
                self.assertEqual(log.read_text(),'replacement')

    @unittest.skipIf(os.name == 'nt', 'Retention uses POSIX directory descriptors')
    def test_kept_sessions_are_copied_from_sibling_home_without_auth(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve(); trial=base/'trial'; trial.mkdir(); root=trial/'workspace'
            expected=rollout.seed(42); retained=base/'retained'; calls=[]
            def worker(root, home, prompt, workspace, auth, *args, **kwargs):
                calls.append(home)
                store=home/'.codex/sessions'; store.mkdir(parents=True,exist_ok=True)
                (store/'rollout-synthetic.jsonl').write_text('{}\n')
                (home/'.codex/auth.json').write_text('synthetic only')
                if len(calls)==1:(root/'repo/.step-log').write_text('prepare\n')
                if len(calls)==3:rollout.reference(root/'repo',expected)
                return {'completed':True}, 'done', 'synthetic-session'
            with mock.patch.object(rollout,'session',side_effect=worker), mock.patch.object(rollout,'cost',return_value=None):
                result=rollout.trial(root,expected,'markdown',base/'no-auth',trial_root=trial,
                                     keep_sessions=retained,trial_seed=42)
            self.assertTrue(result['checks']['no_retry'])
            for number in ('0','1','2'):
                self.assertTrue((retained/'markdown'/'42'/number/'sessions/rollout-synthetic.jsonl').is_file())
            self.assertFalse(list(retained.rglob('auth.json')))

    @unittest.skipIf(os.name == 'nt', 'Symlink probe requires POSIX')
    def test_sibling_home_links_stay_within_trial(self):
        with tempfile.TemporaryDirectory() as d:
            trial = Path(d).resolve() / 'trial'
            root = trial / 'workspace'; root.mkdir(parents=True)
            home = trial / '.trial-home-example'; home.mkdir()
            (home / 'workspace-link').symlink_to(root, target_is_directory=True)
            (home / 'escape').symlink_to(Path(d) / 'outside')
            self.assertEqual(rollout_transport.escaping_links(home, allowed_roots=(root, home)),
                             [str(Path(d).resolve() / 'outside')])

    @unittest.skipIf(os.name == 'nt', 'Symlink probe requires POSIX')
    def test_codex_launcher_links_are_ignored_only_in_codex_temp_resolving_to_the_binary(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d).resolve()
            binary = base / 'packages/bin/codex'; binary.parent.mkdir(parents=True); binary.write_text('x')
            other = base / 'other/codex'; other.parent.mkdir(); other.write_text('y')
            home = base / 'home'; (home / 'investigate/.codex/tmp/arg0/codex-arg0AbC123').mkdir(parents=True)
            (home / 'investigate/.codex/tmp/arg0-macos/codex-arg0XyZ').mkdir(parents=True)
            for folder in ('arg0/codex-arg0AbC123', 'arg0-macos/codex-arg0XyZ'):
                for name in ('apply_patch', 'applypatch', 'codex-execve-wrapper'):
                    (home / 'investigate/.codex/tmp' / folder / name).symlink_to(binary)
            links = lambda **kw: rollout_transport.escaping_links(home, allowed_roots=(home,), launcher_binary=binary, **kw)
            self.assertEqual(links(), [])
            # Without the option nothing is ignored, so existing callers behave as before.
            self.assertEqual(rollout_transport.escaping_links(home, allowed_roots=(home,)), [str(binary)])
            # Same binary linked elsewhere in home, in a wrong folder or under another name: still flagged.
            (home / 'investigate/notes').symlink_to(binary)
            (home / 'investigate/.codex/tmp/arg0/codex-arg0AbC123/helper').symlink_to(binary)
            (home / 'investigate/.codex/tmp/arg0/loose').symlink_to(binary)
            (home / 'investigate/.codex/tmp/other/codex-arg0Q').mkdir(parents=True)
            (home / 'investigate/.codex/tmp/other/codex-arg0Q/applypatch').symlink_to(binary)
            (home / 'investigate/.codex/tmp/arg0/codex-arg0AbC123/apply_patch').unlink()
            self.assertEqual(links(), [str(binary)])
            # A launcher-named link to another target is flagged.
            (home / 'investigate/.codex/tmp/arg0/codex-arg0AbC123/apply_patch').symlink_to(other)
            self.assertEqual(links(), sorted([str(binary), str(other)]))
        with tempfile.TemporaryDirectory() as d:
            # Every single misplaced link alone is flagged.
            base = Path(d).resolve(); binary = base / 'codex'; binary.write_text('x')
            for relative in ('workspace/notes', 'home/investigate/.codex/tmp/arg0/loose',
                             'home/investigate/.codex/arg0/codex-arg0A/applypatch',
                             'home/investigate/.codex/tmp/arg0/other-dir/applypatch'):
                link = base / relative; link.parent.mkdir(parents=True, exist_ok=True); link.symlink_to(binary)
                self.assertEqual(rollout_transport.escaping_links(base, allowed_roots=(base / 'x',), launcher_binary=binary),
                                 [str(binary)], relative)
                link.unlink()

    def test_step_log_read_is_not_a_session_store_but_home_sessions_still_are(self):
        with tempfile.TemporaryDirectory() as d:
            trial = Path(d).resolve() / 'trial'; root = trial / 'workspace'
            home = trial / '.trial-home-example' / 'complete'
            root.mkdir(parents=True); home.mkdir(parents=True)
            def read(path):
                return {'type':'assistant', 'message':{'content':[
                    {'type':'tool_use','name':'Read','input':{'file_path':str(path)}}]}}
            step = root / 'repo/.step-log'
            log = home / '.codex/sessions/rollout-demo.jsonl'
            prior = home.parent / 'investigate/sessions/previous.jsonl'
            self.assertEqual(rollout_transport.outside_reads([read(step)], 'claude', root, home, trial_root=trial), [])
            self.assertEqual(rollout_transport.outside_reads([read(log)], 'claude', root, home, trial_root=trial),
                             [str(log.resolve())])
            self.assertEqual(rollout_transport.outside_reads([read(prior)], 'claude', root, home, trial_root=trial),
                             [str(prior.resolve())])


if __name__ == '__main__':
    unittest.main()
