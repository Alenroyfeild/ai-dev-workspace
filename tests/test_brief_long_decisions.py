"""Ordinary saved decision and rejected-approach balance in a long task."""
from unittest import mock

from test_ws import Base
from ws import answers, core, resume


class LongDecisionBrief(Base):
    def sample(self, days, length=9, note=False, decisions=True, single=False, chat=''):
        path = core.task_path(self.root, 'T-1')
        text = path.read_text(encoding='utf-8')
        saved = [f'Decision: Day {n:02d} catalogue records keep the title in a separate field.' for n in range(1, days + 1)] if decisions else []
        if single: saved = saved[-1:]
        rejected = [f'Day {n:02d} combining title and date hid the label.' + (' ' + ' '.join('detail' + str(i) for i in range(length - 9)) + '.' if length > 9 else '') for n in range(1, days + 1)]
        text = core.set_section(text, 'Handoff', '\n'.join(saved + (['New note: Review the catalogue heading before the next print.'] if note else [])))
        if chat: text = core.set_section(text, 'Handoff', core.section(text, 'Handoff') + '\n\n' + chat)
        text = core.set_section(text, 'Do not redo', '\n'.join('- ' + line for line in rejected))
        path.write_text(text, encoding='utf-8')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Print one sample receipt.')
        before = path.read_bytes()
        brief = core.brief(self.root, 'T-1')
        self.assertEqual(path.read_bytes(), before)
        return brief, saved, rejected

    def verify(self, days, length=9, note=False, decisions=True, chat=''):
        text, saved, rejected = self.sample(days, length, note, decisions, chat=chat)
        self.assertIn('Next action: Print one sample receipt.', text)
        self.assertLessEqual(len(resume.brief_with_commands(self.root, text).split()), core.BRIEF_TOTAL_WORDS)
        self.assertLessEqual(len(text), answers.LIMIT)
        self.assertIn('Do not redo:', text)
        if decisions:
            self.assertIn(saved[-1], ' '.join(text.split()))
            for n in range(days - 1, max(0, days - 4), -1):
                self.assertIn(f'Decision: Day {n:02d} catalogue', text, text)
        if note: self.assertIn('Review the catalogue heading', text)
        if not all(line in text for line in rejected): self.assertIn('ws task show T-1 --section "Do not redo"', text)
        if decisions and not all(line in text for line in saved): self.assertIn('ws task show T-1 --item N', text)
        return text

    def test_six_days(self): self.verify(6)
    def test_twelve_days(self): self.verify(12)
    def test_twenty_four_days(self): self.verify(24)
    def test_forty_days(self): self.verify(40)
    def test_long_rejected_entries(self): self.verify(24, 40)
    def test_no_saved_decisions(self): self.verify(24, decisions=False)
    def test_only_one_decision(self):
        text, saved, _ = self.sample(24, single=True)
        self.assertIn(saved[0], text)
        self.assertIn('Do not redo:', text)
        self.assertNotIn('older items:', text)
    def test_newer_note(self): self.verify(24, note=True)

    def test_a_huge_record_is_not_laid_out_again_and_again(self):
        with mock.patch.object(core, '_dead_ends', wraps=core._dead_ends) as dead_ends, mock.patch.object(core, 'BALANCED_CHARS', 1000): self.sample(40)
        few = dead_ends.call_count
        with mock.patch.object(core, '_dead_ends', wraps=core._dead_ends) as dead_ends: self.sample(40)
        self.assertLess(few, dead_ends.call_count)

    def test_a_chat_that_hooks_captured_changes_nothing_about_it(self):
        chat = ('<!-- ws:captured:claude:session-1 -->\n### Captured 2026-12-20 10:00 (claude session-1)\nUnverified local extraction.\n'
                '- Decision: Keep the footer on every printed page.\n<!-- /ws:captured -->')
        for days in (24, 40): self.verify(days, chat=chat)
