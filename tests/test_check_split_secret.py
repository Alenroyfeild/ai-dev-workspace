import random
import re
import sys
from collections import Counter

from test_ws import Base
from testutil import run_ws
from ws import core


class CheckSplitSecretTests(Base):
    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'fixture')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Inspect the fixture.')

    def run_check(self, text, tail=False):
        source = self.root / 'synthetic-output.txt'
        source.write_bytes(text.encode())
        args = ('--tail', '10000') if tail else ('--full',)
        result = run_ws('--workspace-root', self.root, 'check', *args, '--', sys.executable,
                        '-c', 'import sys; sys.stdout.buffer.write(open(sys.argv[1], "rb").read())', str(source))
        self.assertEqual(result.returncode, 0, 'the fixture command and checkpoint must succeed')
        if not tail:
            return (result.stdout,)
        shown, _, path = result.stdout.partition('full output: ')
        self.assertTrue(path, 'tail mode must report its log file')
        log = self.root / path.rsplit(' (', 1)[0]
        return shown, log.read_bytes().decode()

    def test_matched_prefix_and_unclosed_quote_hide_continuations(self):
        entries = (
            ('key ', 'sk-' + 'A' * 22 + '\r' + 'B' * 10 + '\r' + 'C' * 10, 'ABC'),
            ('password: "' + ' ' * 10000, '\r' + 'Z' * 10 + 'Q' * 10, 'ZQ'),
        )
        for tail in (False, True):
            for label, value, alphabet in entries:
                with self.subTest(tail=tail, kind=label.strip()):
                    for output in self.run_check(label + value + '\n', tail):
                        redactions_removed = output.replace('[REDACTED]', '')
                        self.assertFalse(any(c in redactions_removed for c in alphabet),
                                         'a CR continuation must not expose any synthetic secret characters')

    def test_live_and_tail_keep_progress_output(self):
        text = '10%\r20%\r30%\nDownloading... 3/10\r|\r/\r-\n'
        self.assertEqual(self.run_check(text), (text,), 'live output must retain progress rewrites')
        expected = '\n'.join(text.splitlines()) + '\n'
        self.assertEqual(self.run_check(text, tail=True), (expected, expected),
                         'tail output and saved log must retain each progress frame')

    def test_streams_cover_whole_text_redactions_at_every_split(self):
        rng = random.Random(71203)
        alphabet = 'fjqvxz'
        def secret(size):
            return ''.join(rng.choice(alphabet) for _ in range(size))
        shapes = (
            'sk-proj-' + secret(35),
            'Bearer ' + secret(25),
            'password: "' + secret(29) + '"',
            'https://user:' + secret(23) + '@example.invalid/repo',
            'MY_TOKEN="' + secret(23) + '"',
        )
        cases = [
            shape[:offset] + seam + shape[offset:]
            for shape in shapes for seam in ('\r', '\n', '\r\n') for offset in range(len(shape) + 1)
        ]
        cases += ['Bearer\n \r' + secret(20), 'TOKEN\r:\n' + secret(20),
                  'MY_TOKEN\r="abc\r' + secret(20) + '"']
        corpus = ''.join(f'###CASE {i:04d}###\n{value}\n' for i, value in enumerate(cases))
        for tail in (False, True):
            for output in self.run_check(corpus, tail):
                visible = re.split(r'^###CASE \d+###\r?$', output, flags=re.M)[1:]
                self.assertEqual(len(visible), len(cases), 'the stream must retain every case boundary')
                for i, (text, shown) in enumerate(zip(cases, visible)):
                    expected = core.redact(core.strip_private(text))
                    allowed = Counter(c for c in expected if c in alphabet)
                    observed = Counter(c for c in shown if c in alphabet)
                    with self.subTest(tail=tail, case=i):
                        self.assertFalse(observed - allowed, 'the stream shows more canary characters than whole-text redaction')

    def test_streams_cover_whole_text_redactions_with_several_seams(self):
        rng = random.Random(9417)
        alphabet = 'fjqvxz'
        def secret(size):
            return ''.join(rng.choice(alphabet) for _ in range(size))
        cases = []
        for _ in range(150):
            text = rng.choice(('key ', 'x: ', '')) + rng.choice((
                'sk-' + secret(30), 'ghp_' + secret(36), 'Bearer ' + secret(25),
                'password: "' + ' ' * rng.choice((0, 3, 200, 700)) + secret(20) + '"',
                'TOKEN=' + secret(24), 'api_key: ' + secret(24)))
            for _ in range(rng.choice((1, 2, 3))):
                at = rng.randrange(len(text) + 1)
                text = text[:at] + rng.choice(('\r', '\n', '\r\n', '\r \r', '  \r')) + text[at:]
            cases.append(text)
        corpus = ''.join(f'###CASE {i:04d}###\n{value}\n' for i, value in enumerate(cases))
        for tail in (False, True):
            for output in self.run_check(corpus, tail):
                visible = re.split(r'^###CASE \d+###\r?$', output, flags=re.M)[1:]
                self.assertEqual(len(visible), len(cases), 'the stream must retain every case boundary')
                for i, (text, shown) in enumerate(zip(cases, visible)):
                    allowed = Counter(c for c in core.redact(core.strip_private(text)) if c in alphabet)
                    observed = Counter(c for c in shown if c in alphabet)
                    with self.subTest(tail=tail, case=i):
                        self.assertFalse(observed - allowed, 'several CR/LF seams must not show more canary characters than whole-text redaction')
