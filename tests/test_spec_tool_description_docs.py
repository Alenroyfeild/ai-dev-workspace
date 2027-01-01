from pathlib import Path
import unittest

class SpecToolDescriptionDocsTests(unittest.TestCase):
    def test_external_tool_names_are_not_assumed_equal(self):
        text = (Path(__file__).resolve().parents[1] / "docs/guides/use-spec-tool-ids.md").read_text(encoding="utf-8")
        self.assertIn("the names need not match", text)
        self.assertIn("the following example assumes they match", text)
        self.assertIn("github/spec-kit/blob/main/templates/commands/specify.md", text)
        self.assertIn("Fission-AI/OpenSpec/blob/main/docs/concepts.md", text)
