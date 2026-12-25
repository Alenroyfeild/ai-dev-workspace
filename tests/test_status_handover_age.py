import json
from unittest import mock

from test_ws import Base
from testutil import run_ws
from ws import core, handover

OLD = '2020-01-01T00:00:00+00:00'
NEW = '2020-01-01T00:01:00+00:00'
EPOCH = 1577836800
CUE = 'and notes were saved since.'
EXPECTED = ('Codex got the brief of T-1 after Claude Code did, and notes were saved since. '
            'For Claude Code, start a new session or run `ws brief` there.')


class StatusHandoverAgeTests(Base):
    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'fixture')

    def save(self, stamp, task='T-1', step='Review totals'):
        with mock.patch.object(core, 'now', return_value=stamp):
            core.checkpoint(self.root, task, 'in_progress', step)

    def receipt(self, client, task='T-1', at=EPOCH + 30):
        with mock.patch.object(handover.time, 'time', return_value=float(at)):
            handover.record(self.root, client, task)

    def status(self, *args):
        result = run_ws('--workspace-root', self.root, 'status', *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def report(self):
        return json.loads(self.status('--json'))

    def snapshot(self):
        return {p.relative_to(self.root): (p.read_bytes(), p.stat().st_mtime_ns)
                for p in self.root.rglob('*') if p.is_file()}

    def no_warning(self):
        report = self.report()
        self.assertNotIn('brief_handover_notice', report)
        self.assertFalse(any(row.get('notes_newer') for row in report['brief_handovers'].values()))

    def test_only_one_assistant_saves_three_times_no_warning(self):
        self.receipt('claude')
        for n in range(3):
            self.save(f'2020-01-01T00:01:0{n}+00:00', step=f'Step {n}')
            self.no_warning()

    def test_a_then_b_then_save_warns_a_only(self):
        self.save(OLD)
        self.receipt('claude')
        self.receipt('codex', at=EPOCH + 40)
        self.no_warning()
        with mock.patch.object(core, 'now', return_value=NEW):
            core.remember(self.root, 'Amounts use cents', 'T-1')
        self.assertIn('Amounts use cents', core.brief(self.root, 'T-1'))
        before = self.snapshot()
        self.assertIn(EXPECTED, self.status('--text'))
        report = self.report()
        self.assertEqual(report['brief_handover_notice'], EXPECTED)
        self.assertTrue(report['brief_handovers']['claude']['notes_newer'])
        self.assertFalse(report['brief_handovers']['codex'].get('notes_newer'))
        self.assertEqual(self.snapshot(), before)

    def test_a_b_save_then_a_restarts_no_warning(self):
        self.receipt('claude')
        self.receipt('codex', at=EPOCH + 40)
        self.save(NEW)
        self.assertIn(EXPECTED, self.status('--text'))
        self.receipt('claude', at=EPOCH + 61)
        self.no_warning()

    def test_one_line_for_multiple_assistants_same_task_only(self):
        self.save(NEW)
        self.receipt('claude', at=EPOCH + 20)
        self.receipt('codex', at=EPOCH + 30)
        self.receipt('cursor', at=EPOCH + 40)
        core.task_new(self.root, 'T-2', 'Next task')
        self.receipt('vscode', 'T-2', EPOCH + 62)
        rows = [line for line in self.status('--text').splitlines() if CUE in line]
        self.assertEqual(len(rows), 1)
        self.assertIn('For Claude Code', rows[0])
        self.assertIn('For Codex', rows[0])
        self.assertNotIn('For Cursor', rows[0])
        self.assertNotIn('VS Code', rows[0])

    def test_same_branchless_record_with_open_failure_and_extra_receipts(self):
        with mock.patch.object(core, 'now', return_value=NEW):
            core.checkpoint(self.root, 'T-1', 'in_progress', 'Review totals', notes={
                'Evidence': '- Check failed (exit 1): python example.py at no-git on 2020-01-01T00:00:40Z\n'
                            '- Check passed (exit 0): python other.py at no-git on 2020-01-01T00:00:50Z'})
        for i in range(4):
            core.task_new(self.root, f'other-{i}', f'Other {i}')
            self.receipt('claude', f'other-{i}', EPOCH + i)
        self.receipt('claude')
        self.receipt('codex', at=EPOCH + 40)
        self.assertIn('Failed earlier, not run again since: python example.py.', core.brief(self.root, 'T-1'))
        report = self.report()
        self.assertTrue(report['brief_handovers']['claude']['notes_newer'])
        self.assertEqual(len(report['brief_handovers']['claude']['other_tasks']), 2)
        self.assertEqual(sum(CUE in line for line in self.status('--text').splitlines()), 1)

    def test_automatic_checkpoint_is_not_a_save_and_legacy_second_is_unknown(self):
        path = core.task_path(self.root, 'T-1')
        text = core.set_meta(path.read_text(encoding='utf-8'),
                             {'status': 'in_progress', 'checkpoint_count': '1', 'checkpoint_at': NEW})
        path.write_text(core.set_section(text, 'Next action', core.BRANCH_NEXT), encoding='utf-8')
        self.receipt('claude')
        self.receipt('codex', at=EPOCH + 40)
        self.no_warning()
        with mock.patch.object(core, 'now', return_value=NEW):
            core.remember(self.root, 'Amounts use cents', 'T-1')
        self.assertIn(EXPECTED, self.status('--text'))
        self.receipt('codex', at=EPOCH + 60)
        raw = next(p for p in (self.root / '.ws' / 'handover').glob('codex-*.json'))
        row = json.loads(raw.read_text(encoding='utf-8'))
        row.pop('exact')
        raw.write_text(json.dumps(row), encoding='utf-8')
        self.no_warning()

    def test_equal_unknown_future_claim_only_and_done_do_not_warn(self):
        self.no_warning()
        self.receipt('claude')
        self.receipt('codex', at=EPOCH + 40)
        self.no_warning()  # a claim is not a save
        self.save(NEW)
        self.receipt('codex', at=EPOCH + 60)
        self.no_warning()
        self.receipt('codex', at=EPOCH + 30)
        self.no_warning()  # equal receipt times
        self.receipt('codex', at=EPOCH + 40)
        self.save('9999-01-01T00:00:00+00:00')
        self.no_warning()
        with mock.patch.object(core, 'now', return_value=NEW):
            core.checkpoint(self.root, 'T-1', 'done', '')
        self.no_warning()
