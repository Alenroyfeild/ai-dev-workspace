from pathlib import Path
import unittest

class MemoryComparisonCopyTests(unittest.TestCase):
    def test_license_and_capture_limits(self):
        text = (Path(__file__).resolve().parents[1] / "docs/guides/keep-decisions-without-background-ai.md").read_text(encoding="utf-8")
        self.assertIn("Apache-2.0 open-source core", text)
        self.assertIn("focuses on explicitly saved decisions", text)
        self.assertNotIn("keeps only what is written explicitly", text)
        self.assertIn("unverified and best-effort", text)
        self.assertIn("did not compare against claude-mem", text)
