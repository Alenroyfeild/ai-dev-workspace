import random
import re
import string
import time
import unittest

from ws import core, feedback_privacy, guards

ALNUM = string.ascii_letters + string.digits


def make(rng, n, alphabet=ALNUM):
    return ''.join(rng.choice(alphabet) for _ in range(n))


TOKENS = (lambda r: 'gh' + 'p_' + make(r, 36), lambda r: 'github' + '_pat_' + make(r, 60), lambda r: 'sk-' + 'ant-' + make(r, 40),
          lambda r: 'xo' + 'xb-' + make(r, 12, string.digits) + '-' + make(r, 16),
          lambda r: 'AK' + 'IA' + make(r, 16, string.ascii_uppercase + string.digits), lambda r: 'gl' + 'pat-' + make(r, 20),
          lambda r: 'AI' + 'za' + make(r, 35), lambda r: 'np' + 'm_' + make(r, 36), lambda r: 'py' + 'pi-AgE' + make(r, 80),
          lambda r: 'h' + 'f_' + make(r, 34, string.ascii_letters), lambda r: 's' + 'k_li' + 've_' + make(r, 24))


def value(rng, n):
    return 'Zq7' + make(rng, n - 3)


# (needs a separator before it, builder -> (text, secret)). The True ones only match after a boundary, with or without this module's change.
LABELLED = (
    (False, lambda r: ('token=', value(r, r.randint(6, 11)), '')), (False, lambda r: ('_api_key=', value(r, 20), '')),
    (False, lambda r: ('password: "', value(r, 9), '"')), (False, lambda r: ('{\\"secret\\": \\"', value(r, 10), '\\"}')),
    (False, lambda r: ('Authorization: Basic ', value(r, 24), '')), (False, lambda r: ('postgres://bob:', value(r, 14), '@db.invalid/x')),
    (False, lambda r: ('https://hooks.slack.com/services/', value(r, 30), '')), (True, lambda r: ('Bearer ', value(r, 24), '')),
    (True, lambda r: ('DB_PASSWORD=', value(r, 10), '')), (True, lambda r: ('eyJ', value(r, 20) + '.' + value(r, 20) + '.' + value(r, 20), '')),
)
ANY_SEPARATOR = ('', '', '', '_', '-', '.', ' ', '=', ':', '\n', '\\n', '"', "'", '/', '__', '_x_', '&', ', ', 'x', '9')
BOUNDARY = (' ', '\n', '"', "'", ', ', '-')
END = (' ', '\n', ', ')


def earlier_passes(text):
    """The three sequential passes redact() ran before it recorded spans: whatever they hide must stay hidden."""
    text = core.SECRET_RE.sub('[REDACTED]', core.redact_private_keys(text))
    return core.URL_CREDENTIALS_RE.sub(r'\1[REDACTED]@', core.SHORT_SECRET_RE.sub('[REDACTED]', text))


class NeverShowsASecretTests(unittest.TestCase):
    def test_random_mixtures_show_no_token_and_nothing_the_earlier_passes_hid(self):
        rng, start = random.Random(11), time.perf_counter()
        for _ in range(2500):
            text, tokens, values = '', [], []
            for _ in range(rng.randint(2, 4)):
                if rng.random() < 0.55:
                    token = rng.choice(TOKENS)(rng)
                    text += token + rng.choice(ANY_SEPARATOR)
                    tokens.append((token[-12:], token))
                else:
                    boundary, build = rng.choice(LABELLED)
                    before, secret, after = build(rng)
                    if boundary: text += rng.choice(BOUNDARY)
                    text += before + secret + after + rng.choice(END)
                    values.append(secret)
            out, earlier = core.redact(text), earlier_passes(text)
            # By design two shapes read as a longer word, and may stay when the earlier passes showed them too: an AWS ID before a
            # capital or digit (`ASIA..X`), and a letters-only Hugging Face token with more letters or digits glued on.
            tokens = [end for end, full in tokens if not (end in earlier and (
                full.startswith(('AKIA', 'ASIA')) and re.search(full + '[0-9A-Z]', text)
                or full.startswith('hf_') and re.search(full + '[A-Za-z0-9]', text)))]
            for secret in tokens + [v for v in values if v not in earlier]:
                self.assertNotIn(secret, out, repr(text))
            self.assertIsNone(core.TAILED_SECRET_RE.search(out), repr(text))
        self.assertLess(time.perf_counter() - start, 3)

    def test_short_values_and_url_passwords_after_a_token_are_hidden(self):
        rng = random.Random(5)
        secret = value(rng, 24)
        for build in TOKENS:
            for tail, shown in (('_token=', secret[:6]), ('_postgres://u:', secret[:12] + '@h'), ('postgres://u:', secret[:12] + '@h')):
                text = build(rng) + tail + shown
                with self.subTest(text):
                    self.assertNotIn(shown.split('@')[0], core.redact(text))

    def test_a_label_glued_to_a_fixed_length_or_pypi_token_keeps_its_value_hidden(self):
        rng = random.Random(6)
        secret = value(rng, 24)
        tails = ('api_key=' + secret, '_DB_PASSWORD=' + secret, '-Bearer ' + secret, 'Authorization: Basic ' + secret,
                 'https://hooks.slack.com/services/' + secret + secret[3:9], '-eyJ' + secret + '.' + secret + '.' + secret)
        for build in (TOKENS[4], TOKENS[6], TOKENS[7], TOKENS[8]):  # AWS, Google, npm, PyPI
            for tail in tails:
                text = build(rng) + tail
                with self.subTest(text):
                    self.assertNotIn(secret[:12], core.redact(text))


class NumberAfterTokenTests(unittest.TestCase):
    def test_a_number_after_a_token_still_reaches_the_issue_text_detectors(self):
        token = 'gh' + 'p_' + 'Ab1' * 12
        card, iban = '4111 1111 1111 1111', 'GB82 WEST 1234 5698 7654 32'
        for text, visible in ((token + '_' + card, '1111 1111'), (token + '-' + card.replace(' ', '.'), '1111.1111'),
                              (token + '-' + iban, '1234 5698')):
            with self.subTest(text):
                self.assertNotIn(visible, feedback_privacy.issue_text(text))

    def test_a_private_tag_after_a_token_still_hides_its_span(self):
        text = 'gh' + 'p_' + 'Ab1' * 12 + '://u:<private>pw@h hidden words</private>'
        self.assertNotIn('hidden words', core.shown(text))


class LongIdentifierTests(unittest.TestCase):
    NAMES = ('h' + 'f_AutoModelForSequenceClassificationWrapper_v2 = load()', 'gh' + 'p_' + 'abcdefghij' * 3 + '_handler_name',
             'np' + 'm_' + 'abcdefghij' * 5 + '_setting', 'h' + 'f_AutoModelForSequenceClassificationV2_wrapper',
             'def task_' + 'test_ParseHTTP2ResponseHeaders_ok():', 'def risk_' + 'test_ParseHTTP2ResponseHeaders_rejects():',
             'disk_' + 'live_ParseHTTP2ResponseHeaders_total = 1', 'def mask_' + 'test_ParseHTTP2ResponseHeaders_case():')

    def test_identifiers_are_neither_hidden_nor_denied(self):
        for text in self.NAMES:
            with self.subTest(text):
                self.assertEqual(core.redact(text), text)
                self.assertFalse(guards.looks_secret(text))


if __name__ == '__main__':
    unittest.main()
