import json
import os
import unittest
from pathlib import Path
from unittest import mock
import test_start
from ws import core, repo

NAME = '.claude/settings.local.json'


class PreviewOwnHooksTests(unittest.TestCase):
    setUp = test_start.StartTests.setUp
    start = test_start.StartTests.start

    def commands(self, *args, kit=None, python='python3', windows=False):
        """The "command" lines of the two clients' hook files as `ws start --dry-run --diff` shows them."""
        with mock.patch.object(core, 'KIT', kit or core.KIT), mock.patch.object(core, 'python_command', lambda: python), mock.patch.object(core, 'WINDOWS', windows):
            code, _, err = self.start('--dry-run', '--diff', '--assistants', 'claude,codex', *args)
        self.assertEqual(code, 0, err)
        lines = [line for line in err.splitlines() if '"command": ' in line and ('hook' in line or 'REDACTED' in line or 'EncodedCommand' in line)]
        self.assertEqual(len(lines), 8, err)  # four events per client
        return lines

    def assert_readable(self, lines):
        for line in lines:
            self.assertNotIn('[REDACTED]', line)
            self.assertNotIn('[user-edited]', line)
            self.assertIn('--workspace-root', line)

    def test_posix_hooks_are_readable(self):
        self.assert_readable(self.commands())

    @unittest.skipIf(os.name == 'nt', 'needs a symlink')
    def test_posix_hooks_with_spaces_in_the_paths_are_readable(self):
        kit = Path(self.tmp.name) / 'my tools'; kit.symlink_to(core.KIT)
        lines = self.commands(kit=kit, python='/opt/My Py/bin/python3')
        self.assert_readable(lines)
        self.assertIn("my tools/bin/ws'", lines[0])

    def test_windows_hooks_are_readable(self):
        for python in ('C:\\Py\\python.exe', 'C:\\Program Files\\Py\\python.exe'):  # the second one takes Claude's encoded launcher
            with self.subTest(python):
                lines = self.commands(python=python, windows=True)
                self.assert_readable(lines)

    def test_older_quoted_hooks_of_this_kit_are_readable(self):
        root = Path('/tmp/my memory')
        old = core.memory_hooks(root, 'claude')
        for entries in old['hooks'].values():
            for hook in entries[0]['hooks']: hook['command'] = core.MISSING_WS_GUARD.sub('', hook['command'])  # 0.4.1 had no tail
        diff = repo.wiring_diff(NAME, json.dumps(old).encode(), b'{}', root=root)
        self.assertNotIn('[REDACTED]', diff)
        self.assertNotIn('[user-edited]', diff)

    def test_user_strings_stay_hidden(self):
        root = Path('/tmp/my memory')
        ours = core.memory_hooks(root, 'claude')['hooks']['Stop'][0]['hooks'][0]['command']
        mine = [ours + ' --token OWN1', ours.replace(' nudge ', ' nudge OWN2 '), 'curl -H "Token: OWN3" https://x/ws ',
                'API=OWN4 ' + ours, ours + '; echo OWN5']
        data = {'env': {'PLAIN': 'OWN6'}, 'hooks': {'Stop': [{'hooks': [{'type': 'command', 'command': c} for c in mine]
                                                              + [{'type': 'command', 'command': ours, 'note': 'OWN7'}]}]}}
        diff = repo.wiring_diff(NAME, json.dumps(data).encode(), b'{}', root=root)
        for secret in range(1, 8):
            self.assertNotIn('OWN%d' % secret, diff)
        self.assertIn(json.dumps(ours), diff)


if __name__ == '__main__':
    unittest.main()
