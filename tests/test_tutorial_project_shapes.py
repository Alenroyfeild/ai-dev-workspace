"""Tutorial guidance distinguishes the scope of project checks."""
from pathlib import Path
import unittest


class TutorialProjectShapesTests(unittest.TestCase):
    def test_projects_without_uniform_test_suites(self):
        tutorial = (Path(__file__).resolve().parents[1] / "docs" / "TUTORIAL.md").read_text(encoding="utf-8")
        session = tutorial.split("## 3. Session 1", 1)[1].split("## 4. Session 2", 1)[0]
        for guidance in (
            "Documents only, no test suite",
            "If you only checked one part, say which one",
            "skip `ws check`; review the changed text directly",
            "npm --prefix server test` verifies the server command, not the web part",
            "a JSON syntax check is not a notebook execution",
        ):
            with self.subTest(guidance=guidance):
                self.assertIn(guidance, session)


if __name__ == "__main__":
    unittest.main()
