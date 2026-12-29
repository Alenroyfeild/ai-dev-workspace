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

    def digest(self, text, **options):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'fixture.log'
            path.write_bytes(text.encode())
            return core.digest_file(path, **options)

    def test_a_carriage_return_or_a_form_feed_ends_no_line(self):
        """`wc -l`, `grep -n` and `--focus` count line feeds only."""
        for text, expected in (('10%\r20%\r100%\n', 1), ('10%\r20%', 1), ('page one\n\x0cpage two\n', 2), ('a\x0bb\x1cc\x85d\u2028e\u2029f\n', 1), ('\r\n\r\n', 2)):
            with self.subTest(text=text): self.assertEqual(self.digest(text)['lines'], expected)

    def test_the_number_of_a_problem_is_that_of_its_line_in_the_file(self):
        text = '10%\r20%\r100%\n\x0cpage two\nerror: broken\n'
        self.assertEqual(self.digest(text)['problems'], ['L3 (x1): error: broken'])
        self.assertEqual(self.digest(text, focus='error')['focus_matches'], ['L3: error: broken'])

    def test_a_problem_behind_a_progress_bar_is_still_shown(self):
        bar = ''.join(f'{n}%\r' for n in range(100))  # one line of the file, longer than what is shown of a problem
        digest = self.digest(f'start\n{bar}error: disk full\rwarning: slow\n')
        self.assertEqual((digest['lines'], digest['problems']), (2, ['L2 (x1): error: disk full', 'L2 (x1): warning: slow']))
