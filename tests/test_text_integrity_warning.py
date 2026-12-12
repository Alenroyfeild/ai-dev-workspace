import io
import json
from contextlib import redirect_stderr

from test_ws import Base
from ws import core
from testutil import run_ws


class TextIntegrityWarningTests(Base):
    def capture(self, write):
        output = io.StringIO()
        with redirect_stderr(output):
            write()
        return output.getvalue()

    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'synthetic')

    def test_remember_normal_prose_is_silent(self):
        self.assertEqual(self.capture(lambda: core.remember(self.root, 'The checkpoint stays clear and each step has a useful owner.')), '')

    def test_remember_url_hash_and_code_are_silent(self):
        text = 'https://example.com/' + 'a' * 64 + ' ' + 'a1' * 32 + ' `' + 'b' * 64 + '`'
        self.assertEqual(self.capture(lambda: core.remember(self.root, text)), '')

    def test_remember_glued_paragraph_warns_but_saves_unchanged(self):
        text = 'Thedecisionisto keeptheexistingrecordandavoidrewritingtheusersoriginaltext'
        output = self.capture(lambda: core.remember(self.root, text))
        self.assertIn(core.SPACES_REMOVED_WARNING, output)
        saved = core.task_read(self.root, 'T-1', ['Handoff'])['sections']['Handoff']
        self.assertIn('Decision: ' + text, saved)

    def test_checkpoint_handoff_glued_paragraph_warns_and_keeps_saved_text(self):
        text = 'Currentstatusiswaitingfortheverifiedcomparisonbeforecontinuing'
        output = self.capture(lambda: core.checkpoint(self.root, 'T-1', 'in_progress', 'Continue.', notes={'Handoff': text}))
        self.assertIn(core.SPACES_REMOVED_WARNING, output)
        saved = core.task_read(self.root, 'T-1', ['Handoff'])['sections']['Handoff']
        self.assertIn(text, saved)

    def test_checkpoint_normal_and_code_paragraphs_are_silent(self):
        text = 'The normal Handoff paragraph has useful spaces.\n\n`' + 'c' * 80 + '`'
        self.assertEqual(self.capture(lambda: core.checkpoint(self.root, 'T-1', 'in_progress', 'Continue.', notes={'Handoff': text})), '')

    def test_transcript_capture_keeps_hook_output_clean_and_sets_health_flag(self):
        glued = 'Currentstatusiswaitingfortheverifiedcomparisonbeforecontinuing'
        transcript = self.root / 'transcript.jsonl'
        rows = [
            {'type': 'user', 'message': {'content': 'We decided: ' + glued}},
            {'type': 'assistant', 'message': {'content': [
                {'type': 'tool_use', 'name': 'Read'},
                {'type': 'text', 'text': 'Next step: verify the comparison.'},
            ]}},
        ]
        transcript.write_text('\n'.join(json.dumps(row) for row in rows))
        hook = run_ws('nudge', '--hook', cwd=self.root,
                      input=json.dumps({'hook_event_name': 'Stop', 'transcript_path': str(transcript)}))
        self.assertEqual(hook.returncode, 0, hook.stderr)
        self.assertNotIn(core.SPACES_REMOVED_WARNING, hook.stdout)
        self.assertNotIn(core.SPACES_REMOVED_WARNING, hook.stderr)
        health = core.doctor(self.root)['capture_health']
        self.assertTrue(health['spaces_removed_warning'])
        handoff = core.task_read(self.root, 'T-1', ['Handoff'])['sections']['Handoff']
        self.assertIn(glued, handoff)
