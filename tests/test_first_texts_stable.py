"""What an assistant reads first stays the same bytes: the rules for Claude Code, the same rules in the Codex start text, the tool list.
Model providers cache a prompt up to the first byte that changed, so a time, a count or a random order there would cost every session."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock

from test_ws import Base, KIT
from mcp import server
from ws import core, repo

TIMES = ('2026-12-24T09:00:00+00:00', '2027-02-03T23:59:59+00:00')


class FirstTextsStableTests(Base):
    def moments(self, read):
        """`read()` now, much later, and after each ordinary save."""
        seen = []
        for at in TIMES:
            with mock.patch.object(core, 'now', return_value=at): seen.append(read())
        core.claim(self.root, 'T-1', 'fixture'); seen.append(read())
        core.remember(self.root, 'Store prices in integer cents.', 'T-1'); seen.append(read())
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Add the totals test.', notes={'Do not redo': 'Floats lost a cent.'}); seen.append(read())
        return seen

    def test_the_rules_for_both_assistants(self):
        for at_start in (True, False):  # the rules file of Claude Code, the start text of Codex
            with self.subTest(at_start=at_start):
                seen = self.moments(lambda at_start=at_start: repo.repo_instructions(self.root, at_start=at_start))
                self.assertTrue(seen[0].strip()); self.assertEqual(seen, [seen[0]] * len(seen))

    def tools(self, root): return json.dumps(server.handle(root, {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}))

    def test_the_tool_list(self):
        seen = self.moments(lambda: self.tools(self.root))
        with tempfile.TemporaryDirectory() as other:
            core.init(Path(other) / 'second', 'second'); seen.append(self.tools(Path(other) / 'second'))
        self.assertIn('inputSchema', seen[0]); self.assertEqual(seen, [seen[0]] * len(seen))

    def test_a_new_process_gives_the_same_order(self):
        """Python orders a set by a seed that changes with each process."""
        code = ('import sys; from pathlib import Path; from ws import repo; from mcp import server; import json; root = Path(sys.argv[1]); '
                'print(json.dumps([repo.repo_instructions(root), repo.repo_instructions(root, at_start=False), '
                'server.handle(root, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})]))')
        seen = {subprocess.run([sys.executable, '-c', code, str(self.root)], cwd=KIT, env=dict(os.environ, PYTHONHASHSEED=seed, WS_ROOT=str(self.root)),
                               capture_output=True, encoding='utf-8', timeout=60, check=True).stdout for seed in ('1', '2', '3')}
        self.assertEqual(len(seen), 1)
