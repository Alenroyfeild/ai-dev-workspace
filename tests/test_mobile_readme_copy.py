"""The README source stays readable on a narrow screen. Not a test of a phone browser."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

class MobileReadmeCopyTests(unittest.TestCase):
    def test_shorten_source_and_keep_comparison_in_single_column(self):
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        lines = readme.splitlines()
        self.assertEqual(lines.index('## Quick start') + 1, 17)
        self.assertLessEqual(lines.index('## Results') + 1, 57)
        comparison = readme.split('## Compared with', 1)[1].split('## Known limits', 1)[0]
        self.assertEqual(comparison.count('**ws adds:**'), 4)
        self.assertNotIn('| Alongside |', comparison)
        recipe = (ROOT / 'docs/SETUP.md').read_text(encoding='utf-8').split('## Let Claude Code set it up', 1)[1].split('## 1. Install the kit', 1)[0]
        self.assertLessEqual(max(map(len, recipe.split('```text\n',1)[1].split('```',1)[0].splitlines())), 41)
