"""The front door is one short walkthrough with advanced material elsewhere."""
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class FrontDoorTests(unittest.TestCase):
    def test_walkthrough_precedes_more_link_within_80_lines(self):
        lines = (ROOT / 'README.md').read_text(encoding='utf-8').splitlines()
        more = next((i for i, line in enumerate(lines) if line.startswith('More:')), None)
        self.assertIsNotNone(more, 'add the More: link after the walkthrough')
        self.assertLessEqual(more + 1, 80)
        first = '\n'.join(lines[:more])
        for command in ('pip install ai-dev-workspace', 'ws start --dry-run', 'ws start',
                        'ws remember', 'ws checkpoint', 'ws brief'):
            self.assertIn(command, first)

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

    def test_results_stay_within_eight_lines_and_link_to_benchmark(self):
        text = (ROOT / 'README.md').read_text(encoding='utf-8')
        results = text.split('## Results', 1)[1].split('\n## ', 1)[0]
        self.assertLessEqual(len(results.strip().splitlines()), 8)
        self.assertIn('bench/README.md', results)
        if 'DEV11' in text:
            for phrase in ('7/10', '10/10', '1.41', '1.48', 'input', 'output', 'ae71eae'):
                self.assertIn(phrase, results)
