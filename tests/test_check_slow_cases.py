import contextlib
import io
import sys
import time
import unittest
from unittest import mock

from test_ws import Base
from ws import check


def seconds(first, line, size):
    """Best of three runs of the redactor over `first` and then `size` characters of `line`."""
    best = None
    for _ in range(3):
        redactor, count = check._Redactor(), size // len(line)
        start = time.perf_counter()
        redactor.feed(first)
        for _ in range(count): redactor.feed(line)
        redactor.feed('</private>\n')  # hides what waited: only the waiting is measured here
        redactor.finish()
        took = time.perf_counter() - start
        best = took if best is None else min(best, took)
    return best


class OpenBlockTests(unittest.TestCase):
    def test_time_grows_with_size_while_a_block_is_open(self):
        for first, line in (('<private>\n', 'a->b -----\n'), ('<private>\r', 'a->b -----\r'),
                            ('-----BEGIN PRIVATE KEY-----\n', 'a->b -----\n')):
            with self.subTest(first=first):
                small, large = seconds(first, line, 1 << 15), seconds(first, line, 1 << 18)
                self.assertLess(large, 20 * small + 0.02)  # eight times the text: about 8 when linear, 64 when squared

    def test_the_line_that_closes_a_block_releases_it(self):
        for lines in (['<private>\n', 'hidden\n', '< /\n', 'private x\n', '> shown\n'],
                      ['<private>\n', 'hidden\n', '</private> shown\n'],
                      ['<private>\n', '<private>\n', '</private>\n', 'hidden\n', '</private> shown\n'],
                      ['<private>\n', 'hidden\n', '</private-ip>\n', 'hidden\n', '</private> shown\n'],  # the end of another name
                      ['<private\n', 'why="x">hidden\n', '</private> shown\n'],
                      ['-----BEGIN PRIVATE KEY-----\n', 'hidden\n', '-----END PRIVATE KEY-----\n'],
                      ['-----BEGIN PGP PRIVATE KEY BLOCK-----\n', 'hidden\n', '-----END PGP PRIVATE KEY BLOCK-----\n'],
                      ['-----BEGIN PRIVATE KEY-----\n', '<private>\n', '</private>\n', '-----END PRIVATE KEY-----\n'],
                      ['<private>\n', '-----BEGIN PRIVATE KEY-----\n', '</private>\n', '-----END PRIVATE KEY-----\n']):
            with self.subTest(lines=lines):
                redactor = check._Redactor()
                released = [redactor.feed(line) for line in lines]
                self.assertEqual(released[:-1], [''] * (len(lines) - 1))
                self.assertNotEqual(released[-1], '')
                self.assertNotIn('hidden', released[-1])


class LongOutputTests(Base):
    def test_long_output_is_redacted_once(self):
        fed, feed = [], check._Redactor.feed

        def counting(redactor, line):
            fed.append(len(line))
            return feed(redactor, line)

        out = io.TextIOWrapper(io.BytesIO(), encoding='utf-8')
        with mock.patch.object(check._Redactor, 'feed', counting), contextlib.redirect_stdout(out):
            code, log = check._stream(self.root, 'T-1', [sys.executable, '-c', 'import sys; sys.stdout.write(("x" * 99 + "\\n") * 5000); sys.exit(3)'], check.SHOWN)
        out.flush()
        self.assertEqual(code, 3)
        self.assertIn(b'long output', out.buffer.getvalue())
        self.assertIn(sum(fed), (500000, 505000))  # Windows adds a carriage return to each line
        self.assertEqual((self.root / log).stat().st_size, 500000)


if __name__ == '__main__': unittest.main()
