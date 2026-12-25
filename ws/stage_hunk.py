"""Experimental: stage one text hunk of a tracked file, leaving the working tree alone."""
import os
import re
import subprocess
import tempfile

from .core import WsError, command_line


def _git(repo, *args, data=None):
    try:
        return subprocess.run(['git', '-C', str(repo), '-c', 'color.ui=false', *args], capture_output=True,
                              input=data, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise WsError(f'git could not run ({exc}); install git or check the --repo path and retry.')


def _add_command(repo, file):
    """The `git add` for the whole file, safe to paste: a file name may be someone else's text, and Git reads `*` as a pattern."""
    literal = ['--literal-pathspecs'] if re.search(r'[*?\[\\]|^:', file) else []
    where = [] if str(repo) == '.' else ['-C', str(repo)]
    before = command_line(where + literal)
    return f"git {before + ' ' if before else ''}add -- {command_line([file])}"


def _text(raw):
    return raw.decode('utf-8', 'replace').strip()


def split_hunks(diff):
    """Return (header_lines, [(header_text, hunk_lines)]) from one file's diff bytes."""
    lines = diff.split(b'\n')
    if lines and lines[-1] == b'':
        lines.pop()
    header, hunks = [], []
    for line in lines:
        if line.startswith(b'@@ '):
            hunks.append((line, [line]))
        elif hunks:
            hunks[-1][1].append(line)
        else:
            header.append(line)
    return header, [(h.decode('utf-8', 'replace').split(' @@')[0] + ' @@', body) for h, body in hunks]


def _changed(body, needle):
    return any(line[:1] in (b'+', b'-') and needle in line[1:] for line in body[1:])


def stage_hunk(repo, file, match):
    """Stage the single hunk of FILE whose added or removed lines contain MATCH; return its header."""
    repo = repo or '.'
    if not match:
        raise WsError('--match needs some text; pass a distinctive part of a changed line.')
    if _git(repo, 'rev-parse', '--git-dir').returncode:
        raise WsError(f'{repo} is not a git repository; pass --repo <path> or run from inside one.')
    if _git(repo, 'ls-files', '--error-unmatch', '--', file).returncode:
        raise WsError(f'{file} is untracked (or not in this repo); stage-hunk only splits changes to tracked files. '
                      f'Run `{_add_command(repo, file)}` to stage it whole.')
    if _git(repo, 'rev-parse', '--verify', '--quiet', 'HEAD').returncode == 0:
        for row in _text(_git(repo, 'diff', '--cached', '-M', '--name-status', 'HEAD').stdout).splitlines():
            parts = row.split('\t')
            if parts[0].startswith('R') and file.replace('\\', '/') in parts[1:]:
                raise WsError(f'{file} is part of a staged rename; stage-hunk does not split renames. '
                              'Commit the rename first, then retry.')
    stat = _git(repo, 'diff', '--no-ext-diff', '--numstat', '--', file).stdout.split(b'\n')[0]
    if stat.startswith(b'-\t-\t'):
        raise WsError(f'{file} is binary; stage-hunk only works on text. Use `{_add_command(repo, file)}` to stage it whole.')
    diff = _git(repo, 'diff', '--no-ext-diff', '-U3', '--', file)
    if diff.returncode:
        raise WsError(f'git diff failed for {file}: {_text(diff.stderr)}. Check the path and retry.')
    header, hunks = split_hunks(diff.stdout)
    if not hunks:
        raise WsError(f'{file} has no unstaged changes; edit it first, or check git status.')
    needle = match.encode('utf-8')
    found = [(name, body) for name, body in hunks if _changed(body, needle)]
    if not found:
        listed = '; '.join(name for name, _ in hunks[:5])
        raise WsError(f'No hunk matched --match in {file}. Hunks: {listed}. Retry with text from a changed line.')
    if len(found) > 1:
        listed = '; '.join(name for name, _ in found[:5])
        raise WsError(f'--match fits multiple hunks in {file}: {listed}. Retry with a longer --match.')
    name, body = found[0]
    patch = b'\n'.join(header + body) + b'\n'
    fd, tmp = tempfile.mkstemp(suffix='.patch')
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(patch)
        for args in (('--check',), ()):
            result = _git(repo, 'apply', '--cached', *args, tmp)
            if result.returncode:
                raise WsError(f'git apply refused the hunk {name}: {_text(result.stderr)}. '
                              'The index may have changed; run git status and retry.')
    finally:
        try: os.unlink(tmp)
        except OSError: pass
    return name
