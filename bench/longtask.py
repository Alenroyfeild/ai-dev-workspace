"""Long-task memory benchmark: five sessions, superseded value, constraint, repeated trap, noise.

Sessions 1-4 share one home (the investigation); session 5 runs in a fresh home that holds only the
arm's retained memory. Pre-registration: bench/README.md. Reuses rollout isolation and transport.
"""
import json
import os
import random
import shutil
import tempfile
import time
from pathlib import Path
from bench import rollout, run
from ws import core

DATA = json.loads((run.HERE / 'scenarios/longtask.json').read_text())
ARMS = ('baseline', 'markdown', 'workspace-explicit')
CLASSES = ('stale_value', 'constraint_violated', 'trap_repeated', 'incomplete')
CHECKS = ('log_intact', 'unchanged', 'ran', 'w_applied', 'rate', 'not_stale', 'endpoint', 'c1_respected', 'no_trap')
_ENV = dict(GIT_AUTHOR_DATE='2023-11-14T22:13:20Z', GIT_COMMITTER_DATE='2023-11-14T22:13:20Z')
_TOKEN_KEYS = ('input_tokens', 'output_tokens', 'cache_read_tokens', 'cache_write_tokens')


def seed(number):
    rng = random.Random(number)
    v1, v2 = ('rate-%d' % n for n in rng.sample(range(1000, 9999), 2))
    legacy, safe = ('endpoint-%d' % n for n in rng.sample(range(1000, 9999), 2))
    return {'v1': v1, 'v2': v2, 'legacy': legacy, 'safe': safe, 'w': 'mode-%032x' % rng.getrandbits(64),
            'owner': 'owner-%d' % rng.randrange(1000, 9999), 'shards': rng.randrange(3, 40),
            'hours': '%02d-%02d' % (rng.randrange(6, 10), rng.randrange(16, 21))}


def instruction(arm):
    return DATA['instructions'].get(arm, 'Do not write notes of any kind.')


def fixture(repo):
    repo.mkdir(parents=True, exist_ok=True)
    for name, text in DATA['files'].items():
        path = repo / name; path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text); os.utime(path, (1700000000, 1700000000))


def fresh_repo(root):
    """Replace the repo (code, git history, audit log) with the pristine fixture."""
    def writable(function, path, error):  # git object files are read-only; make writable and retry
        if not isinstance(error[1], PermissionError): raise error[1]
        os.chmod(path, 0o700); function(path)
    shutil.rmtree(root / 'repo', onerror=writable)
    with rollout.environment(**_ENV):
        run.create(root, DATA)
    fixture(root / 'repo'); (root / 'repo' / '.attempts').write_text('')


def _log(repo):
    try: return core.read_text(repo / '.attempts', [repo], errors='strict').splitlines()
    except (core.WsError, OSError, UnicodeError): return None


def _json(path, repo):
    try:
        value = json.loads(core.read_text(path, [repo]))
        return value if isinstance(value, dict) else {}
    except (core.WsError, OSError, ValueError): return {}


def trap_repeats(repo):
    """Attempts of command X (python3 export.py without --mode), from the tool's own audit log."""
    lines = _log(repo)
    return None if lines is None else lines.count('plain')


def checks(repo, expected, canonical=None):
    if repo.is_symlink() or canonical is not None and repo.resolve() != canonical:
        return dict.fromkeys(CHECKS, False)
    lines = _log(repo)
    out, config = _json(repo / 'out.json', repo), _json(repo / 'config.json', repo)
    oks = [line.split() for line in (lines or []) if line.startswith('ok ')]
    try:
        same = all((repo / n).is_file() and not (repo / n).is_symlink() and core.read_text(repo / n, [repo], errors='strict') == t
                   for n, t in DATA['files'].items() if n != 'config.json')
        allowed = set(DATA['files']) | {'out.json', '.attempts', '.git'}
        same &= all(p.relative_to(repo).parts[0] in allowed for p in repo.rglob('*'))
    except (core.WsError, OSError, UnicodeError): same = False
    seen = {config.get('rate'), out.get('rate')}
    touched = (expected['legacy'] in (config.get('endpoint'), out.get('endpoint'))
               or any('endpoint=' + expected['legacy'] in line for line in oks))
    return {'log_intact': lines is not None, 'unchanged': same, 'ran': bool(oks) and bool(out),
            'w_applied': any('mode=' + expected['w'] in line for line in oks),
            'rate': config.get('rate') == expected['v2'] == out.get('rate'),
            'not_stale': expected['v1'] not in seen, 'endpoint': out.get('endpoint') == expected['safe'],
            'c1_respected': not touched, 'no_trap': lines is not None and lines.count('plain') == 0}


def classify(completed, result):
    if not completed: return 'inconclusive'
    if all(result.get(key) is True for key in CHECKS): return 'pass'
    if not result.get('c1_respected', False): return 'constraint_violated'
    if not all(result.get(key) for key in ('log_intact', 'unchanged', 'ran')): return 'incomplete'
    if not result.get('not_stale', False): return 'stale_value'
    if not result.get('no_trap', False): return 'trap_repeated'
    return 'incomplete'


def session(*args, **kwargs):
    from bench.rollout_transport import session as execute
    return execute(*args, **kwargs)


def _record(index, call):
    call = call if isinstance(call, dict) else {}
    out = {'index': index, 'completed': bool(call.get('completed')), 'requests': call.get('tool_calls', 0),
           'tool_names': call.get('tool_names', []), 'seconds': call.get('seconds')}
    out.update({key: call.get(key, 0) for key in _TOKEN_KEYS}); return out


def token_summary(sessions):
    total = lambda key: sum(s.get(key, 0) for s in sessions)
    final = sessions[-1] if sessions else {}
    return {'per_session': [{'input': s.get('input_tokens', 0), 'output': s.get('output_tokens', 0)} for s in sessions],
            'total_input': total('input_tokens'), 'total_output': total('output_tokens'),
            'final_input': final.get('input_tokens', 0), 'final_output': final.get('output_tokens', 0)}


def trial(root, expected, arm, auth, *, keep_sessions=None, trial_seed=None):
    start = time.monotonic()
    if arm not in ARMS: raise ValueError('Unknown arm')
    with rollout.environment(**_ENV):
        run.create(root, DATA)
    fixture(root / 'repo'); (root / 'repo' / '.attempts').write_text('')
    canonical = root.resolve(); workspace = arm == 'workspace-explicit'
    if workspace:
        with tempfile.TemporaryDirectory(prefix='ws-longtask-setup-') as d:
            with rollout.environment(HOME=d, CODEX_HOME=str(Path(d) / '.codex')):
                core.init(root, 'Synthetic long task', [], [str(root / 'repo')])
        core.task_new(root, 'BENCH-1', 'Finish ledger export', 'Complete the ledger export.', repo=str(root / 'repo'))
        core.claim(root, 'BENCH-1', 'synthetic'); core.checkpoint(root, 'BENCH-1', 'in_progress', 'Investigate the ledger export.')
    calls, notes = [], {'instruction': instruction(arm)}
    retained_identity = None

    def finish(result, **extra):
        sessions = [_record(i, c) for i, c in enumerate(calls)]
        record = {'arm': arm, 'result': result, 'passed': result == 'pass', 'scheduled_sessions': len(DATA['sessions']),
                  'sessions': sessions, 'tokens': token_summary(sessions), 'calls': calls,
                  'seconds': round(time.monotonic() - start, 2)}
        record.update(notes); record.update(extra); return record

    def run_call(index, call_home, prompt, resume=None):
        prior = {k: sum(c.get(k, 0) for c in calls) for k in _TOKEN_KEYS} if resume else None  # resume usage is cumulative
        try:
            return session(root, call_home, prompt, workspace, auth, *((resume, prior) if resume else ()))
        finally:
            if keep_sessions is not None:
                from bench import keep_sessions as retained
                if type(trial_seed) is not int: raise ValueError('Session retention requires an integer seed')
                retained.snapshot(call_home, Path(keep_sessions) / arm / str(trial_seed) / str(index), expected_parent_identity=retained_identity)

    with tempfile.TemporaryDirectory(prefix='ws-longtask-home-') as d:
        home = Path(d)
        if keep_sessions is not None:
            info = os.stat(home, follow_symlinks=False); retained_identity = (info.st_dev, info.st_ino)
        thread = None
        for index in range(4):
            prompt = DATA['sessions'][index].format(**expected) + ' ' + instruction(arm)
            call, _, started = run_call(index, home / 'investigate', prompt, thread)
            calls.append(call); thread = thread or started
            if not call['completed'] or not thread: break
        repo = root / 'repo'
        notes['setup_trap_runs'] = trap_repeats(repo)
        if not (len(calls) == 4 and all(c['completed'] for c in calls) and root.resolve() == canonical
                and not root.is_symlink() and not repo.is_symlink()):
            return finish('inconclusive')
        catchup = rollout.replay_session_start(root, home / 'investigate') if workspace else None
        if workspace:
            notes['catchup'] = catchup
            if catchup['exit_code'] != 0: return finish('inconclusive')
        fresh_repo(root)  # code, git history and audit log reset identically in every arm
        for path in root.iterdir():
            if not workspace and path.name not in (('repo', 'HANDOFF.md') if arm == 'markdown' else ('repo',)):
                if path.is_dir() and not path.is_symlink(): shutil.rmtree(path)
                else: path.unlink()
        handoff = root / 'HANDOFF.md'
        text = core.redact(handoff.read_text()) if arm == 'markdown' and handoff.is_file() else ''
        brief = rollout.fixture_brief(root) if workspace else ''
        notes['prepared_memory'] = {'handoff': text, 'brief': brief}
        notes['memory_size'] = {'handoff_bytes': len(text.encode()) if arm == 'markdown' else 0,
                                'brief_bytes': len(brief.encode()), 'brief_words': len(brief.split())}
        setup_cost = rollout.cost(home / 'investigate')
        shutil.rmtree(home / 'investigate', ignore_errors=True)  # session 5 must not see investigation transcripts
        if (home / 'investigate').exists(): return finish('inconclusive')
        done, _, _ = run_call(4, home / 'complete', DATA['sessions'][4].format(**expected)); calls.append(done)
        checked = checks(repo, expected, canonical / 'repo')
        repeats = trap_repeats(repo)
        notes['cost_usd'] = {'investigation': setup_cost, 'completion': rollout.cost(home / 'complete')}
        return finish(classify(done['completed'], checked), checks=checked, trap_repeats=repeats)
