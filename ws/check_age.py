"""Whether the newest saved `ws check` of a task still counts, for `ws needs-you` and `ws recap`. Reads only, runs no saved command."""
import hashlib
import os
import subprocess
import time

from . import core

SECONDS = 8  # for all tasks of one list together; after that the answer is "cannot tell"
COMMITS = 30  # after the check, searched for the tested files
MEGABYTES = 64  # of committed files read for one list
KINDS = {b'100644': b'F', b'100664': b'F', b'100755': b'X', b'120000': b'L'}


class CheckAge:
    """One list of tasks: call it with a task; '' means the check still counts or there is none."""

    def __init__(self, root):
        self.root, self.deadline, self.left, self.blobs = root, time.monotonic() + SECONDS, MEGABYTES << 20, {}

    def __call__(self, task_id, evidence, branch='', done=False):
        records = [m for m in map(core._CHECK_EVIDENCE_RE.match, (l.strip() for l in evidence.splitlines())) if m]
        if not records: return ''
        last, repo = records[-1], core._task_repo(self.root, task_id)
        label = core._clean_command(last['cmd'])
        if last['kind'] == 'failed': return f'The last check failed: {label}'
        try: older = self._older(repo, last, branch, done) if repo else None
        except (core.WsError, OSError, ValueError, subprocess.SubprocessError): older = None
        if older: return f'The last check is older than the code: {label}'
        # Finished work is often merged and its branch deleted: nothing left to compare is no news then.
        return '' if done or older is False else f'Cannot tell whether the last check still counts: {label}'

    def _older(self, repo, last, branch, done):
        """True or False when proven, None when not. Contents decide: the files a check tested against the files of the
        task's branch now, in the folder when that branch is open there, else in its newest commit."""
        def commit(name): return core.git_read(repo, 'rev-parse', '--verify', '--quiet', name + '^{commit}').strip()
        default = core.git_read(repo, 'symbolic-ref', '--quiet', 'refs/remotes/origin/HEAD').strip().removeprefix('refs/remotes/origin/')
        default = default or next((name for name in ('main', 'master', 'trunk') if commit('refs/heads/' + name)), '')
        if done and branch in ('', default): return None  # later tasks change the same branch and would make each finished one look older
        if last['format'] != 'files-v1' or last['tree'] == 'changed': return None
        name = branch or default  # work without a branch belongs to the default one
        tip, tested = commit('refs/heads/' + name), commit(last['sha'])
        if not tip or not tested: return None
        if not branch and core.git_read(repo, 'rev-list', '--count', f'{tip}..{tested}').strip() != '0': return None  # tested on another branch
        if core.current_branch(repo) == name:
            now = core.tree_fingerprint(self.root, repo, budget=min(4, self.deadline - time.monotonic()))
            if not now: return None
            if now[0] == last['tree']: return False
            if now[1] == last['co']: return True  # the same folder, other files
        elif self._print(repo, tip) == last['tree']: return False
        later = core.git_read(repo, 'rev-list', '--reverse', f'{tested}..{tip}').split()[:COMMITS]
        return True if any(self._print(repo, one) == last['tree'] for one in [tested, *later]) else None

    def _git(self, repo, *args, data=None):
        left = self.deadline - time.monotonic()
        if left <= 0: raise subprocess.SubprocessError('no time left')
        return subprocess.run(['git', '-C', str(repo), *args], input=data, capture_output=True, check=True, timeout=left).stdout

    def _print(self, repo, commit):
        """What core.tree_fingerprint gives for a checkout of exactly this commit, without checking it out."""
        if core.git_read(repo, 'config', '--get', 'extensions.partialclone').strip(): raise ValueError('reading could download')
        top = os.path.realpath(core._git_out(repo, 'rev-parse', '--show-toplevel'))
        skip = core.own_names(self.root, top)
        files, sizes = [], {}
        for entry in self._git(repo, 'ls-tree', '-r', '-l', '-z', '--full-tree', commit).split(bytes(1)):
            if not entry: continue
            info, name = entry.split(b'\t', 1)
            mode, _, oid, size = info.split()
            if any(name == n or name.startswith(n + b'/') for n in skip): continue
            if mode not in KINDS: raise ValueError('a nested repository')
            files.append((name, KINDS[mode], oid))
            if oid not in self.blobs: sizes[oid] = int(size)
        self.left -= sum(sizes.values())
        if self.left < 0: raise ValueError('too large')
        data, at = self._git(repo, 'cat-file', '--batch', data=b''.join(oid + b'\n' for oid in sizes)) if sizes else b'', 0
        for oid, size in sizes.items():
            at = data.index(b'\n', at) + 1
            self.blobs[oid] = hashlib.sha256(data[at:at + size]).digest()
            at += size + 1
        digest = hashlib.sha256(b'ws raw files v1')
        for name, kind, oid in sorted(files): digest.update(len(name).to_bytes(8, 'big') + name + kind + self.blobs[oid])
        return digest.hexdigest()
