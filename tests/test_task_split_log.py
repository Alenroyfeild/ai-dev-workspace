import json
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ws import core
from testutil import isolate_home, rmtree_owned


class SplitLogTests(unittest.TestCase):
    """Task records over a size budget warn in validate; split-log moves old material to Tasks/logs/<ID>.log.md."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(rmtree_owned, self.tmp.name, self.tmp.name)
        isolate_home(self, self.tmp.name)
        self.root = Path(self.tmp.name) / 'workspace'
        core.init(self.root, 'fixture')
        core.task_new(self.root, 'BIG', 'Big task')
        self.path = core.task_path(self.root, 'BIG')

    def fill(self, checkpoints=5, filler=600):
        text = self.path.read_text(encoding='utf-8')
        text = core.set_section(text, 'Objective', 'Keep this objective')
        text = core.set_section(text, 'Handoff', 'Keep this handoff')
        text = core.set_section(text, 'Evidence', '\n'.join(f'evidence line {i} ' + 'x' * 40 for i in range(filler)))
        text = core.set_section(text, 'Findings', 'finding one\nfinding two')
        text = text.rstrip('\n') + '\n\n## Scratch notes\nodd section\n'
        extra = ''.join(f'\n### Checkpoint {n}\nbody of checkpoint {n}\nmore {n}\n' for n in range(1, checkpoints + 1))
        text = text.replace('## Handoff\nKeep this handoff\n', '## Handoff\nKeep this handoff\n' + extra, 1)
        self.path.write_text(text, encoding='utf-8')
        return text

    def warnings(self):
        return [w for w in core.validate(self.root)['warnings'] if 'budget' in w]

    def test_over_budget_warns_and_under_does_not(self):
        self.assertEqual(self.warnings(), [])
        self.fill()
        found = self.warnings()
        self.assertEqual(len(found), 1)
        self.assertIn('BIG.md', found[0]); self.assertIn('20 KB budget', found[0]); self.assertIn('ws task split-log BIG', found[0])
        self.assertTrue(core.validate(self.root)['valid'])  # a warning, not an error

    def test_budget_is_configurable(self):
        self.fill(filler=30)  # about 2 KB
        self.assertEqual(self.warnings(), [])
        cfg = self.root / 'workspace.json'
        data = json.loads(cfg.read_text()); data['task_record_max_kb'] = 1; cfg.write_text(json.dumps(data))
        self.assertIn('1 KB budget', self.warnings()[0])
        data['task_record_max_kb'] = 'junk'; cfg.write_text(json.dumps(data))
        self.assertEqual(self.warnings(), [])  # unreadable value falls back to 20

    def test_split_keeps_required_parts_and_two_newest_checkpoints(self):
        original = self.fill()
        result = core.task_split_log(self.root, 'BIG')
        self.assertTrue(result['written']); self.assertLess(result['record_bytes_after'], result['record_bytes_before'])
        record = self.path.read_text(encoding='utf-8')
        for keep in ('Keep this objective', 'Keep this handoff', '### Checkpoint 4', '### Checkpoint 5', 'Tasks/logs/BIG.log'):
            self.assertIn(keep, record)
        for gone in ('### Checkpoint 1', '### Checkpoint 3', 'evidence line 7', 'finding one', 'odd section'):
            self.assertNotIn(gone, record)
        for name in core.REQUIRED: self.assertIn(f'## {name}', record)  # validate stays green
        self.assertTrue(core.validate(self.root)['valid'])
        self.assertEqual(core.parse_meta(record)['id'], 'BIG')
        log = core.task_log_path(self.root, 'BIG').read_text(encoding='utf-8')
        # moved text is byte-identical, in original order
        evidence = core.section(original, 'Evidence')
        self.assertIn(evidence, log)
        self.assertIn('### Checkpoint 1\nbody of checkpoint 1\nmore 1\n', log)
        self.assertLess(log.index('### Checkpoint 1'), log.index('### Checkpoint 3'))
        self.assertLess(log.index('## Evidence'), log.index('## Findings'))
        self.assertLess(log.index('## Findings'), log.index('### Checkpoint 1'))
        self.assertLess(log.index('### Checkpoint 3'), log.index('## Scratch notes'))
        lost = Counter(original.split('\n')) - Counter(record.split('\n')) - Counter(log.split('\n'))
        self.assertEqual([l for l in lost if not l.startswith('updated:')], [])  # only the bumped timestamp differs

    def test_second_split_appends_and_is_stable(self):
        self.fill()
        core.task_split_log(self.root, 'BIG')
        log_path = core.task_log_path(self.root, 'BIG')
        first = log_path.read_text(encoding='utf-8')
        again = core.task_split_log(self.root, 'BIG')
        self.assertFalse(again['written']); self.assertEqual(log_path.read_text(encoding='utf-8'), first)
        text = self.path.read_text(encoding='utf-8').replace('## Do not redo', '### Checkpoint 6\nsix\n\n### Checkpoint 7\nseven\n\n## Do not redo', 1)
        text = core.set_section(text, 'Findings', 'new finding')
        self.path.write_text(text, encoding='utf-8')
        core.task_split_log(self.root, 'BIG')
        second = log_path.read_text(encoding='utf-8')
        self.assertTrue(second.startswith(first.rstrip('\n')))
        self.assertIn('new finding', second); self.assertIn('### Checkpoint 4', second)
        self.assertEqual(self.path.read_text(encoding='utf-8').count('Tasks/logs/BIG.log]]'), 1 + 2)  # one link line plus two stubs
        self.assertNotIn('Checkpoint 4', self.path.read_text(encoding='utf-8'))

    def test_lost_line_guard_refuses_and_writes_nothing(self):
        self.fill()
        before = self.path.read_text(encoding='utf-8')
        real = core._split_plan
        def lossy(text, task_id, link):
            record, chunk, names = real(text, task_id, link)
            return record, chunk.replace('evidence line 3 ', 'changed '), names
        with mock.patch.object(core, '_split_plan', lossy):
            with self.assertRaisesRegex(core.WsError, 'would be lost'):
                core.task_split_log(self.root, 'BIG')
        self.assertEqual(self.path.read_text(encoding='utf-8'), before)
        self.assertFalse(core.task_log_path(self.root, 'BIG').exists())

    def test_dry_run_writes_nothing(self):
        self.fill()
        before = self.path.read_text(encoding='utf-8')
        result = core.task_split_log(self.root, 'BIG', dry_run=True)
        self.assertFalse(result['written']); self.assertTrue(result['dry_run'])
        self.assertIn('Evidence', result['moved_sections']); self.assertGreater(result['bytes_moved'], 0)
        self.assertLess(result['record_bytes_after'], result['record_bytes_before'])
        self.assertEqual(self.path.read_text(encoding='utf-8'), before)
        self.assertFalse(core.task_log_path(self.root, 'BIG').exists())

    def test_claimed_by_someone_else_refuses(self):
        self.fill()
        self.path.write_text(core.set_meta(self.path.read_text(encoding='utf-8'), {'claimed_by': 'other', 'claim_token': 't'}), encoding='utf-8')
        with self.assertRaises(core.WsError): core.task_split_log(self.root, 'BIG', worker='me', token='x')
        self.assertFalse(core.task_log_path(self.root, 'BIG').exists())


if __name__ == '__main__':
    unittest.main()
