import contextlib
import io
import json
import os
import unittest

from test_ws import Base
from ws import cli, core, needs_you

SNAP = dict(tree='t', diff_sha='d', checks=['c'], base='b', source='s', scope=['x'], task_sha='k')  # every field _snapshot needs


class NeedsYouTests(Base):
    def run_record(self, run_id, state, **extra):
        directory = self.root / '.ws' / 'workers' / run_id
        directory.mkdir(parents=True, exist_ok=True)
        (directory / 'run.json').write_text(json.dumps(dict(id=run_id, task='T-1', state=state, **extra)), encoding='utf-8')
        return directory

    def test_empty_workspace_needs_nothing(self):
        report = needs_you.items(self.root)
        self.assertEqual(report, {'count': 0, 'items': []})
        self.assertEqual(needs_you.text(report), 'No pending reviews, blockers or worker requests.')

    def test_lists_review_and_blocked_tasks_with_the_command_to_act(self):
        core.task_new(self.root, 'T-2', 'Wait on key')
        core.task_new(self.root, 'T-3', 'Still coding')
        core.checkpoint(self.root, 'T-1', 'review', 'Read the diff and merge')
        core.checkpoint(self.root, 'T-2', 'blocked', 'Retry the deploy', notes={'Blockers': 'Need the staging key'})
        core.checkpoint(self.root, 'T-3', 'in_progress', 'Write the parser')
        report = needs_you.items(self.root)
        self.assertEqual([(i['kind'], i['id']) for i in report['items']], [('review', 'T-1'), ('blocked', 'T-2')])
        review, blocked = report['items']
        self.assertEqual(review['detail'], 'Read the diff and merge')
        self.assertEqual(review['command'], 'ws task show T-1')
        self.assertIn('Need the staging key', blocked['detail'])
        self.assertEqual(blocked['command'], 'ws task show T-2 --section Blockers')

    def test_blocked_task_without_blockers_falls_back_to_next_action(self):
        core.checkpoint(self.root, 'T-1', 'blocked', 'Ask for the schema')
        self.assertEqual(needs_you.items(self.root)['items'][0]['detail'], 'Ask for the schema')

    def test_long_text_is_clipped(self):
        core.checkpoint(self.root, 'T-1', 'review', 'word ' * 200)
        detail = needs_you.items(self.root)['items'][0]['detail']
        self.assertLessEqual(len(detail), needs_you.LIMIT)
        self.assertTrue(detail.endswith('...'))

    def test_reading_does_not_change_task_memory(self):
        core.checkpoint(self.root, 'T-1', 'blocked', 'Ask for the schema')
        tasks = sorted((self.root / 'vault' / 'Tasks').glob('*.md'))
        before = {p: p.read_bytes() for p in tasks}
        needs_you.items(self.root)
        self.assertEqual({p: p.read_bytes() for p in tasks}, before)

    def test_only_worker_runs_waiting_for_review_are_listed(self):
        self.run_record('a' * 16, 'needs-review', changed=['calc.py'], reason='')
        self.run_record('b' * 16, 'running')
        self.run_record('c' * 16, 'accepted')
        report = needs_you.items(self.root)
        self.assertEqual([(i['kind'], i['id']) for i in report['items']], [('worker', 'a' * 16)])
        self.assertEqual(report['items'][0]['command'], 'ws worker review ' + 'a' * 16)
        self.assertEqual(report['items'][0]['detail'], '1 changed files')

    def test_blocked_worker_run_suggests_discard_with_its_reason(self):
        self.run_record('a' * 16, 'needs-review', blocked=True, reason='Touched a file outside scope')
        item = needs_you.items(self.root)['items'][0]
        self.assertEqual((item['kind'], item['command'], item['detail']), ('worker', 'ws worker discard ' + 'a' * 16, 'Touched a file outside scope'))

    def test_approved_worker_run_suggests_accept(self):
        from ws import workers
        state = dict(SNAP)
        self.run_record('a' * 16, 'needs-review', review=dict(snapshot=workers._snapshot(state)), **state)
        self.assertEqual(needs_you.items(self.root)['items'][0]['command'], 'ws worker accept ' + 'a' * 16)

    def test_unapproved_worker_run_still_suggests_review(self):
        self.run_record('a' * 16, 'needs-review', **SNAP)
        self.assertEqual(needs_you.items(self.root)['items'][0]['command'], 'ws worker review ' + 'a' * 16)

    def test_stale_or_incomplete_approval_falls_back_to_review(self):
        self.run_record('a' * 16, 'needs-review', review=dict(snapshot='old'), **SNAP)
        self.run_record('b' * 16, 'needs-review', review=dict(snapshot='old'), tree='t')
        self.assertEqual([i['command'] for i in needs_you.items(self.root)['items']],
                         ['ws worker review ' + 'a' * 16, 'ws worker review ' + 'b' * 16])

    def test_unreadable_or_mismatched_worker_records_are_skipped(self):
        broken = self.root / '.ws' / 'workers' / ('d' * 16); broken.mkdir(parents=True)
        (broken / 'run.json').write_text('{not json', encoding='utf-8')
        self.run_record('e' * 16, 'needs-review').joinpath('run.json').write_text(
            json.dumps({'id': 'f' * 16, 'state': 'needs-review'}), encoding='utf-8')
        self.assertEqual(needs_you.items(self.root)['items'], [])

    @unittest.skipIf(os.name == 'nt', 'symlinks need extra rights on Windows')
    def test_symlinked_worker_run_is_skipped(self):
        real = self.run_record('a' * 16, 'needs-review')
        (self.root / '.ws' / 'workers' / ('b' * 16)).symlink_to(real, target_is_directory=True)
        self.assertEqual([i['id'] for i in needs_you.items(self.root)['items']], ['a' * 16])

    def test_cli_prints_json_and_text(self):
        core.checkpoint(self.root, 'T-1', 'review', 'Merge it')
        for flags, check in ((['--json'], lambda s: json.loads(s)['count'] == 1),
                             (['--text'], lambda s: s.startswith('Needs you: 1') and 'Next: ws task show T-1' in s)):
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                self.assertEqual(cli.main(['--workspace-root', str(self.root), 'needs-you', *flags]), 0)
            self.assertTrue(check(buffer.getvalue()), buffer.getvalue())


if __name__ == '__main__':
    unittest.main()
