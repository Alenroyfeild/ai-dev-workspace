"""A private mark around only a piece of a secret: the other piece alone looks like ordinary text, so it goes with the marked one."""
import random
import time
import unittest

from test_ws import Base
from testutil import run_ws
from ws import core

HUSH = 'hushKEY'
BODY = '\n'.join((HUSH + 'abcdefghijklmnopqrstuvwxyz0123456789ABCDEFGHIJKLMNOPQRSTUV+/' * 2)[:64] for _ in range(3))
BEGIN, END = ('-----%s RSA PRIVATE KEY-----' % word for word in ('BEGIN', 'END'))
TOKEN = 'ghp_' + HUSH + 'a1B2c3D4' * 4
CUT = {  # what stands there, and what must stay
    'the first line of a key': (f'before\n<private>{BEGIN}</private>\n{BODY}\n{END}\nafter', ('before', 'after')),
    'the last line of a key': (f'before\n{BEGIN}\n{BODY}\n<private>{END}</private>\nafter', ('before', 'after')),
    'the end of an address': (f'see https://user:{HUSH}99<private>@h</private>ost.example/a for more', ('see', 'for more')),
    'the name of a password': (f'then <private>password</private>={HUSH}99 and go', ('then', 'and go')),
    'half of a token': (f'use {TOKEN[:9]}<private>{TOKEN[9:20]}</private>{TOKEN[20:]} here', ('use', 'here')),
    'a key that was copied without its end': (f'before\n<private>{BEGIN}</private>\n{BODY}\nafter', ('before', 'after')),
    'the front of a value that ends with =': (f'then API_KEY=<private>{HUSH[:3]}</private>{HUSH}99= and go', ('then', 'and go')),
    'two pieces of a token': (f'use <private>{TOKEN[:12]}</private>{TOKEN[12:24]}<private>{TOKEN[24:]}</private> here', ('use', 'here')),
    'the first word of an address': (f'see <private>postgres</private>://admin:{HUSH}99@db/x for more', ('see', 'db/x for more')),
    'that word on a line of its own': (f'see\n<private>\npostgres\n</private>://admin:{HUSH}99@db/x for more', ('see', 'db/x for more')),
    'the last letters of that word': (f'see post<private>gres</private>://admin:{HUSH}99@db/x for more', ('see post', 'db/x for more')),
    'the sign after that word': (f'see postgres<private>://</private>admin:{HUSH}99@db/x for more', ('see postgres', 'db/x for more')),
    'the word and the sign': (f'see <private>my postgres://</private>admin:{HUSH}99@db/x for more', ('see', 'db/x for more')),
    'nothing, but it stands inside an address': (f'see postgres<private></private>://admin:{HUSH}99@db/x for more', ('see postgres', 'db/x for more')),
}
WHOLE = {  # nothing is cut here, so nothing more goes than today
    'the value alone': (f'password=<private>{HUSH}99</private> next', 'password=  next'),
    'the value in quotes': (f'"password": "<private>{HUSH}99</private>", "port": 1', '"password": " ", "port": 1'),
    'the value in an address': (f'https://user:<private>{HUSH}99</private>@host.example', 'https://user: @host.example'),
    'the value in an address, and its first word': (f'<private>postgres</private>://admin:<private>{HUSH}99</private>@db/x', ' ://admin: @db/x'),
    'the first word of an address without a password': ('see <private>https</private>://host.example:8080/a?at=10:30 or a@host.example', 'see  ://host.example:8080/a?at=10:30 or a@host.example'),
    'beside a secret': ('the port is 5432 <private>x</private> as before', 'the port is 5432   as before'),
    'a word': ('we ship on <private>Tuesday</private>s only', 'we ship on  s only'),
    'the first line without a last one': (f'a <private>{BEGIN}</private>\nthe plan stays', 'a  \nthe plan stays'),
    'an open mark': ('one <private>two', 'one  '),
}


class MarkCutsSecretTests(Base):
    def shows(self, text):
        """{door: what comes out}: notes, text from elsewhere, and the view of the search."""
        return {'notes': core.redact(core.strip_private(text)), 'paste': core.redact(core.leave_out_private(text)[0]), 'search': core.redact(core._private_as_spaces(text))}

    def test_the_other_piece_goes_too(self):
        for name, (text, kept) in CUT.items():
            for door, said in self.shows(text).items():
                with self.subTest(name, door=door):
                    for piece in (HUSH, TOKEN[12:24], TOKEN[20:]): self.assertNotIn(piece, said)
                    for word in kept: self.assertIn(word, said)

    def test_what_is_not_cut_stays_as_it_was(self):
        for name, (text, plain) in WHOLE.items():
            with self.subTest(name): self.assertEqual(core.strip_private(text), plain)
        self.assertEqual(core.leave_out_private(f'password=<private>{HUSH}99</private> next')[0], 'password=(private) next')

    def test_each_command_that_saves_or_prints(self):
        core.claim(self.root, 'T-1', 'synthetic'); text = CUT['the end of an address'][0]; named = CUT['the name of a password'][0]
        def ws(*args, **more): done = run_ws('--workspace-root', self.root, *args, **more); self.assertEqual(done.returncode, 0, done.stderr); return done.stdout + done.stderr
        out = ws('remember', text) + ws('checkpoint', 'T-1', '--status', 'in_progress', '--next', named, '--note', 'Do not redo=' + text) + ws('paste', input=text + '\n' + named)
        out += ws('brief') + ws('resume') + ws('search', 'more') + ws('pr-notes', 'T-1')
        self.assertNotIn(HUSH, out); self.assertIn('for more', out)
        for file in self.root.rglob('*'):
            if file.is_file(): self.assertNotIn(HUSH, file.read_text(encoding='utf-8', errors='replace'), file)

    def test_random_marks_never_leave_a_piece_and_never_take_the_words_around(self):
        pick = random.Random(7)
        for _ in range(400):
            at, end = sorted(pick.sample(range(len(TOKEN) + 1), 2)); text = f'one {TOKEN[:at]}<private>{TOKEN[at:end]}</private>{TOKEN[end:]} two'
            for door, said in self.shows(text).items():
                left = said.replace('(private)', ' ').replace('[REDACTED]', ' ').split(); self.assertEqual(left, ['one', 'two'], (door, text))

    def test_random_marks_in_an_address_never_leave_a_piece_of_its_password(self):
        pick = random.Random(7); address = 'postgres://admin:7777777@db/x'  # no other 7 in the text; an empty mark is one of the ways
        for _ in range(400):
            at, end = sorted(pick.choices(range(len(address) + 1), k=2)); text = f'one {address[:at]}<private>{address[at:end]}</private>{address[end:]} two'
            for door, said in self.shows(text).items():
                self.assertNotIn('7', said, (door, text)); self.assertTrue(said.startswith('one ') and said.endswith(' two'), (door, text, said))

    def test_a_long_log_stays_quick(self):
        many = ''.join(f'line {n} <private>{TOKEN[:9]}</private>{TOKEN[9:]} password=<private>{HUSH}{n}</private> {BEGIN}\n' for n in range(4000)); start = time.process_time()
        for said in self.shows(many).values(): self.assertNotIn(HUSH, said)
        self.assertLess(time.process_time() - start, 20)


if __name__ == '__main__':
    unittest.main()
