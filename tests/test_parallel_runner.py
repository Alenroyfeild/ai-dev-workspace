"""scripts/test-parallel: a job that is stopped from outside must have said what it was doing, and one file that hangs must not hold the rest."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from testutil import rmtree_owned

RUNNER = Path(__file__).resolve().parents[1] / 'scripts/test-parallel'
ONE = 'import unittest\n\n\nclass T(unittest.TestCase):\n    def test_it(self):\n        {}\n'


class ParallelRunnerTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix='runner-')).resolve(); self.addCleanup(rmtree_owned, self.base, self.base)
        for name in ('scripts', 'tests'): (self.base / name).mkdir()
        shutil.copy(RUNNER, self.base / 'scripts/test-parallel'); self.file('testutil', '')  # counts as a module, without tests

    def file(self, name, text): (self.base / 'tests' / f'{name}.py').write_text(text, encoding='utf-8')

    def runner(self, *args): return subprocess.Popen([sys.executable, str(self.base / 'scripts/test-parallel'), *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding='utf-8')

    def test_a_file_that_hangs_is_named_and_the_others_are_shown_when_they_end(self):
        child = "import subprocess, sys; p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(300)']); open('pid', 'w').write(str(p.pid)); print('began', flush=True); p.wait()"
        self.file('test_hangs', ONE.format(child)); self.file('test_red', ONE.format("self.fail('this one is red')")); self.file('test_good', ONE.format('pass'))
        begun = time.monotonic(); run = self.runner('-j', '3', '--limit', '15'); self.addCleanup(run.stdout.close); first = run.stdout.readline()
        self.assertRegex(first, r'^test_(red|good): '); self.assertIsNone(run.poll(), 'it was printed only at the end')
        rest = run.stdout.read(); self.assertEqual(run.wait(timeout=60), 1); said = first + rest; lines = said.splitlines()
        self.assertLess(time.monotonic() - begun, 120); self.assertRegex(said, r'(?m)^test_good: ok \('); self.assertRegex(said, r'(?m)^test_hangs: FAILED \([\d.]+s\) stopped after 15 s$')
        self.assertIn('began', said)  # what it printed before it was stopped
        self.assertLess(said.index('this one is red'), said.index('test_hangs: '))  # the text of a red one comes at once
        self.assertRegex(lines[-2], r'^Ran 2 tests in 4 modules \(0 serial\), 2 failed, \d+s with -j 3$'); self.assertEqual(sorted(lines[-1].split()), ['FAILED:', 'test_hangs', 'test_red'])
        if os.name != 'nt':
            pid = int((self.base / 'tests/pid').read_text()); end = time.monotonic() + 10
            while time.monotonic() < end:
                try: os.kill(pid, 0)
                except ProcessLookupError: break
                time.sleep(0.1)
            else: self.fail('the program that the file had started still runs')

    def test_all_green(self):
        self.file('test_good', ONE.format('pass')); self.file('test_alone', '# test-parallel: serial\n' + ONE.format("print('a word of its own'); self.skipTest('no')")); run = self.runner('-j', '2'); said = run.communicate(timeout=60)[0]
        self.assertEqual(run.returncode, 0, said); self.assertRegex(said, r'(?m)^test_alone: ok \([\d.]+s\) OK \(skipped=1\)$')  # the gate counts these
        self.assertRegex(said.splitlines()[-1], r'^Ran 2 tests in 3 modules \(1 serial\), 0 failed, \d+s with -j 2$')


if __name__ == '__main__':
    unittest.main()
