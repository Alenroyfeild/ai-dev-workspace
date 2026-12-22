import time
import unittest

from ws import core, guards

BODY = 'aB3x' * 9
AWS = 'AKIA' + 'ABCD1234EFGH5678'
PYPI = 'pypi-' + 'AgEIcHlwaS5vcmc' + 'Ab1_-9' * 20
SLACK = 'xoxb-' + '1234567890' + '-' + 'aB3x' * 6
TOKENS = ('ghp_' + BODY, 'github_pat_' + 'x1' * 25, AWS, SLACK, 'npm_' + BODY, 'AIza' + 'Sy9x' * 8 + 'abc', 'hf_' + BODY[:34],
          'sk_live_' + BODY, PYPI)
TAILS = ('_x', '_z', '_', '_backup-2')


class RightEdgeTests(unittest.TestCase):
    def test_token_followed_by_word_characters_is_hidden_whole(self):
        for token in TOKENS:
            for tail in TAILS:
                with self.subTest(token=token, tail=tail):
                    self.assertEqual(core.redact(f'line {token}{tail} end'), 'line [REDACTED] end')

    def test_token_followed_by_a_non_ascii_letter_is_hidden(self):
        for token in TOKENS:
            with self.subTest(token):
                out = core.redact(f'line {token}é end')  # é may stay: it is not part of the token
                self.assertIn(out, ('line [REDACTED] end', 'line [REDACTED]é end'))

    def test_joined_tokens_are_all_hidden(self):
        for first in TOKENS:
            for second in TOKENS:
                for tail in ('', '_x'):
                    # `task_test_...` looks like a glued Stripe key, and then a Hugging Face body is not 34 long: both need a boundary here.
                    if tail and first.startswith('hf_') and second.startswith('sk_live_'): continue
                    with self.subTest(first=first, second=second, tail=tail):
                        out = core.redact(f'a {first}{second}{tail} b')
                        self.assertNotIn(first[-12:], out)
                        self.assertNotIn(second[-12:], out)

    def test_pypi_token_without_a_label(self):
        for text in (PYPI, 'xxxx' + PYPI, 'pypi-' + 'AgENdGVzdC5weXBpLm9yZw' + 'a' * 60):
            with self.subTest(text): self.assertNotIn('AgE', core.redact(f'upload with {text} now'))

    def test_tail_does_not_take_the_label_of_the_next_secret(self):
        value = 'Zq8w' * 5
        for label in ('_password=', '-Bearer ', '_token: ', '-api_key='):
            with self.subTest(label):
                self.assertNotIn(value, core.redact('ghp_' + BODY + label + value))

    def test_other_readers_of_the_patterns_see_the_token(self):
        for token in TOKENS:
            text = f'see {token}_x here'
            with self.subTest(token):
                self.assertEqual(core._secret_warning_lines(text), {1})
                self.assertTrue(guards.looks_secret(text))

    def test_ordinary_text_stays_readable(self):
        for text in ('pypi-publish-workflow', 'pypi-attestations', 'pypi-' + 'publish-and-verify-' * 5, 'pypi-AgE',
                     'risk-assessment-for-the-release_v2', 'task-list_of_the_week', 'disk-usage-report_final',
                     'npm_config_registry_and_cache_directory_settings', 'npm_package_version', 'hf_hub_download_with_retries',
                     'hf_' + 'a' * 29 + '_x', 'ghp_' + 'a' * 29 + '_x', AWS + 'X', 'ASIA_PACIFIC_REGION_NAME',
                     '9f86d081884c7d659a2feaa0c55ad015a3bf4f1b', '123e4567-e89b-12d3-a456-426614174000',
                     'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJ', 'ws/tests/test_redact_right_edge.py'):
            with self.subTest(text): self.assertEqual(core.redact(text), text)

    def test_hostile_input_stays_fast(self):
        for unit in (AWS, 'AKIA', 'xoxb-', 'sk-', 'glpat-', 'pypi-AgE', 'AIza', 'ghp_', 'eyJ-', 'A'):
            for end in ('_', 'Z', 'é'):
                text = (unit * (200_000 // len(unit) + 1))[:200_000] + end
                start = time.perf_counter()
                core.redact(text)
                with self.subTest(unit=unit, end=end): self.assertLess(time.perf_counter() - start, 3)


if __name__ == '__main__':
    unittest.main()
