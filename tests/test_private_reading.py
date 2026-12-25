"""Reading a task or searching leaves out what stands in <private>; the file keeps it."""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from test_ws import Base
from mcp import server
from ws import core

HANDOFF = ('Decision: Use cents\n<private>\nDecision: pay hiddenword monthly\nReason: hiddenreason\n</private>\n'
           'Decision: Export as CSV <private>for hiddenclient</private> weekly')


class PrivateReadingTests(Base):
    def setUp(self):
        super().setUp()
        self.path = core.existing_task_path(self.root, 'T-1')
        self.path.write_text(core.set_section(self.path.read_text(encoding='utf-8'), 'Handoff', HANDOFF), encoding='utf-8')

    def cli(self, *arguments):
        return subprocess.run([sys.executable, str(Path(__file__).resolve().parents[1] / 'bin/ws'), '--workspace-root', str(self.root), *arguments],
                              capture_output=True, text=True, encoding='utf-8', timeout=60, env={**os.environ, 'WS_OFFLINE': '1', 'PYTHONIOENCODING': 'utf-8'})

    def ask(self, method, params):
        return server.handle(self.root, {'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params})

    def assertClean(self, text, *shown):
        for word in ('hiddenword', 'hiddenreason', 'hiddenclient', 'private>'): self.assertNotIn(word, text)
        for word in shown: self.assertIn(word, text)

    def test_task_show_leaves_private_parts_out(self):
        self.assertClean(self.cli('task', 'show', 'T-1').stdout, 'Decision: Use cents', 'Export as CSV', 'weekly', '## Next action')
        self.assertClean(self.cli('task', 'show', 'T-1', '--section', 'Handoff').stdout, 'Decision: Use cents', 'weekly')
        self.assertIn('hiddenreason', self.path.read_text(encoding='utf-8'))

    def test_search_does_not_find_or_show_them_and_keeps_the_line_numbers(self):
        self.assertClean(self.cli('search', 'hiddenword').stdout)
        found = self.cli('search', 'weekly').stdout
        self.assertClean(found, 'Export as CSV')
        number = next(n for n, line in enumerate(self.path.read_text(encoding='utf-8').splitlines(), 1) if 'weekly' in line)
        self.assertIn(f'{number}: Decision: Export as CSV', found)

    def test_the_tools_of_the_assistant_leave_them_out(self):
        for arguments in ({'id': 'T-1'}, {'id': 'T-1', 'sections': ['Handoff']}):
            self.assertClean(json.dumps(self.ask('tools/call', {'name': 'read_task', 'arguments': arguments})), 'Use cents')
        core.claim(self.root, 'T-1', 'tester')  # the list names claimed tasks only
        uri = next(r['uri'] for r in self.ask('resources/list', {})['result']['resources'] if r['name'] == 'T-1')
        self.assertClean(json.dumps(self.ask('resources/read', {'uri': uri})), 'Use cents')

    def test_a_part_without_its_end_hides_the_sections_below_it(self):
        text = self.path.read_text(encoding='utf-8').replace('</private>\n', '\n').replace('<private>for hiddenclient</private>', '')
        self.path.write_text(core.set_section(text, 'Do not redo', '- hiddenclient paid'), encoding='utf-8')
        self.assertClean(json.dumps(core.task_read(self.root, 'T-1', ['Handoff', 'Do not redo'], shown=True)['sections']), 'Use cents')

    def test_the_sha_is_the_one_of_the_file(self):
        raw = self.path.read_bytes().decode('utf-8')
        for sections in (None, ['Handoff']): self.assertEqual(core.task_read(self.root, 'T-1', sections, shown=True)['sha'], core.digest_text(raw))


if __name__ == '__main__':
    unittest.main()
