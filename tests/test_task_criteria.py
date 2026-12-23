import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ws import core
from testutil import isolate_home, rmtree_owned


class TaskCriteriaTests(unittest.TestCase):
    """TASK-CHECKLIST: items are fixed once added; only the tick and evidence change; the brief shows progress."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(rmtree_owned, self.tmp.name, self.tmp.name)
        isolate_home(self, self.tmp.name)
        self.root = Path(self.tmp.name) / 'workspace'
        core.init(self.root, 'fixture')
        core.task_new(self.root, 'T1', 'demo')
        core.claim(self.root, 'T1', 'w1')

    def test_add_pass_fail_and_brief_summary(self):
        core.task_criteria(self.root, 'T1', 'add', 'brief shows the decision in a new session')
        core.task_criteria(self.root, 'T1', 'add', 'undo leaves the repo clean')
        res = core.task_criteria(self.root, 'T1', 'pass', '1', 'ran ws brief in a new process: decision shown')
        self.assertEqual((res['met'], res['total']), (1, 2))
        self.assertIn('Done when: 1 of 2 open. Next: "undo leaves the repo clean"', core.brief(self.root))
        res = core.task_criteria(self.root, 'T1', 'fail', '1', 'regressed after refactor')
        self.assertEqual(res['met'], 0)
        self.assertEqual(res['criteria'][0]['text'], 'brief shows the decision in a new session')  # text unchanged
        body = core.section(core.task_path(self.root, 'T1').read_text(), 'Acceptance criteria')
        self.assertIn('- [ ] brief shows the decision in a new session — failed: regressed after refactor', body)

    def test_hand_written_prose_in_the_section_is_kept(self):
        path = core.task_path(self.root, 'T1')
        path.write_text(core.set_section(path.read_text(), 'Acceptance criteria', 'Context: the user cares about speed.\n- plain bullet note'), encoding='utf-8')
        core.task_criteria(self.root, 'T1', 'add', 'brief loads in under a second')
        core.task_criteria(self.root, 'T1', 'pass', '1', 'timed 0.3 s')
        body = core.section(path.read_text(), 'Acceptance criteria')
        self.assertIn('Context: the user cares about speed.', body)
        self.assertIn('- plain bullet note', body)
        self.assertIn('- [x] brief loads in under a second — evidence: timed 0.3 s', body)

    def test_refusals(self):
        with self.assertRaisesRegex(core.WsError, 'No criteria yet'):
            core.task_criteria(self.root, 'T1', 'pass', '1', 'x')
        core.task_criteria(self.root, 'T1', 'add', 'outcome one is checkable')
        with self.assertRaisesRegex(core.WsError, 'Evidence is required'):
            core.task_criteria(self.root, 'T1', 'pass', '1', '')
        with self.assertRaisesRegex(core.WsError, 'must be 1-1'):
            core.task_criteria(self.root, 'T1', 'pass', '2', 'x')
        with self.assertRaisesRegex(core.WsError, 'checkable outcome'):
            core.task_criteria(self.root, 'T1', 'add', 'x')

    def test_secret_and_private_text_are_not_stored(self):
        token = 'ghp_' + 'c' * 36
        core.task_criteria(self.root, 'T1', 'add', f'deploy works {token} <private>secret part</private> ok')
        core.task_criteria(self.root, 'T1', 'pass', '1', f'log shows {token}')
        text = core.task_path(self.root, 'T1').read_text()
        self.assertNotIn(token, text)
        self.assertNotIn('secret part', text)

    def test_cli(self):
        env = dict(os.environ, WS_ROOT=str(self.root), WS_OFFLINE='1')
        def ws(*args):
            return subprocess.run([sys.executable, '-m', 'ws.cli', 'task', 'criteria', 'T1', *args], cwd=ROOT, env=env,
                                  capture_output=True, text=True, timeout=60)
        self.assertEqual(ws('add', 'tests pass on Windows').returncode, 0)
        self.assertEqual(ws('pass', '1', '--evidence', 'CI run 8/8').returncode, 0)
        listed = ws()
        self.assertIn('"met": 1', listed.stdout)


if __name__ == '__main__':
    unittest.main()
