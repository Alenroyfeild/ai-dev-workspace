import re

from test_ws import Base
from ws import core, resume


class OlderDecisionsTests(Base):
    """The index of older decisions: complete while there is room, never over the limit of the brief."""

    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'synthetic')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Add the totals line.')

    def brief(self, *decisions):
        for text in decisions: core.remember(self.root, text, 'T-1')
        return core.brief(self.root, 'T-1')

    def test_older_decisions_are_complete_while_there_is_room(self):
        brief = self.brief('The date column of the export uses the dotted day.month.year form that finance calls style K7, not ISO.',
                           'Leave the old sync file alone even if it looks unused. The nightly job RX-58 still imports it.',
                           'Do not lower the retry delay in the mailer. The mail provider blocks us when it goes under 90 seconds.',
                           'An empty region variable falls back to the value in the file because the hosts in pool ZK7 leave it empty.',
                           'The missing file warning starts with the code CFG-62.')
        for mark in ('style K7, not ISO.', 'RX-58 still imports it.', 'under 90 seconds.', 'pool ZK7 leave it empty.', 'CFG-62.'):
            self.assertIn(mark, brief)
        self.assertNotIn('…', brief)
        self.assertLess(len(resume.brief_with_commands(self.root, brief).split()), core.BRIEF_TOTAL_WORDS)

    def long_ones(self, count):
        return self.brief(*(f'D{n} ' + ' '.join(f'w{n}x{i}' for i in range(40)) + '.' for n in range(count)))

    def test_without_room_for_all_the_newest_cut_one_gets_the_rest(self):
        brief = self.long_ones(9)
        self.assertLess(len(resume.brief_with_commands(self.root, brief).split()), core.BRIEF_TOTAL_WORDS)
        index = re.findall(r'(?m)^\[\d+\] .*$', brief)
        self.assertEqual(len(index), 8)
        sizes = [len(line.split()) for line in index]
        self.assertEqual(sizes, sorted(sizes, reverse=True))  # newest first: whole while there is room, then the newest cut one
        cut = [n for n, line in enumerate(index) if line.endswith('…')]
        self.assertTrue(cut and cut == list(range(cut[0], 8)), index)
        self.assertGreater(sizes[cut[0]], sizes[-1])
        self.assertIn('(cut older items: ws task show T-1 --item N)', brief)

    def test_many_long_ones_keep_the_limit_and_the_count_of_the_rest(self):
        brief = self.long_ones(30)
        self.assertLess(len(resume.brief_with_commands(self.root, brief).split()), core.BRIEF_TOTAL_WORDS)
        shown = len(re.findall(r'(?m)^\[\d+\] ', brief))
        self.assertGreater(shown, 5)
        self.assertIn(f'(+{29 - shown} older items: ws task show T-1 --item N)', brief)

    def test_a_line_that_would_name_no_word_of_the_decision_is_counted_instead(self):
        long = 'because ' + ' '.join(f'word{i}' for i in range(45)) + '.'
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Open the report module, ' + ' '.join(f'step{i}' for i in range(28)),
                        notes={'Do not redo': '\n'.join(f'TRIED{n} the footer {long}' for n in range(6))})
        for size in range(1, 30):  # the room that is left differs by a word each time
            brief = self.brief(f'ROUND{size} at the line and not at the total {long}', 'Newest ' + ' '.join(f'n{i}' for i in range(size)))
            self.assertNotRegex(brief, r'(?m)^\[\d+\] (?:Decision:|Decision: \S+)…$')
            if size > 6: self.assertRegex(brief, r'\(\+\d+ older items: ws task show T-1 --item N\)')

    def test_a_short_first_sentence_says_that_more_follows(self):
        brief = self.brief(*(f'Keep part {n}. ' + ' '.join(f'w{n}x{i}' for i in range(40)) + '.' for n in range(12)))
        self.assertRegex(brief, r'(?m)^\[1?\d\] Decision: Keep part \d\.…$')

    def test_an_item_with_private_text_stays_out(self):
        token = 'ghp_' + 'c' * 36
        self.brief(*(f'Keep number {n} as it is in the list of the export and tell nobody about it.' for n in range(6)))
        path = core.task_path(self.root, 'T-1')
        text = path.read_text(encoding='utf-8')
        for n, hidden in ((0, f'use {token} there.'), (1, 'ask first. <private>secret plan</private> Done.')):
            before = f'Keep number {n} as it is in the list of the export and '
            self.assertIn(before + 'tell nobody about it.', text)
            text = text.replace(before + 'tell nobody about it.', before + hidden)
        path.write_text(text, encoding='utf-8')
        brief = core.brief(self.root, 'T-1')
        self.assertIn('Keep number 2 as it is in the list of the export and tell nobody about it.', brief)
        self.assertNotIn(token, brief); self.assertNotIn('secret plan', brief)

    def test_unverified_captured_text_stays_short(self):
        self.brief(*(f'Keep number {n} as it is in the list of the export and tell nobody about it.' for n in range(6)))
        path = core.task_path(self.root, 'T-1')
        text = path.read_text(encoding='utf-8')
        first = next(line for line in text.splitlines() if 'Keep number 0' in line)
        block = ('<!-- ws:captured:abc -->\n### Captured 2026-12-17 (unverified transcript)\nUser constraints:\n'
                 '- always run the slow tests twice before the long report is written down\n<!-- /ws:captured -->\n')
        path.write_text(text.replace(first, block + first, 1), encoding='utf-8')
        brief = core.brief(self.root, 'T-1')
        self.assertIn('[2] Decision: Keep number 0 as it is in the list of the export and tell nobody about it.', brief)
        self.assertRegex(brief, r'(?m)^\[1\] 2026-12-17 From chat \(unverified\): always run the slow tests twice before…$')
