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
  start) printf 'Created files in %s\\n' "$HOME";;
  remember) echo 'Saved fixture decision';;
  checkpoint) echo 'Saved fixture checkpoint';;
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
