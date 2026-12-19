"""Parallel hook processes must not lose updates in the per-session discipline state file."""
import json
import multiprocessing
import os
import sys
import time
import unittest
from pathlib import Path

from test_ws import Base
from ws import core, digest_hint, discipline, guards

PROCS, EACH = 4, 8
SESSION = 'lock-session'


def _state(root):
    return json.loads((root / '.ws' / 'discipline' / (core.digest_text(SESSION)[:16] + '.json')).read_text(encoding='utf-8'))


def _worker(args):
    root, index, barrier = args
    barrier.wait()
    for n in range(EACH):
        name = Path(root) / f'f{index}-{n}.txt'
        name.write_text('x', encoding='utf-8')
        payload = {'hook_event_name': 'PostToolUse', 'session_id': SESSION, 'tool_name': 'Read', 'tool_input': {'file_path': str(name)}, 'tool_response': 'ok'}
        digest_hint._repeat_read(Path(root), payload)
        fail = {'hook_event_name': 'PostToolUseFailure', 'session_id': SESSION, 'tool_name': 'Bash',
                'tool_input': {'command': f'cmd-{index}-{n}'}, 'error': 'Exit code 1\nboom'}
        discipline.hook(Path(root), fail)
        guards._denial_streak({'session_id': SESSION, 'cwd': str(root)}, True)


class DisciplineLockTests(Base):
    @unittest.skipIf(sys.platform == 'win32', 'fork context is POSIX-only')
    def test_parallel_hooks_lose_no_updates(self):
        ctx = multiprocessing.get_context('fork')
        barrier = ctx.Barrier(PROCS)
        procs = [ctx.Process(target=_worker, args=((self.root, i, barrier),)) for i in range(PROCS)]
        for proc in procs: proc.start()
        for proc in procs: proc.join(120)
        self.assertEqual([proc.exitcode for proc in procs], [0] * PROCS)
        state = _state(self.root)
        reads = state.get('reads', {})
        self.assertEqual(len(reads), PROCS * EACH, f'lost reads: {len(reads)} of {PROCS * EACH}')
        self.assertEqual(state.get('denials'), min(PROCS * EACH, 1000), 'lost denial counts')
        counted = [k for k, v in state.items() if k not in ('reads', 'denials')]
        self.assertEqual(len(counted), PROCS * EACH, f'lost command counts: {len(counted)} of {PROCS * EACH}')

    def test_lock_timeout_skips_the_write(self):
        path = self.root / '.ws' / 'discipline' / 'x.json'
        old = core.LOCK_WAIT
        core.LOCK_WAIT = 0.1
        try:
            with core.state_lock(path):
                with self.assertRaises(core.WsError):
                    with core.state_lock(path): pass
        finally:
            core.LOCK_WAIT = old

    def test_prune_keeps_a_lock_beside_a_live_state_file(self):
        directory = self.root / '.ws' / 'discipline'
        directory.mkdir(parents=True)
        old = time.time() - 30 * 86400
        for name in ('live.json', 'live.lock', 'gone.lock'):
            (directory / name).write_text('x', encoding='utf-8')
        for name in ('live.lock', 'gone.lock'): os.utime(directory / name, (old, old))
        digest_hint._prune(directory)
        self.assertTrue((directory / 'live.lock').exists())
        self.assertFalse((directory / 'gone.lock').exists())
