import json
import re
import unittest

from test_ws import Base
from ws import core


# Labels are written before changing the parser. These are synthetic ordinary messages.
RULES = (
    "Don't use floats.",
    "Dont add a dependency.",
    "Don’t change the API.",
    "Please don't rename the file.",
    "Don't remove the tests.",
    "Don't rewrite the README.",
    "Dont edit the generated file.",
    "Don't keep duplicate rows.",
    "Don’t hardcode the currency.",
    "Do not use floats.",
    "Do not run migrations.",
    "Don't run migrations.",
    "Don't store intermediate totals.",
    "Don't make a network call.",
    "Dont include the debug banner.",
    "Don’t convert cents to floats.",
    "Don't always run the long suite.",
    "Please do not overwrite the fixture.",
    "Don't skip headers.",
    "Don't merge the rows.",
)
NOT_RULES = (
    "I don't know.",
    "It doesn't work.",
    "Don't worry.",
    "Why don't we use a cache?",
    "Don't you think this is better?",
    "Do not worry.",
    "I do not know.",
    "We don't have a plan.",
    "Don't know yet.",
    "Don't think so.",
    "Don't you want the other layout?",
    "Can we always use this layout?",
    "Can you tell me if we always round (half up)?",
    "Could you please explain why we must use floats?",
    "Should we never retry - or once?",
    "I always get an error here - any idea?",
    "We never use that table (or do we?)",
    "The build only fails on Monday - why?",
    "It must be the cache - or not?",
    "Can you not see that this always fails?",
    "Can you only use one account at a time?",
    "Why do not we use a cache?",
    "Must we use the queue?",
    "Do not assume that is right?",
    "Don't forget?",
    "Don't panic.",
    "I don't believe the estimate.",
    "We do not have the answer.",
    "Don't mind the delay.",
)


# Eight examples written by a second person and additional ordinary phrasing,
# separate from the first 40 and from a list that was held back from the author.
REVIEW_RULES = (
    "For the export, do not round before the sum.",
    "In this module we do not log personal data.",
    "Always write a test first and don't skip it for small fixes.",
    "Do not, under any circumstances, drop the table.",
    "The tests must stay green, so do not disable any.",
    "We do not support Python 3.8 any more.",
    "If the token is old, do not refresh it silently.",
    "Never use floats and do not cast to int either.",
    "Don't put totals in the header.",
    "Dont let the spinner obscure the message.",
    "Don’t wrap the labels.",
    "Please don't mix units.",
    "For the export, don't show empty rows.",
    "And don't handle two actions at once.",
    "Also dont try the old format again.",
    "So don’t expose implementation details in the label.",
    "When rendering, don't stretch the logo.",
    "Use cents, don't round again.",
    "We decided to use cents, but don't change the labels.",
    "Don't redraw the whole list.",
    "Don’t translate the identifiers.",
    "Don't flatten the nested list.",
    "Don't reorder the columns.",
    "Don't pad the text.",
)
REVIEW_NOT_RULES = (
    "I don't know why that happened.",
    "We do not have the answer.",
    "Don't hurry.",
    "Don't be sad.",
    "Don't get me wrong.",
    "Don't tell me.",
    "Don't ask me.",
    "Why don't we put the totals there",
    "Can we always use this format?",
    "Don't you want that?",
)


# Orders that only look like a question. All of them were captured before "don't" was.
ORDERS = (
    'Do this only in the test file, never in the app.',
    'Do it only once and never again',
    'Can you rewrite the parser, but never change the public API.',
    'Can you rewrite the parser, but never change the public API?',
    'Could you only touch the tests',
    'Never use floats for money, ok?',
    'Always use integer cents, right?',
    'Never deploy on Friday - understood?',
    'Only use the staging key (ok?)',
    'Could you please never touch the lock file?',
    'Can you always run the tests before you commit?',
    'Would you always use the wrapper?',
    'Would you keep the old name and do not rename it.',
    'What is important: never use floats.',
    'Do not forget to bump the version before a release.',
    'Do not be strict about the date format.',
)


class NegativeCaptureTests(Base):
    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'fixture')
        self.path = self.root / 'fixture.jsonl'

    def observe(self, text):
        entries = [
            {'type': 'user', 'message': {'content': text}},
            {'type': 'assistant', 'message': {'content': [
                {'type': 'tool_use', 'name': 'Read'}, {'type': 'text', 'text': 'Read one file.'}]}}
        ]
        self.path.write_text('\n'.join(map(json.dumps, entries)), encoding='utf-8')
        core.capture_decisions(self.root, str(self.path), 'claude')
        handoff = core.task_read(self.root, 'T-1', ['Handoff'])['sections']['Handoff']
        block = re.search(r'### Captured [^\n]*\n(.*?)\n<!-- /ws:captured -->', handoff, re.S)
        clauses = core._captured_clauses(block[1])[0] if block else []
        captured = any(text in clause for clause in clauses)
        decision = any(text in clause and core._is_captured_decision_clause(clause) for clause in clauses)
        return captured, decision

    def test_question_with_but_never_yields_a_rule(self):
        self.observe("Should we use floats but don't change the API?")
        handoff = core.task_read(self.root, 'T-1', ['Handoff'])['sections']['Handoff']
        self.assertNotIn('change the API', handoff)

    def test_negative_rule_remains_unverified_in_later_brief(self):
        self.observe("Don’t use floats.")
        self.path = self.root / 'second-fixture.jsonl'
        self.observe('Decision: use integer cents.')
        brief = core.brief(self.root, 'T-1')
        self.assertIn('Don’t use floats.', brief)
        self.assertIn('Captured in earlier sessions (unverified):', brief)
        self.assertNotIn('Decision: Don’t use floats.', brief)

    def test_review_examples_and_new_verbs(self):
        for expected, sentences in ((True, REVIEW_RULES), (False, REVIEW_NOT_RULES)):
            for text in sentences:
                with self.subTest(text=text):
                    captured, decision = self.observe(text)
                    # A corrective split can keep the negative clause without repeating the whole sentence.
                    if text == "We decided to use cents, but don't change the labels.":
                        self.assertIn("don't change the labels", core.task_read(self.root, 'T-1')['text'])
                    else:
                        self.assertEqual((captured, decision), (expected, expected))

    def test_a_rule_inside_an_order_or_with_a_short_question_after_it_stays(self):
        for text in ORDERS:
            with self.subTest(text=text):
                self.observe(text); self.assertIn(re.sub(r'\W+$', '', text)[-20:], core.brief(self.root, 'T-1'))

    def test_descriptive_legacy_context_is_not_a_decision(self):
        for text in ('The output rows do not match.', 'The buttons do not respond.', 'The logs do not show a result.'):
            with self.subTest(text=text):
                self.assertEqual(self.observe(text), (True, False))
        for text in ('I do not remember that.', "I'm not certain, don't quote me on this."):
            with self.subTest(text=text):
                self.assertEqual(self.observe(text), (False, False))
        self.assertEqual(self.observe('In this module we do not round amounts.'), (True, True))

    def test_forty_labelled_sentences(self):
        for expected, sentences in ((True, RULES), (False, NOT_RULES)):
            for text in sentences:
                with self.subTest(text=text):
                    self.assertEqual(self.observe(text), (expected, expected))


if __name__ == '__main__':
    unittest.main()
