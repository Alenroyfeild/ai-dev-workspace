import tempfile
import unittest
from pathlib import Path

from ws import core, portable_export, sharing

GHP = 'gh' + 'p_' + 'Ab1' * 12
PYPI = 'py' + 'pi-AgE' + 'aB3x' * 20
AWS = 'AK' + 'IA' + 'ABCDEFGH12345678'
HEADS = (GHP + '-', GHP + '_', PYPI + '-', PYPI + '_', AWS + '-', AWS + '_', 'xo' + 'xb-1234567890-' + 'aB3x' * 4 + '_')
WINDOWS = ('C:\\Users\\pathuser\\notes.txt', 'C:/Users/pathuser/notes.txt', 'd:\\work\\pathuser\\notes.txt')


class PathAfterTokenTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def both(self, text):
        return (('sharing', sharing.portable(self.root, text)),
                ('export', portable_export._portable(core.redact(text), self.root)))

    def test_a_drive_path_glued_after_a_token_stays_localized(self):
        for head in HEADS:
            for path in WINDOWS:
                for name, out in self.both('see ' + head + path):
                    if name == 'export' and 'Users' not in path: continue  # export localizes home folders only
                    with self.subTest(name=name, head=head, path=path):
                        self.assertNotIn('pathuser', out)

    def test_a_drive_path_glued_to_a_shared_unix_path_stays_hidden(self):
        for head in ('/srv/data/AI' + 'za' + 'Sy9x' * 8 + 'abc-', '/srv/data/' + GHP + '-'):
            with self.subTest(head):
                self.assertNotIn('pathuser', sharing.portable(self.root, 'see ' + head + 'd:\\work\\pathuser\\notes.txt'))

    def test_a_marker_inside_a_shared_path_does_not_leave_its_tail(self):
        for path in ('/home/pathuser/' + GHP + '_x.pathsuffix', '/opt/data-' + PYPI + '.pathsuffix/more', '/srv/' + AWS + '_pathsuffix'):
            with self.subTest(path):
                self.assertNotIn('pathsuffix', sharing.portable(self.root, 'see ' + path + ' now'))


if __name__ == '__main__':
    unittest.main()
