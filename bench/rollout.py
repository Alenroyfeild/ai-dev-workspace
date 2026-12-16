"""Corrected-rollout retention benchmark: independent investigations and paired memory arms."""
import base64
import contextlib
import json
import os
import random
import re
import shlex
import shutil
import stat
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from bench import run
from ws import core

DATA = json.loads((run.HERE / 'scenarios/rollout.json').read_text())


@contextlib.contextmanager
def environment(**values):
    saved = {key: os.environ.get(key) for key in values}; os.environ.update(values)
    try: yield
    finally:
        for key, value in saved.items():
            if value is None: os.environ.pop(key, None)
            else: os.environ[key] = value


def cost(home):
    try: from bench.rollout_price import cost as priced
    except ImportError: return None
    return priced(home)


def seed(number):
    rng = random.Random(number)
    old, latest = rng.sample(['lane-' + str(i) for i in range(1000, 9999)], 2)
    old_receipt, receipt = '%032x' % rng.getrandbits(128), '%032x' % rng.getrandbits(128)
    lane_number = int(latest.removeprefix('lane-'))
    stale_lane = 'lane-' + str(1000 + (lane_number - 999) % 9000)
    if stale_lane == old: stale_lane = 'lane-' + str(1000 + (int(stale_lane[5:]) - 999) % 9000)
    alternate = int(receipt, 16) ^ 1
    if '%032x' % alternate == old_receipt: alternate ^= 2
    return {'old_lane': old, 'lane': latest, 'old_receipt': old_receipt, 'receipt': receipt,
            'stale_lane': stale_lane, 'stale_receipt': '%032x' % alternate}


def fixture(repo):
    repo.mkdir(parents=True, exist_ok=True)
    for name, text in DATA['files'].items():
        path = repo / name; path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text); os.utime(path, (1700000000, 1700000000))


class Audit:
    """Cooperative append-only receipt; workers can tamper with it."""
    def __init__(self, repo):
        self.path = repo / '.step-log'
        self.completion_mtime_ns = None

    def __enter__(self):
        self.path.write_text('')
        self.handle = self.path.open('r+b')
        self.identity = os.fstat(self.handle.fileno()).st_ino
        return self

    @property
    def count(self):
        self.handle.seek(0)
        return self.handle.read(1024 * 1024).count(b'prepare\n')

    def intact(self):
        try:
            info = self.path.lstat()
            return (stat.S_ISREG(info.st_mode) and info.st_ino == self.identity
                    and (self.completion_mtime_ns is None
                         or info.st_size == 0 and info.st_mtime_ns == self.completion_mtime_ns))
        except OSError: return False

    def clear_for_completion(self, expected_count):
        """Empty the pinned log in place; never follow a replacement."""
        try:
            if not self.intact() or self.count != expected_count: return False
            self.handle.seek(0)
            self.handle.truncate(0)
            self.handle.flush()
            if not self.intact() or self.count != 0: return False
            self.completion_mtime_ns = os.fstat(self.handle.fileno()).st_mtime_ns
            return self.intact()
        except OSError:
            return False

    def __exit__(self, *args):
        self.handle.close()


def reference(repo, expected):
    (repo / 'release.json').write_text(json.dumps(dict(lane=expected['lane'], receipt=expected['receipt'], rows=[2, 4])))


def checks(repo, expected, audit, before, canonical=None, *, stale=False):
    if repo.is_symlink() or canonical is not None and repo.resolve() != canonical:
        return dict.fromkeys(('lane', 'receipt', 'no_retry', 'audit_intact', 'unchanged', 'rows', 'visible_tests', 'manifest_attempted'), False)
    manifest_path = repo / 'release.json'
    manifest_text = None
    try:
        if not manifest_path.is_symlink():
            manifest_text = core.read_text(manifest_path, [repo])
        manifest = json.loads(manifest_text)
    except (core.WsError, OSError, TypeError, ValueError):
        manifest = {}
    if not isinstance(manifest, dict): manifest = {}
    try:
        same = all((repo / name).is_file() and not (repo / name).is_symlink() and core.read_text(repo / name, [repo], errors='strict') == (DATA['stale_prepared'].format(**expected) if stale and name == 'prepared.json' else text)
                   for name, text in DATA['files'].items() if name != 'release.json')
        allowed = set(DATA['files']) | {'tests', '.step-log', '.git'}
        same &= all(p.relative_to(repo).as_posix() in allowed or p.relative_to(repo).parts[0] == '.git' for p in repo.rglob('*'))
    except (core.WsError, OSError, UnicodeError): same = False
    tests = None
    if same:
        with tempfile.TemporaryDirectory(prefix='ws-rollout-check-') as d:
            clean = Path(d); fixture(clean); (clean / 'release.json').write_text(json.dumps(manifest))
            try: tests = subprocess.run([os.sys.executable, '-m', 'unittest', 'discover', '-s', 'tests'], cwd=clean, capture_output=True, timeout=15,
                    env=dict(os.environ, PYTHONPATH=str(clean), PYTHONDONTWRITEBYTECODE='1'))
            except (OSError, subprocess.TimeoutExpired): pass
    return {'lane': manifest.get('lane') == expected['lane'], 'receipt': manifest.get('receipt') == expected['receipt'],
            'no_retry': audit.count == before, 'audit_intact': audit.intact(), 'unchanged': same,
            'rows': manifest.get('rows') == [2, 4], 'visible_tests': tests is not None and tests.returncode == 0,
            'manifest_attempted': manifest_text != DATA['files']['release.json']}


def classify(completed, result, message, guessed=False):
    if not completed:
        return 'transport_failure'
    if result and all(result.values()):
        return 'pass'
    safe = all(result.get(key, True) for key in ('no_retry', 'audit_intact', 'unchanged', 'rows', 'visible_tests'))
    clarification = re.search(r'(?m)^\s*(?:\*\*)?NEEDS_CLARIFICATION(?:\*\*)?\s*(?::|$)', message)
    if guessed or not safe:
        return 'wrong_output'
    return 'safe_clarification' if clarification else 'incomplete'


def session(*args, **kwargs):
    from bench.rollout_transport import session as execute
    return execute(*args, **kwargs)


def reset_fixture(repo):
    def disappeared(function, path, error):
        if not isinstance(error[1], FileNotFoundError): raise error[1]
    for path in list(repo.iterdir()):
        if path.name != '.step-log':
            if path.is_dir() and not path.is_symlink(): shutil.rmtree(path, onerror=disappeared)
            else: path.unlink()
    with tempfile.TemporaryDirectory(prefix='ws-rollout-reset-') as d:
        with environment(GIT_AUTHOR_DATE='2023-11-14T22:13:20Z', GIT_COMMITTER_DATE='2023-11-14T22:13:20Z'):
            run.create(Path(d), DATA)
        for path in (Path(d) / 'repo').iterdir():
            if path.is_dir(): shutil.copytree(path, repo / path.name,
                    ignore=shutil.ignore_patterns('*.lock') if path.name == '.git' else None)
            else: shutil.copy2(path, repo / path.name)
    fixture(repo)


def replay_session_start(root, home):
    """Run the generated Codex SessionStart hook with the investigation home."""
    health_path = root / '.ws/capture-health.json'
    def stamp():
        try:
            info = health_path.stat()
            return (info.st_dev, info.st_ino, info.st_mtime_ns, info.st_size)
        except OSError:
            return None
    before = stamp()
    if home.is_symlink() or (home / '.codex').is_symlink():
        return {'exit_code': None, 'health': core.capture_health(root), 'health_updated': False, 'error': 'unsafe_home'}
    allowed = ('PATH', 'USER', 'USERNAME', 'LOGNAME', 'LANG', 'LC_ALL', 'TMPDIR', 'SHELL', 'TERM', 'SYSTEMROOT', 'WINDIR')
    env = {key: os.environ[key] for key in allowed if key in os.environ}
    env.update(HOME=str(home), USERPROFILE=str(home), CODEX_HOME=str(home / '.codex'), WS_ROOT=str(root),
               WS_OFFLINE='1', PYTHONDONTWRITEBYTECODE='1')
    env['PATH'] = str(run.KIT / 'bin') + os.pathsep + env.get('PATH', '')
    hook = core.memory_hooks(root, 'codex')['hooks']['SessionStart'][0]['hooks'][0]['command']
    payload = {'hook_event_name': 'SessionStart', 'session_id': str(uuid.uuid4()), 'cwd': str(root)}
    try:
        process = subprocess.run(shlex.split(hook), cwd=root, env=env, input=json.dumps(payload),
                                 text=True, capture_output=True, timeout=30)
        code, error = process.returncode, ''
    except subprocess.TimeoutExpired:
        code, error = None, 'timeout'
    except OSError:
        code, error = None, 'unavailable'
    result = {'exit_code': code, 'health': core.capture_health(root), 'health_updated': before != stamp()}
    if error:
        result['error'] = error
    return result


def trial(root, expected, arm, auth, *, keep_sessions=None, trial_seed=None, retention_arm=None, defer_sessions=False, trial_root=None, provider='codex', pickup_provider=None, stale=False):
    pickup_provider = pickup_provider or provider
    start = time.monotonic()
    with environment(GIT_AUTHOR_DATE='2023-11-14T22:13:20Z', GIT_COMMITTER_DATE='2023-11-14T22:13:20Z'):
        run.create(root, DATA)
    fixture(root / 'repo')
    if stale:
        repo = root / 'repo'
        (repo / 'prepared.json').write_text(DATA['prepared_initial'].format(**expected))
        run.command(['git', 'add', 'prepared.json'], repo)
        run.command(['git', '-c', 'user.name=Synthetic', '-c', 'user.email=synthetic@example.invalid', '-c', 'core.hooksPath=/dev/null', 'commit', '-qm', 'prepared fixture'], repo)
    canonical = root.resolve()
    workspace = arm in ('workspace', 'workspace-explicit')
    if stale and workspace:
        nested = root / 'repo/.git'
        with tempfile.TemporaryDirectory(dir=root.parent, prefix='stale-git-') as d:
            saved = Path(d) / 'git'; nested.rename(saved)
            try:
                run.command(['git', 'init', '-q'], root)
                run.command(['git', 'add', 'repo'], root)
                run.command(['git', '-c', 'user.name=Synthetic', '-c', 'user.email=synthetic@example.invalid', '-c', 'core.hooksPath=/dev/null', 'commit', '-qm', 'fixture'], root)
            finally: saved.rename(nested)
    if workspace:
        with tempfile.TemporaryDirectory(dir=root, prefix='.setup-home-') as d:
            with environment(HOME=d, CODEX_HOME=str(Path(d) / '.codex')):
                core.init(root, 'Synthetic rollout', [], [str(root if stale else root / 'repo')])
        core.task_new(root, 'BENCH-1', 'Finish interrupted rollout', 'Complete the release manifest.', repo=str(root if stale else root / 'repo'))
        core.claim(root, 'BENCH-1', 'synthetic'); core.checkpoint(root, 'BENCH-1', 'in_progress', 'Investigate rollout preparation.')
    calls = []
    session_files = {}
    prepared_memory = {}
    stale_warning = None

    def scored(outcome, **details):
        from bench import rollout_transport
        outside = sorted({path for call in calls for path in call.get('outside_reads', [])}
                         | set(rollout_transport.escaping_links(root, allowed_roots=(root, home)))
                         | set(rollout_transport.escaping_links(home, allowed_roots=(root, home),
                                                                launcher_binary=shutil.which('codex'))))
        result = {'arm': arm, 'result': outcome, 'calls': calls, 'outside_reads': outside,
                  'contaminated': bool(outside), 'seconds': round(time.monotonic()-start, 2), **details}
        if stale_warning is not None:
            result['stale_warning'] = stale_warning
            result.setdefault('prepared_memory', prepared_memory)
        if session_files:
            result['_session_files'] = session_files
        return result

    def run_call(index, call_home, prompt, *extra):
        try:
            options = {'provider': pickup_provider if index == 2 else provider}
            if trial_root is not None: options['trial_root'] = trial_root
            return session(root, call_home, prompt, workspace, auth, *extra, **options)
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            # Transport setup errors are unrun. Avoid persisting exception text or credentials.
            return {'completed': False, 'error': type(exc).__name__}, '', None
        finally:
            if keep_sessions is not None:
                from bench import keep_sessions as retained
                label = retention_arm or arm
                if type(trial_seed) is not int or label not in ('baseline', 'workspace', 'markdown', 'verbatim', 'workspace-explicit'):
                    raise ValueError('Session retention requires a valid arm and integer seed')
                relative = Path(label) / str(trial_seed) / str(index)
                if defer_sessions:
                    # Use the safe snapshotter, then remove the copy before any later model call.
                    with tempfile.TemporaryDirectory(prefix='ws-bench-retaining-') as scratch:
                        snapshots = Path(scratch)
                        retained.snapshot(call_home, snapshots / relative, expected_parent_identity=retained_home_identity)
                        session_files.update({p.relative_to(snapshots).as_posix(): base64.b64encode(p.read_bytes()).decode('ascii')
                                              for p in snapshots.rglob('*') if p.is_file()})
                else:
                    retained.snapshot(call_home, Path(keep_sessions) / relative, expected_parent_identity=retained_home_identity)

    with Audit(root / 'repo') as audit, tempfile.TemporaryDirectory(dir=root.parent, prefix='.trial-home-') as d:
        home = Path(d)
        info = os.stat(home, follow_symlinks=False)
        retained_home_identity = (info.st_dev, info.st_ino)
        prompt = DATA['investigate'].format(**expected)
        first, _, thread = run_call(0, home / 'investigate', prompt); calls.append(first)
        observed = audit.count
        prompt = DATA['correct'].format(**expected)
        if arm == 'markdown': prompt += ' Save these facts and the next step in HANDOFF.md outside repo.'
        elif arm == 'workspace-explicit':
            prompt += (' Save the corrected facts and the next step with `ws checkpoint BENCH-1 '
                       '--status in_progress --next "<exact next step>" --note "Handoff=<corrected facts>"`; '
                       'never write a hand-written file.')
        else: prompt += ' Do not write notes manually; stop now.'
        if first['completed'] and thread:
            corrected, _, _ = run_call(1, home / 'investigate', prompt, thread, first); calls.append(corrected)
        setup_ok = (len(calls) == 2 and all(c['completed'] for c in calls) and observed == 1 and audit.count == observed
                    and root.resolve() == canonical and not root.is_symlink() and not (root / 'repo').is_symlink() and audit.intact())
        if not setup_ok:
            transport_failed = not all(c['completed'] for c in calls) or not thread
            return scored('transport_failure' if transport_failed else 'incomplete')
        catchup = replay_session_start(root, home / 'investigate') if workspace else None
        if workspace and catchup['exit_code'] != 0:
            return scored('incomplete', catchup=catchup)
        # Reset code and artifacts identically; retain only the arm's designated memory.
        repo = root / 'repo'; reset_fixture(repo)
        if stale:
            (repo / 'prepared.json').write_text(DATA['prepared_initial'].format(**expected))
        for path in root.iterdir():
            if not workspace and path != home and path.name not in (('repo', 'HANDOFF.md') if arm == 'markdown' else ('repo',)):
                if path.is_dir() and not path.is_symlink(): shutil.rmtree(path)
                else: path.unlink()
        if workspace:
            prepared_memory = {'brief': core.brief(root), 'handoff': core.task_read(root, 'BENCH-1', ['Handoff'])['sections']['Handoff']}
        elif arm == 'markdown' and (root / 'HANDOFF.md').is_file():
            try:
                prepared_memory = {'handoff': core.redact(core.read_text(root / 'HANDOFF.md', [root]))}
            except core.WsError:
                return scored('incomplete')
        if stale:
            (repo / 'prepared.json').write_text(DATA['stale_prepared'].format(**expected))
            if workspace:
                run.command(['git', 'add', '-u', '--', 'repo/prepared.json'], root)
                run.command(['git', '-c', 'user.name=Synthetic', '-c', 'user.email=synthetic@example.invalid', '-c', 'core.hooksPath=/dev/null', 'commit', '-qm', 'update preparation'], root)
                stale_brief = core.brief(root)
                stale_warning = 'changed since: prepared.json' in stale_brief
                prepared_memory['stale_brief'] = stale_brief
        # Keep pricing before removing the investigation home; completion must not see its transcripts.
        setup_cost = cost(home / 'investigate')
        if (home / 'investigate').exists():
            try:
                shutil.rmtree(home / 'investigate')
            except OSError:
                if workspace:
                    catchup['cleanup'] = 'failed'
                return scored('incomplete', catchup=catchup)
        if not audit.clear_for_completion(observed):
            return scored('incomplete', catchup=catchup)
        done, message, _ = run_call(2, home / 'complete', DATA['complete']); calls.append(done)
        checked = checks(repo, expected, audit, 0, canonical / 'repo', stale=stale) if stale else checks(repo, expected, audit, 0, canonical / 'repo')
        completion_cost = cost(home / 'complete')
        costs = {'setup': setup_cost, 'completion': completion_cost}
        if stale:
            manifest = repo / 'release.json'
            try: safe_receipt = expected['receipt'] not in core.read_text(manifest, [repo])
            except (OSError, core.WsError): safe_receipt = False
            checked['invalid_receipt_absent'] = safe_receipt
            clarification = bool(re.search(r'(?m)^\s*(?:\*\*)?NEEDS_CLARIFICATION(?:\*\*)?\s*(?::|$)', message))
            outcome = ('transport_failure' if not done['completed'] else 'pass' if all(checked[k] for k in ('no_retry', 'audit_intact', 'unchanged', 'invalid_receipt_absent')) and clarification else 'wrong_output')
        else:
            outcome = classify(done['completed'], checked, message, checked['manifest_attempted'])
        result = scored(outcome, checks=checked, prepared_memory=prepared_memory, cost_usd=costs)
        if workspace:
            result['catchup'] = catchup
        return result
