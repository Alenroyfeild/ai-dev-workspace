"""Every error a core MCP tool can return names its fix; truncation says how to narrow (Anthropic, "Writing tools for agents")."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from mcp import server
from unittest import mock

from ws import answers, core, knowledge, recall

FIX = re.compile(r'`[^`]+`|--[a-z]|\b(pass|run|use)\b', re.I)


class ActionableErrorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve() / 'workspace'
        core.init(self.root, 'actionable-test')
        core.task_new(self.root, 'T-1', 'Actionable errors')

    def call(self, name, **args):
        reply = server.handle(self.root, {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                                          'params': {'name': name, 'arguments': args}})
        if 'error' in reply:
            return reply['error']['message']
        result = reply['result']
        return result['content'][0]['text'] if result['isError'] else None

    def assertFix(self, message, label):
        self.assertIsNotNone(message, f'{label}: expected an error')
        self.assertRegex(message, FIX, f'{label}: message names no fix: {message!r}')
        for flag in re.findall(r'--[a-z][\w-]*', message):  # a CLI flag must come with the MCP argument that does the same
            mcp = {'--status': 'status', '--note': 'notes', '--item': 'item', '--next': 'next', '--replaces': 'replaces', '--worker': 'worker', '--token': 'token'}.get(flag, 'inputSchema')
            self.assertRegex(message, r'(?<![-\w])' + mcp + r'\b',
                             f'{label}: {flag} is CLI-only syntax with no MCP argument named: {message!r}')

    def test_every_reachable_core_tool_error_names_a_fix(self):
        path = core.task_path(self.root, 'T-1')
        cases = {
            'brief missing task': ('brief', {'id': 'NOPE-1'}),
            'brief bad id': ('brief', {'id': 'bad id!'}),
            'read_task missing task': ('read_task', {'id': 'NOPE-1'}),
            'read_task bad id': ('read_task', {'id': '../x'}),
            'read_task bad item': ('read_task', {'id': 'T-1', 'item': 99}),
            'checkpoint bad status': ('checkpoint', {'id': 'T-1', 'status': 'nonsense', 'next': 'x'}),
            'checkpoint placeholder next': ('checkpoint', {'id': 'T-1', 'status': 'in_progress', 'next': '<exact next step>'}),
            'checkpoint missing next': ('checkpoint', {'id': 'T-1', 'status': 'in_progress'}),
            'checkpoint missing task': ('checkpoint', {'id': 'NOPE-1', 'status': 'in_progress', 'next': 'Do it'}),
            'checkpoint bad note section': ('checkpoint', {'id': 'T-1', 'status': 'in_progress', 'next': 'Do it', 'notes': {'Nope': 'x'}}),
            'checkpoint empty sha': ('checkpoint', {'id': 'T-1', 'status': 'in_progress', 'next': 'Do it', 'expected_sha': ' '}),
            'checkpoint stale sha': ('checkpoint', {'id': 'T-1', 'status': 'in_progress', 'next': 'Do it', 'expected_sha': 'stale'}),
            'remember private': ('remember', {'task': 'T-1', 'text': 'secret #private'}),
            'remember empty': ('remember', {'text': 'Decision:', 'task': 'T-1'}),
            'remember missing task': ('remember', {'text': 'use sqlite', 'task': 'NOPE-1'}),
            'remember bad replaces': ('remember', {'text': 'use sqlite', 'task': 'T-1', 'replaces': '9'}),
            'add_lesson short': ('add_lesson', {'text': 'short'}),
            'add_lesson bad path': ('add_lesson', {'text': 'A long enough lesson text', 'paths': ['/abs']}),
            'search_vault bad id': ('search_vault', {'detail': '/etc/passwd'}),
            'missing required field': ('read_task', {}),
            'unknown field': ('read_task', {'id': 'T-1', 'bogus': 1}),
            'search_vault long id': ('search_vault', {'detail': 'a' * 600}),
            'search_vault bad knowledge id': ('search_vault', {'detail': 'private:../x'}),
            'search_vault missing knowledge id': ('search_vault', {'detail': 'private:nope'}),
            'search_vault hidden note': ('search_vault', {'detail': 'runs/x.md'}),
            'oversize text': ('remember', {'text': 'x' * (server.MAX_TEXT + 1), 'task': 'T-1'}),
            'oversize call': ('add_lesson', {'text': 'A long enough lesson text', 'paths': ['p'] * 100, 'bogus': 'y' * (server.MAX_TOTAL + 1)}),
            'too many items': ('add_lesson', {'text': 'A long enough lesson text', 'paths': ['p'] * (server.MAX_ITEMS + 1)}),
        }
        for label, (tool, args) in cases.items():
            with self.subTest(label):
                self.assertFix(self.call(tool, **args), label)
        core.set_task_text = None
        path.write_text(path.read_text() + '\n<<<<<<< ours\nx\n=======\ny\n>>>>>>> theirs\n', encoding='utf-8')
        for label, (tool, args) in {
            'checkpoint conflicted': ('checkpoint', {'id': 'T-1', 'status': 'in_progress', 'next': 'Do it'}),
            'remember conflicted': ('remember', {'text': 'use sqlite', 'task': 'T-1'}),
        }.items():
            with self.subTest(label):
                self.assertFix(self.call(tool, **args), label)

    def test_private_note_and_resume_limit_name_a_fix(self):
        note = self.root / 'vault' / 'secret.md'
        note.parent.mkdir(parents=True, exist_ok=True)
        note.write_text('# Secret\n#private body\n', encoding='utf-8')
        self.assertFix(self.call('search_vault', detail='vault/secret.md'), 'private note')
        from ws import resume
        with mock.patch.object(resume, 'MAX_CHARS', 1):
            with self.assertRaises(core.WsError) as caught:
                resume.build(self.root, 'T-1')
            self.assertRegex(str(caught.exception), FIX, 'resume limit names no fix')
            self.assertIn('ws task show', str(caught.exception))
            with self.assertRaises(core.WsError) as mcp_caught:
                resume.build(self.root, 'T-1', mcp=True)
        self.assertNotIn('ws task', str(mcp_caught.exception))
        self.assertIn('read_task', str(mcp_caught.exception))
        self.assertIn('sections', str(mcp_caught.exception))

    def test_truncated_recall_detail_says_how_to_narrow(self):
        note = self.root / 'vault' / 'big.md'
        note.parent.mkdir(parents=True, exist_ok=True)
        note.write_text('# Big\n' + 'word ' * 6000, encoding='utf-8')
        result = recall.search(self.root, detail='vault/big.md')
        self.assertTrue(result['truncated'])
        self.assertRegex(result['more'], r'not available through recall; read the note file')
        knowledge.add(self.root, 'word ' * 6000, 'other')
        key = knowledge.list_entries(self.root)['entries'][0]['key']
        private = recall.search(self.root, detail=key)
        self.assertTrue(private['truncated'])
        self.assertIn('not available through recall', private['more'])
        self.assertNotIn('file tools', private['more'])
        small = self.root / 'vault' / 'small.md'
        small.write_text('# Small\nshort', encoding='utf-8')
        self.assertNotIn('more', recall.search(self.root, detail='vault/small.md'))

    def test_claimed_by_someone_else_names_a_fix(self):
        core.claim(self.root, 'T-1', 'other-worker')
        (self.root / '.ws/claims/T-1.json').unlink()  # this session no longer holds the claim
        meta = core.task_read(self.root, 'T-1', ['Next action'])['meta']
        self.assertEqual(meta['claimed_by'], 'other-worker')
        for label, tool, args in (('checkpoint', 'checkpoint', {'id': 'T-1', 'status': 'in_progress', 'next': 'Do it', 'worker': 'me', 'token': 'bad'}),
                                  ('remember', 'remember', {'text': 'use sqlite', 'task': 'T-1'})):
            with self.subTest(label):
                self.assertFix(self.call(tool, **args), label)

    def test_truncated_output_says_how_to_narrow(self):
        narrow = re.compile(r'--item|item=|narrower|fewer|sections=', re.I)
        for tool, more in server.MCP_MORE.items():
            with self.subTest(tool):
                self.assertRegex(more, narrow)
        big = 'word ' * 2000
        for value in (big, {'text': big, 'n': [big] * 4}, [big] * 10):
            shown = json.dumps(answers.read_result(value, server.MCP_MORE['read_task']))
            self.assertIn('truncated', shown)
            for marker in re.findall(r'\[truncated; more: ([^\]]*)\]', shown):
                self.assertRegex(marker, narrow)
            if isinstance(answers.read_result(value, 'X'), dict):
                self.assertEqual(answers.read_result(value, 'X')['more'], 'X')


if __name__ == '__main__':
    unittest.main()
