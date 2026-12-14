import tempfile
import unittest
from pathlib import Path

from ws import core, discipline, guards


class DenialStreakTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve(); (self.root / 'workspace.json').write_text('{}', encoding='utf-8')  # a workspace, but no .ws folder yet

    def call(self, command, session='s1'):
        payload = {'session_id': session, 'cwd': str(self.root), 'tool_name': 'Bash', 'tool_input': {'command': command}}
        out = guards.hook(payload).get('hookSpecificOutput', {})
        return out.get('permissionDecisionReason', '')

    def test_third_denial_asks_the_user(self):
        reasons = [self.call('rm -rf ~') for _ in range(4)]
        self.assertTrue(all(r.startswith('ws guards:') for r in reasons))
        self.assertNotIn(guards.DENIAL_ASK, reasons[0] + reasons[1])
        self.assertIn(guards.DENIAL_ASK, reasons[2])
        self.assertLess(len(guards.DENIAL_ASK), 200)

    def test_allowed_call_resets_the_streak(self):
        self.call('rm -rf ~'); self.call('rm -rf ~')
        self.assertEqual(self.call('git status'), '')
        self.assertNotIn(guards.DENIAL_ASK, self.call('rm -rf ~'))

    def test_sessions_do_not_share_a_streak(self):
        self.call('rm -rf ~', 'a'); self.call('rm -rf ~', 'a')
        self.assertNotIn(guards.DENIAL_ASK, self.call('rm -rf ~', 'b'))

    def test_corrupt_state_does_not_crash(self):
        path = self.root / '.ws' / 'discipline' / (core.digest_text('s1')[:16] + '.json')
        path.parent.mkdir(parents=True); path.write_text('{not json', encoding='utf-8')
        self.assertTrue(self.call('rm -rf ~').startswith('ws guards:'))
        path.write_text('[1]', encoding='utf-8')
        self.assertTrue(self.call('rm -rf ~').startswith('ws guards:'))
        path.write_text('{"denials": "x"}', encoding='utf-8')
        self.assertNotIn(guards.DENIAL_ASK, self.call('rm -rf ~'))

    def test_fresh_workspace_without_ws_dir_counts(self):
        self.assertFalse((self.root / '.ws').exists())
        reasons = [self.call('rm -rf ~') for _ in range(4)]
        self.assertNotIn(guards.DENIAL_ASK, reasons[1])
        self.assertIn(guards.DENIAL_ASK, reasons[2]); self.assertIn(guards.DENIAL_ASK, reasons[3])
        self.assertTrue((self.root / '.ws' / 'discipline').is_dir())

    def test_resolve_failure_still_denies(self):
        from unittest import mock
        with mock.patch.object(Path, 'resolve', side_effect=RuntimeError('Symlink loop')):
            out = guards.hook({'session_id': 's1', 'cwd': str(self.root), 'tool_name': 'Bash', 'tool_input': {'command': 'rm -rf ~'}})
        self.assertEqual(out['hookSpecificOutput']['permissionDecision'], 'deny')

    def test_symlink_loop_cwd_still_denies(self):
        loop = self.root / 'loop'; loop.symlink_to(loop)
        out = guards.hook({'session_id': 's1', 'cwd': str(loop), 'tool_name': 'Bash', 'tool_input': {'command': 'rm -rf ~'}})
        self.assertEqual(out['hookSpecificOutput']['permissionDecision'], 'deny')

    def test_no_session_or_no_workspace_still_denies(self):
        self.assertTrue(guards.hook({'cwd': str(self.root), 'tool_name': 'Bash', 'tool_input': {'command': 'rm -rf ~'}}))
        with tempfile.TemporaryDirectory() as bare:
            out = guards.hook({'session_id': 'x', 'cwd': bare, 'tool_name': 'Bash', 'tool_input': {'command': 'rm -rf ~'}})
            self.assertEqual(out['hookSpecificOutput']['permissionDecision'], 'deny')

    def test_discipline_counts_survive_alongside(self):
        self.call('rm -rf ~')
        payload = {'hook_event_name': 'PostToolUseFailure', 'session_id': 's1', 'tool_name': 'Bash',
                   'tool_input': {'command': 'x'}, 'error': 'Exit code 1\nboom'}
        for _ in range(3): result = discipline.hook(self.root, payload)
        self.assertIn('additionalContext', result['hookSpecificOutput'])
        self.assertIn(guards.DENIAL_ASK, self.call('rm -rf ~') + self.call('rm -rf ~'))


if __name__ == '__main__': unittest.main()
