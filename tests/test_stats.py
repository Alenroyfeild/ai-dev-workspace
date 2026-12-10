import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ws import core
from testutil import isolate_home, rmtree_owned


class StatsTests(unittest.TestCase):
    """LOCAL-STATS: numbers that expose long-lived-memory problems, with no memory text."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(rmtree_owned, self.tmp.name, self.tmp.name)
        isolate_home(self, self.tmp.name)
        self.root = Path(self.tmp.name) / 'workspace'
        core.init(self.root, 'fixture')

    def test_small_workspace_has_no_warnings(self):
        core.task_new(self.root, 'T1', 'demo')
        res = core.stats(self.root)
        self.assertEqual(res['tasks'], 1)
        self.assertEqual(res['largest'][0]['id'], 'T1')
        self.assertEqual(res['warnings'], [])

    def test_long_lived_task_is_flagged_without_leaking_text(self):
        core.task_new(self.root, 'BIG', 'big')
        secret_phrase = 'zebra-confidential-phrase'
        path = core.task_path(self.root, 'BIG')
        text = core.set_meta(path.read_text(), {'checkpoint_count': '150', 'status': 'complete'})
        text = core.set_section(text, 'Handoff', (secret_phrase + ' word ') * 600)
        path.write_text(text, encoding='utf-8')
        res = core.stats(self.root)
        row = res['largest'][0]
        self.assertEqual((row['id'], row['checkpoints']), ('BIG', 150))
        self.assertGreater(row['handoff_words'], 1000)
        joined = '\n'.join(res['warnings'])
        self.assertIn('BIG: Handoff has', joined)
        self.assertIn('BIG: Large task (150 checkpoints', joined)
        self.assertEqual(sum('150 checkpoints' in w for w in res['warnings']), 1)  # one line per cause, with the task ID
        self.assertIn("BIG: status is not standard; run `ws task fix-status`", joined)
        self.assertEqual(row['status'], 'non-standard')
        self.assertNotIn(secret_phrase, repr(res))

    def test_unknown_status_points_to_checkpoint_not_fix_status(self):
        core.task_new(self.root, 'ODD', 'odd')
        path = core.task_path(self.root, 'ODD')
        path.write_text(core.set_meta(path.read_text(), {'status': 'pondering'}), encoding='utf-8')
        joined = '\n'.join(core.stats(self.root)['warnings'])
        self.assertIn('ODD: status is not standard; set one with `ws checkpoint ODD --status <status> --next', joined)
        self.assertNotIn('pondering', joined)  # free text from the file is not echoed
        core.checkpoint(self.root, 'ODD', 'in_progress', 'Pick it up again.')  # the suggested fix clears the warning
        self.assertNotIn('ODD: status', '\n'.join(core.stats(self.root)['warnings']))

    def test_done_task_with_many_checkpoints_keeps_its_line(self):
        core.task_new(self.root, 'OLD', 'old')
        path = core.task_path(self.root, 'OLD')
        path.write_text(core.set_meta(path.read_text(), {'checkpoint_count': '150', 'status': 'done'}), encoding='utf-8')
        self.assertIn('OLD: 150 checkpoints in one task', '\n'.join(core.stats(self.root)['warnings']))

    def test_odd_checkpoint_counts_and_free_text_status_do_not_crash_or_leak(self):
        for count in ('\u00b2', 'abc', '-3', '1' * 40):
            with self.subTest(count=count):
                core.task_new(self.root, 'ODD', 'odd') if not core.task_path(self.root, 'ODD').exists() else None
                path = core.task_path(self.root, 'ODD')
                path.write_text(core.set_meta(path.read_text(), {'checkpoint_count': count, 'status': 'my private status words'}), encoding='utf-8')
                res = core.stats(self.root)
                row = next(t for t in res['largest'] if t['id'] == 'ODD')
                self.assertEqual(row['checkpoints'], 0)
                self.assertNotIn('private status words', repr(res))

    def test_workspace_version_mismatch_is_reported(self):
        cfg = core.config(self.root)
        cfg['kit_version'] = '0.1.0-beta.6'
        (self.root / 'workspace.json').write_text(__import__('json').dumps(cfg))
        self.assertTrue(any('run `ws upgrade --dry-run`' in w for w in core.stats(self.root)['warnings']))


if __name__ == '__main__':
    unittest.main()
