import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ws import core
from testutil import isolate_home, rmtree_owned


class CrlfTaskMetaTests(unittest.TestCase):
    """A task file saved with CRLF (Windows editor, or Path.write_text on Windows) must keep its metadata."""

    def test_parse_meta_reads_crlf_frontmatter(self):
        text = '---\r\nid: T1\r\nstatus: in_progress\r\nclaimed_by: w1\r\n---\r\n\r\n# Title\r\n'
        self.assertEqual(core.parse_meta(text), {'id': 'T1', 'status': 'in_progress', 'claimed_by': 'w1'})
        self.assertEqual(core.parse_meta('﻿' + text)['id'], 'T1')

    def test_capture_still_finds_the_claim_after_a_crlf_save(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(rmtree_owned, tmp.name, tmp.name)
        d = tmp.name
        isolate_home(self, d)
        root = Path(d) / 'workspace'
        core.init(root, 'fixture')
        core.task_new(root, 'T1', 'demo')
        core.claim(root, 'T1', 'w1')
        path = core.task_path(root, 'T1')
        path.write_bytes(path.read_bytes().replace(b'\r\n', b'\n').replace(b'\n', b'\r\n'))
        transcript = Path(d) / 't.jsonl'
        transcript.write_text('{"type": "user", "message": {"content": "Decided: keep CRLF safe."}}\n'
                              '{"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Read"}, '
                              '{"type": "text", "text": "Next step: test it."}]}}\n', encoding='utf-8')
        self.assertTrue(core.capture_decisions(root, str(transcript), 'claude'), core.capture_health(root))
        self.assertIn('keep CRLF safe', core.task_read(root, 'T1', ['Handoff'])['sections']['Handoff'])


if __name__ == '__main__':
    unittest.main()
