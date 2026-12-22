"""Session logs above 50 MB: capture reads the last 20 MB and keeps what it already saved."""
import contextlib
import io
import json
import os
from pathlib import Path
from unittest import mock
import test_closed_followup
from test_ws import Base
from ws import cli, core

SID = '33333333-3333-4333-8333-333333333333'
NOISE = (json.dumps({'type': 'progress', 'data': 'x' * (1024 * 1024)}) + '\n').encode()


def pad(path, megabytes):
    with path.open('ab') as stream:
        for _ in range(megabytes): stream.write(NOISE)


def add(path, rows, end='\n'):
    with path.open('ab') as stream:
        for row in rows: stream.write((json.dumps(row, ensure_ascii=False) + end).encode())


# Each holds "violet" once; six stops must leave one copy.
STORED_FORMS = ('Never remove the <!-- violet --> marker.', 'Never write &lt;!-- violet as text.',
                'We must keep &amp; and violet as they are.', 'We must keep the <b>violet</b> tag.',
                'We must keep &lt;b&gt; violet literal.', 'We must keep blue - green violet switching.',
                '- never drop the violet cache.')


def correction(text):
    return text if text.startswith('-') else 'Correction: ' + text


def step(number, sid=SID):
    return [{'type': 'assistant', 'sessionId': sid, 'message': {'content': [{'type': 'text', 'text': f'Step {number} is finished.'}]}}]


def turn(text, step='Next step: validate cobalt.', sid=SID):
    return [{'type': 'user', 'sessionId': sid, 'message': {'content': text}},
            {'type': 'assistant', 'sessionId': sid, 'message': {'content': [
                {'type': 'tool_use', 'id': 'r', 'name': 'Read', 'input': {}}, {'type': 'text', 'text': step}]}}]


class LargeLogTests(Base):
    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'synthetic')
        self.path = Path.home() / '.claude/projects/example' / (SID + '.jsonl')
        self.path.parent.mkdir(parents=True)
        self.path.write_bytes(b'')

    def capture(self, client='claude', sid=SID, path=None):
        return core.capture_decisions(self.root, str(path or self.path), client, None, sid)

    def saved(self):
        return core.task_read(self.root, 'T-1', ['Handoff'])['sections']['Handoff']

    def reason(self):
        return core.capture_health(self.root)['reason']

    def test_claude_log_above_the_limit_captures_from_the_tail(self):
        add(self.path, turn('Always use amber in the skipped part.'))
        pad(self.path, 51)
        add(self.path, turn('We must keep the violet cache.'))
        self.assertTrue(self.capture(), self.reason())
        self.assertIn('violet cache', self.saved())
        self.assertNotIn('amber', self.saved())

    def test_without_a_session_id(self):
        pad(self.path, 51)
        add(self.path, turn('We must keep the violet cache.'))
        self.assertTrue(self.capture(sid=None), self.reason())
        self.assertIn('violet cache', self.saved())

    def test_earlier_decisions_of_the_session_survive_the_limit(self):
        add(self.path, turn('We decided: always use amber buttons.'))
        self.assertTrue(self.capture())
        pad(self.path, 51)
        add(self.path, turn('Never delete the violet cache.'))
        self.assertTrue(self.capture(), self.reason())
        saved = self.saved()
        self.assertIn('amber buttons', saved); self.assertIn('violet cache', saved)
        self.assertLess(saved.index('amber buttons'), saved.index('violet cache'))
        self.assertEqual(saved.count('ws:captured:'), 1)
        pad(self.path, 21)  # both are now before the tail; a third stop must not drop or repeat them
        add(self.path, turn('Only ship the teal build.'))
        self.assertTrue(self.capture(), self.reason())
        saved = self.saved()
        for phrase in ('amber buttons', 'violet cache', 'teal build'): self.assertEqual(saved.count(phrase), 1, saved)

    def six_stops(self, text):
        pad(self.path, 51); add(self.path, turn(text))
        for number in range(6):
            add(self.path, step(number)); self.capture()
            self.assertEqual(self.saved().count('violet'), 1, (number, self.saved()))

    def test_stored_form_0(self): self.six_stops(STORED_FORMS[0])

    def test_stored_form_1(self): self.six_stops(STORED_FORMS[1])

    def test_stored_form_2(self): self.six_stops(STORED_FORMS[2])

    def test_stored_form_3(self): self.six_stops(STORED_FORMS[3])

    def test_stored_form_4(self): self.six_stops(STORED_FORMS[4])

    def test_stored_form_5(self): self.six_stops(STORED_FORMS[5])

    def test_stored_form_6(self): self.six_stops(STORED_FORMS[6])

    def test_merge_keeps_the_newest_within_the_word_budget(self):
        add(self.path, turn(' '.join(f'Always keep old rule number {i} in place.' for i in range(30))))
        self.assertTrue(self.capture())
        pad(self.path, 51)
        add(self.path, turn(' '.join(f'Always keep new rule number {i} in place.' for i in range(6))))
        self.assertTrue(self.capture(), self.reason())
        saved = self.saved()
        self.assertIn('new rule number 5', saved); self.assertIn('old rule number 29', saved)
        self.assertNotIn('old rule number 0 ', saved)
        lines = [line for line in saved.splitlines() if line.startswith('- ')]
        self.assertLessEqual(sum(len(line.split()) for line in lines), 95)

    def test_a_tail_without_a_decision_keeps_the_saved_ones(self):
        add(self.path, turn('We decided: always use amber buttons.'))
        self.assertTrue(self.capture())
        pad(self.path, 51)
        add(self.path, turn('Carry on.', step='Next step: run the teal check.'))
        self.assertTrue(self.capture(), self.reason())
        self.assertIn('amber buttons', self.saved()); self.assertIn('teal check', self.saved())

    def test_cut_multibyte_crlf_and_half_written_last_line(self):
        add(self.path, [{'type': 'progress', 'data': 'é☂' * (11 * 1024 * 1024)}], end='\r\n')  # the cut lands inside it
        pad(self.path, 31)
        add(self.path, turn('We must keep the café ☂ marker.'), end='\r\n')
        with self.path.open('ab') as stream: stream.write('{"type":"user","message":{"content":"Always é'.encode()[:-1])
        self.assertTrue(self.capture(), self.reason())
        self.assertIn('café ☂ marker', self.saved())

    def test_log_that_grows_while_being_read(self):
        pad(self.path, 51)
        add(self.path, turn('We must keep the violet cache.'))
        real = os.fstat
        def growing(fd):
            info = real(fd)
            if info.st_size > 50 * 1024 * 1024:
                with self.path.open('ab') as stream: stream.write(b'{"type":"progress"}\n')
            return info
        with mock.patch('os.fstat', side_effect=growing):
            self.assertTrue(self.capture(), self.reason())
        self.assertIn('violet cache', self.saved())

    def test_one_huge_line_has_no_usable_tail(self):
        add(self.path, [{'type': 'user', 'sessionId': SID, 'message': {'content': 'Always ' + 'y' * (51 * 1024 * 1024)}}])
        self.assertFalse(self.capture())
        self.assertEqual(self.reason(), 'transcript_too_large')
        add(self.path, turn('We must keep the violet cache.'))
        self.assertTrue(self.capture(), self.reason())

    def test_other_clients(self):
        step = 'Next step: validate cobalt.'
        rows = {
            'cursor': ([], [{'role': 'user', 'message': {'content': 'We must keep the violet cache.'}},
                            {'role': 'assistant', 'message': {'content': [{'type': 'tool_use', 'name': 'Read'}, {'type': 'text', 'text': step}]}}]),
            'gemini': ([], [{'id': '1', 'type': 'user', 'content': 'We must keep the violet cache.'},
                            {'id': '2', 'type': 'gemini', 'content': step, 'toolCalls': [{'name': 'read'}]}]),
            'vscode': ([{'type': 'session.start', 'data': {'version': 1, 'producer': 'copilot-agent'}}],
                       [{'type': 'user.message', 'data': {'content': 'We must keep the violet cache.'}},
                        {'type': 'assistant.message', 'data': {'content': step, 'toolRequests': [{'name': 'read'}]}}]),
            'codex': ([{'type': 'session_meta', 'payload': {'id': SID, 'timestamp': core.now()}}],
                      [{'type': 'response_item', 'payload': {'type': 'message', 'role': 'user', 'content': [{'type': 'input_text', 'text': 'We must keep the violet cache.'}]}},
                       {'type': 'response_item', 'payload': {'type': 'function_call', 'name': 'shell'}},
                       {'type': 'response_item', 'payload': {'type': 'message', 'role': 'assistant', 'content': [{'type': 'output_text', 'text': step}]}}]),
        }
        for client, (head, tail) in rows.items():
            with self.subTest(client=client):
                path = Path.home() / '.codex/sessions' / (client + '-' + SID + '.jsonl') if client == 'codex' else self.root / (client + '.jsonl')
                path.parent.mkdir(parents=True, exist_ok=True)
                add(path, head); pad(path, 51); add(path, tail)
                core.capture_decisions(self.root, str(path), client, None, SID)
                self.assertEqual(self.reason(), 'captured')

    def test_large_codex_session_is_verified_and_followed_by_cursor(self):
        path = Path.home() / '.codex/sessions' / ('rollout-' + SID + '.jsonl')
        path.parent.mkdir(parents=True)
        say = lambda text: [{'type': 'response_item', 'payload': {'type': 'message', 'role': 'user', 'content': [{'type': 'input_text', 'text': text}]}},
                            {'type': 'response_item', 'payload': {'type': 'function_call', 'name': 'shell'}}]
        add(path, [{'type': 'session_meta', 'payload': {'id': SID, 'timestamp': core.now()}}])
        pad(path, 51); add(path, say('We must keep the violet cache.'))
        self.assertTrue(self.capture('codex', path=path), self.reason())
        add(path, say('Always ship the teal build.'))
        core.codex_catchup(self.root, 'T-1')
        self.assertIn('teal build', self.saved())
        with path.open('r+b') as stream: stream.seek(5 * 1024 * 1024); stream.write(b'z')  # rewritten history
        add(path, say('Never use the rewritten one.'))
        core.codex_catchup(self.root, 'T-1')
        self.assertNotIn('rewritten one', self.saved())

    def stop(self, client='claude', event='Stop', path=None, sid=SID):
        payload = {'hook_event_name': event, 'session_id': sid, 'transcript_path': str(path or self.path)}
        output = io.StringIO()
        with mock.patch('sys.stdin', io.StringIO(json.dumps(payload))), contextlib.redirect_stdout(output):
            self.assertEqual(cli.main(['--workspace-root', str(self.root), 'nudge', '--hook', '--client', client]), 0)
        return output.getvalue()

    def test_a_skipped_capture_is_told_once_per_session_and_reason(self):
        core.release(self.root, 'T-1')
        self.path.write_text(json.dumps({'unsupported': 'x'}) + '\n')
        for client in ('claude', 'codex'):
            with self.subTest(client=client):
                sid = SID if client == 'claude' else SID.replace('3', '4')
                self.assertNotIn('did not capture', self.stop(client, 'PreCompact', sid=sid))
                first = json.loads(self.stop(client, sid=sid))
                self.assertIn('did not capture', first['systemMessage']); self.assertNotIn('decision', first)
                self.assertNotIn('did not capture', self.stop(client, sid=sid))
        self.assertIn('did not capture', self.stop(sid=SID.replace('3', '5')))
        self.assertIn('could not be read', self.stop(path=self.root / 'missing'))  # same session, another reason

    def test_quiet_reasons_say_nothing(self):
        self.path.write_text(json.dumps({'type': 'user', 'message': {'content': 'Only synthetic.'}}) + '\n')
        self.assertNotIn('did not capture', self.stop())
        self.assertEqual(self.reason(), 'no_work_or_memory')

    def test_failing_to_record_the_notice_keeps_the_hook_working(self):
        core.release(self.root, 'T-1')
        self.path.write_text(json.dumps({'unsupported': 'x'}) + '\n')
        original = core.atomic_write
        def write(target, text):
            if target.name == 'capture-told.json': raise PermissionError('synthetic')
            return original(target, text)
        with mock.patch.object(core, 'atomic_write', side_effect=write):
            self.assertIn('did not capture', self.stop())


class LargeClosedFollowupTests(test_closed_followup.ClosedFollowupTests):
    """Reuse the fixtures only; the parent's tests run in their own module."""

    def followup(self, task):
        return core.task_read(self.root, task, ['Follow-up after done'])['sections']['Follow-up after done']

    def large_claude(self):
        task, sid, source = self.claude_closed()
        rows = source.read_bytes()
        source.write_bytes(b''); pad(source, 51)
        with source.open('ab') as stream: stream.write(rows)
        return task, sid, source

    def test_large_claude_proof_and_followup(self):
        task, sid, source = self.large_claude()
        self.claude_append(source, sid, 'Correction: always use violet instead.')
        self.assertTrue(self.capture(task, sid, source, 'claude'), core.capture_health(self.root))
        pad(source, 21)
        self.claude_append(source, sid, 'Correction: never ship on Friday.')
        self.assertTrue(self.capture(task, sid, source, 'claude'), core.capture_health(self.root))
        self.assertIn('violet', self.followup(task)); self.assertIn('Friday', self.followup(task))

    def six_stops(self, text):
        task, sid, source = self.large_claude()
        self.claude_append(source, sid, text)
        self.capture(task, sid, source, 'claude')
        pad(source, 21)  # the stored item is now before the tail, so it is carried over ...
        self.claude_append(source, sid, text)  # ... and the same words are also in the new tail
        for number in range(6):
            add(source, step(number, sid)); self.capture(task, sid, source, 'claude')
            self.assertEqual(self.followup(task).count('violet'), 1, (number, self.followup(task)))

    def test_followup_stored_form_0(self): self.six_stops(correction(STORED_FORMS[0]))

    def test_followup_stored_form_1(self): self.six_stops(correction(STORED_FORMS[1]))

    def test_followup_stored_form_2(self): self.six_stops(correction(STORED_FORMS[2]))

    def test_followup_stored_form_3(self): self.six_stops(correction(STORED_FORMS[3]))

    def test_followup_stored_form_4(self): self.six_stops(correction(STORED_FORMS[4]))

    def test_followup_stored_form_5(self): self.six_stops(correction(STORED_FORMS[5]))

    def test_followup_stored_form_6(self): self.six_stops(correction(STORED_FORMS[6]))

    def test_followup_long_dashed_item(self):
        self.six_stops('We must keep violet - ' + ' - '.join(f'part {i}' for i in range(60)) + '.')

    def test_large_claude_proof_still_reads_the_skipped_part(self):
        task, sid, source = self.large_claude()
        rows = source.read_bytes()
        source.write_bytes(b''); add(source, turn('x', sid=SID))  # another session's entries, far before the tail
        with source.open('ab') as stream: stream.write(rows)
        self.claude_append(source, sid, 'Correction: always use violet instead.')
        self.assertFalse(self.capture(task, sid, source, 'claude'))
        self.assertEqual(core.capture_health(self.root)['reason'], 'no_local_claim')

    def test_large_codex_closed_followup_keeps_its_prefix_check(self):
        self.git('branch', '-M', 'main')
        task, sid = 'CASE-7', '00000000-0000-4000-8000-000000000007'
        source = self.home / '.codex/sessions' / ('rollout-' + sid + '.jsonl')
        source.parent.mkdir(parents=True, exist_ok=True)
        add(source, [{'type': 'session_meta', 'payload': {'id': sid, 'timestamp': core.now()}}]); pad(source, 51)
        core.task_new(self.root, task, 'Large rollout', repo=str(self.root))
        core.claim(self.root, task, 'fixture')
        core.checkpoint(self.root, task, 'in_progress', 'Inspect')
        test_closed_followup.assist.observe(self.root, {'hook_event_name': 'SessionStart', 'session_id': sid, 'cwd': str(self.root)})
        with mock.patch.dict(os.environ, CODEX_THREAD_ID=sid):
            core.checkpoint(self.root, task, 'done', 'Stop.')
        self.append(source, 'Correction: always use violet instead.')
        self.assertTrue(self.capture(task, sid, source), core.capture_health(self.root))
        self.assertIn('violet', self.followup(task))
        with source.open('r+b') as stream: stream.seek(5 * 1024 * 1024); stream.write(b'z')
        self.append(source, 'Correction: never ship on Friday.')
        self.assertFalse(self.capture(task, sid, source))
        self.assertNotIn('Friday', self.followup(task))


for _name in [n for n in dir(test_closed_followup.ClosedFollowupTests) if n.startswith('test_')]:
    if _name not in LargeClosedFollowupTests.__dict__: setattr(LargeClosedFollowupTests, _name, None)
