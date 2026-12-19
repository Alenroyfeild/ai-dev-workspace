import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from unittest import mock
from test_ws import Base, KIT
from ws import core


class ConcurrentReadRetryTests(Base):
    def test_workspace_readers_retry_transient_windows_open_errors(self):
        task = core.task_path(self.root, 'T-1')
        readers = (
            (core.read_lenient, task), (core.read_exact, task), (core.read_text, task),
            (lambda _: core.task_items(self.root, 'T-1'), task),
            (lambda _: core.config(self.root), self.root / 'workspace.json'),
        )
        for reader, path in readers:
            with self.subTest(reader=reader):
                self.assert_retries_open(reader, path)

    def assert_retries_open(self, reader, path):
        expected = reader(path)
        original_open = Path.open
        low_open = os.open
        attempts = []

        def check_open(file):
            if Path(file).resolve() == path.resolve():
                attempts.append(file)
                if len(attempts) <= 2:
                    raise PermissionError('fixture sharing violation')

        def open_file(file, *args, **kwargs):
            check_open(file)
            return original_open(file, *args, **kwargs)

        def open_fd(file, *args, **kwargs):
            check_open(file)
            return low_open(file, *args, **kwargs)

        with mock.patch.object(core, 'WINDOWS', True), mock.patch.object(core.time, 'sleep') as sleep, \
                mock.patch.object(Path, 'open', open_file), mock.patch.object(os, 'open', open_fd):
            self.assertEqual(reader(path), expected)
        self.assertEqual(len(attempts), 3)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [0.05, 0.1])

    def test_permission_error_is_raised_after_the_windows_retry_window(self):
        path = core.task_path(self.root, 'T-1')
        error = PermissionError('fixture still in use')
        for native, expected_attempts, expected_seconds in ((True, 6, 1.55), (False, 1, 0)):
            with self.subTest(windows=native), mock.patch.object(core, 'WINDOWS', native), \
                    mock.patch.object(Path, 'open', side_effect=error) as open_file, \
                    mock.patch.object(core.time, 'sleep') as sleep, self.assertRaises(PermissionError) as raised:
                core.read_lenient(path)
            self.assertIs(raised.exception, error)
            self.assertEqual(open_file.call_count, expected_attempts)
            self.assertAlmostEqual(sum(call.args[0] for call in sleep.call_args_list), expected_seconds)

    def test_other_open_errors_do_not_retry_on_windows(self):
        path = core.task_path(self.root, 'T-1')
        with mock.patch.object(core, 'WINDOWS', True), mock.patch.object(Path, 'open', side_effect=FileNotFoundError) as opened, \
                mock.patch.object(core.time, 'sleep') as sleep, self.assertRaises(FileNotFoundError):
            core.read_lenient(path)
        opened.assert_called_once()
        sleep.assert_not_called()


class ConcurrentWriteTests(Base):
    def holder(self, seconds):
        ready = threading.Event()
        def hold():
            with core.lock(self.root):
                ready.set(); time.sleep(seconds)
        thread = threading.Thread(target=hold); thread.start(); ready.wait(5)
        return thread

    def test_a_writer_waits_for_a_short_lock_instead_of_failing(self):
        core.claim(self.root, 'T-1', 'synthetic')
        thread = self.holder(0.4)
        try: core.remember(self.root, 'use Postgres, not SQLite')
        finally: thread.join()
        self.assertIn('Decision: use Postgres', core.task_read(self.root, 'T-1', ['Handoff'])['sections']['Handoff'])

    def test_concurrent_remember_and_checkpoint_lose_nothing(self):
        core.claim(self.root, 'T-1', 'synthetic')
        errors = []
        def run(call, *args):
            try: call(self.root, *args)
            except core.WsError as exc: errors.append(str(exc))
        threads = [threading.Thread(target=run, args=(core.remember, f'decision number {i}')) for i in range(6)]
        threads += [threading.Thread(target=run, args=(core.checkpoint, 'T-1', 'in_progress', f'next step {i}')) for i in range(4)]
        # Ten writers at once is far beyond real use; a slow runner (Windows fsync) must not turn the 4 s wait into a flake.
        with mock.patch.object(core, 'LOCK_WAIT', 120.0):
            for t in threads: t.start()
            for t in threads: t.join()
        self.assertEqual(errors, [])
        record = core.task_read(self.root, 'T-1', ['Handoff'])
        for i in range(6): self.assertIn(f'decision number {i}', record['sections']['Handoff'])
        self.assertEqual(record['meta']['checkpoint_count'], '4')

    def test_stop_hook_waits_for_the_lock_and_still_captures(self):
        core.claim(self.root, 'T-1', 'synthetic')
        transcript = self.root / 'session.jsonl'
        transcript.write_text(json.dumps({'type': 'assistant', 'message': {'content': [
            {'type': 'tool_use', 'name': 'Read'}, {'type': 'text', 'text': 'Next step: add the migration.'}]}}))
        thread = self.holder(0.8)
        try:
            result = subprocess.run([sys.executable, str(KIT / 'bin/ws'), 'nudge', '--hook'], cwd=self.root, capture_output=True, text=True,
                                    input=json.dumps({'hook_event_name': 'Stop', 'transcript_path': str(transcript)}))
        finally: thread.join()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('add the migration', core.task_read(self.root, 'T-1', ['Handoff'])['sections']['Handoff'])


class DeadEndTests(Base):
    def test_a_later_dead_end_does_not_erase_earlier_ones(self):
        core.checkpoint(self.root, 'T-1', 'in_progress', 'x', notes={'Do not redo': 'Session cookies: break the mobile app'})
        core.checkpoint(self.root, 'T-1', 'in_progress', 'y', notes={'Do not redo': 'Polling every second: trips the rate limit',
                                                                    'Failures': 'Multipart upload: server rejects it'})
        core.checkpoint(self.root, 'T-1', 'in_progress', 'z', notes={'Failures': 'Retry loop: still 429', 'Do not redo': 'Polling every second: trips the rate limit'})
        sections = core.task_read(self.root, 'T-1', ['Do not redo', 'Failures'])['sections']
        self.assertIn('Session cookies', sections['Do not redo'])
        self.assertEqual(sections['Do not redo'].count('Polling every second'), 1)
        self.assertIn('Multipart upload', sections['Failures'])
        self.assertIn('Retry loop', sections['Failures'])


class PackWriteTests(Base):
    def test_pack_add_takes_the_workspace_lock(self):
        with mock.patch.object(core, 'LOCK_WAIT', 0, create=True), core.lock(self.root):
            with self.assertRaisesRegex(core.WsError, 'Another workspace update'):
                core.pack_add(self.root, 'ios')

    def test_pack_add_writes_workspace_json_atomically(self):
        original = (self.root / 'workspace.json').read_bytes()
        real = core.atomic_write
        def failing(path, text):
            if Path(path).name == 'workspace.json': raise OSError('disk full')
            return real(path, text)
        with mock.patch.object(core, 'atomic_write', failing):
            with self.assertRaises(OSError): core.pack_add(self.root, 'obsidian')
        self.assertEqual((self.root / 'workspace.json').read_bytes(), original)

    def test_private_pack_keeps_non_ascii_rules_under_a_legacy_locale(self):
        source = Path(self.tmp.name) / 'pack'; (source / 'vault').mkdir(parents=True)
        (source / 'pack.json').write_text(json.dumps(dict(name='private-team', version='1.0', kind='domain', description='Synthetic')))
        (source / 'AGENTS.snippet.md').write_text('Synthetic rule.\n')
        (self.root / 'AGENTS.md').write_text('# Rules\nAlways use the → arrow.\n', encoding='utf-8')
        env = {**os.environ, 'HOME': self.tmp.name, 'PYTHONUTF8': '0', 'PYTHONCOERCECLOCALE': '0', 'LC_ALL': 'en_US.ISO8859-1'}
        for command in (['add', '--from', str(source)], ['remove', 'private-team']):
            proc = subprocess.run([sys.executable, str(KIT / 'bin/ws'), 'pack', *command], cwd=self.root, env=env, text=True, capture_output=True, timeout=20)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn('Always use the → arrow.', (self.root / 'AGENTS.md').read_text(encoding='utf-8'))
