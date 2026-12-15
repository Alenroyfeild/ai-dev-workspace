"""Run one bounded check and save its exit-derived checkpoint."""
import codecs
import datetime
import glob
import os
import shlex
import subprocess
import sys
from pathlib import Path

from . import core

MAX_OUTPUT = 64 * 1024
_CHUNK = 8192
CHECK_LINE = '- Check passed (exit 0): '
MAX_CHECK_LINES = 10
KEEP_CHECK_LOGS = 5


class CommandNotStarted(Exception):
    """Popen failed before a child process existed."""


def _stream(command):
    """Stream child output up to MAX_OUTPUT, drain the rest, and return its exit code."""
    try:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except OSError as exc:
        raise CommandNotStarted(exc) from exc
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


def _log_path(root, task_id):
    """A fresh Tasks/logs/<ID>.check-<UTC stamp>.txt next to split-log's file; never overwrites an older one."""
    logs = core.inside(core.vault(root) / 'Tasks' / 'logs', [root])
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    path, n = logs / f'{task_id}.check-{stamp}.txt', 1
    while path.exists():
        n += 1
        path = logs / f'{task_id}.check-{stamp}-{n:03d}.txt'
    return path


def _prune(path, task_id):
    """Keep only the newest KEEP_CHECK_LOGS check logs of this task."""
    names = sorted(glob.glob(glob.escape(str(path.parent / f'{task_id}.check-')) + '*.txt'), key=lambda n: n[:-4])  # stem order: a same-second -002 follows its base
    for old in names[:-KEEP_CHECK_LOGS]:
        try: os.remove(old)
        except OSError: pass


def _stream_tail(root, task_id, command, tail):
    """Run the command with all output in a log file (redacted); print only the last `tail` lines and the path."""
    path = _log_path(root, task_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(path, 'wb') as handle:
            try:
                process = subprocess.Popen(command, stdout=handle, stderr=subprocess.STDOUT)
            except OSError as exc:
                raise CommandNotStarted(exc) from exc
            code = process.wait()
    except CommandNotStarted:
        path.unlink(missing_ok=True)
        raise
    text = path.read_bytes().decode('utf-8', errors='replace')
    text = core.redact(core.strip_private(text))
    path.write_text(text, encoding='utf-8')
    _prune(path, task_id)
    lines = text.splitlines()
    shown = lines[-tail:] if tail else []
    relative = path.relative_to(Path(root).resolve()).as_posix() if Path(root).resolve() in path.parents else path.as_posix()
    sys.stdout.write(''.join(f'{line}\n' for line in shown))
    sys.stdout.write(f'full output: {relative} ({len(lines)} lines)\n')
    sys.stdout.flush()
    return code, relative


def run(root, task_id, command, next_action=None, expected_sha=None, worker=None, token=None, notes=None, tail=None):
    """Run the command, then checkpoint its result without guessing a next action."""
    task_id = core.claimed_task_id(root, task_id, 'pass the ID: `ws check --task <id> -- <command>`')
    snapshot = core.task_read(root, task_id, ['Next action'])
    if snapshot.get('conflicted'):
        raise core.WsError(core.conflict_hint(task_id))
    next_action = next_action if next_action is not None else snapshot['sections']['Next action']
    if not next_action:
        raise core.WsError('No saved next action; pass `--next "<exact next action>"` before running the check.')
    core.refuse_placeholder_next(core.plain_text(next_action))  # before anything runs

    log_ref = None
    try:
        if tail is None:
            code = _stream(command)
        else:
            code, log_ref = _stream_tail(root, task_id, command, tail)
    except CommandNotStarted as exc:
        detail = core.redact(str(exc.__cause__ or exc))
        hint = ' Pass the words unquoted after --.' if len(command) == 1 and any(c.isspace() for c in command[0]) else ''
        print(f'ws check: command did not start: {detail}; nothing ran and nothing was saved.{hint}', file=sys.stderr)
        return 127
    note_values = dict(notes or {})
    if code:
        detail = core.redact(core.strip_private(shlex.join(command)))[:160]
        note_values['Failures'] = f'Check failed with exit code {code}: {detail}'
    status = 'in_progress'
    try:
        after = core.task_read(root, task_id, ['Next action', 'Evidence'])  # the check may have run long: use the task as it is now
        if after.get('conflicted'):
            raise core.WsError(core.conflict_hint(task_id))
        sha = expected_sha if expected_sha is not None else after['sha']
        if code == 0:
            detail = core.redact(core.strip_private(shlex.join(command)))[:160]
            head = core._task_git(root, task_id, 'rev-parse', 'HEAD').strip()
            stamp = core.now().replace('+00:00', 'Z')
            line = f'{CHECK_LINE}{detail} at {head[:7] or "no repo"} on {stamp}'
            if log_ref: line += f' (full output: {log_ref})'
            lines = [*after['sections']['Evidence'].splitlines(), line]
            ours = [n for n, i in enumerate(lines) if i.startswith(CHECK_LINE)]
            drop = set(ours[:-MAX_CHECK_LINES])  # only ws check's own oldest lines; every other line stays as written
            note_values['Evidence'] = '\n'.join(i for n, i in enumerate(lines) if n not in drop).strip('\n')
            status = 'done' if after['meta'].get('status') == 'done' else 'review'
        core.checkpoint(root, task_id, status, next_action, sha, worker, token, note_values)
        print(f'ws check: checkpoint saved with status {status}.', file=sys.stderr)
    except (core.WsError, OSError) as exc:
        print(f'ws check: checkpoint not saved: {core.redact(str(exc))}', file=sys.stderr)
        if code == 0:
            print('ws check: the check passed but nothing was saved; exiting 3.', file=sys.stderr)
            return 3
    return code
