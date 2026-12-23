import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_start
from ws import core


class OneTimeCopyTests(unittest.TestCase):
    """`uvx` and `pipx run` keep their copy of ws in a cache that is cleared: a hook that points there is dead later."""
    setUp = test_start.StartTests.setUp
    start = test_start.StartTests.start

    def test_start_from_a_one_time_copy_writes_nothing_and_says_how_to_install(self):
        with mock.patch.object(core, 'one_time_copy', return_value=True):
            code, out, err = self.start('--yes', '--no-import')
            self.assertEqual(code, 2, out + err)
            self.assertIn('uv tool install ai-dev-workspace', err)
            self.assertIn('pipx install ai-dev-workspace', err)
            self.assertFalse((self.repo / '.ws-start.json').exists())
            self.assertFalse((self.home / '.ai-dev-workspace').exists())
            code, out, err = self.start('--dry-run', '--no-import')  # looking is fine
            self.assertEqual(code, 0, err)
            self.assertIn('uv tool install ai-dev-workspace', err)
        code, out, err = self.start('--yes', '--no-import')
        self.assertEqual(code, 0, err)
        self.assertNotIn('one-time copy', err)
        with mock.patch.object(core, 'one_time_copy', return_value=True):  # undo must work from anywhere
            code, out, err = self.start('--undo', '--yes')
            self.assertEqual(code, 0, err)
            self.assertFalse((self.repo / '.ws-start.json').exists())

    def test_which_folders_are_one_time_copies(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, metadata, expected in (
                    ('.cache/uv/archive-v0/RL_jnaN5YJnCfYGY', None, True), ('.cache/uv/environments-v2/1f0c', None, True),
                    ('.cache/uv/builds-v0/.tmpAb12', None, True), ('.local/share/uv/tools/ai-dev-workspace', 'uv-receipt.toml', False),
                    ('.cache/pipx/0123456789abcde', 'pipx_metadata.json', True), ('.local/pipx/.cache/0123456789abcde', 'pipx_metadata.json', True),
                    ('.local/pipx/venvs/ai-dev-workspace', 'pipx_metadata.json', False), ('Library/Caches/pipx/0123456789abcde', None, True),
                    ('.local/share/pipx/venvs/ai-dev-workspace', 'pipx_metadata.json', False), ('.ws', None, False), ('usr', None, False)):
                with self.subTest(name=name):
                    folder = Path(tmp) / name
                    folder.mkdir(parents=True)
                    if metadata: (folder / metadata).write_text('{}', encoding='utf-8')
                    self.assertIs(core.one_time_copy(folder), expected)
