import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock
from ws import core, repo, upgrade

NUDGE = 'python3 /k/bin/ws --workspace-root /w nudge --hook'
POSITIVE = ('ws nudge --hook', '/k/bin/ws nudge --hook', 'ws-python -m ws nudge --hook', 'python3 -m ws nudge --hook',
            'python3 /k/bin/ws --workspace-root /r nudge --hook', 'exec ws nudge --hook', 'env WS_ROOT=/r ws nudge --hook',
            'command ws nudge --hook', 'true && ws nudge --hook', 'true; ws nudge --hook', 'x | ws nudge --hook',
            'ws nudge --hook --client codex', 'ws nudge --hook  # trailing note', '# note\nws nudge --hook', 'FOO=1 exec ws nudge --hook', 'ws.exe nudge --hook', 'C:/k/bin/ws.exe --workspace-root C:/r nudge --hook')
NEGATIVE = ('echo "do ws nudge --hook sometime"', "echo 'ws nudge --hook'", 'if false; then ws nudge --hook; fi',
            'python3 ws.py nudge --hook', 'true # ws nudge --hook', '# ws nudge --hook', 'echo ws nudge --hook | cat',
            'ws brief --hook', 'ws guard --hook', 'mws nudge --hook', 'python3 /k/ws.py nudge --hook', 'node ws nudge --hook', 'echo "unbalanced')


class WrapsHookStrictTests(unittest.TestCase):
    def test_commands(self):
        for command in POSITIVE:
            with self.subTest(command=command): self.assertTrue(upgrade._wraps_hook(command, NUDGE))
        for command in NEGATIVE:
            with self.subTest(command=command): self.assertFalse(upgrade._wraps_hook(command, NUDGE))

    def test_huge_command_is_refused_quickly(self):
        start = time.monotonic()
        self.assertFalse(upgrade._wraps_hook('ws nudge --hook ' + 'a' * (2 * 1024 * 1024), NUDGE))
        self.assertLess(time.monotonic() - start, 1)

    def test_huge_command_with_root_is_refused_quickly(self):
        start = time.monotonic()
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(upgrade._wraps_hook('sh s.sh ' + 'a' * (2 * 1024 * 1024), NUDGE, tmp))
        self.assertLess(time.monotonic() - start, 1)

    def test_scripts_follow_the_same_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            for body, expected in (('exec ws paste --hook --client codex\n', True), ('echo "ws paste --hook"\n', False),
                                   ('python3 ws.py paste --hook\n', False), ('true # ws paste --hook\n', False)):
                (root / 's.sh').write_text(body)
                with self.subTest(body=body):
                    self.assertEqual(upgrade._wraps_hook('sh s.sh', 'x ws paste --hook --client codex', str(root)), expected)


class WindowsLauncherTests(unittest.TestCase):
    """On Windows a path that cmd or PowerShell would change (a space in the Python path, %, $) is written as an encoded PowerShell command."""
    def setUp(self):
        patch = mock.patch.object(core, 'WINDOWS', True); patch.start(); self.addCleanup(patch.stop)

    @staticmethod
    def encoded(*tail):
        return core.encoded_hook_command(['C:\\First Last\\python.exe', 'C:\\k\\bin\\ws', '--workspace-root', 'C:\\w', *tail])

    def test_a_wrapper_of_the_user_is_seen_beside_our_encoded_command(self):
        for command in ('ws nudge --hook', 'ws.exe nudge --hook --client claude', 'cd C:/r && ws nudge --hook', 'python C:/k/bin/ws nudge --hook'):
            with self.subTest(command=command): self.assertTrue(upgrade._wraps_hook(command, self.encoded('nudge', '--hook')))

    def test_our_encoded_command_inside_a_wrapper_is_seen(self):
        self.assertTrue(upgrade._wraps_hook('cd C:/r && ' + self.encoded('nudge', '--hook'), self.encoded('nudge', '--hook')))
        self.assertTrue(upgrade._wraps_hook('cd C:/r && ' + self.encoded('nudge', '--hook'), NUDGE))

    def test_only_the_same_reminder_counts_and_never_a_guard(self):
        self.assertFalse(upgrade._wraps_hook('ws brief --hook', self.encoded('nudge', '--hook')))
        self.assertFalse(upgrade._wraps_hook('echo "ws nudge --hook"', self.encoded('nudge', '--hook')))
        self.assertFalse(upgrade._wraps_hook('ws guard --hook', self.encoded('guard', '--hook')))
        self.assertFalse(upgrade._wraps_hook(self.encoded('brief', '--hook'), self.encoded('nudge', '--hook')))

    def test_another_encoded_command_is_not_read(self):
        ours = self.encoded('nudge', '--hook')
        for other in (ours[:-8], ours + ' extra', ours.replace('-NoProfile ', ''), 'powershell.exe -EncodedCommand bm8='):
            with self.subTest(other=other[:60]): self.assertFalse(upgrade._wraps_hook('ws nudge --hook', other)); self.assertFalse(upgrade._wraps_hook(other, NUDGE))

    def test_start_and_upgrade_add_no_second_reminder(self):
        wrapper = {'hooks': {'Stop': [{'hooks': [{'type': 'command', 'command': 'cd C:/r && ws nudge --hook'}]}]}}
        generated = {'hooks': {'Stop': [{'hooks': [{'type': 'command', 'command': self.encoded('nudge', '--hook')}]}]}}
        data = json.loads(json.dumps(wrapper))
        self.assertFalse(repo._merge_hooks(data, generated, 'settings.local.json', 'C:/r')); self.assertEqual(data, wrapper)
        old = json.dumps(wrapper); self.assertEqual(upgrade.hooks(old, json.dumps(generated), allow_new=('Stop',)), old)
