import contextlib
import io
import json

from test_ws import Base
from mcp import server
from ws import cli, core


class RememberReplacesTests(Base):
    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'synthetic')
        for text in ('use SQLite for storage', 'prices are float dollars', 'ship on Friday'):
            core.remember(self.root, text, 'T-1')

    def handoff(self):
        return core.task_read(self.root, 'T-1', ['Handoff'])['sections']['Handoff']

    def record(self):
        return core.task_path(self.root, 'T-1').read_bytes()

    def decisions(self):
        return [l for l in self.handoff().splitlines() if l.startswith('Decision:')]

    def test_replace_by_number(self):
        result = core.remember(self.root, 'prices are integer cents', 'T-1', replaces='2')
        self.assertEqual(result['replaced'], 'prices are float dollars')
        self.assertEqual(result['remembered'], 'prices are integer cents')
        self.assertEqual(self.decisions(), ['Decision: use SQLite for storage', 'Decision: ship on Friday', 'Decision: prices are integer cents'])
        self.assertRegex(self.handoff(), r'Replaced \d{4}-\d\d-\d\d by: prices are integer cents \| was: prices are float dollars')

    def test_replace_by_text_is_case_insensitive(self):
        result = core.remember(self.root, 'ship on Monday', 'T-1', replaces='FRIDAY')
        self.assertEqual(result['replaced'], 'ship on Friday')
        self.assertIn('Decision: ship on Monday', self.decisions())
        self.assertNotIn('Decision: ship on Friday', self.decisions())

    def test_long_new_text_is_cut_to_60_chars_in_the_marker(self):
        new = 'x' * 80
        core.remember(self.root, new, 'T-1', replaces='1')
        self.assertIn(' by: ' + 'x' * 60 + ' | was: use SQLite for storage', self.handoff())

    def test_ambiguous_text_errors_and_writes_nothing(self):
        before = self.record()
        with self.assertRaises(core.WsError) as ctx:
            core.remember(self.root, 'new', 'T-1', replaces='s')  # matches all three
        self.assertIn('1. use SQLite for storage', str(ctx.exception))
        self.assertIn('3. ship on Friday', str(ctx.exception))
        self.assertEqual(self.record(), before)

    def test_no_match_and_bad_number_error_and_write_nothing(self):
        before = self.record()
        for bad in ('postgres', '0', '4', '99'):
            with self.assertRaises(core.WsError, msg=bad):
                core.remember(self.root, 'new', 'T-1', replaces=bad)
            self.assertEqual(self.record(), before, bad)

    def test_private_new_text_still_refused_and_writes_nothing(self):
        before = self.record()
        with self.assertRaises(core.WsError): core.remember(self.root, 'secret #private', 'T-1', replaces='1')
        self.assertEqual(self.record(), before)

    def test_brief_shows_new_decision_not_old_and_record_keeps_it(self):
        core.remember(self.root, 'prices are integer cents', 'T-1', replaces='float')
        brief = core.brief(self.root)
        self.assertIn('prices are integer cents', brief)
        self.assertNotIn('prices are float dollars', brief)
        self.assertIn('was: prices are float dollars', self.record().decode())

    def test_replaced_line_is_never_matched_again(self):
        core.remember(self.root, 'prices are integer cents', 'T-1', replaces='float')
        with self.assertRaises(core.WsError):
            core.remember(self.root, 'again', 'T-1', replaces='float dollars')
        # Numbering now skips the replaced line: 1 SQLite, 2 Friday, 3 cents.
        result = core.remember(self.root, 'ship on Monday', 'T-1', replaces='2')
        self.assertEqual(result['replaced'], 'ship on Friday')

    def test_brief_order_matches_numbering(self):
        shown = [d for d in core.brief(self.root).splitlines() if any(t in d for t in ('SQLite', 'float', 'Friday'))]
        self.assertEqual(len(shown), 3)
        self.assertEqual([d for d in self.decisions()], ['Decision: use SQLite for storage', 'Decision: prices are float dollars', 'Decision: ship on Friday'])

    def test_checkpoint_handoff_rewrite_keeps_replaced_line(self):
        core.remember(self.root, 'prices are integer cents', 'T-1', replaces='float')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'next step', notes={'Handoff': 'Fresh handoff text.'})
        handoff = self.handoff()
        self.assertEqual(sum(l.startswith('Replaced ') for l in handoff.splitlines()), 1)
        self.assertNotIn('Decision: prices are float dollars', handoff)
        self.assertIn('Decision: prices are integer cents', handoff)
        self.assertNotIn('prices are float dollars', core.brief(self.root))

    def test_mcp_remember_accepts_replaces(self):
        rpc = server.handle(self.root, {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {
            'name': 'remember', 'arguments': {'text': 'ship on Monday', 'replaces': 'Friday'}}})
        self.assertFalse(rpc['result']['isError'])
        self.assertEqual(json.loads(rpc['result']['content'][0]['text'])['replaced'], 'ship on Friday')
        props = next(t for t in server.handle(self.root, {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'})['result']['tools'] if t['name'] == 'remember')['inputSchema']['properties']
        self.assertIn('replaces', props)

    def test_cli_flag_end_to_end(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = cli.main(['--workspace-root', str(self.root), 'remember', 'ship on Monday', '--replaces', '3'])
        self.assertEqual(code, 0)
        self.assertIn('ship on Friday', buf.getvalue())
        self.assertIn('Decision: ship on Monday', self.decisions())
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = cli.main(['--workspace-root', str(self.root), 'remember', 'x', '--replaces', 'nomatch'])
        self.assertNotEqual(code, 0)

    def test_cli_unicode_digit_is_text_not_a_crash(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(['--workspace-root', str(self.root), 'remember', 'x', '--replaces', '²'])
        self.assertNotEqual(code, 0)
        self.assertNotIn('Traceback', out.getvalue() + err.getvalue())

    def test_resume_hides_replaced_lines(self):
        from ws import resume
        core.remember(self.root, 'prices are integer cents', 'T-1', replaces='float')
        text = resume.build(self.root, 'T-1')
        self.assertIn('Decision: prices are integer cents', text)
        self.assertNotIn('Replaced ', text)
