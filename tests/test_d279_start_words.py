"""A short truthful line for a new user who has not saved a decision or next action."""
import json

from test_ws import Base
from testutil import run_ws
from ws import core


class StartWordsTests(Base):
    def capture(self, said='Add a subtotal.', answer='Next step: write totals test.'):
        path = self.root / 'chat.jsonl'
        path.write_text('\n'.join(map(json.dumps, [
            {'type': 'user', 'message': {'content': said}},
            {'type': 'assistant', 'message': {'content': [
                {'type': 'tool_use', 'name': 'Read'},
                {'type': 'text', 'text': answer}]}}])))
        self.assertTrue(core.capture_decisions(self.root, str(path)))

    def display(self, captured='', handoff='', blockers='', next_action='', decision=''):
        core.claim(self.root, 'T-1', 'synthetic')
        if next_action: core.checkpoint(self.root, 'T-1', 'in_progress', next_action)
        path = core.task_path(self.root, 'T-1')
        if handoff: path.write_text(core.set_section(path.read_text(), 'Handoff', handoff))
        if blockers: path.write_text(core.set_section(path.read_text(), 'Blockers', blockers))
        if decision: core.remember(self.root, decision, 'T-1')
        if captured: self.capture(captured)
        return core.memory_summary(self.root)

    def test_ten_situations(self):
        for name, args, want in (
            ('empty', {}, 'No saved memory yet for T-1 · next: ws remember "<decision>" or /handoff'),
            ('chat-only ordinary summary', {'captured': 'Add a subtotal.'}, 'Remembered: unverified chat · next not saved'),
            ('chat-only ordinary request', {'captured': 'Focus on invoice rows.'}, 'Remembered: unverified chat · next not saved'),
            ('explicit handoff prose', {'handoff': 'Waiting for the return label.'}, 'Remembered: saved handoff · next not saved'),
            ('only blockers', {'blockers': 'Waiting for the product answer.'}, 'Remembered: saved blockers · next not saved'),
            ('both explicit', {'handoff': 'Waiting for the return label.', 'blockers': 'Await product answer.'}, 'Remembered: saved handoff, blockers · next not saved'),
            ('handoff and chat', {'handoff': 'Waiting for the return label.', 'captured': 'Add a subtotal.'}, 'Remembered: saved handoff, unverified chat · next not saved'),
            ('blockers and chat', {'blockers': 'Await product answer.', 'captured': 'Add a subtotal.'}, 'Remembered: saved blockers, unverified chat · next not saved'),
            ('counted chat decision', {'captured': 'We decided: use cents.'}, 'Remembered: 1 decision (1 unverified)'),
            ('actual saved next', {'next_action': 'Write totals test.'}, 'Remembered: next: Write totals test.'),
        ):
            with self.subTest(name=name):
                self.tearDown(); self.setUp()
                line = self.display(**args)
                print(f'{name}: {line}')
                self.assertEqual(line, want)
                self.assertLessEqual(len(line.split()), 15)

    def test_real_hook_json_keeps_unverified_source_and_brief(self):
        self.display(captured='Add a subtotal.')
        before = core.task_path(self.root, 'T-1').read_bytes()
        result = run_ws('--workspace-root', self.root, 'brief', '--hook', input='{"hook_event_name":"SessionStart","source":"startup"}')
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data['systemMessage'], 'Remembered: unverified chat · next not saved')
        self.assertIn('write totals test', data['hookSpecificOutput']['additionalContext'])
        self.assertEqual(core.task_path(self.root, 'T-1').read_bytes(), before)
