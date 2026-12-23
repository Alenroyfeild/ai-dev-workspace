import json
import unittest
from unittest import mock

from mcp import server
from test_ws import Base
from ws import core, resume


class ResumeParityTests(Base):
    """`ws resume` and the MCP brief must hold what the start text holds: rejected approaches, a changed check, what was left out."""

    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'synthetic')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Write the storage test.')

    def texts(self, task='T-1'):
        reply = server.handle(self.root, {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': 'brief', 'arguments': {'id': task}}})
        return {'resume': resume.build(self.root, task), 'mcp': json.loads(reply['result']['content'][0]['text']), 'brief': core.brief(self.root, task)}

    def note(self, task='T-1', **sections):
        core.checkpoint(self.root, task, 'in_progress', 'Write the storage test.', notes={k.replace('_', ' '): v for k, v in sections.items()})

    def line(self, text, start='Do not redo: '):
        return next((l for l in text.splitlines() if l.startswith(start)), '')

    def test_a_rejected_approach_is_in_all_three(self):
        self.note(Do_not_redo='the regex parser: it fails on quoted commas')
        self.note(Failures='npm test ran out of memory')
        for name, text in self.texts().items():
            with self.subTest(name):
                self.assertIn('the regex parser: it fails on quoted commas', text)
                self.assertIn('npm test ran out of memory', text)
        both = self.texts()
        self.assertEqual(self.line(both['resume']), self.line(both['mcp']))

    def test_nothing_rejected_means_no_line(self):
        for name in ('resume', 'mcp'): self.assertEqual(self.line(self.texts()[name]), '', name)

    def test_many_rejected_approaches_are_counted(self):
        for n in range(40): self.note(Do_not_redo=f'way number {n} with the green form lost {n} rows in the import')
        for name in ('resume', 'mcp'):
            line = self.line(self.texts()[name])
            shown = line.count('way number')
            self.assertGreaterEqual(shown, 1, name)
            self.assertIn(f"+{40 - shown} more in the task's Do not redo/Failures", line)

    def test_private_and_secret_text_stays_out(self):
        self.note(Do_not_redo='the old host <private>HIDDEN_CANARY</private> password=hunter2secret')
        for text in self.texts().values():
            self.assertNotIn('HIDDEN_CANARY', text); self.assertNotIn('hunter2secret', text)

    def test_another_task_keeps_its_own(self):
        core.task_new(self.root, 'T-2', 'Other work', branch='other')
        self.note(Do_not_redo='the regex parser')
        for name in ('resume', 'mcp'): self.assertNotIn('regex parser', self.texts('T-2')[name])

    def test_older_decisions_that_do_not_fit_are_counted(self):
        for n in range(9): core.remember(self.root, f'Decision number {n}: keep module {n} on the blue form because the green one lost {n} rows in the import', task_id='T-1')
        for name in ('resume', 'mcp'):
            text = self.texts()[name]
            shown = sum(f'Decision number {n}:' in text for n in range(9))
            self.assertIn('Decision number 8:', text)
            self.assertIn(f'(+{9 - shown} more decisions: ', text)
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Write the storage test.')
        path = core.task_path(self.root, 'T-1')
        path.write_text(core.set_section(path.read_text(encoding='utf-8'), 'Handoff', 'Decision: use A\nDecision: use A and B'), encoding='utf-8')
        self.assertNotIn('more decision', self.texts()['resume'])

    def full(self, fresh):
        """A record that needs more room than the page has, with this line about the last check."""
        self.note(Do_not_redo='the regex parser: it fails on quoted commas', Handoff='Decision: ' + 'h ' * 3000, Evidence='e ' * 3000, Blockers='b ' * 3000)
        core.checkpoint(self.root, 'T-1', 'in_progress', "' " * 199 + 'x')
        notices = [{'message': 'm ' * 3000, 'suggest': 's ' * 3000} for _ in range(3)]
        with mock.patch.object(core, '_check_freshness', return_value=fresh), mock.patch.object(resume, '_visible_lessons', return_value=['l ' * 300] * 5):
            return resume.build(self.root, 'T-1', notices=notices)

    def test_a_full_page_keeps_the_check_warning_and_the_rejected_approach(self):
        for fresh in ('Last passing check: npm test at 1234567, 1 commit and 2 files changed since; rerun before relying on it.',
                      'Last passing check: npm test at 1234567, still current.'):
            text = self.full(fresh)
            self.assertLessEqual(len(text), resume.MAX_CHARS)
            self.assertIn(fresh, text.splitlines())
            self.assertIn('the regex parser: it fails on quoted commas', text)

    def test_with_no_room_at_all_a_short_warning_stays(self):
        rule = [('Standing rule:', 'r' * 199, 40)]
        seen = set()
        for rules in range(12):
            for fresh, short in (('Last passing check: npm test at 1234567, freshness unknown (another checkout); rerun before relying on it.', 'Last passing check: rerun before relying on it.'),
                                 ('Last passing check: echo still current. at 1234567, the files now differ from the ones it tested; rerun before relying on it.', 'Last passing check: rerun before relying on it.'),
                                 ('Last passing check: npm test at 1234567, still current.', 'Last passing check: still current.')):
                with mock.patch.object(core, '_user_standing_fields', return_value=rule * rules):
                    try: text = self.full(fresh)
                    except core.WsError: seen.add('refused'); continue
                lines = text.splitlines()
                self.assertLessEqual(len(text), resume.MAX_CHARS)
                self.assertTrue(fresh in lines or short in lines, text)
                self.assertTrue(self.line(text), text)
                seen.add('whole' if fresh in lines else 'short')
        self.assertEqual(seen, {'whole', 'short', 'refused'})


if __name__ == '__main__': unittest.main()
