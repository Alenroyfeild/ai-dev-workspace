"""Run the long-task memory benchmark (POSIX, explicitly authorized model calls; live runs only from Claude's shell)."""
import argparse
import json
import os
import random
import shutil
import subprocess
import tempfile
from pathlib import Path
from bench.rollout_run import save, transport_failures


def summarize(runs, scheduled_per_arm):
    """Per-arm totals over every scheduled trial; unrecorded and inconclusive trials stay in the denominator."""
    out = {}
    for arm, scheduled in scheduled_per_arm.items():
        mine = [r for r in runs if r.get('arm') == arm]
        passes = sum(r.get('result') == 'pass' for r in mine)
        classes = {c: sum(r.get('result') == c for r in mine) for c in ('stale_value', 'constraint_violated', 'trap_repeated', 'incomplete')}
        final = [r['tokens']['final_input'] for r in mine if r.get('tokens') and r.get('result') != 'inconclusive']
        out[arm] = {'scheduled': scheduled, 'recorded': len(mine), 'not_run': scheduled - len(mine), 'passes': passes,
                    'pass_rate': passes / scheduled if scheduled else None, 'failure_classes': classes,
                    'inconclusive': scheduled - passes - sum(classes.values()),
                    'trap_repeats': sum(r.get('trap_repeats') or 0 for r in mine),
                    'total_input_tokens': sum((r.get('tokens') or {}).get('total_input', 0) for r in mine),
                    'total_output_tokens': sum((r.get('tokens') or {}).get('total_output', 0) for r in mine),
                    'mean_final_input_tokens': sum(final) / len(final) if final else None}
    markdown, explicit = out.get('markdown', {}), out.get('workspace-explicit', {})
    ratio = None
    if markdown.get('mean_final_input_tokens') and explicit.get('mean_final_input_tokens') is not None:
        ratio = explicit['mean_final_input_tokens'] / markdown['mean_final_input_tokens']
    out['h2_final_input_ratio'] = ratio
    return out


def run_trials(benchmark, args, auth):
    retained = getattr(args, 'keep_sessions', None)
    if retained is not None:
        from bench import keep_sessions
        retained = keep_sessions.validate_destination(retained)
    base_seed = args.seed if args.seed is not None else random.SystemRandom().getrandbits(64)
    claude = os.environ.get('WS_BENCH_PROVIDER') == 'claude'
    result = {'benchmark': 'longtask', 'model': 'sonnet' if claude else 'gpt-6-luna', 'effort': 'default' if claude else 'high',
              'seed': None, 'n': args.n, 'arms': list(benchmark.ARMS), 'sessions': len(benchmark.DATA['sessions']),
              'scheduled': args.n * len(benchmark.ARMS), 'instructions': benchmark.DATA['instructions'],
              'instruction_chars': {k: len(v) for k, v in benchmark.DATA['instructions'].items()},
              'kit': benchmark.run.command(['git', 'rev-parse', 'HEAD'], benchmark.run.KIT).stdout.strip(), 'runs': []}
    failures = 0
    def finish(stopped=None):
        if stopped: result['stopped'] = stopped
        result['seed'] = base_seed
        result['summary'] = summarize(result['runs'], {arm: args.n for arm in benchmark.ARMS})
        save(args.output, result)
    with tempfile.TemporaryDirectory(prefix='ws-longtask-') as d:
        for number in range(args.n):
            expected = benchmark.seed(base_seed + number)
            for arm in benchmark.ARMS:
                root = Path(d) / (str(number) + '-' + arm)
                try:
                    options = {'keep_sessions': retained, 'trial_seed': base_seed + number} if retained is not None else {}
                    record = benchmark.trial(root, expected, arm, auth, **options)
                except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as exc:
                    record = {'arm': arm, 'result': 'inconclusive', 'passed': False, 'calls': [], 'error': type(exc).__name__}
                record['seed_index'] = number; result['runs'].append(record)
                save(args.output, result); print(json.dumps(record), flush=True)  # no seed published during the run
                failures = transport_failures(record.get('calls', []), failures)
                if failures >= 2:
                    finish('two consecutive transport failures'); return False
    finish(); return True


def main():
    p = argparse.ArgumentParser(description=__doc__); p.add_argument('-n', type=int, default=5)
    p.add_argument('--seed', type=int); p.add_argument('--output', type=Path, required=True)
    p.add_argument('--keep-sessions', type=Path, help='retain synthetic Codex session and request logs in DIR/arm/seed/call')
    p.add_argument('--provider', choices=('codex', 'claude'), default='codex')
    args = p.parse_args()
    if args.keep_sessions and args.provider != 'codex': p.error('--keep-sessions supports Codex trials only.')
    if args.keep_sessions is not None:
        from bench import keep_sessions
        try: args.keep_sessions = keep_sessions.validate_destination(args.keep_sessions)
        except ValueError as exc: p.error(str(exc))
    if os.name == 'nt' or args.n < 5 or not shutil.which(args.provider): p.error('Needs POSIX process isolation, the selected CLI and n >= 5; no installs or fallback.')
    os.environ['WS_BENCH_PROVIDER'] = args.provider
    from bench import longtask
    auth = Path(os.environ.get('CODEX_HOME', str(Path.home() / '.codex'))) / 'auth.json'
    if not run_trials(longtask, args, auth): raise SystemExit(2)


if __name__ == '__main__': main()
