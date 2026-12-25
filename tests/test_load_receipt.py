"""The local record of when a hook handed the brief to each assistant."""
import contextlib
import io
import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock
from test_ws import Base
import test_start
import test_worktree_branch
from ws import cli, closed_followup, core, handover

SID = '44444444-4444-4444-8444-444444444444'
git = test_worktree_branch.git


class LoadReceiptTests(Base):
    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'synthetic')
        self.folder = self.root / '.ws/handover'

    def run_ws(self, *args, payload=None):
        out, err = io.StringIO(), io.StringIO()
        stdin = io.StringIO(json.dumps(payload or {'hook_event_name': 'SessionStart', 'session_id': SID}))
        with mock.patch.object(sys, 'stdin', stdin), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(['--workspace-root', str(self.root), *args])
        self.assertEqual(code, 0, err.getvalue())
        return out.getvalue()

    def hook(self, client='claude'):
        return self.run_ws('brief', '--hook', *([] if client == 'claude' else ['--client', client]))

    def rows(self):
        return [json.loads(p.read_text(encoding='utf-8')) for p in sorted(self.folder.glob('*.json'))]

    def status(self):
        return self.run_ws('status', '--text')

    def fields(self, command='status'):
        return json.loads(self.run_ws(command, '--json') if command == 'doctor' else self.run_ws(command))['brief_handovers']

    def choose(self, *assistants):
        path = self.root / 'workspace.json'
        data = json.loads(path.read_text(encoding='utf-8'))
        data['assistants'] = list(assistants)
        path.write_text(json.dumps(data), encoding='utf-8')

    def put(self, name, **row):
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / name).write_text(json.dumps(row), encoding='utf-8')

    def test_hook_stores_no_text_of_the_notes(self):
        before = int(time.time())
        self.assertIn('T-1', self.hook('codex'))
        row, = self.rows()
        self.assertEqual(sorted(row), ['at', 'client', 'exact', 'parts', 'place', 'task', 'ws'])
        self.assertEqual(row['parts'], ['Evidence', 'Blockers', 'Next action', 'Handoff', 'Do not redo'])  # headings only
        self.assertRegex(row['place'], r'^([0-9a-f]{16})?$')  # a digest, no path and no branch name
        self.assertEqual((row['client'], row['task'], row['ws']), ('codex', 'T-1', core.kit_meta()['version']))
        self.assertTrue(before <= row['at'] <= time.time())
        stored = ''.join(p.name + p.read_text(encoding='utf-8') for p in self.folder.iterdir())
        for private in (SID, core.digest_text(SID)[:16], str(self.root), 'Crash'):
            self.assertNotIn(private, stored)

    def test_status_and_doctor_say_per_assistant(self):
        self.choose('claude', 'codex')
        self.hook()
        for command in ('status', 'doctor'):
            text = self.run_ws(command, '--text')
            self.assertIn('Claude Code: brief handed over just now for task T-1', text)
            self.assertIn('Codex: no brief hand-over recorded yet; the next session start records one', text)
            fields = self.fields(command)
            self.assertEqual((fields['claude']['state'], fields['claude']['task']), ('recorded', 'T-1'))
            self.assertEqual(fields['codex'], {'state': 'none'})

    def test_status_says_which_assistant_got_the_brief_before_the_newest_save(self):
        self.hook(); path = next(self.folder.glob('claude-*.json')); row = json.loads(path.read_text(encoding='utf-8')); early = int(time.time()) - 7200
        path.write_text(json.dumps({**row, 'at': early, 'exact': float(early)}), encoding='utf-8'); self.assertNotIn('saved_after', self.fields()['claude'])
        core.remember(self.root, 'the cart lives in Postgres', 'T-1'); self.hook('codex')  # the correction was saved between the two
        for command in ('status', 'doctor'):
            with self.subTest(command):
                fields = self.fields(command); self.assertRegex(fields['claude']['saved_after'], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$'); self.assertNotIn('saved_after', fields['codex'])
        said = self.status(); self.assertIn('Claude Code: brief handed over 2 h ago for task T-1; newer notes saved just now\n', said); self.assertRegex(said, r'Codex: brief handed over just now for task T-1\n')
        self.hook(); self.assertNotIn('newer notes', self.status())  # handed over again
        early = int(time.time()) - 60; path.write_text(json.dumps({**row, 'at': early, 'exact': float(early)}), encoding='utf-8'); core.checkpoint(self.root, 'T-1', 'in_progress', 'write the form'); self.assertIn('for task T-1; newer notes saved', self.status())
        core.task_path(self.root, 'T-1').unlink(); self.assertNotIn('newer notes', self.status())  # nobody can say

    def test_age_is_shown_in_hours(self):
        self.put('claude-a.json', client='claude', task='T-1', at=int(time.time()) - 7300, ws='0.4.2')
        self.assertIn('Claude Code: brief handed over 2 h ago for task T-1', self.status())

    def test_manual_brief_and_nudge_record_nothing(self):
        self.run_ws('brief')
        self.run_ws('nudge', '--hook', payload={'hook_event_name': 'Stop', 'session_id': SID})
        self.assertFalse(self.folder.exists())

    def test_brief_without_a_task_says_so(self):
        core.checkpoint(self.root, 'T-1', 'done', '')
        self.hook()
        self.assertIn('Claude Code: brief handed over just now with no task selected', self.status())

    def test_recently_closed_brief_names_the_closed_task(self):
        found = ({'id': 'OLD-1', 'title': 'Old'}, {'sections': {'Follow-up after done': '> words', 'Evidence': ''}, 'meta': {'claim_token': ''}})
        closed_followup.render(found)
        self.assertEqual(core.brief_task(), 'OLD-1')

    def test_nothing_printed_records_nothing(self):
        with mock.patch.object(core, 'brief_and_summary', return_value=('', '')):
            self.hook('antigravity')
        self.assertFalse(self.folder.exists())

    def test_old_workspace_without_the_folder(self):
        self.choose('claude')
        self.assertIn('Claude Code: no brief hand-over recorded yet; the next session start records one', self.status())
        self.assertFalse(self.folder.exists())

    def test_two_hooks_at_the_same_moment_both_stay(self):
        env = dict(os.environ, WS_OFFLINE='1')
        command = [sys.executable, str(core.KIT / 'bin/ws'), '--workspace-root', str(self.root), 'brief', '--hook']
        running = [subprocess.Popen(command + extra, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
                   for extra in ([], ['--client', 'codex'], ['--client', 'cursor'], [])]
        for process in running:
            process.stdin.write(json.dumps({'hook_event_name': 'SessionStart'}).encode()); process.stdin.close()
        for process in running:
            self.assertEqual(process.wait(timeout=60), 0, process.stderr.read())
            process.stdout.close(); process.stderr.close()
        self.assertEqual(sorted(r['client'] for r in self.rows()), ['claude', 'codex', 'cursor'])
        self.assertEqual(list(self.folder.glob('*.tmp')), [])

    def test_damaged_record_is_unknown_not_none(self):
        self.choose('claude')
        self.folder.mkdir(parents=True)
        for name, data in (('claude-a.json', b'{broken'), ('claude-b.json', b'[1]'), ('claude-c.json', b'\xff' * 2000),
                           ('claude-d.json', b'{"client":"claude","task":"T-1","at":"soon","ws":"1"}'),
                           ('claude-e.json', b'[' * 900)):
            (self.folder / name).write_bytes(data)
        self.assertIn('Claude Code: unknown; the local hand-over record cannot be read', self.status())
        self.hook()
        self.assertIn('Claude Code: brief handed over just now for task T-1', self.status())

    def test_unreadable_folder_is_unknown(self):
        self.choose('claude')
        self.folder.parent.mkdir(exist_ok=True)
        self.folder.write_text('not a folder', encoding='utf-8')
        self.assertIn('T-1', self.hook())
        self.assertIn('Claude Code: unknown', self.status())

    @unittest.skipIf(os.name == 'nt' or getattr(os, 'geteuid', lambda: 1)() == 0, 'needs POSIX permissions')
    def test_read_only_folder_leaves_the_hook_output_alone(self):
        expected = self.hook()
        for path in self.folder.iterdir(): path.unlink()
        self.folder.chmod(0o500)
        try:
            self.assertEqual(self.hook(), expected)
            self.assertEqual(list(self.folder.iterdir()), [])
        finally: self.folder.chmod(0o700)  # tearDown removes the tree before addCleanup would run

    def test_a_failing_write_and_a_held_lock_do_not_delay_or_change_the_hook(self):
        expected = self.hook('cursor')
        with mock.patch('os.replace', side_effect=PermissionError('busy')):
            self.assertEqual(self.hook('cursor'), expected)
        self.assertEqual(list(self.folder.glob('*.tmp')), [])
        with core.lock(self.root):  # the record itself takes no lock
            started = time.monotonic()
            handover.record(self.root, 'codex', 'T-1')
            self.assertLess(time.monotonic() - started, core.LOCK_WAIT / 2)
        self.assertIn('codex', [r['client'] for r in self.rows()])

    def test_clock_that_goes_backwards(self):
        self.put('claude-a.json', client='claude', task='T-9', at=int(time.time()) + 86400, ws='0.4.2')
        self.assertIn("Claude Code: brief handed over (dated ahead of this computer's clock) for task T-9", self.status())
        self.hook()
        self.assertIn('Claude Code: brief handed over just now for task T-1', self.status())

    def test_unknown_or_renamed_client_is_ignored(self):
        self.put('oldname-a.json', client='oldname', task='T-1', at=int(time.time()), ws='0.4.2')
        self.put('codex-a.json', client='oldname', task='T-1', at=int(time.time()), ws='0.4.2')
        self.choose('codex')
        text = self.status()
        self.assertNotIn('oldname', text)
        self.assertIn('Codex: unknown', text)

    def test_old_entries_are_removed(self):
        for number in range(40):
            self.put(f'claude-{number:02}.json', client='claude', task=f'OLD-{number}', at=1000 + number, ws='0.4.2')
            os.utime(self.folder / f'claude-{number:02}.json', (1000 + number, 1000 + number))
        self.hook()
        self.assertEqual(len(self.rows()), 32)
        self.assertIn('T-1', [r['task'] for r in self.rows()])

    def test_sharing_and_export_leave_it_out(self):
        self.put('claude-a.json', client='claude', task='RECEIPT-MARK', at=int(time.time()), ws='0.4.2')
        text = self.run_ws('export', 'T-1', '--handoff')
        self.assertIn('Fix crash', text)
        self.assertNotIn('RECEIPT-MARK', text)
        self.assertNotIn('handover', text)

class WorktreeReceiptTests(unittest.TestCase):
    setUp = test_start.StartTests.setUp

    def ws_proc(self, cwd, *args, payload=None):
        env = dict(os.environ, WS_OFFLINE='1')
        env.pop('WS_ROOT', None)
        r = subprocess.run([sys.executable, str(core.KIT / 'bin/ws'), *args], cwd=cwd, env=env, capture_output=True,
                           encoding='utf-8', input=payload or '')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def test_each_worktree_keeps_its_own_task(self):
        self.ws_proc(self.repo, 'start', '--yes', '--no-import')
        self.ws_proc(self.repo, 'remember', 'Main decision')
        root = Path(json.loads((self.repo / '.ws-start.json').read_text(encoding='utf-8'))['workspace'])
        side = Path(self.tmp.name).resolve() / 'side'
        git(self.repo, 'worktree', 'add', '-q', str(side), '-b', 'feature-b')
        self.ws_proc(side, 'remember', 'Side decision')
        for folder in (self.repo, side):
            self.ws_proc(folder, '--workspace-root', str(root), 'brief', '--hook',
                         payload=json.dumps({'hook_event_name': 'SessionStart', 'cwd': str(folder)}))
        row = json.loads(self.ws_proc(side, 'status'))['brief_handovers']['claude']
        tasks = {row['task'], *(o['task'] for o in row['other_tasks'])}
        self.assertEqual(tasks, {t['id'] for t in core.task_list(root) if t['branch']})
        self.assertEqual(len(tasks), 2)
