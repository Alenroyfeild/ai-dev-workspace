"""Exercise the pilot's report and verdict without a package index or model."""
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'stranger-check.sh'


@unittest.skipUnless(os.name == 'posix', 'the pilot script requires a POSIX shell')
class StrangerCheckTests(unittest.TestCase):
    def test_reports_fresh_brief_match_and_mismatch(self):
        for next_step in ('Add the retry test in tests/test_api.py', 'Stale next step'):
            with self.subTest(next_step=next_step), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                fake = root / 'bin'
                fake.mkdir()

                def executable(name, body):
                    path = fake / name
                    path.write_text('#!/bin/sh\nset -eu\n' + body, encoding='utf-8')
                    path.chmod(0o755)

                executable('python3', f"""if [ "$1" = "-I" ]; then exec {shlex.quote(sys.executable)} "$@"; fi
[ "$1 $2" = "-m venv" ]
mkdir -p "$3/bin"
cp {shlex.quote(str(fake))}/pip {shlex.quote(str(fake))}/ws "$3/bin"
""")
                executable('git', 'if [ "$1" = clone ]; then mkdir "$4"; fi\n')
                executable('pip', 'echo "Installed fixture package"\n')
                executable('ws', f"""[ "$HOME" != {shlex.quote(str(root))} ]
[ -z "${{WS_ROOT:-}}" ]
[ -z "${{OPENAI_API_KEY:-}}" ]
case "$1" in
  start) [ "$*" = 'start --yes --assistants codex --no-import' ]; printf 'Created files in %s\\n' "$HOME";;
  remember) echo 'Saved fixture decision';;
  checkpoint) case "$*" in *'Do not redo=Raw requests were tried; they duplicate writes') ;; *) exit 98;; esac; echo 'Saved fixture checkpoint';;
  brief)
    echo 'Explicit Handoff (saved task record): Decision: Use the retry wrapper, not raw requests'
    echo {shlex.quote('Next action: ' + next_step)}
    ;;
  *) exit 97;;
esac
""")
                env = dict(os.environ, HOME=str(root), WS_ROOT=str(root / 'real-workspace'),
                           OPENAI_API_KEY='synthetic', PATH=str(fake) + os.pathsep + os.environ['PATH'])
                result = subprocess.run(['sh', str(SCRIPT), str(root)], env=env,
                                        capture_output=True, text=True, timeout=30)
                matched = next_step.startswith('Add the retry test')
                self.assertEqual(result.returncode, 0 if matched else 1, result.stderr)
                report, = root.glob('stranger-report-*')
                timing = (report / 'timing.md').read_text(encoding='utf-8')
                transcript = (report / 'transcript.txt').read_text(encoding='utf-8')
                manual = (report / 'manual-sessions.md').read_text(encoding='utf-8')
                self.assertIn('Second session brief', timing)
                self.assertIn('PASS' if matched else 'FAIL', timing)
                self.assertIn('Next action: ' + next_step, transcript)
                self.assertIn('Created files in <sandbox>/home', transcript)
                self.assertNotIn(str(root), transcript)
                self.assertIn('Session 1', manual)
                self.assertIn('Session 2', manual)
                self.assertIn('Live elapsed', manual)


SHEET = """# Record a live handoff

- Outcome (write exactly one of the four words below):
  - `automatic`: reported without you repeating or running anything.
  - `manual recovery`: values came back only after `ws brief`.
- Client and version: Claude Code 2
- Live elapsed (README to second answer): {elapsed}
- Second-session response (reviewed excerpt): {excerpt}
- Both values recovered, and within 5 minutes: {recovered}
- Errors or extra steps: {extra}
"""


@unittest.skipUnless(os.name == 'posix', 'the pilot script requires a POSIX shell')
class StrangerScoreTests(unittest.TestCase):
    def score(self, outcome, **fields):
        values = dict(elapsed='4 minutes', excerpt='Decision and next action', recovered='yes', extra='none')
        values.update(fields)
        text = SHEET.format(**values).replace('- Outcome (', f'- Outcome: {outcome}\n- Outcome (', 1) if outcome else SHEET.format(**values)
        with tempfile.TemporaryDirectory() as temporary:
            sheet = Path(temporary) / 'manual-sessions.md'
            sheet.write_text(text, encoding='utf-8')
            return subprocess.run(['sh', str(SCRIPT), '--score', str(sheet)],
                                  capture_output=True, text=True, timeout=30)

    def test_four_samples_and_incomplete(self):
        cases = [
            ('automatic', {}, 0, 'activation: pass'),
            ('manual recovery', dict(extra='client hook was silent; I ran ws brief'), 1, 'activation: fail'),
            ('wrong task', dict(excerpt='Other task values'), 1, 'activation: fail'),
            ('abandoned', dict(elapsed='', recovered='no'), 1, 'activation: fail'),
            ('', {}, 2, 'Incomplete worksheet'),
        ]
        for outcome, fields, code, text in cases:
            with self.subTest(outcome=outcome or 'blank'):
                result = self.score(outcome, **fields)
                self.assertEqual(result.returncode, code, result.stdout + result.stderr)
                self.assertIn(text, result.stdout)
        self.assertEqual(self.score('automatic', elapsed='7 minutes').returncode, 1)

    def test_elapsed_formats_and_strict_answers(self):
        cases = [
            (dict(elapsed='0:04:59'), 0), (dict(elapsed='0:05:00'), 0), (dict(elapsed='0:05:01'), 1),
            (dict(elapsed='0:12:00'), 1), (dict(elapsed='00:30:00'), 1),
            (dict(elapsed='4:30'), 0), (dict(elapsed='6:00'), 1),
            (dict(elapsed='1 hour 2 min'), 1), (dict(elapsed='2 hours'), 1),
            (dict(elapsed='about four'), 2), (dict(elapsed='1:2'), 2),
            (dict(recovered='Yes/No'), 2), (dict(recovered='yes, mostly'), 2),
            (dict(recovered=' YES '), 0), (dict(recovered='No'), 1),
            (dict(excerpt=''), 2),
        ]
        for fields, code in cases:
            with self.subTest(**fields):
                result = self.score('automatic', **fields)
                self.assertEqual(result.returncode, code, result.stdout + result.stderr)
                if code == 2:
                    self.assertIn('Incomplete worksheet', result.stdout)
                    self.assertNotIn('activation: pass', result.stdout)
