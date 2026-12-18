import random
import unittest

from ws import core

# (input, expected output): secrets of 6-11 characters after a keyword are hidden; the rest of the line stays.
REDACTED = (
    ('password: lessonpw99 here', '[REDACTED] here'),
    ('password=lessonpw99', '[REDACTED]'),
    ('PASSWORD="hunter2x"', '[REDACTED]"'),
    ('api_key: abc123xyz', '[REDACTED]'),
    ('token=Zx81qq', '[REDACTED]'),
    ('password: hunter2', '[REDACTED]'),
    ('token=ab12cd', '[REDACTED]'),
    ('api_key: sk1234', '[REDACTED]'),
    ('secret=ei5l7x', '[REDACTED]'),
    ('{"password": "lessonpw99"}', '{"[REDACTED]"}'),
    ('db:\n  password: lessonpw99\n  host: x', 'db:\n  [REDACTED]\n  host: x'),
)
# Placeholders, type hints, variable references and prose must come back unchanged.
KEPT = (
    'password: required', 'password: <your password>', 'password=${DB_PASSWORD}', 'password: ********',
    'token: none', 'token=null', 'secret: true', 'password reset link', 'the password is wrong',
    'api_key: str', 'token: Optional[str] = None', 'password=os.environ["DB_PASSWORD"]',
    '| password | string |', 'token: abc value', 'token: ok', 'password: changeme', 'secret: optional',
    'max_token=128000 is the context size', 'password: 12345678', 'token: 2026-12-18', 'token=1.2.3.4', 'token: v1.2.3', 'token: 1.2.3',
    'token=get_token2(user)', 'password: string',
)


class RedactShortValuesTests(unittest.TestCase):
    def test_short_keyword_values_are_redacted(self):
        for text, expected in REDACTED:
            self.assertEqual(core.redact(text), expected, text)

    def test_placeholders_and_prose_are_kept(self):
        for text in KEPT:
            self.assertEqual(core.redact(text), text, text)

SLACK = 'https://hooks.slack.com/services/T0000000000000000000000/B000/XXXXXXXXXXXXXXXXXXXXXXXX'
DISCORD = 'https://discord.com/api/webhooks/123/' + 'A1b2C3d4E5' * 3
KEYWORDS = ('secret', 'token', 'password', 'api_key', 'API-KEY')
SEPARATORS = ('=', ': ', '="', ": '")
# Value + `https` stays under 12 characters: longer glued values are already eaten by dev's 12+ rule (unchanged here).
SHORT = ('ei5l7', 'Zx81q', 'a1b2c')


class RedactGluedWebhookTests(unittest.TestCase):
    def test_webhook_glued_after_short_value_is_hidden(self):
        for hook, tail in ((SLACK, 'XXXXXXXX'), (DISCORD, 'A1b2C3d4')):
            for keyword in KEYWORDS:
                for sep in SEPARATORS:
                    for short in SHORT:
                        text = keyword + sep + short + hook
                        out = core.redact(text)
                        self.assertNotIn('services/', out, text)
                        self.assertNotIn('webhooks/', out, text)
                        self.assertNotIn(tail, out, text)
                        self.assertEqual(out, core.SECRET_RE.sub('[REDACTED]', text), text)  # same as the first pass alone

    def test_second_pass_never_shows_what_the_first_pass_hid(self):
        rng = random.Random(644)
        alphabet = 'abcXYZ019_-./+=:" '
        for _ in range(2000):
            secret = rng.choice((SLACK, DISCORD, 'ghp_' + 'a1B2' * 9, 'sk-ant-' + 'q9' * 15, 'Bearer ' + 'z8Y7' * 4, 'x' * 12 + '9' * 3))
            junk = ''.join(rng.choice(alphabet) for _ in range(rng.randint(0, 12)))
            lead = rng.choice(KEYWORDS) + rng.choice(SEPARATORS) + rng.choice(SHORT + ('',)) + junk
            text = lead + secret + junk
            out = core.redact(text)
            hidden = [m for m in core.SECRET_RE.finditer(text)]
            for m in hidden:
                part = m[0]
                for i in range(max(len(part) - 7, 0)):
                    window = part[i:i + 8]
                    if window in secret and window not in junk:  # junk is repeated in clear after the secret on purpose
                        self.assertNotIn(window, out, text)
            self.assertNotIn('[REDACTED', out.replace('[REDACTED]', ''), text)  # marker never split


if __name__ == '__main__':
    unittest.main()
