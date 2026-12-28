import random
import time
import unittest

from ws import core

V, S = 'q7Zk2Vw9Xr4T', 'Tr0ub4dor&3$xQ!z'  # invented
HIDDEN = (  # (text, what stays)
    (f'aws_secret_access_key = {V}', 'aws_secret_access_key = [REDACTED]'), (f'AWS_SECRET_ACCESS_KEY: {V}', 'AWS_SECRET_ACCESS_KEY: [REDACTED]'), (f'"AWS_SECRET_ACCESS_KEY": "{V}"', '"AWS_SECRET_ACCESS_KEY": "[REDACTED]"'),
    (f'SECRET_KEY_BASE={V}', 'SECRET_KEY_BASE=[REDACTED]'), (f'private_key={V}', 'private_key=[REDACTED]'), (f'Encryption key: {V}', 'Encryption key: [REDACTED]'), (f'- API key: `{V}`', '- API key: `[REDACTED]`'),
    ('passwd=hunter2x', 'passwd=[REDACTED]'), ('pwd: hunter2x', 'pwd: [REDACTED]'), ('passphrase: hunter2x', 'passphrase: [REDACTED]'), ('**password:** hunter2x', '**password:** [REDACTED]'), ('`password`: `hunter2x`', '`password`: `[REDACTED]`'),
    ("cfg['password'] = 'hunter2x'", "cfg['password'] = '[REDACTED]'"), ("'password' => 'hunter2x'", "'password' => '[REDACTED]'"), ('password := "hunter2x"', 'password := "[REDACTED]"'), ('const password: string = "hunter2x"', 'const password: string = "[REDACTED]"'),
    (f'password={S}', '[REDACTED]'), (f'password: "{S}" here', '[REDACTED]" here'), ('password=!q7Zk2Vw9', 'password=[REDACTED]'), ('password="q7Zk2(,x;"', 'password="[REDACTED]"'), ('the staging password is Winter2026!', 'the staging password is [REDACTED]'),
    ('DB_PASSWORD="q7Zk 2Vw9, the end was cut o', 'DB_PASSWORD="[REDACTED]'),
    (f'redis://:{V}@cache', 'redis://:[REDACTED]@cache'), (f'smtp://me@x.example:{V}@mail', 'smtp://me@x.example:[REDACTED]@mail'), (f'postgres:\\/\\/me:{V}@db', 'postgres:\\/\\/me:[REDACTED]@db'), (f'postgres://me:ab/{V}@db', 'postgres://me:[REDACTED]@db'),
    ('https://0a1b2c3d4e5f60718293@git.example/r', 'https://[REDACTED]@git.example/r'), (f'Authorization: ApiKey {V}{V}', 'Authorization: ApiKey [REDACTED]'), (f'bearer {V}{V}', 'bearer [REDACTED]'), (f'Set-Cookie: sid={V}; Path=/', 'Set-Cookie: [REDACTED]'),
    ('curl -sS -u me:hunter2x https://x.example', 'curl -sS -u me:[REDACTED] https://x.example'), ('tool --db-password hunter2x --all', 'tool --db-password [REDACTED] --all'), ('<password>hunter2x</password>', '<password>[REDACTED]</password>'),
)
KEPT = (
    'private key: ed25519', 'the password is wrong', 'The password is SHA256-hashed', 'private_key: ./certs/a/server2.pem', 'signing_key = ~/keys/release2.asc', 'PWD=/Users/x1/y2/z', 'token: https://x.example/1a', 'password: ${DB_PASS1}', 'password=$DB_PASS1',
    'token=get_token2(user)', 'aws_secret_access_key=layer1.aws_secret_access_key', 'private_key = rsa.key2.PrivateKey', 'secret key: see step 2', 'password: string', 'const token: string = null', '| password | string |', 'curl -u "$USER:$PASS1" https://x.example', 'tool --token $TOKEN1', 'tool --token-file x1y2z3w4',
    'http://localhost:5173/@vite/client2', 'http://host:8080/a@b1', 'git@github.com:a/b2.git', 'ssh://git@host:22/x1', 'mongodb://localhost:27017/a1@b', 'The cookie: chocolate2 = good', 'authorization = _messages.StringField(1)', 'bearer authentication is on', '<token>', 'max_token=128000 is the context size', 'key: value1', 'primary key: id2', 'keyboard=layout1x2y3z4',
)


class NamedValuesTests(unittest.TestCase):
    def test_a_value_is_hidden_and_the_rest_stays(self):
        for text, expected in HIDDEN: self.assertEqual(core.redact(text), expected, text)

    def test_ordinary_words_stay(self):
        for text in KEPT: self.assertEqual(core.redact(text), text)

    def test_long_values_are_hidden_whole(self):
        for lead in ('bearer ', 'Authorization: ApiKey ', 'token='): self.assertNotIn(V, core.redact(lead + V * 100), lead)

    def test_other_parts_of_an_address_line_stay(self):
        self.assertEqual(core.redact('https://x.example/?token=abc123def&user=joe1'), 'https://x.example/?[REDACTED]&user=joe1')

    def test_a_private_mark_in_the_value_leaves_no_piece(self):
        rnd = random.Random(1)
        for text, _ in HIDDEN:
            for value in (V, S, 'hunter2x', 'Winter2026!'):
                if (at := text.find(value)) < 0: continue
                cut = rnd.randint(1, len(value) - 4); marked = f'{text[:at + cut]}<private>{value[cut:cut + 2]}</private>{text[at + cut + 2:]}'; out = core.plain_text(marked)
                self.assertNotIn(value[:cut] + ' ' + value[cut + 2:], out, marked)
                if len(value) - cut - 2 > 4: self.assertNotIn(value[cut + 2:], out, marked)

    def test_hostile_input_stays_fast(self):
        for unit in ('password', 'password=', 'password=a1&', 'pwd=_a._a.', 'api key: ', 'A_KEY="aaaa ', 'curl -u a', '--password ', 'cookie: a=bbbbbbbbb; ', 'authorization: a ', 'http://a', 'postgres://a:b', 'redis://:', '<password>', 'password is now ', 'a1@', '"\''):
            start = time.process_time(); core.redact(unit * (300000 // len(unit))); core.redact('password="' + unit * (300000 // len(unit))); self.assertLess(time.process_time() - start, 8, unit)


if __name__ == '__main__':
    unittest.main()
