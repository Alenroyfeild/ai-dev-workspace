"""Decision capture cleans only what it keeps; the saved block must not change."""
import json
from pathlib import Path
from unittest import mock

from test_ws import Base
from ws import core


def message(kind, *texts, tool=False):
    blocks = [{'type': 'text', 'text': text} for text in texts]
    if tool: blocks.append({'type': 'tool_use', 'name': 'Read'})
    return {'type': kind, 'message': {'content': blocks}}


class CaptureSpeedTests(Base):
    def capture(self, entries):
        core.claim(self.root, 'T-1', 'synthetic')
        log = Path(self.tmp.name) / 'session.jsonl'
        log.write_text(''.join(json.dumps(entry) + '\n' for entry in entries))
        self.assertTrue(core.capture_decisions(self.root, str(log)))
        handoff = core.task_read(self.root, 'T-1', ['Handoff'])['sections']['Handoff']
        return handoff.split('(unverified transcript)\n')[1].split('\n<!-- /ws:captured -->')[0]

    def test_saved_block_is_unchanged(self):
        key = 'ghp_' + 'a1B2' * 9
        block = self.capture([
            message('user', f'We must keep {self.root}/a.py stable. Never print {key}.'),
            message('assistant', 'Old summary that is replaced.', tool=True),
            message('user'),
            message('assistant', f'Next step: check {self.root}/b.py with {key} <private>hidden words</private> today.'),
            message('assistant', '#private not this one'),
            message('assistant', '<private>only hidden words</private>'),
            message('assistant', '  \n'),
            message('assistant', tool=True),
        ])
        self.assertEqual(block, 'User constraints (oldest first; later lines override earlier):\n'
                                '- We must keep ./a.py stable.\n'
                                '- Never print [REDACTED].\n'
                                'Last assistant summary / next step: Next step: check ./b.py with [REDACTED] today.')

    def test_replaced_assistant_messages_are_not_cleaned(self):
        entries = [message('assistant', f'Synthetic step {n}.', tool=True) for n in range(200)]
        with mock.patch.object(core, 'redact', wraps=core.redact) as redact:
            block = self.capture([message('user', 'We must keep cobalt.'), *entries])
        self.assertIn('Synthetic step 199.', block)
        self.assertLess(redact.call_count, 40)
