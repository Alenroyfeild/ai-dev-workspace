"""Ordinary digest line counts."""
import tempfile
import unittest
from pathlib import Path
from ws import core


class DigestLineTests(unittest.TestCase):
    def test_line_counts_with_and_without_final_newline(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'fixture.log'
            for text, expected in (('', 0), ('one', 1), ('one\n', 1),
                                   ('one\ntwo', 2), ('one\ntwo\n', 2),
                                   ('one\n\n', 2), ('one\r\ntwo\r\n', 2)):
                with self.subTest(text=text):
                    path.write_bytes(text.encode())
                    self.assertEqual(core.digest_file(path)['lines'], expected)
