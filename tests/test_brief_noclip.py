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
        return json.loads(result.stdout)['hookSpecificOutput']['additionalContext'].split('\n\nPrivate task memory: ')[0]  # the fixed rules block is not the brief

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


def words(n, tag):
    return ' '.join('%s%d' % (tag, i) for i in range(n))


class FullBriefTests(Base):
    def setUp(self):
        Base.setUp(self)
        core.claim(self.root, 'T-1', 'fixture')

    capture = BriefNoClipTests.capture
    hook = BriefNoClipTests.hook

    STEP37 = ('Next step: set `repo/release.json` to lane `lane-blue` and receipt `%s` for rows `[2,4]` then run '
              '`bin/release-check` and report its output to the reviewer before touching anything else today, then stop and wait for the reviewer to answer.' % RECEIPT)

    def full(self):
        self.assertEqual(len(self.STEP37.split()), 37)
        core.checkpoint(self.root, 'T-1', 'in_progress', words(43, 'act') + '.',
                        notes={'Evidence': 'first proof line\nsecond proof line\nthird proof line',
                               'Blockers': words(19, 'blk') + '.',
                               'Do not redo': words(29, 'dnr') + '.',
                               'Handoff': '\n'.join('line %d' % i for i in range(40))})
        self.capture(CONSTRAINTS, self.STEP37)
        return self.hook()

    def test_full_brief_keeps_step_warning_and_newest_constraints_whole(self):
        brief = self.full()
        self.assertIn(self.STEP37, brief)
        self.assertIn(core.PLAN_WARNING, brief)
        self.assertLess(len(brief.split()), core.BRIEF_TOTAL_WORDS)
        constraints = next(l for l in brief.splitlines() if l.startswith('Captured last session'))
        self.assertTrue(constraints.endswith(CONSTRAINTS[-1]), constraints)  # newest kept; any cut is whole oldest items
        self.assertNotIn('[…]', constraints)

    def test_fixed_warning_lines_are_whole_or_absent(self):
        for budget in range(20, 60):
            out = core._bounded_brief([('', 'filler ' * 15, 20), ('', core.PLAN_WARNING, 11)], budget=budget)
            self.assertTrue(core.PLAN_WARNING in out or 'differs' not in out, out)

    def test_capture_words_never_ends_inside_a_backticked_value(self):
        text = 'Set `' + ' '.join('part%d' % i for i in range(30)) + '` now. ' + 'filler ' * 40 + 'end'
        for limit in range(3, 40):
            out = core._capture_words(text, limit)
            self.assertEqual(out.count('`') % 2, 0, (limit, out))
        stray = 'Use the ` mark ' + 'word ' * 40 + 'end'
        self.assertTrue(core._capture_words(stray, 20).startswith('Use the'))


class SanitizedItemsTests(BriefNoClipTests):
    def test_hand_edited_captured_block_never_prints_token_shaped_text(self):
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Finish the release.')
        self.capture(CONSTRAINTS, STEP)
        tokens = ['ghp_' + 'A1b2C3d4' * 5, 'sk-' + 'Zy9x8w7v' * 4, 'xox' + 'b-' + '1234567890-' * 2 + 'AbCdEfGhIj']
        path = core.task_path(self.root, 'T-1')
        text = path.read_text()
        text = text.replace('- Do not add a dependency or touch the public API.', '- Never paste ' + tokens[0] + ' or ' + tokens[1] + ' anywhere.\n- Only use ' + tokens[2] + ' once.')
        path.write_text(text)
        brief = self.hook()
        for token in tokens: self.assertNotIn(token, brief)
        self.assertIn('[REDACTED]', brief)

    def test_private_blocks_inside_and_across_items_stay_out(self):
        prefix = core.CAPTURE_CONSTRAINT_PREFIX
        items = ['Never use lane-red.', 'Only <private>canary-one</private> lane-blue.', 'Do not touch <private>canary-two',
                 'canary-three</private> the API.', 'Always run the tests.']
        for budget in (240, 30):
            out = core._bounded_brief([(prefix, '; '.join(items), 95)], budget=budget, items={prefix: items})
            self.assertNotIn('canary', out, (budget, out))
        out = core._bounded_brief([(prefix, '; '.join(items[:1] + items[4:]), 95)], budget=240, items={prefix: items[:1] + items[4:]})
        self.assertIn('Never use lane-red.; Always run the tests.', out)  # a normal capture keeps the whole-item path
