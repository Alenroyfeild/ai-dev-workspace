import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ws import core


class CaptureWordsTests(unittest.TestCase):
    """BRIEF-INDEX: long memory keeps a short label, then the newest whole sentences; nothing newer is cut."""

    def test_short_text_is_unchanged(self):
        self.assertEqual(core._capture_words('Keep the router.  Next: test it.', 20), 'Keep the router. Next: test it.')

    def test_newest_whole_sentences_follow_the_label(self):
        older = ' '.join(f'Old fact {i} was recorded here.' for i in range(30))
        text = older + ' Decision: use SQLite for the cache. Next action: add the migration.'
        out = core._capture_words(text, 30)
        self.assertLessEqual(len(out.split()), 30)
        label, _, rest = out.partition(' […] ')
        self.assertEqual(label, ' '.join(text.split()[:8]))
        self.assertTrue(rest.endswith('Decision: use SQLite for the cache. Next action: add the migration.'), rest)
        for sentence in rest.split('. '):  # every kept piece after the marker is a whole sentence from the text
            self.assertIn(sentence.rstrip('.'), text)
        self.assertTrue(rest.startswith('Old fact') or rest.startswith('Decision'), rest)

    def test_one_oversized_sentence_keeps_opening_and_end(self):
        text = ' '.join(f'w{i}' for i in range(100)) + '.'
        out = core._capture_words(text, 20)
        self.assertTrue(out.startswith('w0 '), out)
        self.assertTrue(out.endswith('w99.'), out)
        self.assertIn('[…]', out)
        self.assertLessEqual(len(out.split()), 20)

    def test_tiny_limits(self):
        self.assertEqual(core._capture_words('a b c d', 0), '')
        self.assertEqual(core._capture_words('a b c d', 2), 'c d')


if __name__ == '__main__':
    unittest.main()
