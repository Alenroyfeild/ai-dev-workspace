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
            'No permanent install or assistant; it saves and removes an example, not your tests.',
            'In Claude Code, trust the project when it asks.',
            'In Codex, trust the folder, type `/hooks`',
            'With uv, run `uv tool install ai-dev-workspace`',
            'without uv and pipx, use [Python alone]',
            'Replace the path.',
            'Open a fresh session on the same branch',
            'type `y` and Enter to accept; Enter alone declines.',
            '`Set up:`, `Refreshed setup:` or `Already set up:` means setup succeeded',
            'Only after setup confirms the intended repository',
            'Or type it yourself:',
            'ws remember "<your actual decision>"',
            'ws checkpoint --status in_progress --next "<your actual next step>"',
        ):
            with self.subTest(phrase=phrase): self.assertIn(phrase, text)
        self.assertLess(text.index('`Set up:`, `Refreshed setup:` or'), text.index('ws remember'))
        self.assertLess(text.index('type `y` and Enter to accept'), text.index('ws remember'))
        self.assertLess(text.index('Or type it yourself:'), text.index('ws remember'))
        self.assertIn('until then, Codex gets neither your notes nor the instruction to save.', text)
        setup = (ROOT / 'docs/SETUP.md').read_text(encoding='utf-8')
        self.assertIn('without either tool, use [Python alone]', setup)
        self.assertIn('Use your repo path; generated files stay out of commits.', setup)
        self.assertIn('`Set up:`, `Refreshed setup:` or `Already set up:` means that it worked', setup)
        self.assertIn('manual step pending', text)
        self.assertIn('they read local transcripts even with `--no-import`', text.lower())

    def test_quick_start_word_budget_keeps_tutorial_and_setup_details(self):
        text = quick_start()
        self.assertLessEqual(len(text.split()), 490)  # with the game; it was 662
        self.assertIn('docs/TUTORIAL.md#1-install-and-make-a-demo-repo', text)
        self.assertIn('docs/SETUP.md', text)
        tutorial = (ROOT / 'docs/TUTORIAL.md').read_text(encoding='utf-8')
        self.assertIn('play-you-are-the-ai.png', text)
        for phrase in ('docs/demo.gif', 'Rerun after dependency, interpreter or ignored-file changes too.', 'Before switching sessions, save the latest next step.', 'public form; no private names or session text'):
            self.assertIn(phrase, tutorial)

    def test_opening_and_results_position(self):
        text = (ROOT / 'README.md').read_bytes().replace(b'\r\n', b'\n')  # Git on Windows checks it out with CRLF
        opening = re.sub(rb'pypi-v[0-9.]+-blue', b'pypi-v0.5.0-blue', text.split(b'## Quick start', 1)[0])  # the words, not the number on the badge
        self.assertEqual(hashlib.sha256(opening).hexdigest(), '4750d229a88b647aa7610c4fddfb463ef8b5c7b904f972d01c6d7dbc3898c3b5')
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
