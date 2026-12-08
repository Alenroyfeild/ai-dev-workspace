"""Raw terminal control sequences in saved or synced text never reach the terminal."""
import io
import json
import os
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

    def test_text_commands_print_no_controls_from_a_hand_edited_task(self):
        self.edit('Next action', EVIL)
        self.edit('Handoff', 'Decision: keep ' + EVIL)
        self.edit('Blockers', 'Waiting ' + EVIL)
        self.target.write_text(core.set_meta(self.target.read_text(), {'title': 'Title' + OSC_TITLE}))
        for args in (('brief',), ('brief', '--hook', '--client', 'codex'), ('needs-you', '--text'), ('status', '--text'),
                     ('task', 'show', 'T-1'), ('task', 'show', 'T-1', '--start-here'), ('task', 'show', 'T-1', '--section', 'Next action'),
                     ('task', 'list'), ('resume', 'T-1'), ('export', '--handoff', 'T-1'), ('search', 'Finish'), ('recap',), ('pr-notes', 'T-1')):
            with self.subTest(args=args):
                self.assertFalse(has_control(self.ws(*args)), args)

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
