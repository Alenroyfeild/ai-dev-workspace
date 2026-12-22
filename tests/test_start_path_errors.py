"""First-run failure hints do not change an existing workspace or create an unintended one."""
import errno
import unittest
from unittest import mock

import test_start


class StartPathErrorsTests(unittest.TestCase):
    setUp = test_start.StartTests.setUp
    start = test_start.StartTests.start

    def test_read_only_default_parent_explains_writable_alternative(self):
        failures = (PermissionError(errno.EACCES, 'permission fixture'),
                    OSError(errno.EROFS, 'read-only fixture'))
        for failure in failures:
            with self.subTest(errno=failure.errno), mock.patch('ws.core.init', side_effect=failure):
                code, _, err = self.start('--yes')
                self.assertEqual(code, 2, err)
                self.assertIn('not writable', err)
                self.assertIn('ws start --workspace', err)
                self.assertFalse((self.repo / '.ws-start.json').exists())

    def test_invalid_workspace_config_is_left_unchanged(self):
        root = self.home / '.ai-dev-workspace' / self.repo.name
        root.mkdir(parents=True)
        config = root / 'workspace.json'
        for invalid in (b'{bad json', b'[]', b'{"repos":false}'):
            with self.subTest(config=invalid):
                config.write_bytes(invalid)
                code, _, err = self.start('--yes')
                self.assertEqual(code, 2, err)
                self.assertIn('workspace.json', err)
                self.assertIn('backup', err)
                self.assertIn('ws start --workspace', err)
                self.assertEqual(config.read_bytes(), invalid)
                self.assertFalse((self.repo / '.ws-start.json').exists())

    def test_dangling_default_path_refuses_before_even_previewing(self):
        root = self.home / '.ai-dev-workspace' / self.repo.name
        root.parent.mkdir()
        absent = self.tmp.name + '/unused-fixture'
        try:
            root.symlink_to(absent, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest('directory symlinks unavailable')
        with mock.patch('ws.core.init') as init:
            code, _, err = self.start('--dry-run')
        init.assert_not_called()
        self.assertEqual(code, 2, err)
        self.assertIn('broken link', err)
        self.assertIn('ws start --workspace', err)
        self.assertTrue(root.is_symlink())
        self.assertFalse(root.exists())
        self.assertFalse((self.repo / '.ws-start.json').exists())
