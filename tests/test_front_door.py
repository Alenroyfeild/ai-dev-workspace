"""The front door is one short walkthrough with advanced material elsewhere."""
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class FrontDoorTests(unittest.TestCase):
    def test_walkthrough_precedes_the_next_pages_within_80_lines(self):
        lines = (ROOT / 'README.md').read_text(encoding='utf-8').splitlines()
        more = next((i for i, line in enumerate(lines) if line.startswith('**Three starting points:**')), None)
        self.assertIsNotNone(more, 'add the links to the next pages after the walkthrough')
        self.assertLessEqual(more + 1, 80)
        first = '\n'.join(lines[:more])
        for command in ('uvx --from ai-dev-workspace ws demo', 'pipx run --spec ai-dev-workspace ws demo',
                        'pipx install ai-dev-workspace', 'pipx ensurepath', 'ws start --dry-run', 'ws start',
                        'ws remember', 'ws checkpoint', 'ws brief'):
            self.assertIn(command, first)
        self.assertIn('docs/TUTORIAL.md#1-install-and-make-a-demo-repo', first)
        tutorial = (ROOT / 'docs/TUTORIAL.md').read_text(encoding='utf-8')
        self.assertIn('python3 -m venv', tutorial)
        self.assertIn('pip install ai-dev-workspace', tutorial)

    def test_client_guide_starts_with_copyable_offline_demo(self):
        guide = (ROOT / 'docs/INSTALL-BY-CLIENT.md').read_text(encoding='utf-8')
        start = guide.split('| Client |', 1)[0]
        self.assertIn('```bash\nuvx --from ai-dev-workspace ws demo\n```', start)
        self.assertIn('`pipx run --spec ai-dev-workspace ws demo`', start)
        self.assertIn('TUTORIAL.md#1-install-and-make-a-demo-repo', start)
        self.assertIn('review the setup preview', start)

    def test_preview_and_experimental_table_rows_move_to_advanced(self):
        text = (ROOT / 'README.md').read_text(encoding='utf-8')
        advanced = (ROOT / 'docs/ADVANCED.md').read_text(encoding='utf-8')
        features = text.split('## Features', 1)[1].split('\n## ', 1)[0]
        experimental = text.split('## Experimental', 1)[1].split('\n## ', 1)[0]
        self.assertNotIn('| Claude Code plugin | Preview |', features)
        self.assertNotIn('| `ws task next` | Experimental |', experimental)
        self.assertIn('| Claude Code plugin | Preview |', advanced)
        self.assertIn('| `ws task next` | Experimental |', advanced)
        self.assertIn('[Team use](TEAM.md)', advanced)
        self.assertIn('[Team workspace setup](TEAM-WORKSPACE.md)', advanced)

    def test_results_claims_are_backed_by_measurements(self):
        # Every number in README Results must appear in docs/MEASUREMENTS.md, with limits stated.
        text = (ROOT / 'README.md').read_text(encoding='utf-8')
        results = text.split('## Results', 1)[1].split('\n## ', 1)[0]
        measurements = (ROOT / 'docs/MEASUREMENTS.md').read_text(encoding='utf-8')
        self.assertLessEqual(len(results.strip().splitlines()), 2)
        self.assertIn('bench/README.md', results)
        self.assertIn('docs/MEASUREMENTS.md#', results)
        self.assertIn('one synthetic task', results)
        self.assertNotIn('|', results)
        self.assertIsNone(re.search(r'\d,\d{3}', results))
        self.assertIsNone(re.search(r'\d+/\d+', text))
        for number in re.findall(r'\d{4}-\d{2}-\d{2}|\d+(?:\.\d+)?x?', results):
            with self.subTest(number=number):
                self.assertIn(number, measurements)
