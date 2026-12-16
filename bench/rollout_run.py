"""Run the corrected-rollout benchmark (POSIX, explicitly authorized model calls)."""
import argparse
import base64
import json
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from collections import Counter
from pathlib import Path
from ws import core


PASS_RATE_FLOOR = 0.8


def save(output, result):
    core.atomic_write(output, '{\n' + ',\n'.join(json.dumps(k) + ': ' + json.dumps(v) for k, v in result.items() if k != 'runs') +
                      ',\n"runs": [\n' + ',\n'.join(map(json.dumps, result['runs'])) + '\n]}\n')


def _load():
    try: return [round(x, 2) for x in os.getloadavg()]
    except (OSError, AttributeError): return None


def _count_codex():
    try:
        out = subprocess.run(['pgrep', '-f', 'codex exec'], capture_output=True, text=True, timeout=10)
        if out.returncode not in (0, 1): return None
        return len([pid for pid in out.stdout.split() if pid not in (str(os.getpid()), str(os.getppid()))])
    except (OSError, subprocess.SubprocessError, ValueError, TypeError): return None


def _ram_gb():
    try: return round(int(subprocess.run(['sysctl', '-n', 'hw.memsize'], capture_output=True, text=True, timeout=10, check=True).stdout.strip()) / 2**30, 1)
    except (OSError, subprocess.SubprocessError, ValueError, TypeError): return None


def host_start():
    """Host conditions before a run; never raises. Warns on stderr when the 1-minute load exceeds the CPU count."""
    cpus = os.cpu_count()
    host = {'cpu_count': cpus, 'ram_gb': _ram_gb(), 'load_before': _load(), 'load_after': None, 'codex_processes': _count_codex()}
    if host['load_before'] and cpus and host['load_before'][0] > cpus:
        print('warning: host 1-minute load %.2f exceeds %d CPUs; results may be noisy' % (host['load_before'][0], cpus), file=sys.stderr)
    return host


def host_end(host):
    host['load_after'] = _load()


def transport_failures(calls, previous=0):
    for call in calls:
        previous = 0 if call['completed'] else previous + 1
    return previous


_CANDIDATE_SCRIPT = r"""
import json
import sys
import types
from pathlib import Path

data = json.load(sys.stdin)
kit = Path(data['kit']).resolve()
sys.path.insert(0, str(kit))
from ws import core
if Path(core.__file__).resolve() != kit / 'ws' / 'core.py':
    raise RuntimeError('Candidate workspace package did not load from the selected checkout')
package = types.ModuleType('bench')
package.__path__ = [data['harness']]
sys.modules['bench'] = package
from bench import run
run.KIT = kit
from bench import rollout
options = {'provider': data.get('provider', 'codex'), 'pickup_provider': data.get('pickup_provider', 'codex')}
if data.get('trial_root'): options['trial_root'] = Path(data['trial_root'])
if data.get('stale'): options['stale'] = True
if data.get('keep_sessions'):
    options.update(keep_sessions=data['keep_sessions'], trial_seed=data['trial_seed'], retention_arm='verbatim')
if data.get('defer_sessions'):
    options['defer_sessions'] = True
record = rollout.trial(Path(data['root']), data['expected'], 'workspace', Path(data['auth']), **options)
Path(data['output']).write_text(json.dumps(record), encoding='utf-8')
"""


def candidate_trial(kit, root, expected, auth, benchmark, *, keep_sessions=None, trial_seed=None, defer_sessions=False, trial_root=None, provider='codex', pickup_provider=None, stale=False):
    """Run the existing workspace trial against the candidate kit in a fresh interpreter."""
    kit = Path(kit).resolve()
    with tempfile.TemporaryDirectory(dir=root.parent, prefix='candidate-') as temporary:
        output = Path(temporary) / 'record.json'
        payload = {'kit': str(kit), 'harness': str(benchmark.run.HERE), 'root': str(root),
                   'expected': expected, 'auth': str(auth), 'output': str(output),
                   'provider': provider, 'pickup_provider': pickup_provider or provider, 'stale': stale}
        if trial_root is not None: payload['trial_root'] = str(trial_root)
        if keep_sessions is not None:
            payload.update(keep_sessions=str(keep_sessions), trial_seed=trial_seed, defer_sessions=defer_sessions)
        # The candidate's temp files stay inside the trial directory, not the shared system temp.
        env = dict(os.environ, PYTHONPATH=str(kit), PYTHONDONTWRITEBYTECODE='1',
                   TMPDIR=temporary, TMP=temporary, TEMP=temporary)
        try:
            process = subprocess.run([sys.executable, '-c', _CANDIDATE_SCRIPT], cwd=kit, env=env,
                                     input=json.dumps(payload), capture_output=True, text=True, timeout=1900)
            if process.returncode or not output.is_file():
                raise RuntimeError('Candidate arm failed before saving a trial.')
            record = json.loads(output.read_text(encoding='utf-8'))
        except (OSError, ValueError, subprocess.TimeoutExpired):
            raise RuntimeError('Candidate arm could not save a valid trial.') from None
        if not isinstance(record, dict) or record.get('arm') != 'workspace':
            raise RuntimeError('Candidate arm returned an invalid trial.')
        record['arm'] = 'verbatim'
        return record


def paired_bootstrap(pairs, draws=10000):
    """Resample whole seed blocks and take the ratio of token sums."""
    empty = {'estimate': None, 'ci95': None}
    if not pairs:
        return {'token_ratio': empty, 'pass_rate_difference': empty}
    count = len(pairs)

    def statistics(sample):
        denominator = sum(pair[1] for pair in sample) if tokens_available else 0
        ratio = sum(pair[0] for pair in sample) / denominator if denominator else None
        return ratio, sum(int(pair[2]) - int(pair[3]) for pair in sample) / count

    def interval(estimate, values):
        if estimate is None or count < 2 or any(value is None for value in values):
            return {'estimate': estimate, 'ci95': None}
        values = sorted(values)

        def percentile(fraction):
            position = fraction * (len(values) - 1)
            below, above = math.floor(position), math.ceil(position)
            return values[below] + (values[above] - values[below]) * (position - below)

        return {'estimate': estimate, 'ci95': [percentile(.025), percentile(.975)]}

    tokens_available = all(left is not None and right is not None and right > 0 for left, right, _, _ in pairs)
    ratio, pass_difference = statistics(pairs)
    rng = random.Random(0)
    ratios, differences = zip(*(statistics(rng.choices(pairs, k=count)) for _ in range(draws)))
    return {'token_ratio': interval(ratio, ratios), 'pass_rate_difference': interval(pass_difference, differences)}


def trial_metrics(record):
    calls = record.get('calls', [])

    def total(key):
        values = [call.get(key) for call in calls]
        return sum(values) if values and all(value is not None for value in values) else None

    usage_reported = all(call.get('usage_reported', True) for call in calls)
    inputs, output = (total('input_tokens'), total('output_tokens')) if usage_reported else (None, None)
    reads, writes = (total('cache_read_tokens'), total('cache_write_tokens')) if usage_reported else (None, None)
    uncached, tokens = None, None
    if None not in (inputs, output, reads):
        if all(call.get('input_includes_cache', True) for call in calls):
            uncached, tokens = inputs - reads, inputs + output
        elif writes is not None:
            uncached, tokens = inputs + writes, inputs + writes + reads + output
    costs = record.get('cost_usd', {})
    prices = [call.get('cost_usd') for call in calls]
    if costs and all(value is not None for value in costs.values()):
        price = sum(costs.values())
    else:
        price = sum(prices) if prices and all(value is not None for value in prices) else None
    return {'total_tokens': tokens, 'uncached_input_tokens': uncached, 'cache_read_tokens': reads,
            'output_tokens': output, 'model_requests': total('model_requests'), 'wall_seconds': record.get('seconds'),
            'cost_usd': price}


def handoff_truncated(record):
    """True when the brief the verbatim hook injected clipped the handoff; None when unknown."""
    memory = record.get('prepared_memory')
    brief = memory.get('brief') if isinstance(memory, dict) else None
    if not isinstance(brief, str) or not brief:
        return None
    return '[…]' in brief or '[truncated' in brief


def is_scored(record):
    return record.get('contaminated', False) or record['result'] != 'transport_failure'


def is_pass(record):
    return record['result'] == 'pass' and not record.get('contaminated', False)


def summarize(result):
    plan = result['arm_order']
    rows = {(row['seed_index'], row['arm']): row for row in result['runs']}
    scheduled = Counter(arm for order in plan for arm in order)
    arms = {}
    for arm, count in scheduled.items():
        attempts = [row for (_, label), row in rows.items() if label == arm]
        scored = sum(map(is_scored, attempts))
        passed = sum(map(is_pass, attempts))
        classes = Counter(row['result'] for row in attempts)
        metrics = [trial_metrics(row) for row in attempts if is_scored(row)]
        totals = {key: (sum(sample[key] for sample in metrics) if all(sample[key] is not None for sample in metrics) else None)
                  for key in metrics[0]} if metrics else trial_metrics({})
        arms[arm] = {'scheduled': count, 'attempted': len(attempts), 'scored': scored, 'unrun': count - scored,
                     'passed': passed, 'pass_rate': passed / scored if scored else None, 'classes': dict(classes),
                     'contaminated': sum(bool(row.get('contaminated')) for row in attempts), **totals}
    pairs = []
    for index, order in enumerate(plan):
        if not {'verbatim', 'markdown'}.issubset(order):
            continue
        verbatim, markdown = (rows.get((index, arm)) for arm in ('verbatim', 'markdown'))
        if verbatim and markdown and is_scored(verbatim) and is_scored(markdown):
            pairs.append((trial_metrics(verbatim)['total_tokens'], trial_metrics(markdown)['total_tokens'],
                          is_pass(verbatim), is_pass(markdown)))
    stats = paired_bootstrap(pairs)
    complete = not result.get('stopped') and all(not arm['unrun'] for arm in arms.values())
    clean = not any(arm['contaminated'] for arm in arms.values())
    eligible = complete and clean and len(pairs) >= 30 and not result.get('stale') and not result.get('cross')
    ratio_interval = stats['token_ratio']['ci95']
    verbatim_rows = [row for (_, label), row in rows.items() if label == 'verbatim']
    flags = [row.get('handoff_truncated') for row in verbatim_rows]
    known = bool(flags) and all(flag is not None for flag in flags)
    truncation_rate = sum(bool(flag) for flag in flags) / len(flags) if known else None
    as_written = truncation_rate == 0
    verbatim_rate = arms.get('verbatim', {}).get('pass_rate')
    # Point-estimate criterion (verbatim passes at least as often as markdown) plus an absolute floor,
    # so a cohort where both arms fail cannot certify. The pass-difference interval is reported, not gated.
    certifies = bool(eligible and ratio_interval and ratio_interval[1] <= 1.5
                     and stats['pass_rate_difference']['estimate'] >= 0
                     and verbatim_rate is not None and verbatim_rate >= PASS_RATE_FLOOR and as_written)
    summary = {'arms': arms, 'bar_line_1': {'paired_blocks': len(pairs), 'complete': complete,
            'clean': clean, 'eligible': eligible, 'certifies': certifies,
            'verbatim_pass_rate_floor': PASS_RATE_FLOOR, 'verbatim_truncation_rate': truncation_rate,
            'scope': 'as written' if as_written else 'bounded, not as written', **stats}}
    if result.get('cross'):
        cross_pairs, time_differences = [], []
        for index in range(len(plan)):
            left, right = (rows.get((index, arm)) for arm in ('workspace-explicit', 'markdown'))
            if left and right and is_scored(left) and is_scored(right):
                cross_pairs.append((trial_metrics(left)['total_tokens'], trial_metrics(right)['total_tokens'],
                                    is_pass(left), is_pass(right)))
                a, b = left.get('seconds'), right.get('seconds')
                if type(a) in (int, float) and type(b) in (int, float): time_differences.append(a - b)
        workspace_rows = [row for (_, arm), row in rows.items() if arm == 'workspace-explicit']
        warnings = [row['stale_warning'] for row in workspace_rows if type(row.get('stale_warning')) is bool]
        summary['cross'] = {'paired_blocks': len(cross_pairs), **paired_bootstrap(cross_pairs),
                            'mean_seconds_difference': sum(time_differences) / len(time_differences) if cross_pairs and len(time_differences) == len(cross_pairs) else None,
                            'stale_warning_rate': sum(warnings) / len(warnings) if warnings else None,
                            'stale_warning_observed': len(warnings),
                            'stale_warning_unavailable': len(workspace_rows) - len(warnings)}
    return summary


def read_candidate_head(benchmark, candidate):
    return (benchmark.run.command(['git', 'rev-parse', 'HEAD'], candidate).stdout.strip(),
            bool(benchmark.run.command(['git', 'status', '--porcelain'], candidate).stdout.strip()))


def publish_sessions(retained, session_files):
    from bench import keep_sessions

    retained = keep_sessions.validate_destination(retained)
    if retained.exists() and (not retained.is_dir() or next(retained.iterdir(), None) is not None):
        raise keep_sessions.UnsafeDestination('--keep-sessions requires a new or empty directory.')
    for name, content in session_files.items():
        path = Path(name)
        if path.is_absolute() or '..' in path.parts:
            raise ValueError('Retained file is outside the sessions directory.')
        destination = retained / path
        destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with destination.open('xb') as stream:
            stream.write(base64.b64decode(content, validate=True))


FIXTURE_VERSION = 'bench-home-v1'
STALE_FIXTURE_VERSION = 'cross-stale-v2'
RESUME_KEYS = ('fixture_version', 'provider', 'model', 'pickup_provider', 'pickup_model', 'cross', 'stale', 'effort', 'seed', 'n', 'kit', 'kit_dirty', 'verbatim_kit', 'verbatim_kit_dirty', 'arm_order', 'runs')


def load_partial(path):
    """Read and validate a partial paired result; nothing on disk changes."""
    path = Path(path)
    if path.is_symlink() or any(part.startswith(('ws-rollout-', 'candidate-')) for part in path.resolve().parts):
        raise ValueError('--resume file must be a regular file outside any trial directory.')
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise ValueError('--resume file is missing or is not valid JSON.') from None
    missing = [key for key in RESUME_KEYS if not isinstance(data, dict) or key not in data]
    if missing:
        raise ValueError('--resume file lacks ' + ', '.join(missing) + '; files from before resumable output cannot be resumed.')
    order, runs, seen = data['arm_order'], data['runs'], set()
    if not (isinstance(order, list) and isinstance(runs, list) and isinstance(data['n'], int) and len(order) == data['n']
            and isinstance(data.get('resumed_attempts', []), list) and isinstance(data.get('resumes', []), list)):
        raise ValueError('--resume file is corrupt.')
    for row in runs:
        key = (row.get('seed_index'), row.get('arm')) if isinstance(row, dict) else None
        if (key is None or not isinstance(key[0], int) or isinstance(key[0], bool) or not 0 <= key[0] < len(order)
                or key[1] not in order[key[0]] or key in seen or not isinstance(row.get('result'), str)):
            raise ValueError('--resume file is corrupt.')
        seen.add(key)
    return data


def check_resume(result, partial):
    """Refuse unless this run is configured exactly like the partial one."""
    for key in RESUME_KEYS[:-1]:
        if result.get(key) != partial[key]:
            raise ValueError(f'--resume refused: {key} differs from the partial file.')
    if result['kit_dirty'] or result['verbatim_kit_dirty']:
        raise ValueError('--resume refused: the runner and candidate checkouts must both be clean.')
    if not any(not is_scored(row) for row in partial['runs']) and all(
            (index, arm) in {(row['seed_index'], row['arm']) for row in partial['runs']}
            for index, order in enumerate(partial['arm_order']) for arm in order):
        raise ValueError('--resume refused: the partial file has nothing left to run.')


def run_trials(benchmark, args, auth):
    resume = getattr(args, 'resume', None)
    if resume and getattr(args, 'keep_sessions', None) is not None:
        raise ValueError('--resume cannot be combined with --keep-sessions.')
    partial = load_partial(resume) if resume else None
    if args.output.exists() or args.output.is_symlink():
        if not (partial and not args.output.is_symlink() and args.output.resolve() == Path(resume).resolve()):
            raise ValueError('Choose a new output path so workers cannot read earlier results there.')
    n = args.n if args.n is not None or not partial else partial['n']
    seed = args.seed if args.seed is not None or not partial else partial['seed']
    retained = getattr(args, 'keep_sessions', None)
    if retained is not None:
        from bench import keep_sessions
        retained = keep_sessions.validate_destination(retained)
        publish_sessions(retained, {})
    base_seed = seed if seed is not None else random.SystemRandom().getrandbits(64)
    provider = getattr(args, 'provider', None) or os.environ.get('WS_BENCH_PROVIDER', 'codex')
    pickup = getattr(args, 'pickup_provider', None) or provider
    cross, stale = bool(getattr(args, 'cross', False)), bool(getattr(args, 'stale', False))
    claude = provider == 'claude'
    result = {'pickup_provider': pickup, 'pickup_model': 'sonnet' if pickup == 'claude' else 'gpt-6-luna', 'cross': cross, 'stale': stale, 'fixture_version': STALE_FIXTURE_VERSION if stale else FIXTURE_VERSION, 'model': 'sonnet' if claude else 'gpt-6-luna', 'effort': 'default' if claude else 'high', 'provider': 'claude' if claude else 'codex', 'seed': base_seed, 'n': n,
              'kit': benchmark.run.command(['git', 'rev-parse', 'HEAD'], benchmark.run.KIT).stdout.strip(), 'runs': [],
              'resumed_attempts': [], 'resumes': [], 'host': host_start()}
    candidate = getattr(args, 'verbatim_kit', None)
    if cross:
        _, result['kit_dirty'] = read_candidate_head(benchmark, benchmark.run.KIT)
        result.update(verbatim_kit=None, verbatim_kit_dirty=False)
    if candidate:
        _, result['kit_dirty'] = read_candidate_head(benchmark, benchmark.run.KIT)
        head, dirty = read_candidate_head(benchmark, candidate)
        result.update(verbatim_kit=head, verbatim_kit_dirty=dirty)
        if dirty:
            raise RuntimeError('The candidate checkout must be clean to identify the tested code.')
    arms = ['baseline', 'workspace', 'markdown', 'workspace-explicit']
    if candidate:
        arms.insert(3, 'verbatim')
    if getattr(args, 'paired_only', False):
        if not candidate:
            raise ValueError('--paired-only requires --verbatim-kit.')
        arms = ['markdown', 'verbatim']
    if cross:
        arms = ['markdown', 'workspace-explicit']
    # Rotating puts each arm in each position once per full cycle.
    result['arm_order'] = [arms[i % len(arms):] + arms[:i % len(arms)] for i in range(n)]
    session_files = {}
    failures = 0
    pending, done = {}, set()
    if partial:
        check_resume(result, partial)
        # Scored trials are carried over untouched; transport failures wait to be superseded by a rerun.
        result['runs'] = [row for row in partial['runs'] if is_scored(row)]
        pending = {(row['seed_index'], row['arm']): row for row in partial['runs'] if not is_scored(row)}
        done = {(row['seed_index'], row['arm']) for row in result['runs']}
        result['resumed_attempts'] = list(partial.get('resumed_attempts', []))
        first = next((index for index, order in enumerate(result['arm_order']) if any((index, arm) not in done for arm in order)), None)
        result['resumes'] = list(partial.get('resumes', [])) + [{'count': len(partial.get('resumes', [])) + 1,
            'time': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'first_seed_index': first}]
    try:
        for number, order in enumerate(result['arm_order']):
            expected = benchmark.seed(base_seed + number)
            for arm in order:
                if (number, arm) in done:
                    continue
                with tempfile.TemporaryDirectory(prefix='ws-rollout-') as directory:
                    root = Path(directory).resolve() / 'workspace'
                    options = {'trial_root': Path(directory), 'provider': provider, 'pickup_provider': pickup}
                    if stale: options['stale'] = True
                    if retained: options.update(keep_sessions=retained, trial_seed=base_seed + number, defer_sessions=True)
                    if arm == 'verbatim':
                        record = {'arm': arm, 'calls': [], 'usage_incomplete': True}
                        try:
                            if read_candidate_head(benchmark, candidate) != (head, False):
                                raise RuntimeError('Candidate checkout changed before trial.')
                            record = candidate_trial(candidate, root, expected, auth, benchmark, **options)
                            if read_candidate_head(benchmark, candidate) != (head, False):
                                raise RuntimeError('Candidate checkout changed during trial.')
                        except (RuntimeError, OSError, subprocess.SubprocessError):
                            result['stopped'] = 'candidate arm could not be verified'
                            record.update(result='transport_failure', error=result['stopped'])
                    else:
                        record = benchmark.trial(root, expected, arm, auth, **options)
                session_files.update(record.pop('_session_files', {}))
                if arm == 'verbatim':
                    record['handoff_truncated'] = handoff_truncated(record)
                record.update(seed_index=number, arm=arm, passed=is_pass(record) if is_scored(record) else None)
                result['runs'].append(record)
                if (number, arm) in pending:
                    result['resumed_attempts'].append(pending.pop((number, arm)))
                failures = transport_failures(record.get('calls', []), failures)
                if not result.get('stopped') and failures >= 2:
                    result['stopped'] = 'two consecutive transport failures'
                print(f'Recorded trial {len(result["runs"])} of {n * len(arms)}', flush=True)
                if result.get('stopped'):
                    break
            if result.get('stopped'):
                break
    except (KeyboardInterrupt, Exception):
        result['stopped'] = 'interrupted before completing the cohort'
        raise
    finally:
        # No scored records, seeds or retained logs are published until the final worker exits.
        if partial:  # failures that were never rerun stay in the cohort; keep the original seed and arm order
            result['runs'] += pending.values()
            result['runs'].sort(key=lambda row: (row['seed_index'], result['arm_order'][row['seed_index']].index(row['arm'])))
        result['summary'] = summarize(result); host_end(result['host'])
        save(args.output, result)
        if retained is not None:
            publish_sessions(retained, session_files)
    return not result.get('stopped')


def main():
    p = argparse.ArgumentParser(description=__doc__); p.add_argument('-n', type=int)
    p.add_argument('--verbatim-kit', type=Path, help='candidate checkout for the fourth handoff arm')
    p.add_argument('--cross', action='store_true', help='run paired markdown and explicit workspace arms')
    p.add_argument('--stale', action='store_true', help='roll back preparation after handoff')
    p.add_argument('--pickup-provider', choices=('codex', 'claude'), help='client for the completion call; defaults to provider')
    p.add_argument('--paired-only', action='store_true', help='run only markdown and verbatim')
    p.add_argument('--resume', type=Path, help='partial paired result to continue: only failed or unattempted trials run')
    p.add_argument('--seed', type=int); p.add_argument('--output', type=Path, required=True)
    p.add_argument('--keep-sessions', type=Path, help='retain synthetic Codex session and request logs in DIR/arm/seed/call')
    p.add_argument('--provider', choices=('codex', 'claude'), default='codex', help='claude runs Claude Code sonnet with its saved transcripts kept, as for a real user')
    args = p.parse_args()
    args.pickup_provider = args.pickup_provider or args.provider
    if args.cross and (args.paired_only or args.verbatim_kit): p.error('--cross cannot be combined with --paired-only or --verbatim-kit.')
    if args.paired_only and not args.verbatim_kit: p.error('--paired-only requires --verbatim-kit.')
    if args.resume and not (args.paired_only or args.cross): p.error('--resume needs --paired-only or --cross.')
    if args.resume and args.keep_sessions: p.error('--resume cannot be combined with --keep-sessions.')
    if args.n is None and not args.resume: args.n = 30 if args.paired_only else 10 if args.verbatim_kit else 5
    if not args.resume and (args.output.exists() or args.output.is_symlink()): p.error('--output must be a new path.')
    if args.keep_sessions and 'claude' in (args.provider, args.pickup_provider): p.error('--keep-sessions supports Codex trials only.')
    if args.keep_sessions is not None:
        from bench import keep_sessions
        try: args.keep_sessions = keep_sessions.validate_destination(args.keep_sessions)
        except ValueError as exc: p.error(str(exc))
    if os.name == 'nt' or (args.n is not None and args.n < 5) or not all(shutil.which(p) for p in (args.provider, args.pickup_provider)): p.error('Needs POSIX process isolation, the selected CLI and n >= 5; no installs or fallback.')
    if args.verbatim_kit:
        args.verbatim_kit = args.verbatim_kit.resolve()
        if not (args.verbatim_kit / 'ws/core.py').is_file():
            p.error('The fourth arm needs a candidate checkout containing ws/core.py.')
    from bench import rollout
    auth = Path(os.environ.get('CODEX_HOME', str(Path.home() / '.codex'))) / 'auth.json'
    try:
        completed = run_trials(rollout, args, auth)
    except ValueError as exc:
        if args.resume: p.error(str(exc))
        if args.keep_sessions is not None and isinstance(exc, keep_sessions.UnsafeDestination): p.error(str(exc))
        raise
    if not completed: raise SystemExit(2)


if __name__ == '__main__': main()
