"""A replaced decision takes its own reason with it: no reader may show that reason under another decision."""
from test_ws import Base
from ws import core

HAND = ('Decision: Amounts are integer cents\nReason: floats lost a cent in March\n'
        'Decision: Refunds go through the queue\nReason: the web request timed out\n'
        'Decision: The export is CSV\n  with a header line\nReason: the partner reads by position\n  and never by name\n')
OLD = ('lost a cent', 'by position', 'never by name', 'with a header line')


class ReplacedReasonTests(Base):
    def setUp(self):
        super().setUp(); core.claim(self.root, 'T-1', 'synthetic'); core.checkpoint(self.root, 'T-1', 'in_progress', 'Go on.')
        self.path = core.task_path(self.root, 'T-1'); self.write(HAND)

    def write(self, lines):
        text = self.path.read_text(encoding='utf-8'); body = core.section(text, 'Handoff'); head = '## Handoff\n'
        start = text.index(head) + len(head); self.path.write_text(text[:start] + '\n' + lines + '\n' + text[text.index('\n## ', start):], encoding='utf-8'); return body

    def replace(self):
        core.remember(self.root, 'Amounts are decimal strings', 'T-1', replaces='Amounts are integer cents')
        core.remember(self.root, 'The export is JSON', 'T-1', replaces='The export is CSV')

    def test_the_brief_shows_no_reason_of_a_replaced_decision(self):
        self.replace(); text = core.brief(self.root, 'T-1')
        for words in OLD: self.assertNotIn(words, text)
        self.assertIn('Decision: Refunds go through the queue\nReason: the web request timed out\n', text)
        self.assertIn('The export is JSON', text); self.assertIn('Amounts are decimal strings', text)

    def test_the_pr_notes_give_each_decision_only_its_own_reason(self):
        self.replace(); text = core.pr_notes(self.root, 'T-1')['markdown']
        for words in OLD: self.assertNotIn(words, text)
        self.assertIn('- Refunds go through the queue\n  - Why: the web request timed out\n- Amounts', text); self.assertEqual(text.count('Why:'), 1)

    def test_the_record_keeps_every_word(self):
        self.replace(); text = self.path.read_text(encoding='utf-8')
        for words in (*OLD, 'Amounts are integer cents', 'The export is CSV'): self.assertIn(words, text)

    def test_a_note_that_only_begins_with_the_word_replaced_stays(self):
        self.write('Replaced the old parser with our own one.\nReason: it was slow\nDecision: Keep the parser small\n'); text = core.brief(self.root, 'T-1')
        self.assertIn('Replaced the old parser with our own one.\nReason: it was slow\n', text)

    def test_what_follows_the_reason_of_a_replaced_decision_stays(self):
        self.assertEqual(core.drop_replaced('Replaced 2026-12-24 by: B | was: A\nReason: old\n\nReason: old too\nA plain note.\nReason: of the note\n  goes on\nDecision: B'),
                         '\nA plain note.\nReason: of the note\n  goes on\nDecision: B')
