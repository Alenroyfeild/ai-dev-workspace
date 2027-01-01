"""The manual handoff template stays short and preserves six facts."""
from pathlib import Path
import re
import unittest


class HandoffTemplateDocsTests(unittest.TestCase):
    def test_six_short_fields_without_installation(self):
        root = Path(__file__).resolve().parents[1]
        guide = (root / "docs/guides/keep-the-next-step-through-compaction.md").read_text(encoding="utf-8")
        block = guide.split("```markdown\n", 1)[1].split("```", 1)[0]
        self.assertEqual(re.findall(r"^## (.+)$", block, re.M),
                         ["Current task", "Decisions", "Do not retry", "Last check", "Still unverified", "Next action"])
        self.assertLessEqual(len(block.split()), 90)
        self.assertIn("You do not need to install anything", guide)
        self.assertIn("not verified now", guide)


if __name__ == "__main__":
    unittest.main()
