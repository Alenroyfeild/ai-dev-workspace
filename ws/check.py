"""Run one bounded check and save its exit-derived checkpoint."""
import codecs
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
    decoder = codecs.getincrementaldecoder('utf-8')(errors='replace')
    total = 0
    truncated = False
    try:
        chunk = process.stdout.read(_CHUNK)
        while chunk:
            upcoming = process.stdout.read(_CHUNK)
            remaining = MAX_OUTPUT - total
            if truncated or remaining <= 0:
                truncated = True
            else:
                cut = min(remaining, len(chunk))
                # Only when the cap is reached here: never end inside a multi-byte UTF-8 character.
                if remaining < len(chunk) or (remaining == len(chunk) and upcoming):
                    while cut > 0 and ((chunk[cut] if cut < len(chunk) else upcoming[0]) & 0xC0) == 0x80:
                        cut -= 1
                visible = chunk[:cut]
                if output is None:
                    sys.stdout.write(decoder.decode(visible))
                    sys.stdout.flush()
                else:
                    output.write(visible)
                    output.flush()
                total += len(visible)
                if cut < len(chunk):
                    truncated = True
            chunk = upcoming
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


def run(root, task_id, command, next_action=None, expected_sha=None, worker=None, token=None, notes=None, finish=False):
    """Run the command, then checkpoint its result without guessing a next action.

    finish=True (`--status done`): a passing command saves done, a failing one saves in_progress."""
    task_id = core.claimed_task_id(root, task_id, 'pass the ID: `ws check <id> -- <command>`')
    snapshot = core.task_read(root, task_id, ['Next action'])
    if snapshot.get('conflicted'):
        raise core.WsError(core.conflict_hint(task_id))
    given_next = next_action
    saved_next = snapshot['sections']['Next action']
    next_action = given_next if given_next is not None else saved_next
    if not next_action and not finish:
        raise core.WsError('No saved next action; pass `--next "<exact next action>"` before running the check.')

    code = _stream(command)
    note_values = dict(notes or {})
    if code:
        detail = core.redact(core.strip_private(shlex.join(command)))[:160]
        note_values['Failures'] = f'Check failed with exit code {code}: {detail}'
    status = 'in_progress'
    try:
        after = core.task_read(root, task_id, ['Next action'])  # the check may have run long: use the task as it is now
        if after.get('conflicted'):
            raise core.WsError(core.conflict_hint(task_id))
        sha = expected_sha if expected_sha is not None else after['sha']
        if code == 0:
            status = 'done' if finish or after['meta'].get('status') == 'done' else 'review'
        if finish:  # like `ws checkpoint --status done`: a given --next is kept; the saved one is not carried into done
            if code == 0: next_action = given_next or ''
            else: next_action = given_next or saved_next or 'Fix the failing check and run it again.'
        core.checkpoint(root, task_id, status, next_action, sha, worker, token, note_values)
        print(f'ws check: checkpoint saved with status {status}.', file=sys.stderr)
    except (core.WsError, OSError) as exc:
        print(f'ws check: checkpoint not saved: {core.redact(str(exc))}', file=sys.stderr)
        if code == 0:
            print('ws check: the check passed but nothing was saved; exiting 3.', file=sys.stderr)
            return 3
    return code
