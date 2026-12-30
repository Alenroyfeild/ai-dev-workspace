"""Quick start gives the rejected approach its own valid note."""
from pathlib import Path
import unittest


class ReadmeRejectedNoteTests(unittest.TestCase):
    def test_quick_start_saves_dead_end_in_its_own_note(self):
        readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
        quick = readme.split("## Quick start", 1)[1].split("## Everyday commands", 1)[0]
        self.assertIn('Save what did not work, and why, as a separate Do not redo note.', quick)
        self.assertIn('--note "Do not redo=<what failed, and why>"', quick)


if __name__ == "__main__":
    unittest.main()
