"""A repo can keep its hooks after ws is uninstalled: Claude Code blocks on exit 2, so Claude's hooks must not give it then."""
import io
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock
from test_ws import Base
from ws import core, repo as repo_setup, upgrade


def commands(data):
    return [h['command'] for groups in data['hooks'].values() for g in groups for h in g.get('hooks', [g])]


class HookLauncherTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / 'mem'; self.root.mkdir()
        (self.root / 'workspace.json').write_text(json.dumps({'packs': ['guards', 'discipline', 'digest']}))

    def generated(self, client, kit):
        with mock.patch.object(core, 'KIT', kit):
            return commands(core.memory_hooks(self.root, client)) + commands({'hooks': core.pack_hooks(self.root, client)})

    @unittest.skipIf(os.name == 'nt', 'needs /bin/sh')
    def test_missing_ws_never_exits_2_and_an_installed_ws_keeps_its_exit_code(self):
        kit = self.base / "a kit's folder"; (kit / 'bin').mkdir(parents=True)
        hooks = self.generated('claude', kit)
        self.assertEqual(len(hooks), 7)
        run = lambda command: subprocess.run(['/bin/sh', '-c', command], input='payload', capture_output=True, text=True)
        for command in hooks:  # ws is gone: a warning (1), never a block (2)
            self.assertEqual(run(command).returncode, 1, command)
        for code in (0, 1, 2, 3):  # ws is there: its own answer, its stdin and its output pass through
            (kit / 'bin/ws').write_text(f'import sys\nprint(sys.stdin.read())\nsys.exit({code})\n')
            for command in hooks:
                result = run(command)
                self.assertEqual((result.returncode, result.stdout), (code, 'payload\n'), command)

    def test_only_claude_commands_change(self):
        with mock.patch.object(core, 'WINDOWS', False), mock.patch.object(core, 'python_command', return_value='python3'), \
                mock.patch.object(core, 'KIT', Path('/kit')):
            root = core.command_line([str(self.root)])
            for client in ('codex', 'cursor'):
                hooks = commands(core.memory_hooks(self.root, client)) + commands({'hooks': core.pack_hooks(self.root, client)})
                subs = ['brief --hook', 'nudge --hook', 'nudge --hook'] + (['nudge --hook'] if client == 'cursor' else []) + ['paste --hook']
                if client == 'codex': subs += ['guard --hook', 'discipline --hook', 'digest-hint --hook']
                # Byte for byte: Codex asks the user to trust a hook again when its definition changes.
                base = Path('/kit/bin/ws')
                self.assertEqual(hooks, [f'python3 {base} --workspace-root {root} {sub} --client {client}' for sub in subs])

    def test_guarded_command_is_still_recognized_as_ws_own(self):
        for command in self.generated('claude', core.KIT):
            self.assertIsNotNone(repo_setup._ws_hook_parts(command), command)
            if 'discipline' not in command and 'digest-hint' not in command and ' guard ' not in command:
                self.assertTrue(upgrade.managed_command(command), command)
        self.assertFalse(upgrade.managed_command(self.generated('claude', core.KIT)[0] + ' && echo mine'))


class OldHookRefreshTests(Base):
    def start(self, repo):
        cwd = os.getcwd(); os.chdir(repo)
        try:
            with mock.patch('ws.setup.detect', return_value=[]), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                repo_setup.start(yes=True)
        finally: os.chdir(cwd)

    def test_ws_start_rewrites_an_old_claude_hook_and_leaves_codex_bytes(self):
        repo = self.root.parent / 'app'; repo.mkdir()
        subprocess.run(['git', '-C', str(repo), 'init', '-q'], check=True)
        with mock.patch.object(core, 'hook_command', lambda arguments, suffix, client: core.command_line(arguments + suffix)):
            self.start(repo)  # what an older ws wrote: the same command without the guard, same kit version
        claude, codex = repo / '.claude/settings.local.json', repo / '.codex/hooks.json'
        self.assertNotIn('exit 1', claude.read_text())
        before = codex.read_bytes()
        self.start(repo)
        for command in commands(json.loads(claude.read_text())):
            self.assertRegex(command, core.MISSING_WS_GUARD)
        self.assertEqual(len(commands(json.loads(claude.read_text()))), 4)  # replaced, not added beside the old ones
        self.assertEqual(codex.read_bytes(), before)
        after = claude.read_bytes()
        self.start(repo)
        self.assertEqual(claude.read_bytes(), after)
