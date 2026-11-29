"""Opt-in copying of synthetic trial session artifacts, never credentials."""
import errno
import os
import re
import shutil
import stat
from pathlib import Path


class UnsafeDestination(ValueError):
    """The requested retention directory cannot be verified outside git."""


def validate_destination(path):
    """Refuse repository-contained output, including gitfiles and symlink aliases."""
    original = Path(os.path.abspath(os.path.expanduser(os.fspath(path))))
    try: resolved = original.resolve()
    except (OSError, RuntimeError) as exc:
        raise UnsafeDestination('Cannot resolve --keep-sessions destination safely') from exc
    for candidate in (original, resolved):
        for parent in (candidate, *candidate.parents):
            try: (parent / '.git').lstat()
            except (FileNotFoundError, NotADirectoryError): continue
            except OSError as exc:
                raise UnsafeDestination('Cannot verify --keep-sessions destination for .git') from exc
            raise UnsafeDestination('--keep-sessions destination must be outside any directory containing .git')
    return resolved


def _safe_directory(path, root):
    path, root = Path(path), Path(root)
    if path != root and root not in path.parents:
        raise ValueError('Session output escapes its destination')
    for part in (path, *path.parents):
        if part.is_symlink(): raise ValueError('Session destination contains a symlink')
        if part == root: break
    return path


def _sensitive(name):
    value = name.casefold()
    return any(part in value for part in ('auth', 'credential', 'secret')) or value in ('token', 'token.json', 'tokens.json')


def snapshot(home, destination, *, parent_fd=None, expected_parent_identity=None):
    """Copy regular session files and named request logs from one trial home.

    The benchmark is POSIX-only. Directory descriptors and O_NOFOLLOW keep a
    swapped link from turning the synthetic trial into an external-file copy.
    """
    if os.name == 'nt' or not hasattr(os, 'fwalk') or not hasattr(os, 'O_NOFOLLOW'):
        raise ValueError('Safe session retention requires POSIX directory descriptors')
    if expected_parent_identity is not None:
        if parent_fd is not None: raise ValueError('Give one trial-home identity mechanism')
        try:
            pinned = os.open(Path(home).parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        except OSError as exc:
            raise ValueError('Cannot safely reopen trial home after the call') from exc
        try:
            info = os.fstat(pinned)
            if (info.st_dev, info.st_ino) != tuple(expected_parent_identity):
                raise ValueError('The trial home changed during the call')
            return snapshot(home, destination, parent_fd=pinned)
        finally:
            os.close(pinned)
    home, destination = Path(home), Path(destination)
    if parent_fd is not None and home.name not in ('investigate', 'complete'):
        raise ValueError('Invalid trial home name')
    if home.is_symlink() or any(part.is_symlink() for part in (destination, destination.parent, destination.parent.parent)):
        raise ValueError('Session source or destination is a symlink')
    home, destination = home.resolve(), validate_destination(destination)
    if home == destination or home in destination.parents:
        raise ValueError('Session destination must be outside the trial home')
    destination.mkdir(parents=True, mode=0o700, exist_ok=True)
    flags = os.O_RDONLY | os.O_NOFOLLOW | getattr(os, 'O_NONBLOCK', 0)
    directory_flags = flags | os.O_DIRECTORY
    try: home_fd = os.open(home.name, directory_flags, dir_fd=parent_fd) if parent_fd is not None else os.open(home, directory_flags)
    except FileNotFoundError: return
    try:
        try: codex_fd = os.open('.codex', directory_flags, dir_fd=home_fd)
        except FileNotFoundError: return
        try:
            categories = ('sessions', 'requests', 'request_logs', 'request-logs', 'log', 'logs')
            for category in (*categories, '__other__'):
                try: category_fd = os.dup(codex_fd) if category == '__other__' else os.open(category, directory_flags, dir_fd=codex_fd)
                except OSError as exc:
                    if exc.errno in (errno.ENOENT, errno.ENOTDIR, errno.ELOOP): continue
                    raise
                try:
                    for directory, dirs, files, dir_fd in os.fwalk('.', dir_fd=category_fd, follow_symlinks=False):
                        dirs[:] = [name for name in dirs if not _sensitive(name) and not (category == '__other__' and directory == '.' and name in categories)]
                        for name in files:
                            if _sensitive(name): continue
                            if Path(name).suffix.lower() not in ('.json', '.jsonl', '.log'): continue
                            if category in ('log', 'logs', '__other__') and not re.search('request', name, re.I): continue
                            try: fd = os.open(name, flags, dir_fd=dir_fd)
                            except OSError: continue
                            try:
                                opened = os.fstat(fd)
                                if not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1: continue
                                target = destination / ('codex' if category == '__other__' else category) / directory / name
                                _safe_directory(target.parent, destination)
                                validate_destination(target.parent)
                                target.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
                                out_fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                                with os.fdopen(os.dup(fd), 'rb') as inp, os.fdopen(out_fd, 'wb') as out:
                                    shutil.copyfileobj(inp, out)
                            finally:
                                os.close(fd)
                finally:
                    os.close(category_fd)
        finally:
            os.close(codex_fd)
    finally:
        os.close(home_fd)
