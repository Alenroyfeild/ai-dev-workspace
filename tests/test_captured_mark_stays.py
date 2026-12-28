"""Somebody marks a line private in what `ws` saved from the running chat. The chat knows nothing of the mark, so the next answer must not bring the line back without it."""
import json

from test_ws import Base
from ws import core


class CapturedMarkStaysTests(Base):
    SAID = ('We must pay Hiddenword monthly.', 'We must keep invoices for ten years.', 'We must never round the total.')

    def setUp(self):
        super().setUp(); core.claim(self.root, 'T-1', 'synthetic'); self.path = core.existing_task_path(self.root, 'T-1')
        self.chat = self.root / 'chat.jsonl'; self.said = []; self.answer(*self.SAID[:2])

    def answer(self, *words):
        self.said += words
        lines = [{'type': 'user', 'message': {'content': one}} for one in self.said]
        lines.append({'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'name': 'Edit', 'input': {'file_path': 'a.py'}}, {'type': 'text', 'text': 'Next action: write the export'}]}})
        self.chat.write_text(''.join(json.dumps(line) + '\n' for line in lines), encoding='utf-8')
        core.capture_decisions(self.root, str(self.chat), task_id='T-1')

    def change(self, old, new):
        text = self.path.read_text(encoding='utf-8'); self.assertEqual(text.count(old), 1, text); self.path.write_text(text.replace(old, new), encoding='utf-8')

    def line(self, word):
        return next(line for line in self.path.read_text(encoding='utf-8').splitlines() if word in line and line.startswith('- '))

    def check(self, count=1):
        text = self.path.read_text(encoding='utf-8'); self.assertEqual(text.count('Hiddenword'), count, text)  # the file keeps it
        shown = core.brief(self.root) + core.task_read(self.root, 'T-1', shown=True)['text']
        self.assertNotIn('Hiddenword', shown); self.assertIn('invoices', shown)
        return shown

    def test_every_form_of_the_mark_stays_through_the_next_answers(self):
        before = self.path.read_text(encoding='utf-8')
        for form in ('- {} #private', '- /private {}', '/private {}', '<private>- {}</private>', '- <private>{}</private>', '<private>\n- {}\n</private>'):
            with self.subTest(form):
                self.path.write_text(before, encoding='utf-8'); self.said = list(self.SAID[:2])
                line = self.line('Hiddenword'); self.change(line, form.format(line[2:]))
                self.answer(); self.check(); self.answer(self.SAID[2]); self.assertIn('never round', self.check()); self.answer(); self.check()

    def test_the_mark_can_be_taken_away_again(self):
        line = self.line('Hiddenword'); self.change(line, line + ' #private'); self.answer(self.SAID[2]); self.check()
        self.change(' #private', ''); self.answer('We must use cents.'); self.assertIn('Hiddenword', core.task_read(self.root, 'T-1', shown=True)['text'])

    def test_a_line_that_nobody_marked_changes_nothing(self):
        before = self.path.read_bytes(); self.answer(); self.assertEqual(self.path.read_bytes(), before)

    LONG = 'We must pay the vendor Hiddenword ninety thousand every single month without fail because the contract signed last spring says so and finance insists on it strongly.'

    def test_a_shortened_copy_of_a_marked_sentence_is_marked_too(self):
        """With more decisions ws keeps only the start and the end of a long one."""
        self.said = []; self.answer(self.LONG, self.SAID[1]); line = self.line('vendor'); self.change(line, line + ' #private')
        for n in range(6):
            self.answer(f'We must always validate field number {n} of the import file before writing anything to the database at all.')
            with self.subTest(n): self.assertNotIn('vendor', core.brief(self.root) + core.task_read(self.root, 'T-1', shown=True)['text']); self.assertEqual(self.path.read_text(encoding='utf-8').count('Hiddenword'), 1)

    def test_the_same_sentence_in_another_chat_is_marked_too(self):
        line = self.line('Hiddenword'); self.change(line, line + ' #private'); self.chat = self.root / 'fork.jsonl'; self.answer(self.SAID[2]); self.assertIn('never round', self.check(2))

    def test_what_counts_as_the_same_sentence(self):
        cut = 'We must pay the vendor […] insists on it strongly.'
        for one, other, same in ((self.LONG, cut, True), (cut, 'We must pay the […] on it strongly', True), (self.LONG, self.LONG.upper(), True), (self.LONG, 'We must pay the vendor', False),
                                 (cut, 'We must pay the landlord […] on it strongly.', False), (cut, 'We must pay the vendor […] by Friday.', False), ('Decision: use cents', 'We decided to use cents.', True)):
            with self.subTest(other): self.assertIs(core._same_saying(one, other), same); self.assertIs(core._same_saying(other, one), same)
