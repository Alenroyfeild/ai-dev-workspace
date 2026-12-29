import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from testutil import isolate_home, run_ws
from ws import cli, core

ROOT = Path(__file__).resolve().parents[1]


class UnfinishedTaskTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        isolate_home(self, self.tmp.name)
        self.root = Path(self.tmp.name) / 'workspace'
        core.init(self.root, 'fixture')

    def add(self, task, status='ready', step='Add example', **meta):
        core.task_new(self.root, task, task, branch='topic/' + task)
        p = core.task_path(self.root, task)
        content = core.set_meta(p.read_text(encoding='utf-8'), {'status': status, **meta})
        p.write_text(core.set_section(content, 'Next action', step), encoding='utf-8')

    def args(self, *options):
        return ['--workspace-root', str(self.root), 'task', 'list', *options]

    def rows(self, *options):
        result = subprocess.run([sys.executable, str(ROOT / 'bin/ws'), *self.args(*options)],
                                cwd=ROOT, env=dict(os.environ, WS_JSON='1'), text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def snapshot(self):
        return {p.relative_to(self.root): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
                for p in self.root.rglob('*') if p.is_file()}

    def test_hundred_mixed_tasks_filter_order_limit_and_no_write(self):
        for i in range(100):
            status = ('done', 'backlog', 'ready', 'in_progress', 'review', 'blocked')[i % 6]
            self.add(f'T{i:03}', status, step=f'Next {i}', checkpoint_count='2',
                     checkpoint_at=f'2026-01-01T{i // 60:02}:{i % 60:02}:00+00:00')
        before = self.snapshot()
        expected = [i for i in range(100) if i % 6 != 0]
        for sort, ids in [('oldest', expected[:20]), ('newest', expected[::-1][:20])]:
            rows = self.rows('--unfinished', '--sort', sort)
            self.assertEqual([r['id'] for r in rows], [f'T{i:03}' for i in ids])
            for row, i in zip(rows, ids):
                self.assertEqual(row['branch'], f'topic/T{i:03}')
                self.assertEqual(row['next'], f'Next {i}')
                self.assertEqual(row['last_saved'], f'2026-01-01T{i // 60:02}:{i % 60:02}:00+00:00')
            with mock.patch.object(cli, 'human', return_value=True):
                result = run_ws(*self.args('--unfinished', '--sort', sort))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(len(result.stdout.splitlines()), 21)
            self.assertEqual(result.stdout.splitlines()[-1], f'+{len(expected) - 20} more unfinished tasks: ws task list')
            self.assertIn(f'Next {ids[0]}', result.stdout.splitlines()[0])
        self.assertEqual(self.rows('--unfinished'), self.rows('--unfinished', '--sort', 'oldest'))
        default = self.rows()
        self.assertEqual(len(default), 100)
        self.assertNotIn('last_saved', default[0])
        self.assertEqual(self.snapshot(), before)

    def test_meaningful_saves_and_ties(self):
        self.add('A', checkpoint_count='2', checkpoint_at='2026-01-01T03:00:00+03:00',
                 remembered_at='2026-01-02T00:00:00+00:00')
        self.add('B', checkpoint_count='2', checkpoint_at='2026-01-02T05:30:00+05:30')
        self.add('C', checkpoint_count='1', step=core.BRANCH_NEXT, checkpoint_at='2026-01-03T00:00:00+00:00')
        self.add('D', claimed_at='2026-01-10T00:00:00+00:00', step='Read fixture')
        self.add('E', checkpoint_count='2', checkpoint_at='2026-01-01T00:00:00+00:00')
        self.add('F', checkpoint_at='not a date')
        for sort, ids in [('oldest', ['E', 'A', 'B', 'C', 'D', 'F']), ('newest', ['A', 'B', 'E', 'C', 'D', 'F'])]:
            rows = self.rows('--unfinished', '--sort', sort)
            self.assertEqual([r['id'] for r in rows], ids)
            self.assertEqual([r['last_saved'] for r in rows[-3:]], [None, None, None])
            self.assertEqual(next(r for r in rows if r['id'] == 'C')['next'], '')

    def test_empty_and_multiline_text(self):
        self.add('done', 'done')
        self.assertEqual(self.rows('--unfinished'), [])
        self.add('open', step='First line\nSecond line', checkpoint_count='2')
        with mock.patch.object(cli, 'human', return_value=True):
            result = run_ws(*self.args('--unfinished'))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(result.stdout.splitlines()), 1)
        self.assertIn('First line Second line', result.stdout)
        self.assertIn('not recorded', result.stdout)

    def test_actual_checkpoint_and_remember(self):
        for args in [('task', 'new', 'refund', 'Refund test', '--branch', 'topic/refund'),
                     ('claim', 'refund', '--worker', 'fixture'),
                     ('checkpoint', 'refund', '--status', 'in_progress', '--next', 'Add refund assertion'),
                     ('remember', 'Use cents', '--task', 'refund')]:
            result = run_ws('--workspace-root', self.root, *args)
            self.assertEqual(result.returncode, 0, result.stderr)
        meta = core.parse_meta(core.task_path(self.root, 'refund').read_text(encoding='utf-8'))
        row, = self.rows('--unfinished')
        self.assertEqual(row['id'], 'refund')
        self.assertEqual(row['next'], 'Add refund assertion')
        self.assertEqual(row['branch'], 'topic/refund')
        self.assertEqual(row['last_saved'], meta['remembered_at'])

    def test_overflow_notice_preserves_json_array_and_terminal_rows(self):
        for i in range(25):
            self.add(f'T{i:03}')
        result = subprocess.run([sys.executable, str(ROOT / 'bin/ws'), *self.args('--unfinished')],
                                cwd=ROOT, env=dict(os.environ, WS_JSON='1'), text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(json.loads(result.stdout)), 20)
        self.assertEqual(result.stderr.strip(), '+5 more unfinished tasks: ws task list')
        with mock.patch.object(cli, 'human', return_value=True):
            result = run_ws(*self.args('--unfinished'))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(result.stdout.splitlines()), 21)
        self.assertEqual(result.stdout.splitlines()[-1], '+5 more unfinished tasks: ws task list')
        self.add('unknown', status='paused')
        result = subprocess.run([sys.executable, str(ROOT / 'bin/ws'), *self.args('--unfinished')],
                                cwd=ROOT, env=dict(os.environ, WS_JSON='1'), text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(json.loads(result.stdout)), 20)
        self.assertEqual(result.stderr.strip(), '+5 more unfinished tasks; 1 task with unknown status: ws task list')


    def test_conflicted_first_and_unknown_counted(self):
        self.add('A', checkpoint_count='2', checkpoint_at='2026-01-01T00:00:00+00:00')
        self.add('Z-conflict')
        path = core.task_path(self.root, 'Z-conflict')
        path.write_text(path.read_text(encoding='utf-8') + '\n<<<<<<< ours\nExample A\n=======\nExample B\n>>>>>>> theirs\n',
                        encoding='utf-8')
        self.add('unknown', status='paused')
        self.add('done', status='done')
        before = self.snapshot()
        for sort in ('oldest', 'newest'):
            with mock.patch.object(cli, 'human', return_value=True):
                result = run_ws(*self.args('--unfinished', '--sort', sort))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('Z-conflict | conflicted', result.stdout.splitlines()[0])
            self.assertIn('1 task with unknown status: ws task list', result.stdout.splitlines()[-1])
            self.assertEqual([row['id'] for row in self.rows('--unfinished', '--sort', sort)], ['Z-conflict', 'A'])
        self.assertEqual(self.snapshot(), before)

    def test_sort_requires_unfinished(self):
        result = run_ws(*self.args('--sort', 'newest'))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('--unfinished', result.stderr)
