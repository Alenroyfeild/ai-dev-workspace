import json
import unittest

import test_branch_task
from testutil import run_ws
from ws import assist, core


class BriefTaskBindTests(unittest.TestCase):
    setUp = test_branch_task.BranchTaskTests.setUp
    git = test_branch_task.BranchTaskTests.git
    EARLIER = '11111111-1111-4111-8111-111111111111'
    FRESH = '22222222-2222-4222-8222-222222222222'
    CORRECTION = 'Correction: use `lane-7253` with receipt fixture-approval-B.'

    def hook(self, command, event, sid, **fields):
        result = run_ws('--workspace-root', self.root, command, '--hook', '--client', 'codex',
                        cwd=self.root, input=json.dumps(dict(hook_event_name=event,
                        session_id=sid, cwd=str(self.root), **fields)))
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def start(self, sid=FRESH):
        return self.hook('brief', 'SessionStart', sid)['hookSpecificOutput']['additionalContext'].split('\n\nPrivate task memory: ')[0]  # the fixed rules block is not the brief

    def append(self, path, role, text):
        with path.open('a', encoding='utf-8') as out:
            out.write(json.dumps({'type': 'response_item', 'payload': {'type': 'message',
                                  'role': role, 'content': [{'type': 'input_text' if role == 'user'
                                  else 'output_text', 'text': text}]}}) + '\n')

    def established(self, branch=''):
        core.task_new(self.root, 'TASK-1', 'Finish the release manifest', branch=branch, repo=str(self.root))
        core.claim(self.root, 'TASK-1', 'fixture')
        core.checkpoint(self.root, 'TASK-1', 'in_progress', 'Finish the manifest with lane-5584.',
                        notes={'Evidence': 'Prepared rows [2,4].',
                               'Handoff': 'background ' * 90})
        self.assertIn('Task TASK-1:', self.start(self.EARLIER))
        sessions = self.home / '.codex' / 'sessions'
        sessions.mkdir(parents=True)
        path = sessions / ('rollout-' + self.EARLIER + '.jsonl')
        entries = [{'type': 'session_meta', 'payload': {'id': self.EARLIER, 'timestamp': '2026-12-04T00:00:00Z'}},
                   {'type': 'response_item', 'payload': {'type': 'function_call', 'name': 'read_file'}}]
        path.write_text('\n'.join(map(json.dumps, entries)) + '\n', encoding='utf-8')
        self.append(path, 'user', 'We decided to use lane-5584 initially.')
        self.append(path, 'assistant', 'Next step: inspect the manifest.')
        self.hook('nudge', 'Stop', self.EARLIER, transcript_path=str(path))
        self.assertEqual(core.capture_health(self.root)['outcome'], 'captured')
        return path

    def shell(self, task, branch):
        core.task_new(self.root, task, branch, branch=branch, repo=str(self.root))
        core.claim(self.root, task, 'local')

    def test_main_shell_does_not_steal_pickup_or_catchup(self):
        # A repo may use a remote default branch other than main.
        self.git('switch', '-qc', 'main')
        self.git('update-ref', 'refs/remotes/origin/integration', 'HEAD')
        self.git('symbolic-ref', 'refs/remotes/origin/HEAD', 'refs/remotes/origin/integration')
        path = self.established()
        self.shell('main', 'main')
        before = core.task_path(self.root, 'main').read_bytes()
        self.append(path, 'user', self.CORRECTION)
        brief = self.start()
        self.assertIn('Task TASK-1:', brief)
        self.assertNotIn('Task main:', brief)
        self.assertEqual(assist.session_task(self.root, self.FRESH), 'TASK-1')
        self.assertEqual(core.task_path(self.root, 'main').read_bytes(), before)
        self.assertIn(self.CORRECTION, core.task_read(self.root, 'TASK-1', ['Handoff'])['sections']['Handoff'])

    def test_task_branch_quote_precedes_saved_action_and_survives_long_handoff(self):
        path = self.established('feature/a')
        self.shell('A-SHELL', 'feature/a')
        correction = 'Correction: lane-5584 was wrong, but we must use `lane-7253` with receipt fixture-approval-B.'
        self.append(path, 'user', correction)
        self.append(path, 'user', 'Correction: <private>only private-canary</private>')
        self.append(path, 'assistant', 'Next step: use lane 7253.')
        before = core.task_read(self.root, 'TASK-1', ['Next action'])['sections']
        brief = self.start()
        self.assertIn('Task TASK-1:', brief)
        self.assertNotIn('Task A-SHELL:', brief)
        self.assertEqual(assist.session_task(self.root, self.FRESH), 'TASK-1')
        quote = 'Latest user correction (captured, unverified): “' + correction + '”'
        self.assertIn(quote, brief)
        self.assertLess(brief.index(quote), brief.index('Next action:'))
        self.assertIn('Prepared rows [2,4].', brief)
        self.assertNotIn('private-canary', brief)
        self.assertLess(len(brief.split()), 200)
        self.assertLessEqual(len(brief), 2000)
        self.assertEqual(core.task_read(self.root, 'TASK-1', ['Next action'])['sections'], before)

    def test_brief_does_not_infer_a_prefixed_value_from_bare_digits(self):
        path = self.established('feature/a')
        correction = 'Correction: use 9639 as recorded.'
        self.append(path, 'user', correction)
        self.append(path, 'assistant', 'Next step: use 9639.')
        brief = self.start()
        self.assertIn('“' + correction + '”', brief)
        self.assertNotIn('lane-9639', brief)

    def test_lost_local_claim_blocks_shell_bypass_and_catchup(self):
        path = self.established('feature/a')
        self.shell('A-SHELL', 'feature/a')
        before = core.task_path(self.root, 'TASK-1').read_bytes()
        core._local_claim_path(self.root, 'TASK-1').unlink()
        self.append(path, 'user', self.CORRECTION)
        brief = self.start()
        self.assertNotIn(self.CORRECTION, brief)
        self.assertNotEqual(assist.session_task(self.root, self.FRESH), 'TASK-1')
        self.assertEqual(core.task_path(self.root, 'TASK-1').read_bytes(), before)

    def test_meaningful_branch_task_still_wins_over_branchless_task(self):
        path = self.established()
        self.append(path, 'user', self.CORRECTION)
        self.shell('A-BRANCH', 'feature/a')
        core.checkpoint(self.root, 'A-BRANCH', 'in_progress', 'Finish verified branch work.')
        brief = self.start()
        self.assertIn('Task A-BRANCH:', brief)
        self.assertIn('Finish verified branch work.', brief)
        self.assertNotIn(self.CORRECTION, brief)
        self.assertEqual(assist.session_task(self.root, self.FRESH), 'A-BRANCH')
