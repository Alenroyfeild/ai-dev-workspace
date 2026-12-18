import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ws import core
from testutil import isolate_home, rmtree_owned

BOM = '﻿'


class ReadLenientBomTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(rmtree_owned, self.tmp.name, self.tmp.name)
        isolate_home(self, self.tmp.name)
        self.root = Path(self.tmp.name) / 'workspace'
        core.init(self.root, 'fixture')
        core.task_new(self.root, 'T1', 'demo')
        core.claim(self.root, 'T1', 'w1')

    def add_bom(self):
        path = core.task_path(self.root, 'T1')
        path.write_bytes(BOM.encode() + path.read_bytes())
        return path

    def test_leading_bom_is_dropped(self):
        path = self.add_bom()
        self.assertFalse(core.read_lenient(path).startswith(BOM))
        self.assertNotIn(BOM, core.task_read(self.root, 'T1')['text'])

    def test_file_without_bom_is_unchanged(self):
        path = Path(self.tmp.name) / 'plain.md'
        path.write_bytes('a é\n'.encode() + b'\xff')
        self.assertEqual(core.read_lenient(path), 'a é\n�')

    def test_shown_sha_is_accepted_by_checkpoint_on_a_bom_task(self):
        self.add_bom()
        sha = core.task_read(self.root, 'T1')['sha']
        core.checkpoint(self.root, 'T1', 'in_progress', 'next step', expected_sha=sha)
        # the sha shown after the save also matches the next check
        core.checkpoint(self.root, 'T1', 'in_progress', 'again', expected_sha=core.task_read(self.root, 'T1')['sha'])

    def test_checkpoint_returned_sha_equals_next_task_sha(self):
        self.add_bom()
        result = core.checkpoint(self.root, 'T1', 'in_progress', 'next step')
        self.assertEqual(result['sha'], core.task_read(self.root, 'T1')['sha'])
