"""ws start keeps a leading UTF-8 BOM on user JSON client files it merges into; ws undo restores the bytes."""
import json
import unittest

from test_damaged_client_files import ClientFilesCase

BOM = b'\xef\xbb\xbf'
FILES = ('.claude/settings.local.json', '.mcp.json')


class StartKeepsBomTests(ClientFilesCase):
    def seed(self, bom):
        originals = {}
        for name in FILES:
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            raw = (BOM if bom else b'') + json.dumps({'userKey': name}, indent=2).encode() + b'\n'
            path.write_bytes(raw)
            originals[name] = raw
        return originals

    def start(self):
        result = self.ws('start', '--yes', '--assistants', 'claude')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_bom_file_keeps_its_bom_after_start(self):
        self.seed(True)
        self.start()
        for name in FILES:
            raw = (self.repo / name).read_bytes()
            self.assertTrue(raw.startswith(BOM), name + ' lost its BOM')
            self.assertFalse(raw.startswith(BOM + BOM), name)
            data = json.loads(raw.decode('utf-8-sig'))
            self.assertEqual(data['userKey'], name)
            self.assertNotEqual(set(data), {'userKey'}, name + ' was not merged into')

    def test_file_without_bom_stays_without_one(self):
        self.seed(False)
        self.start()
        for name in FILES:
            raw = (self.repo / name).read_bytes()
            self.assertFalse(raw.startswith(BOM), name)
            self.assertNotEqual(set(json.loads(raw)), {'userKey'}, name)

    def test_undo_after_start_restores_the_original_bytes(self):
        for bom in (True, False):
            originals = self.seed(bom)
            self.start()
            result = self.ws('start', '--undo')
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            for name in FILES:
                self.assertEqual((self.repo / name).read_bytes(), originals[name], name)


if __name__ == '__main__':
    unittest.main()
