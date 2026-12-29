"""What somebody marks private in a task file is left out by every command that prints notes: `ws brief`, the text at session start, the lists and
`ws pr-notes`, whose text goes to other people. Also when a private part begins above the heading of a section."""
import json
import unittest

import test_marked_reading
from test_ws import Base
from ws import core, needs_you


class MarkedEverywhereTests(Base):
    def setUp(self):
        super().setUp(); self.path = core.existing_task_path(self.root, 'T-1')

    fill = test_marked_reading.MarkedReadingTests.fill
    cli = test_marked_reading.MarkedReadingTests.cli

    def pages(self):
        text, line = core.brief_and_summary(self.root, 'T-1')
        return {'brief': text, 'session line': line, 'task list': json.dumps(core.task_list(self.root)), 'unfinished': json.dumps(core.unfinished_tasks(self.root)),
                'needs-you': json.dumps(needs_you.items(self.root)), 'recap': core.recap(self.root)['markdown'], 'criteria': json.dumps(core.task_criteria(self.root, 'T-1')),
                'pr-notes': core.pr_notes(self.root, 'T-1', recorded_check=True)['markdown'], 'status': self.cli('status', '--text').stdout}

    def hidden(self, *words):
        for name, page in self.pages().items():
            for word in words: self.assertNotIn(word, page, name)

    def test_a_marked_line_is_on_no_page(self):
        core.claim(self.root, 'T-1', 'local')
        for status in ('in_progress', 'review', 'blocked'):
            text = core.set_meta(self.path.read_text(encoding='utf-8'), {'status': status, 'updated': core.now()}); self.path.write_text(text, encoding='utf-8')
            for line in test_marked_reading.MARKED:
                with self.subTest(line, status=status):
                    self.fill(Objective=f'Pay weekly\n{line}', Handoff=f'Decision: Use cents\n{line}\nDecision: Export as CSV', Do_not_redo=f'- Retry in a loop\n{line}',
                              Blockers=f'{line}\nThe key is missing', Next_action=f'{line}\nWrite the export', Acceptance_criteria='- [ ] The export opens\n- [ ] hiddenword signs #private', Checks=line)
                    self.hidden('hiddenword'); pages = self.pages()
                    for name, word in (('brief', 'The key is missing'), ('brief', 'Export as CSV'), ('task list', 'Write the export'), ('pr-notes', 'Retry in a loop'), ('pr-notes', 'Export as CSV'), ('criteria', '(private)')):
                        self.assertIn(word, pages[name], name)

    def test_only_marked_text_is_called_hidden_and_not_missing(self):
        core.claim(self.root, 'T-1', 'local'); self.fill(Next_action='Ask hiddenword #private')
        self.assertIn('Next action: Saved text hidden by private markers.', core.brief(self.root, 'T-1')); self.hidden('hiddenword')

    def test_a_marked_decision_keeps_the_numbers_of_the_others(self):
        self.fill(Handoff='\n'.join(['Decision: Use cents', 'Decision: pay hiddenword monthly #private', *(f'Decision: Rule {n} of the export stays as it was written in the first week' for n in range(3, 14))]))
        text = core.brief(self.root, 'T-1'); self.assertIn('[12] ', text); self.assertNotIn('hiddenword', text); self.assertNotIn('[2]', text)
        self.assertIn('Rule 12 ', next(line for line in text.splitlines() if line.startswith('[12] ')))

    def test_a_private_part_that_begins_above_the_heading_stays_out_of_pr_notes(self):
        self.fill(Checks='Run by hand\n<private>\nhiddenword', Do_not_redo='hiddenword: too dear\n- hiddenword twice', Failures='hiddenword slow\n</private>\nThe cache was stale')
        text = self.path.read_text(encoding='utf-8'); order = [text.index(f'## {name}') for name in ('Checks', 'Do not redo', 'Failures')]; self.assertEqual(order, sorted(order))
        page = core.pr_notes(self.root, 'T-1')['markdown']
        self.assertNotIn('hiddenword', page); self.assertNotIn('private>', page); self.assertIn('Run by hand', page)

    def test_a_save_that_joins_the_marks_of_such_a_part_shows_nothing_either(self):
        """The save takes the marks inside the part away, because the part around them hides the words: every page has to see that part."""
        core.claim(self.root, 'T-1', 'local')
        self.fill(Blockers='<private>hiddenword one', Do_not_redo='- plain words <private>hiddenword two</private>', Failures='</private>\nThe cache was stale')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Write the export'); self.assertIn('hiddenword two', self.path.read_text(encoding='utf-8')); self.hidden('hiddenword', 'plain words')

    def test_replaces_names_nothing_that_is_marked(self):
        core.claim(self.root, 'T-1', 'local')
        self.fill(Handoff='Decision: Use cents\nDecision: pay hiddenword monthly #private', Do_not_redo='- Retry in a loop\n- call hiddenword #private'); before = self.path.read_bytes()
        for words in ('nothing like it', 'hiddenword', '2'):
            with self.subTest(words):
                with self.assertRaises(core.WsError) as said: core.remember(self.root, 'new', 'T-1', replaces=words)
                self.assertEqual(str(said.exception).count('hiddenword'), int(words == 'hiddenword')); self.assertEqual(self.path.read_bytes(), before)  # only what was typed
        self.assertEqual(core.remember(self.root, 'Use whole cents', 'T-1', replaces='1')['replaced'], 'Use cents')

    def test_the_word_private_names_the_decision_that_says_it_and_no_hidden_one(self):
        core.claim(self.root, 'T-1', 'local'); self.fill(Handoff='Decision: Keep private keys out of the export\nDecision: pay hiddenword monthly #private')
        self.assertEqual(core.remember(self.root, 'Export no keys', 'T-1', replaces='private')['replaced'], 'Keep private keys out of the export')

    def test_a_marked_line_under_a_rejected_approach_is_not_taken_away_with_it(self):
        core.claim(self.root, 'T-1', 'local')
        for name in ('Failures', 'Do_not_redo'):
            self.fill(**{name: '- Pay hiddenword #private\n  redis was slow\n- tried memcached\n  /private hiddenword two\n- Retry in a loop'}); before = self.path.read_bytes()
            for words in ('redis', 'memcached'):
                with self.assertRaisesRegex(core.WsError, 'has words marked private; nothing saved') as said: core.remember(self.root, 'new', 'T-1', replaces=words)
                self.assertNotIn('hiddenword', str(said.exception)); self.assertEqual(self.path.read_bytes(), before)
            self.assertIn('Retry in a loop', core.remember(self.root, f'Retry twice, {name}', 'T-1', replaces='loop')['replaced']); self.assertEqual(self.path.read_text(encoding='utf-8').count('hiddenword'), 2)
            self.fill(**{name: ''})

    def test_replaces_names_nothing_under_a_part_without_an_end(self):
        core.claim(self.root, 'T-1', 'local'); self.fill(Findings='<private>note', Handoff='Decision: pay hiddenword monthly', Do_not_redo='- call hiddenword')
        with self.assertRaises(core.WsError) as said: core.remember(self.root, 'new', 'T-1', replaces='nothing like it')
        self.assertNotIn('hiddenword', str(said.exception))


if __name__ == '__main__':
    unittest.main()
