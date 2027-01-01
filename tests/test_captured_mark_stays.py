"""Somebody marks a line private in what `ws` saved from the running chat. The chat knows nothing of the mark, so the next answer must not bring the line back without it."""
import json
import time

from test_ws import Base
from ws import core


class CapturedMarkStaysTests(Base):
    SAID = ('We must pay Hiddenword monthly.', 'We must keep invoices for ten years.', 'We must never round the total.')

    def setUp(self):
        super().setUp(); core.claim(self.root, 'T-1', 'synthetic'); self.path = core.existing_task_path(self.root, 'T-1')
        self.chat = self.root / 'chat.jsonl'; self.said = []; self.empty = self.path.read_text(encoding='utf-8'); self.answer(*self.SAID[:2])

    def answer(self, *words):
        self.said += words
        lines = [{'type': 'user', 'message': {'content': one}} for one in self.said]
        lines.append({'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'name': 'Edit', 'input': {'file_path': 'a.py'}}, {'type': 'text', 'text': 'Next action: write the export'}]}})
        self.chat.write_text(''.join(json.dumps(line) + '\n' for line in lines), encoding='utf-8')
        core.capture_decisions(self.root, str(self.chat), task_id='T-1')

    def answer_step(self, step):
        rows = [{'type': 'user', 'message': {'content': one}} for one in self.said]
        rows.append({'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'name': 'Edit', 'input': {'file_path': 'a.py'}}, {'type': 'text', 'text': f'Next action: {step}'}]}})
        self.chat.write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8'); core.capture_decisions(self.root, str(self.chat), task_id='T-1')

    def change(self, old, new):
        text = self.path.read_text(encoding='utf-8'); self.assertEqual(text.count(old), 1, text); self.path.write_text(text.replace(old, new), encoding='utf-8')

    def line(self, word):
        return next(line for line in self.path.read_text(encoding='utf-8').splitlines() if word in line and line.startswith('- '))

    def lines(self):
        return [line for line in self.path.read_text(encoding='utf-8').splitlines() if line.startswith('- ')]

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

    def test_a_line_cut_very_short_hides_its_own_sentence_only(self):
        """`We must […] in the office.` fits many sentences; its place in the block tells which one it was."""
        for words in range(78, 90):
            with self.subTest(words):
                self.said = []; self.answer('We must keep the Hiddenword list away from everybody in the office.', ' '.join(['We must always'] + ['check'] * (words - 4) + ['twice.']))
                line = next((line for line in self.lines() if '[…]' in line or line in ('- in the office.', '- office.')), None)
                if line is None: continue
                self.change(line, line + ' #private'); self.answer('We must never ship without a second reviewer in the office.')
                self.assertIn('- We must never ship without a second reviewer in the office.', self.lines()); self.assertIn(line + ' #private', self.lines())
                self.assertNotIn('Hiddenword', ''.join(self.lines())); self.chat = self.root / f'other-{words}.jsonl'; self.said = []
                self.answer('We must ask first in the office.'); self.assertIn('- We must ask first in the office.', self.lines())  # a sentence of another chat has nothing to do with it
                self.chat = self.root / f'chat-{words}.jsonl'; self.path.write_text(self.empty, encoding='utf-8')

    def test_a_marked_sentence_stays_hidden_when_only_its_last_words_would_fit(self):
        for words in range(80, 95):
            with self.subTest(words):
                self.path.write_text(self.empty, encoding='utf-8'); self.said = []; self.answer(self.SAID[0]); line = self.line('Hiddenword'); self.change(line, line + ' #private')
                self.answer(' '.join(['We must always'] + ['check'] * (words - 4) + ['twice.'])); self.assertEqual([one for one in self.lines() if 'monthly' in one], [line + ' #private'])

    def test_what_nobody_marked_stays_beside_a_similar_marked_sentence(self):
        for marked, other in (('We must never log the Hiddenword in the debug file.', 'We must keep notes next to the debug file.'), ('Never show the Hiddenword, decided.', 'Always use UTC, decided.'), ('We must pay Hiddenword monthly.', 'We must pay Hiddenworld monthly.')):
            with self.subTest(other):
                self.path.write_text(self.empty, encoding='utf-8'); self.said = []; self.answer(marked, other); line = f'- {marked}'; self.change(line, line + ' #private')
                for more in ('We must use cents.', 'We must always ' + 'check ' * 60 + 'twice.', 'We must never guess.'): self.answer(more); self.assertIn(line + ' #private', self.lines()); self.assertNotIn(line, self.lines()); self.assertIn(f'- {other}', self.lines())

    def test_a_private_part_that_ends_after_the_block_stays_open(self):
        """An opener without its end hides everything below it, also the notes below the block."""
        line = self.line('invoices'); self.change(line, f'<private>\n{line}'); end = '<!-- /ws:captured -->\n'; self.change(end, end + '\nHiddenword by hand\n'); hand = self.path.read_text(encoding='utf-8').split(end)[1]
        for said in (self.SAID[2], 'We must use cents.'):
            self.answer(said); text = self.path.read_text(encoding='utf-8'); self.assertEqual(text.split(end)[1], hand); self.assertIn(f'{line} #private', self.lines()); self.assertIn(f'- {said}', self.lines())
            shown = core.task_read(self.root, 'T-1', shown=True)['text']; self.assertNotIn('by hand', shown); self.assertNotIn('invoices', shown); self.assertIn(said, shown)
        before = self.path.read_bytes(); self.answer(); self.assertEqual(self.path.read_bytes(), before)

    def test_a_private_part_that_ends_in_the_block_ends_there(self):
        marker = '<!-- ws:captured:'; line = self.line('Hiddenword'); self.change(marker, '<private>\nby hand\n' + marker); self.change(line, line + '\n</private>')
        for said in (self.SAID[2], 'We must use cents.'): self.answer(said); shown = self.check(); self.assertNotIn('by hand', shown); self.assertIn(said, core.task_read(self.root, 'T-1', shown=True)['text'])
        before = self.path.read_bytes(); self.answer(); self.assertEqual(self.path.read_bytes(), before)

    def test_many_similar_marked_lines_cost_no_time(self):
        self.path.write_text(self.empty, encoding='utf-8'); self.said = []; self.answer(*(f'We must always check `field --{n}` of the import file twice.' for n in range(200))); line = self.lines()[0]
        self.change(line, '\n'.join([*(f'- We must […] {n} of the import file twice. #private' for n in range(40)), line])); began = time.process_time(); self.answer('We must use cents.'); self.assertLess(time.process_time() - began, 8)  # it took 20 s
        self.assertEqual(sum('#private' in one for one in self.lines()), 40)

    def test_the_last_two_words_of_a_marked_sentence_hide_it(self):
        """0.6.0 saved such an end, below 3 words and without `[…]`; the line after it is shortened itself in the next answer."""
        self.path.write_text(self.empty, encoding='utf-8'); self.said = []; first = 'We must pay the vendor Hiddenword each month on time today, please.'; second = 'Never ' + ' '.join(f'word{n}' for n in range(50)) + ' today, please.'
        self.answer(first, second, 'We must ' + 'check ' * 34 + 'twice.'); self.assertNotIn('- today, please.', self.lines()); self.change('- Never word0', '- /private today, please.\n- Never word0')
        for said in ('We must use cents and nothing else.', 'We must never guess a rate for the export.'): self.answer(said); self.answer(); self.assertNotIn('Hiddenword', self.path.read_text(encoding='utf-8')); self.assertIn(f'- {said}', self.lines()); self.assertIn('- /private today, please.', self.lines())

    def test_a_mark_brings_no_older_sentence_up(self):
        """What stood too far back to be saved stays there, also when somebody marks the newer lines about the same thing."""
        self.path.write_text(self.empty, encoding='utf-8'); self.said = []; self.answer(*(f'We must never show plan number {n} to anybody outside of the team.' for n in range(20))); before = self.lines()
        text = self.path.read_text(encoding='utf-8')
        for line in before[-3:]: text = text.replace(line, line + ' #private')
        self.path.write_text(text, encoding='utf-8'); self.answer(); self.assertEqual(self.lines(), before[:-3] + [line + ' #private' for line in before[-3:]])

    def test_a_marked_last_word_of_the_assistant_stays_hidden_when_it_is_said_again(self):
        answer = self.answer_step; self.change('- We must pay Hiddenword monthly.\n', ''); self.said = [self.SAID[1]]; answer('call Hiddenword about the price')
        line = next(line for line in self.path.read_text(encoding='utf-8').splitlines() if 'Hiddenword' in line); self.change(line, line + ' #private')
        for step in ('write the export', 'call Hiddenword about the price', 'write the export', 'write the import'):
            with self.subTest(step): answer(step); self.check(); before = self.path.read_bytes(); core.capture_decisions(self.root, str(self.chat), task_id='T-1'); self.assertEqual(self.path.read_bytes(), before)
        self.assertIn('Last assistant summary / next step: Next action: write the import', self.path.read_text(encoding='utf-8'))

    def test_two_private_parts_that_end_in_the_block_both_end_there(self):
        marker = '<!-- ws:captured:'; line = self.line('Hiddenword'); self.change(marker, '<private>\n<private>\nby hand\n' + marker); self.change(line, line + '\n</private></private>')
        for said in (self.SAID[2], 'We must use cents.'): self.answer(said); shown = self.check(); self.assertNotIn('by hand', shown); self.assertIn(said, core.task_read(self.root, 'T-1', shown=True)['text'])

    def test_the_assistant_repeats_a_marked_sentence_as_its_last_word(self):
        """Whole, inside other words or longer than the limit of a next step; also when only your own line has the mark."""
        long = 'We must pay ' + 'very ' * 45 + 'Hiddenword to the landlord.'
        for name, said, steps in (('whole', self.SAID[0], (self.SAID[0],)), ('among other words', self.SAID[0], (f'write to them, {self.SAID[0].lower()}', f'{self.SAID[0]} Then the export.')), ('long', long, (long,))):
            for step in steps:
                with self.subTest(name, step=step[:30]):
                    self.path.write_text(self.empty, encoding='utf-8'); self.said = [said, self.SAID[1]]; self.answer_step(step); text = self.path.read_text(encoding='utf-8')
                    line = next(line for line in text.splitlines() if line.startswith('- We must pay')); self.path.write_text(text.replace(line + '\n', line + ' #private\n', 1), encoding='utf-8')
                    for again in (step, step, 'write the import', step, step):
                        self.answer_step(again); shown = core.brief(self.root) + core.task_read(self.root, 'T-1', shown=True)['text']; self.assertNotIn('Hiddenword', shown); self.assertIn('invoices', shown)
                        before = self.path.read_bytes(); core.capture_decisions(self.root, str(self.chat), task_id='T-1'); self.assertEqual(self.path.read_bytes(), before)

    def test_a_short_marked_sentence_in_every_last_word_adds_no_lines(self):
        for said in ('Never push Hiddenword!', 'Never Hiddenword.'):
            with self.subTest(said):
                self.path.write_text(self.empty, encoding='utf-8'); self.said = [said, self.SAID[1]]; self.answer_step('write the export'); self.change(f'- {said}\n', f'- {said} #private\n')
                for n in range(6): self.answer_step(f'fix part {n}; we {said[0].lower()}{said[1:-1]} before the review'); self.check(2)
                self.answer_step('write the import'); self.check(); self.assertEqual(self.lines(), [f'- {said} #private', f'- {self.SAID[1]}'])

    def test_a_marked_sentence_without_spaces_hides_a_last_word_that_goes_on(self):
        said = 'Decision: 每月支付Hiddenword给房东。'; self.path.write_text(self.empty, encoding='utf-8'); self.said = [said, self.SAID[1]]; self.answer_step('write the export'); self.change(f'- {said}\n', f'- {said} #private\n')
        self.answer_step('每月支付Hiddenword给房东，然后继续'); self.check(2); self.answer_step('write the import'); self.check()

    def test_a_marked_sentence_in_a_last_word_that_is_shortened_adds_no_lines(self):
        """The limit of a next step cuts the repeated sentence out; ws still knows that the mark on that line was its own."""
        filler = 'write the list of names for every vendor and branch ' * 4; self.path.write_text(self.empty, encoding='utf-8'); self.said = self.SAID[:2]; self.answer_step('write the export')
        self.change(f'- {self.SAID[0]}\n', f'- {self.SAID[0]} #private\n')
        for n in range(6): self.answer_step(f'part {n}: {filler}; {self.SAID[0].lower()[:-1]}; {filler}'); self.check(); self.assertIn('#private (ws: repeats a marked line)', self.path.read_text(encoding='utf-8'))
        self.assertEqual(self.lines(), [f'- {self.SAID[0]} #private', f'- {self.SAID[1]}'])

    def test_a_marked_next_step_stays_hidden_when_it_is_said_without_its_label(self):
        self.path.write_text(self.empty, encoding='utf-8'); self.said = [self.SAID[1]]; self.answer_step('call Hiddenword about the price'); self.change('call Hiddenword about the price\n', 'call Hiddenword about the price #private\n')
        for step in ('write the export', 'then I call Hiddenword about the price, and stop', 'write the import'):
            with self.subTest(step): self.answer_step(step); self.check(1 + ('Hiddenword' in step)); self.assertEqual(self.lines(), ['- Next action: call Hiddenword about the price #private', f'- {self.SAID[1]}'])
        rows = self.chat.read_text(encoding='utf-8').replace('Next action: write the import', 'Call Hiddenword about the price.'); self.chat.write_text(rows, encoding='utf-8')
        core.capture_decisions(self.root, str(self.chat), task_id='T-1'); self.check(2); self.answer_step('write the import'); self.check()

    def test_your_own_mark_beside_the_sign_of_ws_is_kept(self):
        mine, sign = f'- {self.SAID[0]}', ' #private (ws: repeats a marked line)'; last = f'Last assistant summary / next step: Next action: {self.SAID[0]}'
        for name, marked in (('at the start', f'/private {last}{sign}'), ('around it', f'<private>{last}{sign}</private>'), ('before the sign', f'{last} #private{sign}')):
            with self.subTest(name):
                self.path.write_text(self.empty, encoding='utf-8'); self.said = self.SAID[:2]; self.answer_step('write the export'); self.change(f'{mine}\n', f'{mine} #private\n'); self.answer_step(self.SAID[0]); self.check(2)
                self.change(last + sign, marked); self.change(f'{mine} #private\n', ''); self.said = self.SAID[1:2]
                for step in (self.SAID[0], 'write the import', self.SAID[0]): self.answer_step(step); self.check(1 if step != 'write the import' else self.path.read_text(encoding='utf-8').count('Hiddenword'))
