"""Run one bounded check and save its exit-derived checkpoint."""
import shlex
import subprocess
import sys

from . import core

MAX_OUTPUT = 64 * 1024
_CHUNK = 8192


def _stream(command):
    """Stream child output up to MAX_OUTPUT, drain the rest, and return its exit code."""
    try:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except OSError as exc:
        print(f'ws check: could not start command: {core.redact(str(exc))}', file=sys.stderr)
        return 127
    output = getattr(sys.stdout, 'buffer', None)
    total = 0
    truncated = False
    try:
        while True:
            chunk = process.stdout.read(_CHUNK)
            if not chunk:
                break
            remaining = MAX_OUTPUT - total
            if remaining > 0:
                visible = chunk[:remaining]
                if output is None:
                    sys.stdout.write(visible.decode('utf-8', errors='replace'))
                    sys.stdout.flush()
                else:
                    output.write(visible)
                    output.flush()
                total += len(visible)
            if len(chunk) > max(remaining, 0):
                truncated = True
    finally:
        process.stdout.close()
    if truncated:
        marker = b'\n[ws check output truncated after 65536 bytes]\n'
        if output is None:
            sys.stdout.write(marker.decode())
            sys.stdout.flush()
        else:
            output.write(marker)
            output.flush()
    return process.wait()


def run(root, task_id, command, next_action=None, expected_sha=None, worker=None, token=None, notes=None):
    """Run the command, then checkpoint its result without guessing a next action."""
    task_id = core.claimed_task_id(root, task_id, 'pass the ID: `ws check <id> -- <command>`')
    snapshot = core.task_read(root, task_id, ['Next action'])
    if snapshot.get('conflicted'):
        raise core.WsError(core.conflict_hint(task_id))
    next_action = next_action if next_action is not None else snapshot['sections']['Next action']
    if not next_action:
        raise core.WsError('No saved next action; pass `--next "<exact next action>"` before running the check.')

    code = _stream(command)
    status = 'review' if code == 0 else 'in_progress'
    note_values = dict(notes or {})
    if code:
        detail = core.redact(core.strip_private(shlex.join(command)))[:160]
        note_values['Failures'] = f'Check failed with exit code {code}: {detail}'
    try:
        core.checkpoint(root, task_id, status, next_action,
                        expected_sha if expected_sha is not None else snapshot['sha'],
                        worker, token, note_values)
        print(f'ws check: checkpoint saved with status {status}.', file=sys.stderr)
    except (core.WsError, OSError) as exc:
        print(f'ws check: checkpoint not saved: {core.redact(str(exc))}', file=sys.stderr)
    return code
