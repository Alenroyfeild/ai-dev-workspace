from pathlib import Path
import unittest

class ModelSizeDocsTests(unittest.TestCase):
    def test_download_and_runtime_are_distinguished(self):
        text = (Path(__file__).resolve().parents[1] / "docs/SETUP.md").read_text(encoding="utf-8")
        self.assertIn("download of several GB", text)
        self.assertIn("Runtime RAM depends on the model and context", text)
        self.assertNotIn("any small instruct model works", text)
