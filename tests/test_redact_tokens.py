import unittest

from ws import core


class RedactTokenTests(unittest.TestCase):
    def test_bare_prefixed_tokens_are_redacted(self):
        for token in ('ghp_' + 'A1b2' * 9, 'github_pat_' + 'x1' * 25, 'sk-' + 'Z9y8' * 6, 'xoxb-1234567890-abcdef', 'AKIA' + 'ABCD1234EFGH5678'):
            with self.subTest(token):
                text = core.redact(f'use {token} for the deploy')
                self.assertNotIn(token, text)
                self.assertIn('[REDACTED]', text)

    def test_every_slack_token_prefix_is_redacted(self):
        for prefix in 'xoxa xoxb xoxc xoxd xoxe xoxp xoxr xoxs'.split():
            with self.subTest(prefix):
                token = prefix + '-' + 'A' * 30
                self.assertNotIn(token, core.redact(f'use {token} now'))

    def test_more_provider_token_families_are_redacted(self):
        tokens = ('glpat-' + 'aB3_' * 6, 'AIza' + 'Sy9-' * 8 + 'abc', 'AIza' + 'x' * 34 + '-', 'npm_' + 'aB3x' * 9,
                  'hf_' + 'aB3x' * 8, 'sk_live_' + 'aB3x' * 6, 'sk_test_' + 'aB3x' * 6, 'rk_live_' + 'aB3x' * 6,
                  'rk_test_' + 'aB3x' * 6, 'sk-ant-api03-' + 'aB3x' * 6)
        for token in tokens:
            with self.subTest(token):
                text = core.redact(f'use {token} for the deploy')
                self.assertNotIn(token[:-1], text)
                self.assertEqual(text, 'use [REDACTED] for the deploy')

    def test_ordinary_words_are_left_alone(self):
        for text in ('ask-the-team before deploying', 'the sk- prefix is documented', 'AKIA is an AWS key prefix',
                     'hf_config and npm_install are names', 'AIzaYZ is too short', 'sk_live_short and glpat-short',
                     'The quick brown fox jumps over the lazy dog.'):
            with self.subTest(text): self.assertEqual(core.redact(text), text)


class GluedTokenTests(unittest.TestCase):
    TOKENS = ('ghp_' + 'A1b2' * 9, 'gho_' + 'a' * 36, 'ghs_' + 'b' * 36, 'github_pat_' + 'x1' * 25, 'sk-ant-api03-' + 'aB3x' * 6, 'sk-proj-' + 'aB3x' * 6, 'sk-svcacct-' + 'aB3x' * 6,
              'xoxb-' + 'A' * 30, 'xoxp-1234567890-abcdef', 'AKIA' + 'ABCD1234EFGH5678',
              'glpat-' + 'aB3_' * 6, 'AIza' + 'Sy9-' * 8 + 'abc', 'npm_' + 'aB3x' * 9, 'hf_' + 'aB3x' * 8,
              'sk_live_' + 'aB3x' * 6, 'rk_test_' + 'aB3x' * 6)

    def test_token_glued_after_letters_digits_or_underscore_is_redacted(self):
        for token in self.TOKENS:
            for glue in ('xxxx', 'filler', '12345', 'a1_', '_', 'mask_'):
                with self.subTest(token=token, glue=glue):
                    text = core.redact(f'line {glue}{token} end')
                    self.assertEqual(text, f'line {glue}[REDACTED] end')

    def test_token_at_line_start_or_after_punctuation_is_still_redacted(self):
        for token in self.TOKENS:
            for before in ('', 'token=', 'x: ', 'path/', '"', '(', '-'):
                with self.subTest(token=token, before=before):
                    self.assertNotIn(token[:-1], core.redact(f'{before}{token}\nnext'))

    def test_look_alikes_are_left_alone(self):
        for text in ('task-', 'risk-', 'the task-list and risk- notes', 'mask_ghp_' + 'a' * 5, 'mask_ghp_short',
                     'sk-short', 'task-short', 'risk-assessment-for-the-release', 'disk-usage-report-for-the-cluster-nodes',
                     'ghp_' + 'a' * 29, 'glued_ghp_' + 'a' * 29, 'xxAKIA' + 'A' * 15, 'xhf_' + 'a' * 29, 'sk-ant-short'):
            with self.subTest(text): self.assertEqual(core.redact(text), text)

    def test_plain_sk_keeps_its_word_boundary(self):
        for text in ('risk-assessment-for-the-release-2', 'disk-usage-report-2026-12-15-final', 'fillersk-' + 'a1' * 20):
            with self.subTest(text): self.assertEqual(core.redact(text), text)
        self.assertEqual(core.redact('task-sk-0123456789abcdefghij'), 'task-[REDACTED]')
        self.assertEqual(core.redact('xxsk-ant-api03-' + 'aB3x' * 6), 'xx[REDACTED]')
        self.assertEqual(core.redact('xxsk-proj-' + 'aB3x' * 6), 'xx[REDACTED]')

    def test_ten_megabytes_stay_fast(self):
        import time
        text = ('sk-' * 3_400_000)[:10_000_000]
        start = time.perf_counter()
        core.redact(text)
        self.assertLess(time.perf_counter() - start, 10)
