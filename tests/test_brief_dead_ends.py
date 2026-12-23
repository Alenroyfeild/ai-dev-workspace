import re

from test_ws import Base
from mcp import server
from ws import core, resume


class DeadEndTests(Base):
    def test_do_not_redo_and_failures_reach_the_brief(self):
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Fix the upload.', notes={
            'Do not redo': '- Retrying the upload in a loop: the API rate-limits after 3 calls',
            'Failures': 'Switching to multipart: the server rejects it'})
        brief = core.brief(self.root)
        self.assertIn('Do not redo:', brief)
        self.assertIn('Retrying the upload in a loop: the API rate-limits after 3 calls', brief)
        self.assertIn('Switching to multipart: the server rejects it', brief)

    def test_empty_template_and_captured_text_add_nothing(self):
        self.assertNotIn('Do not redo:', core.brief(self.root))
        core.checkpoint(self.root, 'T-1', 'in_progress', 'x', notes={
            'Do not redo': '<!-- ws:captured:2026-10-16 -->\nguessed dead end\n<!-- /ws:captured -->'})
        brief = core.brief(self.root)
        self.assertNotIn('guessed dead end', brief)
        self.assertNotIn('Do not redo:', brief)

    def test_long_dead_ends_stay_within_the_brief_budget(self):
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Fix the upload.', notes={'Do not redo': 'tried approach number ' * 60})
        brief = core.brief(self.root)
        self.assertIn('Do not redo:', brief)
        self.assertLess(len(resume.brief_with_commands(self.root, brief).split()), core.BRIEF_TOTAL_WORDS)
        self.assertIn('Fix the upload.', brief)

    def test_mcp_checkpoint_can_save_a_dead_end(self):
        core.claim(self.root, 'T-1', 'synthetic')
        args = {'id': 'T-1', 'status': 'in_progress', 'next': 'Fix the upload.',
                'notes': {'Do not redo': 'Polling every second: it trips the rate limit'}}
        reply = server.handle(self.root, {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': 'checkpoint', 'arguments': args}})
        self.assertFalse(reply['result']['isError'], reply)
        self.assertIn('Polling every second', core.brief(self.root))

    def test_items_are_kept_whole_and_the_rest_are_counted(self):
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Fix the upload.', notes={
            'Do not redo': 'Never retry the upload in a loop; the API rate-limits after 3 calls.',
            'Failures': 'Multipart upload failed: the server rejects it with 415 and a long explanation ' + 'about content types and ' * 60 + 'more.'})
        brief = core.brief(self.root)
        self.assertIn('Never retry the upload in a loop; the API rate-limits after 3 calls.', brief)
        self.assertIn('(+1 more: ws task show T-1 --section Failures)', brief)
        self.assertNotIn('[…]', brief.split('Do not redo:')[1].split('\n')[0])

    def test_an_over_budget_first_item_is_pointed_to_not_cut(self):
        long_item = 'Rewriting the uploader as a streaming client ' + 'with extra retry and backoff layers ' * 45 + 'failed: it deadlocks.'
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Fix the upload.', notes={'Do not redo': long_item + '\n- Short one: fails too'})
        line = core.brief(self.root).split('Do not redo:')[1].split('\n')[0]
        self.assertNotIn('[…]', line)
        self.assertNotIn('streaming client', line)
        self.assertTrue(line.strip().startswith('Short one: fails too (+1 more: ws task show T-1 --section "Do not redo")'), line)
        core.task_new(self.root, 'T-2', 'Other upload', 'Synthetic')  # dead ends accumulate, so a lone item needs a fresh task
        core.checkpoint(self.root, 'T-2', 'in_progress', 'Fix the upload.', notes={'Do not redo': long_item, 'Failures': ''})
        line = core.brief(self.root, 'T-2').split('Do not redo:')[1].split('\n')[0]
        self.assertIn('1 saved; read before retrying: ws task show T-2 --section "Do not redo"', line)


class NewestDeadEndTests(Base):
    """When not all rejected approaches fit, the newest one is the one a new session must see."""
    OLD = 'Retrying the upload in a loop: the API limits us after three calls'
    MIDDLE = 'Rounding each line with floats: the total is off by one cent'
    NEW = 'Caching the tax table on disk: two workers wrote it at once'

    def note(self, text): core.checkpoint(self.root, 'T-1', 'in_progress', 'Fix the total.', notes={'Do not redo': text})

    LONG = ' and one more detail of it' * 40

    def line(self, text): return next(l for l in text.splitlines() if l.startswith('Do not redo: '))

    def test_the_newest_is_shown_and_the_older_ones_are_counted(self):
        for text in (self.OLD + self.LONG, self.MIDDLE, self.NEW): self.note(text)
        line = self.line(core.brief(self.root))
        self.assertIn(self.NEW, line)
        self.assertNotIn(self.OLD, line)
        self.assertIn('(+1 more: ws task show T-1 --section "Do not redo")', line)

    def test_resume_starts_with_the_newest_too(self):
        for n in range(40): self.note(f'way number {n} with the green form lost {n} rows in the import')
        self.assertTrue(self.line(resume.build(self.root, 'T-1')).startswith('Do not redo: way number 39 with'))

    def test_for_every_room_each_entry_is_shown_or_counted(self):
        """The list marks count as words in the whole text but not in the single entries: between the two sizes nothing is left out."""
        template = (core.KIT / 'template/vault/Templates/Task.md').read_text(encoding='utf-8'); where = core.rejected_where('T-1')
        for count in (1, 2, 11, 12, 13, 14, 20, 40):
            entries = [f'way number {n} lost all of its rows' for n in range(count)]; sections = {'Do not redo': '\n'.join('- ' + entry for entry in entries), 'Failures': ''}
            for room in range(9 * count + 20):
                with self.subTest(count=count, room=room):
                    text = core._dead_ends(sections, template, room, where); shown = sum(re.search(re.escape(entry) + r'(?!\w)', text) is not None for entry in entries)
                    rest = re.search(r'\(\+(\d+) more: |^(\d+) saved; ', text); self.assertEqual(shown + (int(rest[1] or rest[2]) if rest else 0), count, text)

    def test_an_entry_of_two_lines_stays_whole_and_counts_once(self):
        for text in (self.OLD + self.LONG, self.MIDDLE, '- Skip the global retry.\n  It repeats the failing request.'): self.note(text)
        line = self.line(core.brief(self.root))
        self.assertIn('Do not redo: Skip the global retry. It repeats the failing request.', line)
        self.assertIn('(+1 more', line)

    def test_what_was_rejected_stands_before_what_failed(self):
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Fix the total.', notes={'Do not redo': self.NEW, 'Failures': self.OLD})
        brief = core.brief(self.root)
        self.assertLess(brief.index(self.NEW), brief.index(self.OLD))

    def test_all_that_fit_keep_the_order_of_the_task(self):
        for text in ('Way one', 'Way two'): self.note(text)
        self.assertIn('- Way one\n- Way two', core.brief(self.root))
