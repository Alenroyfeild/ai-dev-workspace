import io
from contextlib import redirect_stderr

from test_ws import Base
from ws import core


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
