import random
import unittest
from unittest import mock

from ws import check, core

TOKEN = 'gh' + 'p_' + 'Ab1' * 12
AWS = 'AK' + 'IA' + 'ABCDEFGH12345678'


def stream(chunks):
    redactor = check._Redactor()
    return ''.join(redactor.feed(chunk) for chunk in chunks) + redactor.finish()


def earlier_passes(text):
    text = core.SECRET_RE.sub('[REDACTED]', core.redact_private_keys(text))
    return core.URL_CREDENTIALS_RE.sub(r'\1[REDACTED]@', core.SHORT_SECRET_RE.sub('[REDACTED]', text))


def visible_within(new, old):
    """Every visible stretch of `new` appears, in order, in the visible stretches of `old`: nothing hidden before is shown."""
    hay, at = '\x00'.join(old.split('[REDACTED]')), 0
    for part in new.split('[REDACTED]'):
        at = hay.find(part, at)
        if at < 0: return False
        at += len(part)
    return True


class LabelAfterTokenTests(unittest.TestCase):
    def test_value_on_the_next_line_or_cr_segment_stays_hidden(self):
        for index, (head, value) in enumerate(((TOKEN + '-api_key:\n', '   '), (TOKEN + '-password:\r\n', ' '),
                                               (TOKEN + '_api_key:\r', '   '), (AWS + 'token: \r', '  '))):
            secret = f'Zq7SecretValue{index}x99'
            with self.subTest(head):
                self.assertNotIn(secret, stream([head, value + secret + '\n']))

    def test_random_streams_show_nothing_the_earlier_passes_hid(self):
        rng = random.Random(23)
        atoms = ('token:', 'password=', 'api_key: ', 'Authorization: ', 'Bearer', 'DB_PASSWORD=', 'X_TOKEN="', 'secret: "',
                 'postgres://u:', '@h', '_', '-', '"', ' ', '    ', 'x', TOKEN, AWS, 'py' + 'pi-AgE' + 'aB3x' * 20,
                 'xo' + 'xb-1234567890-' + 'aB3x' * 4, 's' + 'k-ant-' + 'aB3x' * 8)
        for _ in range(700):
            text = ''
            for _ in range(rng.randint(2, 5)):
                for _ in range(rng.randint(1, 4)):
                    text += rng.choice(atoms) if rng.random() < 0.8 else 'Zq7' + ''.join(rng.choice('aB3x9Q') for _ in range(rng.randint(5, 20)))
                text += rng.choice(('\n', '\n', '\r', '\r\n'))
            cuts = sorted(rng.sample(range(1, len(text)), min(len(text) - 1, rng.randint(0, 6))))
            chunks = [text[a:b] for a, b in zip([0] + cuts, cuts + [len(text)])]
            if rng.random() < 0.5: chunks = [c for c in check.re.split(r'(?<=[\r\n])', text) if c]
            new = stream(chunks)
            with mock.patch.object(core, 'redact', earlier_passes), mock.patch.object(core, 'earlier_redact', earlier_passes, create=True):
                old = stream(chunks)
            self.assertTrue(visible_within(new, old), (chunks, old, new))


if __name__ == '__main__':
    unittest.main()
