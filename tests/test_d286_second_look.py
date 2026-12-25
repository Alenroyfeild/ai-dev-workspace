"""Twelve fresh ordinary fictional records, expectations fixed before initial integration check."""
import datetime
import json
import os
import sys

from test_ws import Base
from testutil import run_ws
from ws import core, resume

CHAT = 'Chat context only (unverified)'
NO_CHECK = 'No check result recorded.'
CAPTURE_ONLY = 'Remembered: unverified chat · next not saved'


class SecondLookTests(Base):
    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'synthetic')
        os.chdir(self.root)

    def capture(self, said='Sort the invoice rows.', answer='Next step: write invoice test.', n=1):
        path = self.root / f'chat-{n}.jsonl'
        path.write_text('\n'.join(map(json.dumps, [
            {'type': 'user', 'message': {'content': said}},
            {'type': 'assistant', 'message': {'content': [
                {'type': 'tool_use', 'name': 'Read'}, {'type': 'text', 'text': answer}]}}])))
        self.assertTrue(core.capture_decisions(self.root, str(path)))

    def write_section(self, name, value):
        path = core.task_path(self.root, 'T-1')
        path.write_text(core.set_section(path.read_text(), name, value))

    def view(self, number, expected, chat, check, facts=(), *, prefix=False):
        path = core.task_path(self.root, 'T-1'); before = path.read_bytes()
        brief = core.brief(self.root, 'T-1')
        summary = core.memory_summary(self.root)
        words = len(resume.brief_with_commands(self.root, brief).split())
        print(json.dumps({'case': number, 'summary': summary, 'chat': CHAT in brief,
                          'no_check': NO_CHECK in brief, 'words': words, 'brief': brief}), flush=True)
        if prefix: self.assertTrue(summary.startswith(expected), summary)
        else: self.assertEqual(summary, expected)
        self.assertEqual(CHAT in brief, chat)
        if check is not None: self.assertEqual(NO_CHECK in brief, check)
        for fact in facts: self.assertIn(fact, brief)
        self.assertLessEqual(words, 280)
        self.assertEqual(path.read_bytes(), before)
        return brief

    def test_01_chat_only(self):
        self.capture()
        self.assertNotIn('See the task Handoff for captured constraint details.', self.view(1, CAPTURE_ONLY, True, True, ['write invoice test']))

    def test_02_chat_claim_is_not_a_recorded_check(self):
        self.capture(answer='All 30 tests passed. Next step: write invoice test.')
        text = self.view(2, CAPTURE_ONLY, True, True)
        self.assertNotIn('Last passing check:', text)

    def test_03_counted_chat_decision(self):
        self.capture('We decided: keep invoice rows in order.')
        self.view(3, 'Remembered: 1 decision (1 unverified)', True, True, ['keep invoice rows in order'])

    def test_04_handoff_and_chat(self):
        self.write_section('Handoff', 'Waiting for the invoice layout.')
        self.capture()
        self.view(4, 'Remembered: saved handoff, unverified chat · next not saved', False, True, ['Waiting for the invoice layout.'])

    def test_05_blocker_and_chat(self):
        self.write_section('Blockers', 'Waiting for the product answer.')
        self.capture()
        self.view(5, 'Remembered: saved blockers, unverified chat · next not saved', False, True, ['Waiting for the product answer.'])

    def test_06_rejected_approach_and_chat(self):
        self.write_section('Do not redo', 'Sorting formatted amounts lost numeric order.')
        self.capture()
        self.view(6, 'Remembered: saved rejected approach, unverified chat · next not saved', False, True, ['Sorting formatted amounts lost numeric order.'])

    def test_07_evidence_and_chat(self):
        self.write_section('Evidence', 'Reviewed three example invoices.')
        self.capture()
        self.view(7, 'Remembered: saved evidence, unverified chat · next not saved', False, True, ['Reviewed three example invoices.'])

    def test_08_recorded_check_and_chat(self):
        self.capture()
        check = run_ws('--workspace-root', self.root, 'check', '--', sys.executable, '-c', 'pass')
        self.assertEqual(check.returncode, 0, check.stderr)
        text = self.view(8, 'Remembered: saved evidence, unverified chat · next not saved', False, False, ['Check passed (exit 0)'], prefix=True)
        self.assertIn('pass', text)
        result = run_ws('--workspace-root', self.root, 'brief', '--hook',
                        input='{"hook_event_name":"SessionStart","source":"startup"}')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('recorded check', json.loads(result.stdout)['systemMessage'])

    def test_09_saved_next_and_chat(self):
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Write invoice test.')
        self.capture()
        self.view(9, 'Remembered: next: Write invoice test.', False, True, ['Write invoice test.'])

    def test_10_crowded_record(self):
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Write invoice test.')
        for n in range(3): core.remember(self.root, 'Decision ' + str(n) + ': ' + ' '.join(f'column{i}' for i in range(22)) + '.', 'T-1')
        for n in range(1, 6): self.capture(f'Please focus on row {n}.', n=n)
        self.view(10, 'Remembered: 3 decisions · next: Write invoice test.', False, None, ['Write invoice test.'])

    def test_11_aged_chat(self):
        self.capture()
        old = (datetime.datetime.fromisoformat(core.now()).date() - datetime.timedelta(days=30)).isoformat()
        path = core.task_path(self.root, 'T-1')
        path.write_text(path.read_text().replace('### Captured ' + core.now()[:10], '### Captured ' + old))
        self.view(11, CAPTURE_ONLY + ' · last saved 30 days ago', True, True)

    def test_12_no_capture(self):
        self.write_section('Blockers', 'Waiting for design review.')
        self.view(12, 'Remembered: saved blockers · next not saved', False, False, ['Waiting for design review.'])
