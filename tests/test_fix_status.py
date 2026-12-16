import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ws import core
from testutil import isolate_home, rmtree_owned


class _Base(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(rmtree_owned, self.tmp.name, self.tmp.name)
        isolate_home(self, self.tmp.name)
        self.root = Path(self.tmp.name) / 'workspace'
        core.init(self.root, 'fixture')

    def task(self, task_id, status):
        core.task_new(self.root, task_id, task_id)
        path = core.task_path(self.root, task_id)
        path.write_text(core.set_meta(path.read_text(), {'status': status}), encoding='utf-8')
        return path


class FixStatusTests(_Base):
    """OFF-1: imported vaults use other status spellings; validate names the fix and fix-status renames them."""

    def test_validate_names_the_standard_status(self):
        self.task('A', 'complete'); self.task('B', 'weird')
        report = core.validate(self.root)
        errors = '\n'.join(report['errors'])
        self.assertIn('use done (`ws task fix-status` previews the rename)', '\n'.join(report['warnings']))
        self.assertRegex(errors, r'B\.md: status must be one of [^\n]*done\n|B\.md: status must be one of [^\n]*done$')

    def test_validate_accepts_aliases_without_rewriting_tasks(self):
        for i, (spelling, canonical) in enumerate((('in-progress', 'in_progress'), ('done', 'done'),
                                                    ('In Review', 'review'))):
            with self.subTest(spelling=spelling):
                path = self.task(f'ALIAS-{i}', spelling)
                before = path.read_bytes()
                self.assertTrue(core.validate(self.root)['valid'])
                self.assertEqual(path.read_bytes(), before)
                preview = core.task_fix_status(self.root)
                expected = [] if spelling == canonical else [{'task': path.stem, 'from': spelling, 'to': canonical}]
                self.assertEqual(preview['renames'], expected)
                core.task_fix_status(self.root, apply=True)

    def test_preview_changes_nothing_and_apply_renames_with_old_status(self):
        paths = {s: self.task(f'T-{i}', s) for i, s in enumerate(['in-progress', 'Complete', 'queued', 'waiting', 'diagnosed', 'mystery'])}
        before = {s: p.read_bytes() for s, p in paths.items()}
        preview = core.task_fix_status(self.root)
        self.assertFalse(preview['applied'])
        self.assertTrue(preview['next'].startswith('ws task fix-status --yes'))
        self.assertEqual({r['from']: r['to'] for r in preview['renames']},
                         {'in-progress': 'in_progress', 'Complete': 'done', 'queued': 'ready', 'waiting': 'blocked', 'diagnosed': 'review'})
        self.assertEqual(preview['unknown'], [{'task': 'T-5', 'status': 'mystery'}])
        self.assertEqual({s: p.read_bytes() for s, p in paths.items()}, before)
        done = core.task_fix_status(self.root, apply=True)
        self.assertTrue(done['applied'])
        meta = core.parse_meta(paths['Complete'].read_text())
        self.assertEqual((meta['status'], meta['old_status']), ('done', 'Complete'))
        self.assertEqual(paths['mystery'].read_bytes(), before['mystery'])
        self.assertEqual(core.task_fix_status(self.root)['renames'], [])

    def test_renamed_complete_task_is_not_claimable(self):
        self.task('OLD', 'complete'); self.task('NEW', 'ready')
        core.task_fix_status(self.root, apply=True)
        statuses = {t['id']: t['status'] for t in core.task_list(self.root)}
        self.assertEqual(statuses['OLD'], 'done')
        self.assertEqual(core.claim_next(self.root, 'w1')['task'], 'NEW')

class UnknownStatusHintTests(_Base):
    """OFF2-FIXSTATUS: investigating/superseded are built in; unknown words get a next hint naming status_aliases."""

    def test_investigating_and_superseded_are_renamed_keeping_old_status(self):
        a = self.task('A', 'investigating'); b = self.task('B', 'superseded')
        preview = core.task_fix_status(self.root)
        self.assertEqual({r['from']: r['to'] for r in preview['renames']}, {'investigating': 'in_progress', 'superseded': 'done'})
        self.assertEqual(preview['unknown'], [])
        self.assertEqual(preview['next'], 'ws task fix-status --yes')
        core.task_fix_status(self.root, apply=True)
        meta_a, meta_b = core.parse_meta(a.read_text()), core.parse_meta(b.read_text())
        self.assertEqual((meta_a['status'], meta_a['old_status']), ('in_progress', 'investigating'))
        self.assertEqual((meta_b['status'], meta_b['old_status']), ('done', 'superseded'))
        self.assertEqual(core.task_fix_status(self.root, apply=True)['next'], '')

    def test_unknown_status_next_names_it_and_status_aliases(self):
        self.task('A', 'parked-forever'); self.task('B', 'parked-forever'); self.task('C', 'abandoned')
        result = core.task_fix_status(self.root)
        self.assertEqual(len(result['unknown']), 3)
        self.assertIn('abandoned, parked-forever', result['next'])  # sorted, deduplicated
        self.assertEqual(result['next'].count('parked-forever'), 1)
        self.assertIn('status_aliases', result['next'])
        self.assertIn('ws task fix-status', result['next'])
        self.assertFalse(result['next'].startswith('ws task fix-status --yes'))

    def test_renames_pending_plus_unknown_keeps_yes_first(self):
        self.task('A', 'complete'); self.task('B', 'parked-forever')
        preview = core.task_fix_status(self.root)
        self.assertTrue(preview['next'].startswith('ws task fix-status --yes; then map '), preview['next'])
        self.assertIn('parked-forever', preview['next'])
        applied = core.task_fix_status(self.root, apply=True)
        self.assertTrue(applied['next'].startswith('map '), applied['next'])
        self.assertIn('parked-forever', applied['next'])
        self.assertNotIn('--yes', applied['next'])


class StatusAliasConfigTests(_Base):
    """OFF-STATUS-ALIAS: workspace.json status_aliases extends the built-in map; the user's words win."""

    def set_aliases(self, aliases):
        path = self.root / 'workspace.json'
        cfg = json.loads(path.read_text(encoding='utf-8'))
        cfg['status_aliases'] = aliases
        path.write_text(json.dumps(cfg), encoding='utf-8')

    def test_alias_is_read_as_canonical(self):
        self.set_aliases({'shipped': 'done', 'Wip': 'review'})
        merged = core.status_aliases(self.root)
        self.assertEqual(merged['shipped'], 'done')
        self.assertEqual(merged['wip'], 'review')  # user wins over the built-in wip -> in_progress
        self.assertEqual(merged['complete'], 'done')  # built-ins stay
        self.task('A', 'shipped')
        report = core.validate(self.root)
        self.assertTrue(report['valid'])
        self.assertIn('use done (`ws task fix-status` previews the rename)', '\n'.join(report['warnings']))
        core.task_new(self.root, 'B', 'B')
        core.checkpoint(self.root, 'B', 'shipped')
        self.assertEqual(core.parse_meta(core.task_path(self.root, 'B').read_text())['status'], 'done')

    def test_bad_alias_value_is_a_validation_error_naming_each(self):
        self.set_aliases({'x': 'finished_ok', 'y': 'done', 'z': 7})
        errors = '\n'.join(core.validate(self.root)['errors'])
        self.assertIn('"x" maps to \'finished_ok\'', errors)
        self.assertIn('"z" maps to 7', errors)
        self.assertNotIn('"y"', errors)
        self.assertNotIn('x', core.status_aliases(self.root))
        with self.assertRaises(core.WsError) as caught:
            core.task_fix_status(self.root)
        self.assertIn('"x"', str(caught.exception))

    def test_fix_status_rewrites_and_keeps_old_value(self):
        self.set_aliases({'shipped': 'done'})
        path = self.task('S', 'shipped')
        self.assertEqual(core.task_fix_status(self.root)['renames'], [{'task': 'S', 'from': 'shipped', 'to': 'done'}])
        core.task_fix_status(self.root, apply=True)
        meta = core.parse_meta(path.read_text())
        self.assertEqual((meta['status'], meta['old_status']), ('done', 'shipped'))

    def test_no_config_behaviour_unchanged(self):
        self.assertEqual(core.status_aliases(self.root), core.STATUS_ALIASES)
        self.task('A', 'shipped')
        self.assertEqual(core.task_fix_status(self.root)['unknown'], [{'task': 'A', 'status': 'shipped'}])
        self.assertEqual(core.status_alias_problems(core.config(self.root)), [])


if __name__ == '__main__':
    unittest.main()
