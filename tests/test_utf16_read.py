"""Windows PowerShell 5.1 writes `>` as UTF-16. Such a file is read as text before anything in it is hidden or saved."""
import codecs
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_native_memory import NativeBase
from ws import core, memory_import, native

KIT = Path(__file__).resolve().parents[1]
LOG = 'step 1 ok\r\nerror: two é\r\n<private>error: zz hidden words</private>\r\nerror: DB_PASSWORD=zz-synthetic-value-81\r\n'
HIDDEN = ('zz hidden words', 'zz-synthetic-value-81')


def encodings(text):
    return {'UTF-8 with a mark': codecs.BOM_UTF8 + text.encode(),
            'UTF-16 with a mark': text.encode('utf-16'),
            'UTF-16 big end with a mark': codecs.BOM_UTF16_BE + text.encode('utf-16-be'),
            'UTF-16 without a mark': text.encode('utf-16-le'),
            'UTF-16 big end without a mark': text.encode('utf-16-be'),
            'UTF-32 with a mark': text.encode('utf-32')}


# An UTF-8 log that PowerShell has added to with `>>`, and UTF-32 without a mark: no one way to read them.
UNCLEAR = {'UTF-16 added to UTF-8': b'start\r\n' * 900 + LOG.encode('utf-16-le') + b'end\r\n' * 900,
           'UTF-32 without a mark': LOG.encode('utf-32-le'),
           'more UTF-16 added to UTF-8': (LOG + 'step 1 ok\r\n' * 3).encode() + ('error: second\r\n' * 60).encode('utf-16-le'),
           'UTF-16 added to one line of UTF-8': b'DB_PASSWORD=zz-synthetic-value-81\r\n' + ('error: second\r\n' * 60).encode('utf-16-le'),
           'UTF-8 added to UTF-16 with a mark': ('error: first\r\n' * 60).encode('utf-16') + LOG.encode(),
           'one line of UTF-8 added to UTF-16': ('error: first\r\n' * 60).encode('utf-16-le') + b'DB_PASSWORD=zz-synthetic-value-81\r\n',
           'UTF-8 between UTF-16': ('error: first\r\n' * 60).encode('utf-16') + LOG.encode() + ('error: third\r\n' * 60).encode('utf-16-le')}


class Utf16ReadTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.path = self.tmp / 'build.log'

    def digest(self, data, **options):
        self.path.write_bytes(data)
        return core.digest_file(self.path, **options)

    def assert_hidden(self, value):
        value = str(value).replace('\\x00', '').replace('\x00', '')
        for word in HIDDEN:
            for odd in (word, ('x' + word)): self.assertNotIn(odd[:len(odd) // 2 * 2].encode().decode('utf-16-le')[1:-1], value)  # two letters read as one sign
            self.assertNotIn(word, value)

    def test_texts_in_other_scripts_are_read(self):
        for text in ('错误：第二步失败了\r\n' * 40, 'त्रुटि: दूसरा चरण विफल\r\n' * 40, 'ошибка: второй шаг\r\n' * 40, 'エラー：二番目\r\nerror: two\r\n' * 40,
                     '╔' + '═' * 60 + '╗\r\n' + '║ error: two ║\r\n' * 12 + '╚' + '═' * 60 + '╝\r\n', '═' * 30 + '\r\n' + 'error: two\r\n' * 12 + '═' * 30, 'പരിശോധനയിൽ error: two\r\nപ്രവർത്തനം', 'ここにかいてください\r\nerror: two\r\nここにかいてください'):
            for name, data in encodings(text).items():
                with self.subTest(text=text[:8], name=name):
                    if 'without' not in name or 'error' in text: self.assertEqual(core.file_text(data).removeprefix('\ufeff'), text)

    def test_digest_is_the_same_as_for_utf8(self):
        for focus in (None, 'error'):
            expected = self.digest(LOG.encode(), focus=focus)
            self.assert_hidden(expected)
            for name, data in encodings(LOG).items():
                with self.subTest(name=name, focus=focus): self.assertEqual(self.digest(data, focus=focus), expected)

    def test_a_file_that_cannot_be_read_safely_shows_nothing(self):
        for name, data in UNCLEAR.items():
            with self.subTest(name=name):
                with self.assertRaisesRegex(core.WsError, 'UTF-8') as failed: self.digest(data)
                self.assert_hidden(failed.exception)

    def test_zero_bytes_that_are_no_text_change_nothing(self):
        for data in (b'\x00' * 64, b'error: a\x00\x00\x00\x00b\n', b'a\x00', bytes(range(256)) * 4):
            with self.subTest(data=data[:12]):
                self.assertEqual(core.file_text(data), data.decode('utf-8', 'replace'))

    def ws(self, *args, data):
        root = self.tmp / 'workspace'
        if not root.exists(): core.init(root, 'synthetic')
        done = subprocess.run([sys.executable, str(KIT / 'bin/ws'), '--workspace-root', str(root), *args], cwd=root, input=data, capture_output=True)
        saved = b''.join(p.read_bytes() for p in root.rglob('*') if p.is_file())
        return done, (done.stdout + done.stderr).decode('utf-8', 'replace'), saved.replace(b'\x00', b'').decode('utf-8', 'replace')

    def test_paste_of_utf16_shows_and_saves_nothing_hidden(self):
        for name, data in {**encodings(LOG), **UNCLEAR}.items():
            with self.subTest(name=name):
                done, shown, saved = self.ws('paste', data=data)
                self.assert_hidden(shown); self.assert_hidden(saved)
                self.assertEqual(done.returncode, 2 if name in UNCLEAR else 0, shown)

    def test_check_leaves_out_utf16_output(self):
        source = self.tmp / 'out.log'
        for tail in (0, 5):
            for name, data in {**encodings(LOG), **UNCLEAR}.items():
                if name.startswith('UTF-8'): continue
                with self.subTest(name=name, tail=tail):
                    source.write_bytes(data)
                    args = ['check', '--task', 'T-1'] + (['--tail', str(tail)] if tail else [])
                    if not (self.tmp / 'workspace').exists():
                        self.ws('task', 'new', 'T-1', 'one', data=b'')
                    done, shown, saved = self.ws(*args, '--', sys.executable, '-c',
                                                 f'import sys; sys.stdout.buffer.write(open({str(source)!r}, "rb").read())', data=b'')
                    self.assert_hidden(shown); self.assert_hidden(saved)
                    self.assertIn('UTF-16 output left out', shown + saved)

    def test_task_import_reads_utf16(self):
        path = self.tmp / 'tasks.md'
        for name, data in encodings('- [ ] T001 first step\r\n- [x] T002 second\r\n').items():
            with self.subTest(name=name):
                path.write_bytes(data)
                self.assertEqual([i['title'] for i in core._parse_import(path)[0]], ['first step', 'second'])

    def test_the_memory_import_of_start_takes_nothing_hidden(self):
        path = self.tmp / 'CLAUDE.md'
        for name, data in {**encodings(LOG), **UNCLEAR}.items():
            with self.subTest(name=name):
                path.write_bytes(data)
                raw, text, why = memory_import._usable(path, self.tmp)
                self.assert_hidden(text)
                self.assertEqual(bool(why), name in UNCLEAR, why)


class Utf16NativeImportTests(NativeBase):
    def test_native_import_takes_nothing_hidden(self):
        path = self.claude_dir(self.repo) / 'money.md'
        for name, data in {**encodings('<private>zz hidden words</private> use integer cents\r\n'), **UNCLEAR}.items():
            with self.subTest(name=name):
                path.write_bytes(data)
                texts = [i['text'] for i in native.collect(self.root, 'claude')]
                for word in HIDDEN: self.assertNotIn(word, str(texts).replace('\\x00', ''))
                if name not in UNCLEAR: self.assertEqual(texts, ['use integer cents'])


if __name__ == '__main__':
    unittest.main()
