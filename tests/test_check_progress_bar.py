"""`ws check` and output with many lone carriage returns: a progress bar is read about once, and shows what it showed before."""
import dis
import functools
import random
import re
import types
import unittest
from unittest import mock

from ws import check, core

try: from re import _parser as sre_parse  # Python 3.11 and newer
except ImportError: import sre_parse

# Samples of secrets, in pieces, so that no scanner takes this file for a leak.
SECRETS = tuple(a + b for a, b in (
    ('Bear', 'er Zq7Zq7Zq7Zq7'), ('ey', 'JZq7Zq7.Zq7Zq7.Zq7'), ('github', '_pat_' + 'Zq7x' * 11), ('sk', '-' + 'Zq7x' * 6),
    ('AK', 'IA' + 'ZQ7X' * 4), ('py', 'pi-AgE' + 'Zq7x' * 14), ('https://hooks.', 'slack.com/services/' + 'Zq7x' * 6),
    ('api_', 'key: Zq7xZq7xZq7x'), ('pass', 'word = "Zq7xZq7xZq7x"'), ('author', 'ization: basic Zq7xZq7xZq7x'),
    ('MY_SEC', 'RET="Zq7x Zq7x Zq7x"'), ('postgres:', '//user:Zq7xZq7x@host/db')))
PATTERNS = ('_LONG_START_RE', '_URL_USER_RE', '_OPEN_ENV_RE', '_OPEN_FIELD_QUOTE_RE', '_SIGN_RE')
QUIET = ('.' * 999 + '\r') * 9  # longer than what is kept of earlier frames


def pieces(text):
    """The text as `ws check` reads it without `--tail`: one piece for each line or progress frame."""
    return re.findall(r'[^\r\n]*(?:\r\n|\n|\r)|[^\r\n]+', text)


def shown(parts):
    redactor = check._Redactor()
    return ''.join(redactor.feed(part) for part in parts) + redactor.finish()


def shown_by_full_search(parts):
    """The same with a sign seen everywhere, so that every frame is searched together with the ones before it."""
    with mock.patch.object(check, '_SIGN_RE', re.compile(''), create=True): return shown(parts)


def work(parts):
    """How many characters all patterns together are asked to read for this output."""
    read, views = [], core.redact_views

    class Counting:
        def __init__(self, pattern): self.pattern = pattern

        def search(self, text):
            read.append(len(text))
            return self.pattern.search(text)

    def counting(text):
        read.append(len(text))
        return views(text)

    patterns = {name: Counting(getattr(check, name)) for name in PATTERNS if hasattr(check, name)}
    with mock.patch.multiple(check, **patterns), mock.patch.object(core, 'redact_views', counting): shown(parts)
    return sum(read)


@functools.lru_cache(maxsize=None)
def characters(items):
    """The tab and all visible ASCII characters that a parsed `[...]` takes."""
    kinds = {'CATEGORY_SPACE': str.isspace, 'CATEGORY_DIGIT': str.isdigit, 'CATEGORY_WORD': lambda char: char.isalnum() or char == '_'}
    takes = {'LITERAL': lambda char, value: ord(char) == value, 'RANGE': lambda char, value: value[0] <= ord(char) <= value[1],
             'CATEGORY': lambda char, value: kinds[str(value)](char)}
    tests, negated = [(takes[str(kind)], value) for kind, value in items if str(kind) != 'NEGATE'], any(str(kind) == 'NEGATE' for kind, _ in items)
    return [char for char in map(chr, (9, *range(32, 127))) if any(test(char, value) for test, value in tests) != negated]


def made(nodes, rng):
    """A random text in the form of a parsed pattern. Word borders and look-arounds are left out, so it does not always match."""
    out = ''
    for kind, value in nodes:
        kind = str(kind)
        if kind == 'LITERAL': out += chr(value)
        elif kind in ('ANY', 'NOT_LITERAL'): out += 'x'
        elif kind == 'IN': out += rng.choice(characters(tuple(value)))
        elif kind == 'BRANCH': out += made(rng.choice(value[1]), rng)
        elif kind == 'SUBPATTERN':
            part = made(value[-1], rng)
            out += rng.choice((str, str.upper, str.title))(part) if value[1] & re.I else part
        elif kind.endswith('_REPEAT'):  # sometimes a run that is longer than what `_sign` reads again of earlier frames
            out += ''.join(made(value[2], rng) for _ in range(rng.randint(value[0], min(value[1], value[0] + rng.choice((1, 2, 2, 45))))))
    return out


PATTERNS_THAT_HIDE = {
    name: getattr(core, name) for name in ('SECRET_RE', 'SHORT_SECRET_RE', 'TAILED_SECRET_RE', 'URL_CREDENTIALS_RE', 'PRIVATE_KEY_BEGIN_RE')}
PATTERNS_THAT_HIDE.update({name: getattr(check, name) for name in ('_OPEN_ENV_RE', '_OPEN_FIELD_QUOTE_RE')})
FORMS = [sre_parse.parse(pattern.pattern, pattern.flags) for pattern in PATTERNS_THAT_HIDE.values()]


def patterns_used(function):
    """Names of the patterns that a function of core uses, also through the functions it calls."""
    names, seen, todo = set(), set(), [function.__code__]
    while todo:
        code = todo.pop(); seen.add(code)
        for step in dis.get_instructions(code):
            value = getattr(core, step.argval, None) if step.opname == 'LOAD_GLOBAL' else step.argval
            if isinstance(value, re.Pattern): names.add(step.argval)
            value = getattr(value, '__code__', value)
            if isinstance(value, types.CodeType) and value not in seen: todo.append(value)
    return names


class ProgressBarTests(unittest.TestCase):
    def test_each_frame_is_read_a_few_times_only(self):
        for frame in ('{:04d} -----\r', '[====>   ] {:04d}/9973 keys\r', 'http://localhost:8080/a.tgz {:04d}\r',
                      'token: {:04d}/9973 [=>  ]\r', 'hf_hub task-list {:04d}\r'):
            bar = lambda count: ''.join(frame.format(n * 7919 % 9973) for n in range(count))  # every frame differs, as in a real one
            for name, cut in (('one piece, as with --tail', lambda text: [text]), ('frame by frame', pieces),
                              ('an open <private>', lambda text: ['<private>\r', *pieces(text)])):
                with self.subTest(name, frame=frame):
                    small, large = work(cut(bar(300))), work(cut(bar(1200)))
                    self.assertLess(large, 5 * small)
                    self.assertLess(large, 60 * len(bar(1200)))  # before: all that is kept of earlier frames, again at every frame

    def test_ordinary_lines_are_not_searched_for_signs(self):
        lines = ['tests/unit/test_pay.py PASSED\n', 'token count: 12\r\n', '\n', 'no line end']
        with mock.patch.object(check, '_SIGN_RE', None, create=True):  # any use would raise
            for parts in (lines, [''.join(lines)]): self.assertEqual(shown(parts), ''.join(lines))

    def test_a_secret_slows_down_only_what_follows_it_closely(self):
        bar = lambda count: ''.join(f'{n * 7919 % 9973:04d} -----\r' for n in range(count))
        extra = [work(['token: "\r" ' + bar(count)]) - work([bar(count)]) for count in (1000, 3000)]
        self.assertGreater(extra[0], 1000 * check.SEAM_WINDOW // 2)
        self.assertLess(extra[1], 1.1 * extra[0])  # the search ends with the kept frames, however long the bar is

    def test_a_new_pattern_of_core_is_not_forgotten(self):
        """Without its beginning in `_SIGN_RE`, a secret that only the new pattern finds would be shown when a frame cuts it."""
        only_keeps = {'PRIVATE_TAG_RE'}  # leaves something readable, hides nothing
        self.assertEqual(patterns_used(core.redact_views) - only_keeps, {name for name in PATTERNS_THAT_HIDE if hasattr(core, name)},
                         'name the new pattern in PATTERNS_THAT_HIDE; the next test then asks for its beginning')

    def test_every_text_that_a_pattern_can_match_has_a_sign(self):
        rng = random.Random(5)
        for (name, pattern), nodes in zip(PATTERNS_THAT_HIDE.items(), FORMS):
            matched = 0
            for _ in range(1000):
                text = made(nodes, rng); match = pattern.search(' ' + text) or pattern.search('a' + text)
                if not match: continue
                matched += 1
                self.assertIsNotNone(check._SIGN_RE.search(match[0]), f'{name} can hide {match[0]!r}: _SIGN_RE needs its beginning')
            self.assertGreater(matched, 200, name)

    def test_a_value_far_behind_its_label_stays_hidden_in_the_next_frame(self):
        """The next frame does not show the label again, so what was seen at the end of this one has to be remembered."""
        far, value = ' ' * 40, 'Zq7x' * 4
        for first, then in (
                ('token' + far, f': {value}'), ('token:' + far, value), ('token:' + far + '\\', f'"{value}'), ('api_key: "' + far, value),
                ('authorization' + far, f': basic {value}'), ('authorization: basic' + far, value), ('Bearer' + far, value),
                ('MY_KEY' + far, f'= {value}'), ('MY_TOKEN=' + far, value), ('MY_TOKEN="' + 'a b ' * 20, value + '"'),
                ('MY_TOKEN=' + far, ' ' * (check.CARRY_CAP + 9) + value),  # one frame longer than all that is kept
                ('ey' + 'J' + 'a' * 60, f'.{value}.{value}'), ('sk' + '-' + 'a' * 60, value),
                ('postgres://' + 'u' * 60, f':{value}@host'), ('postgres://u:' + 'p' * 60, value + '@host')):
            for parts in ([first + '\r', then + '\r'], [f'{first}\r{then}\r'], [QUIET, first + '\r', then + '\r', '5%\r']):
                with self.subTest(first=first.strip()[:14], then=then.strip()[:14], parts=len(parts)):
                    self.assertNotIn('Zq7x', shown(parts)); self.assertEqual(shown(parts), shown_by_full_search(parts))
            for between in ('\r', '   \r'):
                parts = [QUIET, first + '\r', between, then + '\r', '5%\r']
                with self.subTest(first=first.strip()[:14], then=then.strip()[:14], between=between):
                    self.assertEqual(shown(parts), shown_by_full_search(parts))

    def test_a_value_in_the_line_after_a_cut_label_stays_hidden(self):
        for parts in (['Bea\r', 'rer\n', 'Zq7xZq7xZq7x\n'], ['token:\n', 'ab\r', 'Zq7x\r']):
            for before in ([], [QUIET]):
                with self.subTest(parts=parts, quiet=bool(before)):
                    self.assertNotIn('Zq7x', shown(before + parts))
                    self.assertEqual(shown(before + parts), shown_by_full_search(before + parts))

    def test_a_text_cut_anywhere_shows_the_same_as_with_a_full_search(self):
        """Texts made from the patterns. Little is kept of earlier frames here, so quiet stretches and long frames go over it often."""
        rng = random.Random(6)
        with mock.patch.object(check, 'CARRY_CAP', 700):
            for case in range(300):
                text = made(rng.choice(FORMS), rng)
                for cut in ['\r'] * rng.randint(1, 3) + ['\r' + rng.choice(' .') * 720] * (rng.random() < .4):
                    at = rng.randint(0, len(text)); text = text[:at] + cut + text[at:]
                text = ('.' * 720 + '\r') * rng.randint(0, 1) + text + '\r5%\r'
                for parts in ([text], pieces(text)):
                    with self.subTest(case=case, parts=len(parts)): self.assertEqual(shown(parts), shown_by_full_search(parts))

    def test_a_secret_cut_where_a_block_ends_stays_hidden(self):
        for block in ('<private>\rhidden\r</private>', '-----BEGIN ' + 'PRIVATE KEY-----\rhidden\r-----END ' + 'PRIVATE KEY-----'):
            text = f'{QUIET}{block} sk' + '-' + 'Zq7x' * 3 + '\r' + 'Zq7y' * 3 + '\r'
            for parts in ([text], pieces(text)):
                with self.subTest(block[:10], parts=len(parts)):
                    self.assertNotIn('hidden', shown(parts))
                    self.assertNotIn('Zq7y', shown(parts))

    def test_random_frames_show_the_same_as_with_a_full_search(self):
        rng = random.Random(41)
        words = ('token', 'token: ', 'password="', 'API_KEY=', "X_SECRET='", '"', "'", 'Bearer', ' ', '    ', ' ' * 700, '=', ':', '://', 'https://u', ':p', '@h',
                 '10%', '[====>   ]', '-----', '<private>', '</private>', 'x' * 130, '#' * 650, '.' * 5000, 'risk-', *SECRETS)
        for case in range(100):
            text = ''
            for _ in range(rng.randint(2, 14)):
                for _ in range(rng.randint(1, 3)):
                    word = rng.choice(words)
                    text += word if rng.random() < 0.7 else word[:rng.randint(1, len(word))]
                text += rng.choice(('\r', '\r', '\r', '\r', '\n', '\r\n'))
            for parts in ([text], pieces(text)):
                with self.subTest(case=case, parts=len(parts)): self.assertEqual(shown(parts), shown_by_full_search(parts))


if __name__ == '__main__': unittest.main()
