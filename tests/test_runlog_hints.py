import contextlib
import io
import re
import shlex
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / 'bin/ws'


class _Parsed(Exception):
    pass


def parse_only(argv):
    """Run ws.cli.main up to argparse; return the namespace or raise SystemExit on a parse error."""
    from ws import cli
    orig = cli.WsParser.parse_args
    box = {}

    def spy(self, *a, **k):
        box['ns'] = orig(self, *a, **k)
        raise _Parsed

    cli.WsParser.parse_args = spy
    try:
        with contextlib.redirect_stderr(io.StringIO()) as err:
            try:
                cli.main(argv)
            except _Parsed:
                pass
            except SystemExit as e:
                raise AssertionError(f'{argv}: exit {e.code}: {err.getvalue()}')
    finally:
        cli.WsParser.parse_args = orig
    return box['ns']


def help_text(*args):
    r = subprocess.run([sys.executable, str(CLI), *args, '--help'], cwd=ROOT, text=True, capture_output=True)
    assert r.returncode == 0, r.stderr
    return r.stdout


def examples(text):
    return [shlex.split(m.group(1))[1:] for m in re.finditer(r'^\s+(ws .+)$', text, re.M)]


class RunLogHintTests(unittest.TestCase):
    def test_template_says_run_log_only_for_delegation(self):
        line = next(l for l in (ROOT / 'template/AGENTS.md').read_text().splitlines() if 'ws run log' in l)
        self.assertIn('Delegating', line)
        self.assertIn('solo: skip', line)

    def test_top_level_epilog_commands_parse(self):
        top = subprocess.run([sys.executable, str(CLI), '--help'], cwd=ROOT, text=True, capture_output=True).stdout
        names = {m.group(1) for m in re.finditer(r'`ws ([a-z][a-z-]*)', top)}
        self.assertTrue(names)
        for name in names:
            r = subprocess.run([sys.executable, str(CLI), name, '--help'], cwd=ROOT, text=True, capture_output=True)
            self.assertEqual(r.returncode, 0, f'ws {name} --help: {r.stderr}')
        r = subprocess.run([sys.executable, str(CLI), 'help', 'all'], cwd=ROOT, text=True, capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_epilog_examples_parse(self):
        for cmd in (['run', 'log'], ['checkpoint']):
            found = examples(help_text(*cmd))
            self.assertTrue(found, cmd)
            for argv in found:
                parse_only(argv)

    def test_run_log_example_types(self):
        ns = parse_only(['run', 'log', 'T-1', 'build', '--provider', 'codex', '--result', 'ok', '--check', 'pytest=0', '--files', '3'])
        self.assertEqual((ns.files, ns.check), ('3', ['pytest=0']))
        from ws import core
        self.assertEqual(core._run_files_count(ns.files), 3)  # stored count


if __name__ == '__main__':
    unittest.main()
