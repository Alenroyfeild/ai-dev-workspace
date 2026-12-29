import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ws import core
from testutil import isolate_home, rmtree_owned


class StartHereTests(unittest.TestCase):
    """START-HERE: a human page from saved memory, so users stop hand-writing one."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(rmtree_owned, self.tmp.name, self.tmp.name)
        isolate_home(self, self.tmp.name)
        self.root = Path(self.tmp.name) / 'workspace'
        core.init(self.root, 'fixture')
        core.task_new(self.root, 'T1', 'Cache rollout')
        core.claim(self.root, 'T1', 'w1')

    def test_page_has_rules_next_action_and_newest_decisions_first(self):
        core.lesson_add(self.root, 'Ask before deleting any data', always=True)
        for i in range(18):
            core.remember(self.root, f'decision number {i}')
        core.checkpoint(self.root, 'T1', 'in_progress', 'Add the cache migration.')
        page = core.start_here(self.root, 'T1')
        self.assertTrue(page.startswith('# Start here: Cache rollout (T1)'))
        self.assertIn('## Standing rules\n\n- Ask before deleting any data', page)
        self.assertIn('## Next action\n\nAdd the cache migration.', page)
        decisions = page.split('## Decisions (newest first)\n\n')[1]
        self.assertTrue(decisions.startswith('- decision number 17'))
        self.assertIn('3 older decisions: `ws task show T1 --section Handoff`', page)
        self.assertNotIn('## Objective', page)  # untouched template sections are left out

    def test_private_and_secret_text_never_appears(self):
        path = core.task_path(self.root, 'T1')
        text = core.set_section(path.read_text(), 'Evidence', 'token ghp_' + 'a' * 36 + ' and <private>hidden words</private> visible')
        path.write_text(text, encoding='utf-8')
        page = core.start_here(self.root, 'T1')
        self.assertNotIn('ghp_' + 'a' * 36, page)
        self.assertNotIn('hidden words', page)
        self.assertIn('visible', page)

    def test_hand_edited_title_and_branch_are_redacted(self):
        path = core.task_path(self.root, 'T1')
        token = 'ghp_' + 'b' * 36
        text = path.read_text().replace('# Cache rollout', f'# Hand title {token} <private>privtitle</private>', 1)
        path.write_text(core.set_meta(text, {'branch': f'feat/{token}'}), encoding='utf-8')
        page = core.start_here(self.root, 'T1')
        self.assertNotIn(token, page)
        self.assertNotIn('privtitle', page)
        self.assertIn('# Start here: Hand title', page)

    def test_start_here_with_section_is_refused(self):
        env = dict(os.environ, WS_ROOT=str(self.root), WS_OFFLINE='1')
        res = subprocess.run([sys.executable, '-m', 'ws.cli', 'task', 'show', 'T1', '--start-here', '--section', 'Evidence'],
                             cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn('use it or --section, not both', res.stdout + res.stderr)

    def test_cli_flag_is_read_only(self):
        before = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        env = dict(os.environ, WS_ROOT=str(self.root), WS_OFFLINE='1')
        res = subprocess.run([sys.executable, '-m', 'ws.cli', 'task', 'show', 'T1', '--start-here'], cwd=ROOT, env=env,
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn('# Start here: Cache rollout (T1)', res.stdout)
        self.assertEqual({p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}, before)


if __name__ == '__main__':
    unittest.main()
