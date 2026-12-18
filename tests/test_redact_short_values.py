import unittest

from ws import core

# (input, expected output): secrets of 6-11 characters after a keyword are hidden; the rest of the line stays.
REDACTED = (
    ('password: lessonpw99 here', '[REDACTED] here'),
    ('password=lessonpw99', '[REDACTED]'),
    ('PASSWORD="hunter2x"', '[REDACTED]"'),
    ('api_key: abc123xyz', '[REDACTED]'),
    ('token=Zx81qq', '[REDACTED]'),
    ('{"password": "lessonpw99"}', '{"[REDACTED]"}'),
    ('db:\n  password: lessonpw99\n  host: x', 'db:\n  [REDACTED]\n  host: x'),
)
# Placeholders, type hints, variable references and prose must come back unchanged.
KEPT = (
    'password: required', 'password: <your password>', 'password=${DB_PASSWORD}', 'password: ********',
    'token: none', 'token=null', 'secret: true', 'password reset link', 'the password is wrong',
    'api_key: str', 'token: Optional[str] = None', 'password=os.environ["DB_PASSWORD"]',
    '| password | string |', 'token: abc value', 'token: ok', 'password: changeme', 'secret: optional',
    'token=get_token2(user)', 'password: string',
)


class RedactShortValuesTests(unittest.TestCase):
    def test_short_keyword_values_are_redacted(self):
        for text, expected in REDACTED:
            self.assertEqual(core.redact(text), expected, text)

    def test_placeholders_and_prose_are_kept(self):
        for text in KEPT:
            self.assertEqual(core.redact(text), text, text)


if __name__ == '__main__':
    unittest.main()
