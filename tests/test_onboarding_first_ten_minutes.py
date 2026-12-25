import hashlib
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from testutil import isolate_home, seeded_repo

ROOT = Path(__file__).resolve().parents[1]


def quick_start():
    return (ROOT / 'README.md').read_text(encoding='utf-8').split('## Quick start', 1)[1].split('\n## ', 1)[0]


class FirstTenMinutesTests(unittest.TestCase):
    def test_seven_stops_have_clear_next_actions(self):
        text = quick_start()
        for phrase in (
            'Already have a Git repository? Skip the demo',
            '- **Claude Code:** trust the folder',
            '- **Codex:** trust the folder, type `/hooks`',
            'if uv is installed use `uv tool install ai-dev-workspace`',
            'Replace `path/to/your/repository` with your actual project folder',
            'Look for `Set up:` or `Already set up:`',
            'Manual saves work before hook approval',
            'branch `feature/refunds` may use task ID `feature-refunds`',
            'replace both quoted placeholders with your actual decision and next action',
        ):
            with self.subTest(phrase=phrase): self.assertIn(phrase, text)
        self.assertIn('Codex: setup saved; verify in a fresh Codex session.', text)
        self.assertLess(text.index('Look for `Set up:`'), text.index('ws remember'))
        self.assertLess(text.index('Manual saves work before hook approval'), text.index('ws remember'))
        self.assertIn('Until approved, the Codex startup hook does not deliver the brief.', text)

    def test_opening_and_results_position(self):
        text = (ROOT / 'README.md').read_bytes()
        opening = text.split(b'## Quick start', 1)[0]
        self.assertEqual(hashlib.sha256(opening).hexdigest(), 'dcce3cd2d3ad5032bf65e9668a4e173ceb50b2864dae660dd9f5f9a415c2e7ed')
        self.assertLessEqual(text[:text.index(b'## Results')].count(b'\n') + 1, 57)

    def test_normal_quickstart_commands_work_in_synthetic_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            isolate_home(self, tmp)
            repo = Path(tmp) / 'my orders'
            seeded_repo(repo, 'feature/refunds', {'refund.py': 'total = 0\n'})
            cli = str(ROOT / 'bin/ws')
            env = dict(os.environ, WS_OFFLINE='1', PYTHONDONTWRITEBYTECODE='1')
            blocks = re.findall(r'```bash\n(.*?)```', quick_start(), re.S)
            setup = next(b for b in blocks if 'ws start' in b)
            save = next(b for b in blocks if 'ws remember' in b)
            # Use the actual displayed commands; replace the path and the two marked examples.
            def run(block, answer=''):
                block = re.sub(r'(?m)(^|&&\s+)ws ', lambda m: m[1] + '"' + cli + '" ', block)
                result = subprocess.run(['sh', '-e', '-c', block], cwd=repo, env=env, input=answer,
                                        capture_output=True, text=True, timeout=60)
                self.assertEqual(result.returncode, 0, result.stderr)
                return result.stdout
            self.assertIn('Set up:', run(setup.replace('path/to/your/repository', '"' + str(repo) + '"'), 'y\n'))
            output = run(save.replace('<your actual decision>', 'Store refunds in cents').replace('<your actual next step>', 'Add refund test'))
            self.assertIn('feature-refunds', output)
            self.assertIn('Store refunds in cents', output)
            self.assertIn('Add refund test', output)
            self.assertIn('Add refund test', run('ws brief'))
            run('ws start --undo', 'y\n')
