"""`ws search` tells what somebody saved from what was only said in a chat."""
import json
import re

from test_ws import Base
from ws import core, memory_import

SAID = 'We decided: amounts are stored as integer cents.'
SAVED = 'Amounts are shown with two decimals.'


class SearchUnverifiedTests(Base):
    def setUp(self):
        super().setUp(); core.claim(self.root, 'T-1', 'synthetic'); core.checkpoint(self.root, 'T-1', 'in_progress', 'Print the amounts.')

    def session(self, said):
        path = self.root / 'session.jsonl'
        path.write_text('\n'.join(map(json.dumps, [
            {'type': 'user', 'message': {'content': said}},
            {'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'name': 'Edit'}, {'type': 'text', 'text': 'Changed one file.'}]}}])), encoding='utf-8')
        self.assertTrue(core.capture_decisions(self.root, str(path), 'claude'))

    def lines(self, words='amounts'):
        return [line for hit in core.search(self.root, words) for line in hit['lines']]

    def change(self, old, new):
        path = core.task_path(self.root, 'T-1'); text = path.read_text(encoding='utf-8'); self.assertIn(old, text)
        path.write_text(text.replace(old, new, 1), encoding='utf-8')

    def test_a_sentence_from_the_chat_says_so_and_a_saved_one_does_not(self):
        self.session(SAID); core.remember(self.root, SAVED, 'T-1')
        said, = [line for line in self.lines('integer cents') if 'integer cents' in line]
        self.assertRegex(said, r'^\d+: From chat \(unverified\): .*integer cents\.$')
        saved, = [line for line in self.lines('decimals') if 'two decimals' in line]
        self.assertNotIn('unverified', saved)

    def test_the_step_and_the_sections_after_the_block_carry_no_mark(self):
        self.session(SAID)
        text = core.task_path(self.root, 'T-1').read_text(encoding='utf-8')
        marked = {int(line.split(':', 1)[0]) for line in self.lines() if 'From chat (unverified): ' in line}
        first, last = (text[:text.index(mark)].count('\n') + 1 for mark in ('### Captured ', '<!-- /ws:captured -->'))
        self.assertTrue(marked); self.assertTrue(all(first < n < last for n in marked), (first, marked, last))
        self.assertIn('Print the amounts.', '\n'.join(line for line in self.lines('print') if 'unverified' not in line))

    def test_a_block_without_its_end_reaches_to_the_next_section(self):
        self.session(SAID); self.change('\n<!-- /ws:captured -->', '')
        self.change('## Do not redo\n', '## Do not redo\n\nThe amounts were rounded twice.\n')
        lines = self.lines()
        self.assertTrue(any('From chat (unverified): ' in line and 'integer cents' in line for line in lines), lines)
        self.assertFalse(any('unverified' in line and 'rounded twice' in line for line in lines), lines)

    def test_lines_taken_over_from_the_memory_of_an_assistant_say_so_too(self):
        self.change('## Handoff\n', '## Handoff\n\n### Imported 2026-12-24 (unverified, from claude)\n- The tax table is monthly.\n<!-- /ws:imported -->\n')
        line, = [line for line in self.lines('monthly') if 'monthly' in line]
        self.assertRegex(line, r'^\d+: Imported \(unverified\): - The tax table is monthly\.$')

    def test_memory_that_was_taken_over_at_the_start_says_so_too(self):
        text = '# Shop\n\nThe tax table is monthly.\n\n## Dates\n\nInvoices close monthly on day 3.\n'
        memory_import.apply(self.root, self.root, 'T-1', [{'label': 'MEMORY.md', 'sha': 'a' * 64, 'text': text}])
        lines = [line for line in self.lines('monthly') if 'monthly' in line]; self.assertGreaterEqual(len(lines), 3, lines)  # the note, and its first words in the task
        for line in lines: self.assertRegex(line, r'^\d+: Imported \(unverified\): ')
        saved = self.lines('Print amounts'); self.assertTrue(saved); self.assertFalse([line for line in saved if 'unverified' in line])

    def test_the_heading_that_already_says_it_is_not_marked_twice(self):
        self.session(SAID)
        for line in self.lines('captured unverified transcript'): self.assertLessEqual(len(re.findall('unverified', line)), 1, line)

    def test_a_note_that_only_writes_about_the_marker_is_not_marked(self):
        (self.root / 'vault/Learnings.md').write_text('# Learnings\n\nWrite `### Captured ` by hand and the amounts stay as they are.\n', encoding='utf-8')
        self.assertFalse(any('unverified' in line for line in self.lines()), self.lines())
