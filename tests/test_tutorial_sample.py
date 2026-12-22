"""The sample in docs/TUTORIAL.md is what `ws start` prints for the tutorial repo."""
import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from testutil import seeded_repo
from ws import cli, core

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipIf(os.name == 'nt', 'the sample shows a Mac')
class TutorialSampleTests(unittest.TestCase):
    def test_connect_sample_matches_the_real_output(self):
        doc = (ROOT / 'docs/TUTORIAL.md').read_text(encoding='utf-8')
        sample = doc.split('## 2. Connect the repo', 1)[1].split('```text\n', 1)[1].split('```', 1)[0]
        with tempfile.TemporaryDirectory() as tmp:
            top = Path(tmp).resolve()
            home, repo = top / 'home', top / 'demo-app'
            home.mkdir()
            seeded_repo(repo, 'fix-login', {'README.md': 'demo\n'})
            self.addCleanup(os.chdir, os.getcwd())
            output = io.StringIO()
            with mock.patch.dict(os.environ, HOME=str(home), CODEX_HOME=str(home / '.codex'), WS_OFFLINE='1'), \
                    mock.patch('ws.setup.detect', return_value=[]), \
                    mock.patch.object(core, 'cli_found', return_value={'claude': True, 'codex': True}), \
                    mock.patch('builtins.input', return_value='y'), \
                    contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
                os.environ.pop('CLAUDE_CONFIG_DIR', None)
                os.chdir(repo)
                self.assertEqual(cli.main(['start']), 0, output.getvalue())
                os.chdir(top)
        real = output.getvalue().replace(str(repo), '$demo_dir').replace(str(home), '~')
        self.assertEqual(sample.splitlines(), real.replace('Apply this setup? [y/N] ', '').splitlines())


if __name__ == '__main__':
    unittest.main()
