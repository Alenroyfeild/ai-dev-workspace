from pathlib import Path
import unittest

class PromptGuidanceDocsTests(unittest.TestCase):
    def test_recommendation_not_requirement(self):
        text = (Path(__file__).resolve().parents[1] / "docs/guides/get-better-results-with-fewer-tokens.md").read_text(encoding="utf-8")
        self.assertIn("suggests these four as a useful default", text)
        self.assertNotIn("asks for these four in each prompt", text)

    def test_subagent_usage_and_check_scope(self):
        text = (Path(__file__).resolve().parents[1] / "docs/guides/get-better-results-with-fewer-tokens.md").read_text(encoding="utf-8")
        self.assertIn("subagent’s own requests still count toward your usage", text)
        self.assertIn("does not by itself mean the task is finished", text)
        self.assertNotIn("A passing test is the best done-when", text)
