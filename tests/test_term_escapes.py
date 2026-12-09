"""Raw terminal control sequences in saved or synced text never reach the terminal."""
import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from contextlib import redirect_stdout
from unittest import mock

from test_ws import Base
from testutil import run_ws
from ws import cli, core

OSC_TITLE = '\x1b]0;owned\x07'
OSC_CLIP = '\x1b]52;c;c2VjcmV0\x1b\\'
CSI = '\x1b[2J\x1b[31m'
EVIL = f'Fix it{OSC_TITLE}{OSC_CLIP}{CSI} now\x07\x08\r\x7f\x9b2J'
TOKEN = 'ghp_' + 'A1b2C3d4' * 5


def has_control(text):
    text = text.replace('\r\n', '\n')  # CRLF pairs are kept on purpose; a lone CR still counts
    return any(c in text for c in '\x1b\x07\x08\r\x7f\x9b\x9d')


class StripTests(Base):
    def test_whole_sequences_go_and_text_stays(self):
        self.assertEqual(core.strip_terminal(EVIL), 'Fix it now')
        self.assertEqual(core.strip_terminal('a\x1b]0;x\x07b\x1b]8;;http://h\x1b\\link\x1b]8;;\x1b\\'), 'ablink')
        self.assertEqual(core.strip_terminal('a\x1bPdata\x1b\\b\x1b_apc\x07c\x1b7d'), 'abcd')

    def test_unterminated_osc_does_not_swallow_later_text(self):
        self.assertEqual(core.strip_terminal('a\x1b]0;title\nsecond line\nthird'), 'a0;title\nsecond line\nthird')
        self.assertEqual(core.strip_terminal('tail\x1b'), 'tail')

    def test_clean_text_is_unchanged(self):
        text = 'line\ttab\nemoji \U0001f600 cjk 日本 é שלום العربية ‏'
        self.assertIs(core.strip_terminal(text), text)
        self.assertIs(core.printable(text), text)
        self.assertEqual(core.printable_tree({'a': [text, 1, None]}), {'a': [text, 1, None]})

    def test_crlf_pairs_stay_and_clean_text_is_not_redacted_again(self):
        text = 'one\r\ntwo ' + TOKEN[:8] + ' ' + 'x\r\n'
        self.assertIs(core.printable(text), text)
        self.assertEqual(core.printable('a\rb\r\nc'), 'ab\r\nc')
        self.assertEqual(core.printable_tree({'k': text}), {'k': text})

    def test_hostile_lines_are_stripped_in_linear_time(self):
        for text in ('\x9d' * 200000, '\x90' * 200000, '\x1b]' * 100000, '\x1b]' + 'a' * 200000, '\x9b1' * 100000, '\x1b[' * 100000):
            start = time.monotonic()
            core.strip_terminal(text)
            self.assertLess(time.monotonic() - start, 5, repr(text[:6]))

    def test_a_token_split_by_an_escape_is_redacted_after_stripping(self):
        split = TOKEN[:12] + '\x1b[0m' + TOKEN[12:]
        self.assertNotIn(TOKEN, core.printable('use ' + split))
        self.assertIn('[REDACTED]', core.printable('use ' + split))
        self.assertNotIn(TOKEN, json.dumps(core.printable_tree({'k': split})))


class OutputTests(Base):
    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'fixture')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Finish the release.')
        self.target = core.task_path(self.root, 'T-1')

    def edit(self, section, text):
        self.target.write_text(core.set_section(self.target.read_text(), section, text))

    def ws(self, *args, **kw):
        result = run_ws('--workspace-root', self.root, *args, **kw)
        return result.stdout + result.stderr

    def test_windows_stdout_normalizes_preserved_crlf_before_text_translation(self):
        self.assertEqual(cli._stdout_text('one\r\ntwo\r\n', windows=True), 'one\ntwo\n')
        self.assertEqual(cli._stdout_text('one\r\ntwo\r\n', windows=False), 'one\r\ntwo\r\n')

    def test_text_commands_print_the_edited_text_without_controls(self):
        self.edit('Next action', 'MARKNEXT ' + EVIL)
        self.edit('Handoff', 'Decision: MARKHAND keep ' + EVIL)
        self.edit('Blockers', 'MARKBLOCK ' + EVIL)
        self.target.write_text(core.set_meta(self.target.read_text(), {'title': 'MARKTITLE' + OSC_TITLE}))
        for args, marker in ((('brief',), 'MARKNEXT'), (('brief', '--hook', '--client', 'codex'), 'MARKNEXT'),
                             (('task', 'show', 'T-1'), 'MARKNEXT'), (('task', 'show', 'T-1', '--start-here'), 'MARKNEXT'),
                             (('task', 'show', 'T-1', '--section', 'Next action'), 'MARKNEXT'), (('task', 'list'), 'MARKNEXT'),
                             (('resume', 'T-1'), 'MARKNEXT'), (('export', '--handoff', 'T-1'), 'MARKNEXT'),
                             (('search', 'MARKHAND'), 'MARKHAND'), (('recap',), 'MARKHAND'), (('pr-notes', 'T-1'), 'MARKHAND')):
            with self.subTest(args=args):
                out = self.ws(*args, input=json.dumps({'hook_event_name': 'SessionStart', 'source': 'startup'}))
                self.assertIn(marker, out)
                self.assertFalse(has_control(out), args)

    def test_blocked_task_lists_print_the_edited_text_without_controls(self):
        core.checkpoint(self.root, 'T-1', 'blocked', 'placeholder')
        self.edit('Next action', 'MARKNEXT ' + EVIL)
        self.edit('Blockers', 'MARKBLOCK ' + EVIL)
        for args, marker in ((('needs-you', '--text'), 'MARKBLOCK'), (('status', '--text'), 'MARKNEXT')):
            with self.subTest(args=args):
                out = self.ws(*args)
                self.assertIn(marker, out)
                self.assertFalse(has_control(out), args)

    def test_notices_print_saved_feedback_text_without_controls(self):
        self.ws('feedback', 'add', 'MARKFEED note')
        path = next(p for p in Path(self.root).rglob('*') if p.is_file() and 'MARKFEED' in p.read_text(errors='ignore') and '.git' not in p.parts)
        path.write_text(path.read_text().replace('MARKFEED', 'MARKFEED' + OSC_TITLE + CSI))
        out = self.ws('notices')
        self.assertIn('MARKFEED', out)
        self.assertFalse(has_control(out))

    def test_task_item_prints_a_captured_item_without_controls(self):
        rows = [{'type': 'response_item', 'payload': {'type': 'message', 'role': 'user',
                 'content': [{'type': 'input_text', 'text': 'Use lane lane-blue only; MARKITEM stays.'}]}},
                {'type': 'response_item', 'payload': {'type': 'function_call', 'name': 'Read'}},
                {'type': 'response_item', 'payload': {'type': 'message', 'role': 'assistant',
                 'content': [{'type': 'output_text', 'text': 'Next step: run the focused tests now.'}]}}]
        rollout = self.root / 'rollout.jsonl'
        rollout.write_text('\n'.join(map(json.dumps, rows)))
        self.assertTrue(core.capture_decisions(self.root, str(rollout), 'codex'))
        raw = self.target.read_bytes().replace(b'\r\n', b'\n').replace(b'\n', b'\r\n')  # CRLF on every platform
        self.target.write_bytes(raw.replace(b'MARKITEM', ('MARKITEM' + EVIL).encode('utf-8')))
        number = next(i for i, item in enumerate(core.task_items(self.root, 'T-1'), 1) if 'MARKITEM' in item)
        kit = Path(__file__).resolve().parents[1]
        result = subprocess.run([sys.executable, str(kit / 'bin/ws'), '--workspace-root', str(self.root), 'task', 'show', 'T-1', '--item', str(number)],
                                env=os.environ.copy(), capture_output=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        text = result.stdout.decode('utf-8')
        self.assertIn('MARKITEM', text)
        self.assertIn('\r\n', text)
        self.assertFalse(has_control(text))

    def test_error_and_notice_text_on_stderr_loses_controls(self):
        def noisy(_value): print('MARKERR ' + EVIL, file=sys.stderr); print(TOKEN[:9] + '\x1b[0m' + TOKEN[9:], file=sys.stderr)
        with mock.patch.object(cli, 'out', noisy):
            result = run_ws('--workspace-root', self.root, 'notices')
        self.assertIn('MARKERR Fix it now', result.stderr)
        self.assertFalse(has_control(result.stderr))
        self.assertNotIn(TOKEN, result.stderr)
        result = run_ws('--workspace-root', self.root, 'task', 'show', 'NO-SUCH')  # the shared error print
        self.assertIn('ws:', result.stderr)
        self.assertNotEqual(sys.stderr.__class__.__name__, '_CleanStream')  # main puts the real stream back

    def test_json_output_is_cleaned_value_by_value(self):
        self.edit('Next action', EVIL)
        for args in (('status',), ('needs-you',), ('doctor', '--json')):
            with self.subTest(args=args):
                text = self.ws(*args)
                self.assertFalse(has_control(text))
                json.loads(text) if args[0] != 'doctor' else None

    def test_hook_json_is_cleaned_and_keeps_its_structure(self):
        self.edit('Next action', 'Finish the release.' + OSC_CLIP)
        text = self.ws('brief', '--hook', '--client', 'claude', input=json.dumps({'hook_event_name': 'SessionStart', 'source': 'startup'}))
        self.assertFalse(has_control(text))
        self.assertIn('Finish the release.', json.loads(text)['hookSpecificOutput']['additionalContext'])

    def test_a_token_split_by_an_escape_stays_redacted_in_every_print(self):
        self.edit('Next action', 'Use ' + TOKEN[:10] + '\x1b[0m' + TOKEN[10:] + ' now')
        for args in (('brief',), ('task', 'show', 'T-1'), ('task', 'show', 'T-1', '--section', 'Next action')):
            with self.subTest(args=args):
                self.assertNotIn(TOKEN, self.ws(*args))

    def test_saved_file_is_not_rewritten_by_reading(self):
        self.edit('Next action', EVIL)
        before = self.target.read_bytes()
        self.ws('brief'); self.ws('task', 'show', 'T-1')
        self.assertEqual(self.target.read_bytes(), before)

    def test_out_cleans_strings_and_terminal_views(self):
        for tty in (True, False):
            buffer = io.StringIO(); buffer.isatty = lambda tty=tty: tty
            with mock.patch.dict(os.environ, {}), redirect_stdout(buffer):
                cli.out('plain' + OSC_TITLE); cli.out({'k': EVIL})
            self.assertFalse(has_control(buffer.getvalue()))

    def test_closed_stderr_keeps_the_exit_code(self):
        with mock.patch.object(sys, 'stderr', None), redirect_stdout(io.StringIO()):
            code = cli.main(['--workspace-root', str(self.root), 'task', 'show', 'NO-SUCH'])
        self.assertEqual(code, 2)
