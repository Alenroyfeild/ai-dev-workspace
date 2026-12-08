"""A normal handoff reaches the next session with its next step and corrections whole."""
import json

from test_ws import Base
from testutil import run_ws
from ws import core

RECEIPT = 'a1b2c3d4e5f60718293a4b5c6d7e8f90'
CONSTRAINTS = ['Use lane lane-blue only; lane-red is retired.',
               'Only receipt %s is valid; the old receipt is void.' % RECEIPT,
               'Do not add a dependency or touch the public API.',
               'Rows [2,4] must stay unchanged until the review passes.',
               'Never retry preparation after a failed upload.',
               'Always run the focused tests before every commit.']
STEP = ('Next step: set `repo/release.json` to lane `lane-blue` and receipt `%s` for rows `[2,4]`, '
        'then run `bin/release-check` and report its output.' % RECEIPT)
MARKER = '[truncated: see task record]'


class BriefNoClipTests(Base):
    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'fixture')

    def capture(self, constraints, step):
        rows = [{'type': 'response_item', 'payload': {'type': 'message', 'role': 'user',
                 'content': [{'type': 'input_text', 'text': text}]}} for text in constraints]
        rows += [{'type': 'response_item', 'payload': {'type': 'function_call', 'name': 'Read'}},
                 {'type': 'response_item', 'payload': {'type': 'message', 'role': 'assistant',
                  'content': [{'type': 'output_text', 'text': step}]}}]
        path = self.root / 'rollout.jsonl'
        path.write_text('\n'.join(map(json.dumps, rows)))
        self.assertTrue(core.capture_decisions(self.root, str(path), 'codex'))

    def hook(self):
        result = run_ws('--workspace-root', self.root, 'brief', '--hook', '--client', 'codex',
                        input=json.dumps({'hook_event_name': 'SessionStart', 'source': 'startup'}))
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)['hookSpecificOutput']['additionalContext']

    def test_normal_handoff_arrives_whole_without_truncation_marker(self):
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Finish the release.')
        self.capture(CONSTRAINTS, STEP)
        brief = self.hook()
        self.assertIn(STEP, brief)
        self.assertIn('; '.join(CONSTRAINTS), brief)
        self.assertNotIn(MARKER, brief)
        self.assertNotIn('[…]', brief)

    def test_next_step_beats_lower_priority_fields_in_a_full_brief(self):
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Finish the release. ' + 'Check the row. ' * 3,
                        notes={'Handoff': 'Background sentence. ' * 30, 'Blockers': 'Waiting for review. ' * 3,
                               'Do not redo': 'Skip the retry. ' * 20})
        self.capture(CONSTRAINTS, STEP)
        brief = self.hook()
        self.assertIn(STEP, brief)
        self.assertIn('; '.join(CONSTRAINTS), brief)

    def test_huge_handoff_stays_bounded_and_says_it_was_clipped(self):
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Finish the release.',
                        notes={'Handoff': ' '.join('Background sentence number %d.' % i for i in range(700))})
        self.capture(CONSTRAINTS, STEP)
        brief = self.hook()
        self.assertIn(MARKER, brief)
        self.assertIn(STEP, brief)
        self.assertLessEqual(len(brief.split()), core.BRIEF_TOTAL_WORDS)  # the hook output: brief plus commands

    def test_a_clipped_line_never_cuts_a_backticked_value_or_word(self):
        value = '`' + 'dir/' * 30 + 'file.json`'
        line = 'Next action: ' + ('word ' * 40) + value + ' ' + ('tail ' * 40) + 'end'
        clipped = core._clip_chars(line, 200)
        self.assertEqual(clipped.count('`') % 2, 0)
        self.assertNotIn('wor ', clipped.replace('word ', ''))
        self.assertIn(' […] ', clipped)

    def test_private_text_and_secrets_at_the_boundary_stay_out(self):
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Finish the release.')
        secret = 'ghp_' + 'A1b2C3d4' * 5
        self.capture(CONSTRAINTS + ['Never use <private>hidden boundary canary</private> anywhere.',
                                    'Only paste token %s into the log.' % secret],
                     STEP + ' <private>hidden step canary</private> Token %s.' % secret)
        brief = self.hook()
        self.assertNotIn('canary', brief)
        self.assertNotIn(secret, brief)
        self.assertIn(STEP[:60], brief)
