"""`ws search` finds words that are written with vowel signs, and two-sign words in Chinese, Japanese and Korean."""
import contextlib
import io
import json
from test_ws import Base
from ws import cli, core, recall

SAVED = {'తెలుగులో': 'బటన్ పేరు తెలుగులో ఉంచాలి', 'कीमत': 'कीमत पैसे में रखें', 'விலை': 'விலை பைசாவில் சேமிக்கவும்', 'สตางค์': 'ราคาเก็บเป็นสตางค์',
         '蓝色': '按钮用蓝色', '整数': '価格は整数で保存する', '가격': '가격은 정수로 저장한다'}


class SearchOtherScripts(Base):
    def run_ws(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out): code = cli.main(['--workspace-root', str(self.root), *args])
        return code, out.getvalue()

    def test_a_saved_word_is_found_in_its_own_script(self):
        core.task_new(self.root, 'labels', 'Labels')
        for text in SAVED.values(): core.remember(self.root, text, 'labels')
        for word, text in SAVED.items():
            with self.subTest(word=word):
                code, said = self.run_ws('search', word)
                self.assertEqual(code, 0, said)
                self.assertEqual([hit['path'] for hit in json.loads(said)], ['vault/Tasks/labels.md'])
                self.assertIn(text, said)
                self.assertTrue(recall.search(self.root, word), 'the assistant tool finds it too')

    def test_lessons_are_found_too(self):
        core.lesson_add(self.root, 'తెలుగు పదం -> 12 అక్షరాలు')
        core.lesson_add(self.root, 'dates -> UTC only')
        code, said = self.run_ws('lesson', 'search', 'తెలుగు')
        self.assertEqual(code, 0, said); self.assertIn('అక్షరాలు', said); self.assertNotIn('UTC', said)

    def test_words_of_a_query(self):
        for query, words in {'Buy the TEA at 10:30 in one_two': ['buy', 'the', 'tea', 'one_two'], 'ab cd': [], 'తె': [], 'a蓝 色': [], '蓝色 api API': ['蓝色', 'api'],
                             'క్\u200cష ధర': ['క్\u200cష'], 'naïve cafe\u0301': ['naïve', 'cafe\u0301']}.items():
            with self.subTest(query=query): self.assertEqual(core.search_words(query), words)
        self.assertEqual(len(core.search_words(' '.join(f'word{n}' for n in range(50)))), core.MAX_QUERY_WORDS)

    def test_a_query_that_is_too_short_still_says_so(self):
        code, said = self.run_ws('search', 'ab')
        self.assertEqual(code, 2); self.assertIn('3+ letters', said)
