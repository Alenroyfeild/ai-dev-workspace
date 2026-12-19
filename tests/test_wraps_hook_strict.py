import tempfile
import time
import unittest
from pathlib import Path
from ws import upgrade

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
