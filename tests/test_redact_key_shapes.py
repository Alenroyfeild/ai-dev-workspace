import random
import re
import time
import unittest

from ws import core

BODY = 'aB3x' * 8
DOTTED = 'sk.ant.api03.' + BODY
SHAPES = (DOTTED, 'pk_live_' + BODY, 'pk_test_' + BODY, 'ASIA' + 'ABCD1234EFGH5678')
# Old (pre-change) wording of the three families, to prove the new SECRET_RE never hides less.
OLD_FAMILIES = re.compile(
    r'(?:sk-(?:ant|proj|svcacct)-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|[rs]k_(?:live|test)_[A-Za-z0-9]{20,})(?:\b|(?<=-))')


def hidden(regex, text):
    mask = [False] * len(text)
    for m in regex.finditer(text):
        for i in range(m.start(), m.end()): mask[i] = True
    return mask


class KeyShapeRedactedTests(unittest.TestCase):
    def test_shapes_in_plain_text_json_assignment_and_line_end(self):
        for token in SHAPES:
            with self.subTest(token):
                self.assertEqual(core.redact(f'use {token} for the deploy'), 'use [REDACTED] for the deploy')
                self.assertEqual(core.redact(f'{{"id": "{token}"}}'), '{"id": "[REDACTED]"}')
                self.assertEqual(core.redact(f'id={token}'), 'id=[REDACTED]')
                self.assertEqual(core.redact(f'where: {token}\nnext line'), 'where: [REDACTED]\nnext line')
                self.assertEqual(core.redact(f'ends with {token}'), 'ends with [REDACTED]')
                self.assertEqual(core.redact(token), '[REDACTED]')

    def test_aws_temporary_id_is_hidden_like_akia(self):
        for prefix in ('AKIA', 'ASIA'):
            self.assertEqual(core.redact(f'id {prefix}ABCD1234EFGH5678.'), 'id [REDACTED].')


class KeyShapeKeptTests(unittest.TestCase):
    def test_look_alikes_are_left_alone(self):
        for text in ('sk.ant', 'sk.ant and more', 'ask.antenna', 'ask.antenna.' + BODY, 'task.ant.' + BODY, 'sk.ant.short',
                     'ASIA' + 'ABCD1234EFGH567', 'ASIAN', 'ASIA is a region', 'pk_live_', 'pk_test_', 'pk_live_short',
                     'ASIA' + 'ABCD1234EFGH5678X', 'version 1.2.3', 'v2026.12.18-rc1', 'tests/test_redact_key_shapes.py',
                     'pk_config.py', 'sk.ant.py'):
            with self.subTest(text): self.assertEqual(core.redact(text), text)


class NeverHidesLessTests(unittest.TestCase):
    def test_old_full_redactions_stay_fully_redacted(self):
        for old in ('sk-ant-api03-' + BODY, 'sk-proj-' + BODY, 'sk-svcacct-' + BODY, 'AKIA' + 'ABCD1234EFGH5678',
                    'sk_live_' + BODY, 'rk_test_' + BODY, 'sk-ant-api03-' + BODY + '-'):
            for text in (old, f'x {old} y', f'glue{old}', f'a={old}.', f'{old}.tail'):
                with self.subTest(text):
                    self.assertTrue(OLD_FAMILIES.search(text))
                    new, before = hidden(core.SECRET_RE, text), hidden(OLD_FAMILIES, text)
                    self.assertTrue(all(n or not o for n, o in zip(new, before)))
                    self.assertNotIn(old.rstrip('-')[-12:], core.redact(text))

    def test_random_text_never_hides_less_than_old_families(self):
        rng, parts = random.Random(7), ['sk', 'sk-', 'ant', 'ant-', '-', '.', '_', 'AKIA', 'ASIA', 'pk_', 'sk_', 'rk_', 'live_', 'test_',
                                        'proj-', 'a1B2c3D4e5F6g7H8i9J0', 'ABCD1234EFGH5678', 'xyz', ' ', '\n', '"', '=']
        for _ in range(4000):
            text = ''.join(rng.choice(parts) for _ in range(rng.randint(2, 14)))
            new, before = hidden(core.SECRET_RE, text), hidden(OLD_FAMILIES, text)
            self.assertTrue(all(n or not o for n, o in zip(new, before)), repr(text))


class KeyShapeSpeedTests(unittest.TestCase):
    def test_adversarial_input_stays_fast(self):
        for unit in ('sk.ant.', 'sk.ant.api03.', 'ASIA', 'ASIAA', 'pk_live_', 'pk_', 'pk_live_' + 'a' * 19 + ' ', 'sk.ant.' + 'a' * 19 + ' '):
            text = (unit * (200_000 // len(unit) + 1))[:200_000]
            start = time.perf_counter()
            core.redact(text)
            with self.subTest(unit): self.assertLess(time.perf_counter() - start, 3)


if __name__ == '__main__':
    unittest.main()
