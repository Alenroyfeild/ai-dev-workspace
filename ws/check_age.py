"""Whether the newest recorded `ws check` of a task still counts, for `ws needs-you` and `ws recap`. Reads only, runs no saved command."""
import hashlib
import os
import subprocess
import time
from pathlib import Path

from . import check_docs, core

PASS_WORDS = {False: 'the last pass still matches the files', True: 'the last pass is older than the code', None: 'cannot tell whether the last pass still matches the files'}
SECONDS = 8  # for all tasks of one list together; after that the answer is "cannot tell"
COMMITS = 30  # after the check, searched for the tested files
MEGABYTES = 64  # of committed files read for one list
KINDS = {b'100644': b'F', b'100664': b'F', b'100755': b'X', b'120000': b'L'}
UNSURE = 'Cannot tell whether the last recorded check still counts'


def fold(tasks):
    """More than three "cannot tell" answers are one line at the end: (their IDs, that line)."""
    ids = [t['id'] for t in tasks if t.get('check', '').startswith(UNSURE)]
    return (set(ids), f'{UNSURE} for {len(ids)} items: {", ".join(ids)}') if len(ids) > 3 else (set(), '')


def recorded_check_summary(root, task_id, evidence, meta):
    """The newest saved check line, not an assertion of test coverage. No saved command is executed."""
    line = next((line.strip() for line in reversed(evidence.splitlines())
                 if line.strip().startswith(('- Check passed', '- Check failed'))), '')
    if not line: return ''
    record = core._CHECK_EVIDENCE_RE.match(line)
    if not record: return 'The latest recorded check could not be read.'
    changed, docs = None, ''
    # Failed runs and old records do not carry a comparable file snapshot.
    if record['format'] == 'files-v1' and record['tree'] != 'changed' and record['kind'] == 'passed':
        repo = core._task_repo(root, task_id)
        if repo:
            age = CheckAge(root)
            branch = meta.get('branch', '')
            changed = (age._older(repo, record, branch, meta.get('status') == 'done') if branch
                       else age.open_files_older(repo, record))
            if changed: docs = age.documents(task_id, record)
    files = {True: f'yes (only in {docs})' if docs else 'yes (recorded project files differ)', False: 'no (recorded project files match)',
             None: 'unknown (no comparable recorded snapshot)'}[changed]
    command = core._clean_command(record['cmd'], core.CHECK_COMMAND_CHARS)
    earlier = core._failed_earlier_line(evidence, lambda: core._task_repo(root, task_id))
    return (f'- Command: {command}\n- Result: recorded {record["kind"]} (exit {record["code"]})'
            f'\n- Files changed since: {files}' + (f'\n- {earlier}' if earlier else ''))


class CheckAge:
    """One list of tasks: call it with a task; '' means the check still counts or there is none.

    With `core.autocrlf` and an untracked file, a checkout that rewrites only line endings can still read "older"."""

    def __init__(self, root):
        self.root, self.deadline, self.left, self.blobs, self.seen = root, time.monotonic() + SECONDS, MEGABYTES << 20, {}, {}
        self.files, self.scanned = {}, {}  # folder -> its files now; Evidence line -> the folder it was compared with

    def __call__(self, task_id, evidence, branch='', done=False, known=None):
        """`known`: (Evidence line, whether its files are the ones now) when the caller has just compared them."""
        lines = [l.strip() for l in evidence.splitlines()]
        newest = next((l for l in reversed(lines) if l.startswith(('- Check passed', '- Check failed'))), '')
        if newest and not core._CHECK_EVIDENCE_RE.match(newest): return UNSURE  # cut off or damaged
        records = [m for m in map(core._CHECK_EVIDENCE_RE.match, lines) if m]
        if not records: return ''
        last, repo = records[-1], core._task_repo(self.root, task_id)
        label = core._clean_command(last['cmd'])
        def is_older(record):
            if known and known[0] == record.string: return not known[1]
            try: return self._older(repo, record, branch, done) if repo else None
            except (core.WsError, OSError, ValueError, subprocess.SubprocessError): return None
        if last['kind'] == 'failed':  # the newest run comes first; whether the last pass still counts is a question of its own
            passed = next((m for m in reversed(records) if m['kind'] == 'passed'), None)
            return f'The last recorded check failed: {label}' + (f'; {PASS_WORDS[is_older(passed)]}: {core._clean_command(passed["cmd"])}' if passed else '')
        older = is_older(last)
        if older:
            docs = self.documents(task_id, last)
            return f'The last recorded check is older than {docs}, the only change: {label}' if docs else f'The last recorded check is older than the code: {label}'
        # Finished work is often merged and its branch deleted: nothing left to compare is no news then.
        return '' if done or older is False else f'{UNSURE}: {label}'

    def _once(self, key, make):
        """One answer per key and list, so identical tasks get identical answers. None: could not tell."""
        if key not in self.seen:
            try: self.seen[key] = make()
            except (core.WsError, OSError, ValueError, subprocess.SubprocessError): self.seen[key] = None
        return self.seen[key]

    def documents(self, task_id, last):
        """The documents that are the only change since this pass, in words; '' when more changed or no folder was read."""
        return check_docs.changed(self.root, task_id, last, self.files.get(self.scanned.get(last.string), {}))

    def _now(self, folder, last):
        self.scanned[last.string] = str(folder)
        files = self.files.setdefault(str(folder), {})
        return self._once(('now', str(folder)), lambda: core.tree_fingerprint(self.root, folder, budget=min(4, self.deadline - time.monotonic()), seen=files))

    def open_files_older(self, repo, last):
        """A branchless task describes the files in its open checkout, like the brief, not the default branch."""
        def compare():
            here, top = core.checkout_top(Path.cwd()), core.checkout_top(repo)
            if not here or not top or not core._same_folder(here, top): return None
            if self._partial(repo) is not False: return None
            if not self._say(repo, 'rev-parse', '--verify', '--quiet', last['sha'] + '^{commit}'): return None
            now = self._now(repo, last)
            return now[0] != last['tree'] if now and now[1] == last['co'] else None
        return self._once(('open-files', str(repo), last['sha'], last['tree'], last['co']), compare)

    def _older(self, repo, last, branch, done):
        """True or False when proven, None when not. Contents decide: the files a check tested against the files of the
        task's branch now, in the folder that has it open, else in its newest commit."""
        key = ('older', str(repo), last['sha'], last['format'], last['tree'], last['co'], branch, done)
        return self._once(key, lambda: self._compare(repo, last, branch, done))

    def _compare(self, repo, last, branch, done):
        def commit(name): return self._say(repo, 'rev-parse', '--verify', '--quiet', name + '^{commit}')
        if self._once(('partial', str(repo)), lambda: self._partial(repo)) is not False: return None  # reading could download
        default = self._say(repo, 'symbolic-ref', '--quiet', 'refs/remotes/origin/HEAD').removeprefix('refs/remotes/origin/')
        default = default or next((name for name in ('main', 'master', 'trunk') if commit('refs/heads/' + name)), '')
        if done and branch in ('', default): return None  # later tasks change the same branch and would make each finished one look older
        if last['format'] != 'files-v1' or last['tree'] == 'changed': return None
        name = branch or default  # work without a branch belongs to the default one
        tip, tested = commit('refs/heads/' + name), commit(last['sha'])
        if not tip or not tested: return None
        if not branch and self._say(repo, 'rev-list', '--count', f'{tip}..{tested}') != '0': return None  # tested on another branch
        def searched():  # True when a commit after the check holds the tested files, and what is there now differs
            later = self._say(repo, 'rev-list', '--reverse', f'{tested}..{tip}').split()[:COMMITS]
            return True if any(self._print(repo, one) == last['tree'] for one in [tested, *later]) else None
        def commits():  # what the commits alone prove
            return False if self._print(repo, tip) == last['tree'] else searched()
        folder = self._folder(repo, name)
        if not folder: return commits()
        now = self._now(folder, last)
        if not now: return None
        if now[0] == last['tree']: return False
        same = now[1] == last['co']
        if self._once(('filtered', str(folder)), lambda: self._converts(folder, ('filter',))) is not False:
            return True if commits() else None  # asking Git what changed could run the filter
        if not self._once(('clean', str(folder)), lambda: self._clean(folder)): return True if same else searched()
        # Git has nothing to commit here, so line endings or a filter may be all that differs from the tested bytes.
        if self._once(('hidden', str(folder)), lambda: self._hidden(folder)) is not False: return True if commits() else None
        proven = commits()
        if proven is not None or not same: return proven
        return None if self._once(('converts', str(folder)), lambda: self._converts(folder)) is not False else True

    def _clean(self, folder):
        """Nothing to commit, told by file times and names only: no file is read, so no filter runs."""
        return not any(self._git(folder, *args) for args in
                       (('diff-files', '--name-only'), ('diff-index', '--cached', '--name-only', 'HEAD'), ('ls-files', '--others', '--exclude-standard')))

    def _hidden(self, folder):
        """Some file is marked assume-unchanged or skip-worktree, so Git does not look for edits in it."""
        return any(entry[:1].islower() or entry[:1] == b'S' for entry in self._git(folder, 'ls-files', '-v', '-z').split(bytes(1)))

    def _converts(self, folder, names=('filter', 'text', 'eol', 'crlf', 'ident', 'working-tree-encoding')):
        """Git writes other bytes than it keeps, for some file here; with other names, only what those attributes say."""
        if 'text' in names and self._say(folder, 'config', '--get', 'core.autocrlf').lower() in ('true', 'input'): return True
        said = self._git(folder, 'check-attr', '-z', '--stdin', *names, data=self._git(folder, 'ls-files', '-z'))
        return any(value not in (b'unspecified', b'unset') for value in said.split(bytes(1))[2::3])

    def _folder(self, repo, name):
        """The checkout that has this branch open, also another worktree; None when none is there to read."""
        if core.current_branch(repo) == name: return repo
        common = lambda at: os.path.realpath(os.path.join(at, self._say(at, 'rev-parse', '--git-common-dir')))
        for block in self._say(repo, 'worktree', 'list', '--porcelain').split('\n\n'):
            lines = block.splitlines()
            if 'branch refs/heads/' + name not in lines: continue
            folder = Path(lines[0].removeprefix('worktree '))
            if folder.is_dir() and os.access(folder, os.R_OK | os.X_OK) and common(folder) == common(repo): return folder
        return None

    def _partial(self, repo):
        """A partial clone fetches missing objects when they are read."""
        keys = self._say(repo, 'config', '--get-regexp', r'^(remote\..*\.promisor|extensions\.partialclone)$')
        for key, _, value in (line.partition(' ') for line in keys.splitlines()):
            if key.startswith('extensions.') or value.lower() not in ('false', 'no', 'off', '0'): return True
        return False

    def _git(self, repo, *args, data=None, check=True):
        left = self.deadline - time.monotonic()
        if left <= 0: raise subprocess.SubprocessError('no time left')
        env = {**os.environ, 'GIT_NO_LAZY_FETCH': '1', 'GIT_OPTIONAL_LOCKS': '0'}
        # A list reads the repositories of all tasks, also one that came with somebody's workspace: start no program its settings name.
        return subprocess.run(['git', '-c', 'core.fsmonitor=false', '-C', str(repo), *args], input=data, capture_output=True, check=check, timeout=left, env=env).stdout

    def _say(self, repo, *args):
        """Git's answer as text; '' when it has none."""
        return self._git(repo, *args, check=False).decode('utf-8', 'replace').strip()

    def _print(self, repo, commit):
        """What core.tree_fingerprint gives for a checkout of exactly this commit, without checking it out."""
        top = os.path.realpath(self._say(repo, 'rev-parse', '--show-toplevel'))
        skip = tuple(core.own_names(self.root, top))
        found = self._once(('print', skip, commit), lambda: self._read(repo, commit, skip))  # each commit is read once
        if not found: raise ValueError('the commit could not be read')
        return found

    def _read(self, repo, commit, skip):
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
