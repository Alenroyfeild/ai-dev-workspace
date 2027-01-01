"""Keep the upgrade guide's three user-facing clarifications."""
from pathlib import Path
import unittest


class UpgradeGuideClarityTests(unittest.TestCase):
    def test_shared_folder_approval_and_matching_rollback(self):
        text = (Path(__file__).resolve().parents[1] / "docs/UPGRADE-CHECK.md").read_text(encoding="utf-8")
        self.assertIn("upgrade that folder once, then review and refresh each connected repo separately", text)
        self.assertIn("**If Codex asks again:**", text)
        self.assertIn("approve only the intended changes", text)
