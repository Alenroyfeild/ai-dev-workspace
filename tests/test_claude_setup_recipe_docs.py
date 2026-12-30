"""The optional Claude recipe lives in Setup, not Quick start."""
from pathlib import Path
import unittest


class ClaudeSetupRecipeDocsTests(unittest.TestCase):
    def test_readme_link_and_recipe_consent(self):
        root = Path(__file__).resolve().parents[1]
        readme = (root / "README.md").read_text(encoding="utf-8")
        setup = (root / "docs" / "SETUP.md").read_text(encoding="utf-8")
        self.assertIn("[Claude-assisted setup](docs/SETUP.md#let-claude-code-set-it-up)", readme)
        self.assertIn('id="let-claude-code-set-it-up"', readme)
        self.assertNotIn("## Let Claude Code set it up", readme)
        recipe = setup.split("## Let Claude Code set it up", 1)[1].split("## 1. Install the kit", 1)[0]
        recipe = " ".join(recipe.split())
        for text in (
            "ws start --dry-run --no-import",
            "hooks read local session transcripts",
            "Then wait for my yes.",
            "Only after that yes run",
            "After a no, change nothing.",
            "Never approve hooks or permissions for me.",
        ):
            self.assertIn(text, recipe)


if __name__ == "__main__":
    unittest.main()
