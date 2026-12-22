"""First-run failure hints do not change an existing workspace or create an unintended one."""
import errno
import os
import shlex
import unittest
from pathlib import Path
from unittest import mock

import test_start


class StartPathErrorsTests(unittest.TestCase):
    setUp = test_start.StartTests.setUp
    start = test_start.StartTests.start
    start_ok = test_start.StartTests.start_ok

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

    def link(self, at, target):
        try:
            at.symlink_to(target, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest('directory symlinks unavailable')

    def snapshot(self):
        top = Path(self.tmp.name)
        return sorted((str(p.relative_to(top)), p.is_symlink(), p.is_file() and p.read_bytes()) for p in top.rglob('*'))

    def refused(self, workspace):
        before = self.snapshot()
        code, _, err = self.start('--yes', '--assistants', 'claude', '--workspace', str(workspace))
        self.assertEqual(code, 2, err)
        self.assertEqual(len(err.strip().splitlines()), 1, err)
        self.assertIn('ws start --workspace "NEW-WORKSPACE-PATH"', err)
        self.assertEqual(self.snapshot(), before)
        return err

    def follow_retry(self, err):
        command = err.split('`')[1].replace('NEW-WORKSPACE-PATH', str(Path(self.tmp.name) / 'new workspace'))
        with mock.patch('builtins.input', return_value='y') as asked:  # the printed command asks before applying
            self.start_ok(*shlex.split(command.replace(os.sep, '/'))[2:])
        asked.assert_called_once()

    def test_dangling_link_above_explicit_workspace_is_refused_and_both_recoveries_work(self):
        top = Path(self.tmp.name)
        self.link(top / 'linked', top / 'absent disk')
        for case in ('retry', 'create'):
            with self.subTest(case=case):
                err = self.refused(top / 'linked' / 'memory')
                self.assertIn('broken link', err)
                if case == 'retry':
                    self.follow_retry(err)
                    self.start_ok('--undo', '--yes')
                else:
                    (top / 'absent disk').mkdir()
                    self.start_ok('--yes', '--assistants', 'claude', '--workspace', str(top / 'linked' / 'memory'))
                    self.assertTrue((top / 'absent disk' / 'memory' / 'workspace.json').is_file())

    def test_creating_the_folder_a_workspace_link_names_then_retrying_works(self):
        top = Path(self.tmp.name)
        self.link(top / 'memory', top / 'absent')
        self.assertIn('create the folder', self.refused(top / 'memory'))
        (top / 'absent').mkdir()
        self.start_ok('--yes', '--assistants', 'claude', '--workspace', str(top / 'memory'))
        self.assertTrue((top / 'absent' / 'workspace.json').is_file())

    def test_unusable_workspace_argument_is_one_line_and_writes_nothing(self):
        top = Path(self.tmp.name)
        self.link(top / 'one', top / 'two')
        self.link(top / 'two', top / 'one')
        cases = [top / 'one' / 'memory', top / 'one']
        if os.name != 'nt':  # Windows guesses a sibling profile folder instead of failing
            cases.append('~nosuchuser_x/w')
        for workspace in cases:
            with self.subTest(workspace=str(workspace)):
                err = self.refused(workspace)
                self.follow_retry(err)
                self.start_ok('--undo', '--yes')

    @unittest.skipIf(os.name == 'nt', 'Windows guesses a sibling profile folder instead of failing')
    def test_unusable_workspace_argument_on_a_started_repo_is_one_line(self):
        self.start_ok('--yes')
        code, _, err = self.start('--yes', '--workspace', '~nosuchuser_x/w')
        self.assertEqual(code, 2, err)
        self.assertEqual(len(err.strip().splitlines()), 1, err)
        self.assertIn('Retry without --workspace', err)

    def test_an_empty_folder_is_announced_as_new_memory_and_a_missing_one_is_not(self):
        top = Path(self.tmp.name).resolve()
        empty = top / 'empty memory'
        empty.mkdir()
        shown = str(empty).replace(os.sep, '/')
        tail = 'If you expected saved work there, stop and check that its disk is connected.'
        args = ('--assistants', 'claude', '--workspace', str(empty))
        _, _, preview = self.start_ok('--dry-run', *args)
        self.assertIn(f'{shown} is empty: this creates a NEW memory. {tail}\n', preview)
        _, out, preview = self.start_ok('--yes', *args)
        self.assertIn(f'{shown} is empty: this creates a NEW memory. {tail}\n', preview)
        self.assertIn(f'{empty} was empty, so this is a NEW memory. {tail}\n', out)
        _, out, preview = self.start_ok('--yes', *args)  # set up already: nothing is new
        self.assertNotIn('NEW memory', out + preview)
        self.start_ok('--undo', '--yes')
        _, out, preview = self.start_ok('--yes', '--assistants', 'claude', '--workspace', str(top / 'missing'))
        self.assertNotIn('NEW memory', out + preview)
