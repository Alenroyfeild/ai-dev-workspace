"""ws start keeps every leading UTF-8 BOM of a user JSON client file it merges into; ws undo restores the bytes."""
import json
import unittest

from test_damaged_client_files import ClientFilesCase

BOM = b'\xef\xbb\xbf'
FILES = ('.claude/settings.local.json', '.mcp.json')


class StartKeepsBomRunTests(ClientFilesCase):
    def seed(self, count):
        originals = {}
        for name in FILES:
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            raw = BOM * count + json.dumps({'userKey': name}, indent=2).encode() + b'\n'
            path.write_bytes(raw)
            originals[name] = raw
        return originals

    def start(self):
        result = self.ws('start', '--yes', '--assistants', 'claude')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_two_boms_are_both_kept_after_start(self):
        self.seed(2)
        self.start()
        for name in FILES:
            raw = (self.repo / name).read_bytes()
            self.assertTrue(raw.startswith(BOM * 2) and not raw.startswith(BOM * 3), name)
            self.assertEqual(json.loads(raw.decode('utf-8-sig').lstrip('﻿'))['userKey'], name)

    def test_undo_after_start_restores_two_boms(self):
        originals = self.seed(2)
        self.start()
        result = self.ws('start', '--undo')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for name in FILES:
            self.assertEqual((self.repo / name).read_bytes(), originals[name], name)


if __name__ == '__main__':
    unittest.main()
