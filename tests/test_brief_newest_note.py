"""What was saved last in the Handoff stands in the brief, in whatever words, and nothing leaves it without a word."""
import json
import random
import re
from unittest import mock

from test_ws import Base
from ws import core, resume

LONG = 'the cart lives in Postgres in the table cart_lines, because Redis lost the carts of two days when the machine was started again, and the old keys may be read until the end of the month but never written'
NOTE = ('The import runs until Friday: do not touch the table cart_lines before that, it destroys the orders of the week. The new column has no default yet, '
        'so every insert without it fails on the test database, but not on the laptop.')
FOUR = ['the cart lives in Redis because the sessions live there already and nobody wants a second store',
        'prices are shown with tax and never without it, on every page and in every mail of the shop',
        'guests may order without an account but they must confirm the address by mail before the order is sent',
        'refunds go through the queue and are not sent inside the web request, because the bank answers slowly']
STEP = 'Write the test for the cart.'


class NewestNoteTests(Base):
    def setUp(self):
        super().setUp(); core.claim(self.root, 'T-1', 'synthetic'); self.save(); self.count = 0

    def save(self, step=STEP, **notes): core.checkpoint(self.root, 'T-1', 'in_progress', step, notes=notes)

    def hand(self, *lines):
        """The Handoff as a person writes it in an editor."""
        path = core.task_path(self.root, 'T-1'); path.write_text(core.set_section(path.read_text(encoding='utf-8'), 'Handoff', '\n'.join(lines)), encoding='utf-8')

    def brief(self):
        text = core.brief(self.root, 'T-1'); self.assertLess(len(resume.brief_with_commands(self.root, text).split()), core.BRIEF_TOTAL_WORDS); return text

    def flat(self): return ' '.join(self.brief().split())

    def session(self, *said, day=None):
        self.count += 1; path = self.root / f'session-{self.count}.jsonl'
        entries = [{'type': 'user', 'message': {'content': text}} for text in said]
        entries.append({'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'name': 'Edit'}, {'type': 'text', 'text': 'Changed one file.'}]}})
        path.write_text('\n'.join(map(json.dumps, entries)), encoding='utf-8')
        with mock.patch.object(core, 'now', lambda: day + 'T10:00:00+00:00') if day else mock.patch.dict({}): self.assertTrue(core.capture_decisions(self.root, str(path), 'claude'))

    def test_a_note_after_a_long_decision_stands_whole_beside_it(self):
        core.remember(self.root, LONG, 'T-1'); self.save(Handoff=NOTE); text = self.flat()
        self.assertIn(NOTE, text); self.assertIn('Decision: ' + LONG, text)

    def test_the_newest_entry_stands_there_however_it_is_written(self):
        for newest in ('**Decision:** the cart lives in Postgres, Redis is switched off', '- **Decision:** the cart lives in Postgres, Redis is switched off', 'DECISION: the cart lives in Postgres, Redis is switched off',
                       '### Decision\nThe cart lives in Postgres, Redis is switched off', '### Decision\n\nThe cart lives in Postgres, Redis is switched off', '2026-12-24 Decision: the cart lives in Postgres, Redis is switched off',
                       'Since today the cart lives in Postgres, Redis is switched off. Do not start it again.', 'What changed:\n- the cart lives in Postgres, Redis is switched off\n- the old keys stay'):
            with self.subTest(newest):
                self.hand(*('Decision: ' + one for one in FOUR), newest); text = self.flat(); self.assertIn(' '.join(newest.split()), text); self.assertIn('Decision: ' + FOUR[-1], text)

    def test_a_note_that_does_not_fit_is_named_with_the_way_to_it(self):
        many = [f'Note {n}: ' + ' '.join(f'word{n}x{i}' for i in range(30)) + '.' for n in range(12)]; four = ['Decision: ' + one for one in FOUR]
        self.hand(many[0], '', many[1], '', *four); text = self.brief()
        for line in four: self.assertIn(line, text)  # the decisions come first; the notes get the room that is left
        self.assertIn('[note] ' + many[1], text); self.assertIn('[note] ' + many[0], text); self.assertNotIn('--section Handoff', text)
        self.hand('\n\n'.join(many), *four); text = self.brief(); shown = text.count('[note] '); self.assertGreater(shown, 0)
        for line in four: self.assertIn(line, text)
        self.assertIn(f'(+{12 - shown} notes: ws task show T-1 --section Handoff)', text); self.assertIn('[note] ' + many[-1], text)

    def test_a_long_newest_note_is_cut_and_the_newest_decision_stays_whole(self):
        core.remember(self.root, LONG, 'T-1'); self.save(Handoff=' '.join(f'word{n}' for n in range(200)) + '.', **{'Do not redo': ' '.join(f'tried{n}' for n in range(90))}); text = self.flat()
        self.assertIn('Explicit Handoff (saved task record): word0 word1 ', text); self.assertIn('Decision: ' + LONG, text); self.assertIn('[truncated: see task record]', text)

    def test_the_second_line_of_a_decision_belongs_to_it(self):
        nightly = 'Decision: delete the orders of the test shop every night\n  except the orders of March, which the tax office still needs'
        for place in ('last', 'first', 'with a reason'):
            with self.subTest(place):
                rest = ['Decision: ' + one for one in FOUR]; self.hand(*({'last': [*rest, nightly], 'first': [nightly, *rest], 'with a reason': [*rest, nightly, 'Reason: they are many', '  and they are old']}[place])); text = self.flat()
                self.assertTrue(' '.join(nightly.split()) in text or 'delete the orders of the test shop…' in text, text)
                if place != 'first': self.assertIn(' '.join(nightly.split()), text)

    def test_nothing_leaves_the_brief_without_a_word(self):
        """Mixed records: every entry stands there whole, or the brief says that something is left out; of the newest one at least the beginning is there."""
        dice, goods = random.Random(7), ('cart', 'mail', 'price', 'queue', 'store', 'tax'); words = lambda n, mark: ' '.join(f'{dice.choice(goods)}{mark if i % 4 == 0 else ""}' for i in range(n)); flat = lambda text: ' '.join(text.split()).removeprefix('- ')
        for turn in range(60):
            entries, lines = [], []
            for n in range(dice.randint(1, 8)):
                kind, body = dice.choice(['Decision: ', 'Decision: ', '- Decision: ', 'Decided: ', '**Decision:** ', '', '### Part\n\n', 'Notes:\n- ']), words(dice.choice([4, 9, 20, 45, 90]), f'q{n}q')
                entries.append(kind + body + ('\n  except ' + words(4, f'q{n}q') if kind == 'Decision: ' and dice.random() < .3 else '')); lines += [entries[-1]] if kind.endswith(('ed: ', 'on: ')) else ['', entries[-1], '']
            self.hand(*lines); self.save(words(dice.choice([5, 20, 55]), 'n') + '.', Blockers=words(dice.choice([5, 60]), 'b') + '.'); text = self.brief(); shown = flat(text)
            with self.subTest(turn=turn):
                if any(flat(entry) not in shown for entry in entries): self.assertRegex(text, r'older items: ws task show|notes?: ws task show|\[truncated: ')
                self.assertIn(' '.join(flat(entries[-1]).split()[:4]), shown)
                for entry in entries:
                    first, _, more = entry.partition('\n  except ')
                    if more: self.assertNotRegex(shown, re.escape(flat(first)) + r'(?! except|…)')

    def test_private_and_imported_text_is_no_note(self):
        self.hand('### Imported 2026-12-20 (unverified)', '- A line of another tool.', '<!-- /ws:imported -->', '', '<private>', 'The shop is for sale.', '', 'Nobody knows it yet.', '</private>', *('Decision: ' + one for one in FOUR)); text = self.brief()
        self.assertNotIn('for sale', text); self.assertNotIn('Nobody knows', text); self.assertNotIn('[note]', text); self.assertNotIn('--section Handoff', text)

    def test_a_replaced_decision_does_not_come_back_as_a_spoken_one(self):
        for wide in (False, True):
            with self.subTest(wide=wide):
                self.tearDown(); self.setUp(); core.remember(self.root, 'the cart lives in Redis', 'T-1'); self.session('Decided: the cart lives in Redis.')
                core.remember(self.root, 'the cart lives in Postgres', 'T-1', replaces='Redis'); self.session('Please correct the cart, thanks. Always run the linter.')
                if wide: core.remember(self.root, LONG.replace('Redis', 'the old store'), 'T-1')
                self.assertNotIn('Redis', self.brief()); self.session('Decided: the header is blue.'); text = self.brief()
                self.assertNotIn('Redis', text); self.assertIn('the header is blue', text); self.assertIn('the cart lives in Postgres', text)

    def test_what_was_said_again_on_a_later_day_is_shown(self):
        core.remember(self.root, 'the cart lives in Redis', 'T-1'); core.remember(self.root, 'the cart lives in Postgres', 'T-1', replaces='Redis')
        self.session('Decided: the cart lives in Redis.', day='2099-01-01'); self.assertIn('Decided: the cart lives in Redis.', self.brief())
        self.session('Decided: the header is blue.', day='2099-01-02'); text = self.brief(); self.assertIn('the cart lives in Redis', text); self.assertIn('the header is blue', text)

    def test_the_number_in_the_brief_is_the_number_for_replaces(self):
        self.hand('- Decision: the shop only sells in euro, prices are shown with tax on every page and in every mail', 'Decided: ' + FOUR[1], 'A plain note.', *('Decision: ' + one for one in (FOUR[0], FOUR[2], FOUR[3])))
        self.session('Decided: the header is blue.'); shown = next(line for line in self.brief().splitlines() if 'the cart lives in Redis' in line); number = shown.split(']')[0].lstrip('['); self.assertEqual(number, '3')
        with self.assertRaisesRegex(core.WsError, r'matches no decision.* 1\. the shop only sells .* 2\. prices are .* 3\. the cart .* 4\. guests .* 5\. refunds '): core.remember(self.root, 'x is y', 'T-1', replaces='6')
        core.remember(self.root, 'the cart lives in Postgres', 'T-1', replaces=number); body = core.section(core.task_read(self.root, 'T-1')['text'], 'Handoff')
        self.assertIn(' | was: ' + FOUR[0], body); self.assertIn('Decision: ' + FOUR[2], body); self.assertNotIn('Redis', self.brief())
        core.remember(self.root, 'the shop sells in euro and dollar', 'T-1', replaces='only sells in euro'); self.assertNotIn('only sells in euro', self.brief())
        self.assertIn(core.task_item(self.root, 'T-1', 2), ['Decision: ' + FOUR[2]])

    def test_a_long_blocker_is_cut_and_not_gone(self):
        blocker = ('Do not run the migration yet: the owner of the live database must first make a copy and say yes in writing, because the last run deleted the orders of two days. '
                   'The test database is free to use, but its data is old, and the import job must be stopped before anybody touches it again this month.')
        step = ' '.join(['Run the migration on the live database, then', *(f'step{n}' for n in range(50))]) + '.'
        for one in FOUR: core.remember(self.root, one, 'T-1')
        self.save(step, Blockers=blocker); text = self.brief()
        self.assertRegex(text, r'(?m)^Blockers: Do not run the migration yet: the owner .*\[…\]'); self.assertIn('Next action: Run the migration', text); self.assertIn('[truncated: see task record]', text)
        self.save(step, Blockers='Wait for the owner.'); self.assertIn('Blockers: Wait for the owner.', self.brief())
        self.save(step, Blockers=' '.join(f'reason{n}' for n in range(100))); text = self.brief(); self.assertIn('Blockers: reason0', text); self.assertIn('step49', text)  # it leaves the next step its room

    def test_the_tools_and_resume_name_the_newest_decision_before_older_ones(self):
        newest = ('the cart does not live in Redis any more but in Postgres, in the table cart_lines, because Redis lost the carts of two days when the machine was started again; '
                  'the old keys may be read until the end of the month, and after that nobody may read or write them, also not the report')
        for one in ('the cart lives in Redis', 'prices are shown with tax', 'guests may order without an account', newest): core.remember(self.root, one, 'T-1')
        self.session('Only look at the tests of the cart.')
        for room in (1600, 400, 200):
            with self.subTest(room=room):
                shown = resume._latest(core.section(core.task_read(self.root, 'T-1')['text'], 'Handoff'), room); self.assertLessEqual(len(shown), room)
                if 'Decision: the cart lives in Redis' in shown: self.assertIn('Decision: ' + newest, shown)
                if room > 200: self.assertIn('Decision: the cart does not live in Redis any more', shown)
