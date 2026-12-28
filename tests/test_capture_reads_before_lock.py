"""After each answer `ws` reads the chat. A long one takes seconds, so it is read before the workspace lock: a save in another session does not wait for it."""
import json
from unittest import mock

from test_ws import Base
from testutil import run_ws
from ws import core


class ReadsBeforeLockTests(Base):
    def setUp(self):
        super().setUp(); core.claim(self.root, 'T-1', 'synthetic'); self.chat = self.root / 'chat.jsonl'; self.say('We must keep invoices for ten years.')

    def say(self, words):
        lines = [{'type': 'user', 'message': {'content': words}},
                 {'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'name': 'Edit', 'input': {'file_path': 'a.py'}}, {'type': 'text', 'text': 'Next action: write the export'}]}}]
        with self.chat.open('a', encoding='utf-8') as stream: stream.write(''.join(json.dumps(line) + '\n' for line in lines))

    def capture(self, meanwhile=lambda: None, always=False):
        """`meanwhile` happens right after the chat was read for the first time, or `always` after a reading before the lock. The times it was read come back."""
        read, times = core._read_chat, []
        def reading(*args, **options):
            result = read(*args, **options); times.append(options.get('ahead', False))
            if len(times) == 1 or always and times[-1]: meanwhile()
            return result
        with mock.patch.object(core, '_read_chat', side_effect=reading): self.said = core.capture_decisions(self.root, str(self.chat), task_id='T-1')
        return times

    def handoff(self):
        return core.task_read(self.root, 'T-1', ['Handoff'])['sections']['Handoff']

    def test_another_session_saves_while_the_chat_is_read(self):
        def save():
            done = run_ws('--workspace-root', str(self.root), 'remember', '--task', 'T-1', 'Use cents', cwd=self.root); self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.capture(save), [True]); self.assertTrue(self.said)
        self.assertIn('Use cents', self.handoff()); self.assertIn('keep invoices for ten years', self.handoff())

    def test_a_chat_that_went_on_meanwhile_is_read_again(self):
        self.assertEqual(self.capture(lambda: self.say('We must never round the total.')), [True, True])  # both times before the lock
        self.assertIn('never round the total', self.handoff())

    def test_a_chat_that_never_stands_still_is_read_under_the_lock_in_the_end(self):
        self.assertEqual(self.capture(lambda: self.say('We must never round the total.'), always=True), [True, True, False])
        self.assertTrue(self.said); self.assertIn('never round the total', self.handoff())

    def test_a_task_that_was_finished_meanwhile_gets_nothing_from_before(self):
        before = self.handoff()
        self.assertEqual(self.capture(lambda: core.checkpoint(self.root, 'T-1', 'done')), [True, False])
        self.assertFalse(self.said); self.assertEqual(self.handoff(), before)

    def test_a_chat_that_did_not_change_is_read_once(self):
        self.assertEqual(self.capture(), [True]); self.assertEqual(self.capture(), [True]); self.assertFalse(self.said)
        self.assertEqual(self.handoff().count('<!-- ws:captured:'), 1)
