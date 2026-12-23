"""An ordinary update to a new Python moves site-packages: the hooks and the tool server must still start afterwards. And when ws is
really gone, a notes hook must not stop a prompt or keep a turn going (exit 2), while a guard must not become silent."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from testutil import isolate_home, rmtree_owned
from ws import core, repo as repo_setup, upgrade

PYTHON = sys.executable  # some tests replace it
NOTES = ('claude', 'codex', 'cursor', 'gemini', 'vscode', 'antigravity')


def commands(data): return [(event, h['command']) for event, groups in data.items() for g in groups for h in g.get('hooks', [g])]


@unittest.skipIf(os.name == 'nt', 'on Windows site-packages has no version in its path')
class HookProgramPathTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="a kit's ")).resolve(); self.addCleanup(rmtree_owned, self.base, self.base); isolate_home(self, self.base)
        self.root = self.base / 'notes'; self.root.mkdir(); (self.root / 'workspace.json').write_text(json.dumps({'packs': ['guards', 'discipline', 'digest']}))
        self.bin = self.base / 'venv/bin'; self.bin.mkdir(parents=True); self.kit = self.base / 'venv/lib/python3.12/site-packages/ws'; (self.kit / 'bin').mkdir(parents=True)
        (self.bin / 'python').symlink_to(PYTHON)
        for name in ('ws', 'ai-dev-workspace'): self.script(name)

    def script(self, name, code=0):
        """What pip writes next to the Python of an installation."""
        file = self.bin / name
        file.write_text(f'#!{PYTHON}\nimport sys  # {self.bin / "python"}\n# from ws.cli import main\nprint(sys.stdin.read())\nprint("reason", file=sys.stderr)\nsys.exit({code})\n'); file.chmod(0o755)

    def installed(self):
        for patch in (mock.patch.object(core, 'PACKAGED', True), mock.patch.object(core, 'KIT', self.kit), mock.patch.object(core.sys, 'executable', str(self.bin / 'python'))):
            patch.start(); self.addCleanup(patch.stop)

    def notes_hooks(self, client): return commands(core.memory_hooks(self.root, client)['hooks'])

    def run_in(self, shell, command): return subprocess.run([shell, '-c', command], input='payload', capture_output=True, text=True)

    def test_no_line_names_a_folder_with_a_python_version(self):
        self.installed()
        for client in NOTES:
            for event, line in self.notes_hooks(client) + commands(core.pack_hooks(self.root, client)):
                with self.subTest(client=client, event=event): self.assertNotRegex(line, r'python3\.\d+'); self.assertIn(core.command_line([str(self.bin / 'ws')]), line)
        server = core.mcp_command(self.root)
        self.assertEqual(server, {'command': str(self.bin / 'python'), 'args': [str(self.bin / 'ai-dev-workspace'), '--root', str(self.root)]})

    def test_without_the_script_of_this_installation_the_line_is_as_before(self):
        self.installed()
        for what in ('gone', 'of another installation'):
            if what == 'gone': (self.bin / 'ws').unlink()
            else: (self.bin / 'ws').write_text('#!/bin/sh\necho mine\n'); (self.bin / 'ws').chmod(0o755)
            for client in NOTES:
                for event, line in self.notes_hooks(client):
                    with self.subTest(what, client=client, event=event): self.assertTrue(line.startswith(core.command_line([str(self.bin / 'python'), str(self.kit / 'bin/ws')])), line)

    def test_when_ws_is_gone_no_notes_hook_stops_anything(self):
        self.installed(); lines = [(client, *hook) for client in NOTES for hook in self.notes_hooks(client)]; (self.bin / 'ws').unlink()
        without = [(client, *hook) for client in NOTES for hook in self.notes_hooks(client)]  # an installation without a script of its own
        self.assertFalse(set(lines) & set(without)); lines += without
        for client, event, line in lines:
            for shell in filter(None, map(shutil.which, ('sh', 'bash', 'zsh', 'fish'))):
                if client == 'claude' and shell.endswith('fish'): continue  # Claude Code runs its hooks in sh
                with self.subTest(client=client, event=event, shell=shell):
                    run = self.run_in(shell, line); self.assertNotEqual(run.returncode, 2, line)
                    if (client, event) == ('codex', 'SessionStart'):
                        self.assertEqual(run.returncode, 0, run.stderr); said = json.loads(run.stdout)
                        self.assertEqual(list(said), ['systemMessage']); self.assertIn('notes were not loaded', said['systemMessage']); self.assertIn('ws start', said['systemMessage'])

    def test_an_installation_without_a_script_passes_the_answer_through_too(self):
        self.installed(); (self.bin / 'ws').rename(self.kit / 'bin/ws'); (self.kit / 'bin/ws').chmod(0o644)
        for client in NOTES:
            for event, line in self.notes_hooks(client):
                with self.subTest(client=client, event=event):
                    run = self.run_in('/bin/sh', line); self.assertEqual((run.returncode, run.stdout), (0, 'payload\n'), line)
                    self.assertTrue(upgrade.managed_command(line), line); self.assertIsNotNone(repo_setup._ws_hook_parts(line), line)

    def test_when_ws_is_there_its_answer_passes_through(self):
        self.installed()
        for code in (0, 2):
            self.script('ws', code)
            for client in NOTES:
                for event, line in self.notes_hooks(client):
                    if (client, event) == ('codex', 'SessionStart') and code: continue
                    with self.subTest(client=client, event=event, code=code):
                        run = self.run_in('/bin/sh', line); self.assertEqual((run.returncode, run.stdout), (code, 'payload\n'), line)

    def test_a_guard_whose_program_is_gone_is_not_silent(self):
        self.installed(); lines = {client: commands(core.pack_hooks(self.root, client)) for client in ('codex', 'gemini')}; (self.bin / 'ws').unlink()
        for hooks in lines.values():
            for _, line in hooks:
                if ' guard ' in line: self.assertEqual(self.run_in('/bin/sh', line).returncode, 2, line)

    def test_every_line_is_known_as_our_own(self):
        self.installed()
        for client in NOTES:
            for event, line in self.notes_hooks(client):
                with self.subTest(client=client, event=event):
                    parts = repo_setup._ws_hook_parts(line); self.assertEqual(parts[:4], [str(self.bin / 'python'), str(self.bin / 'ws'), '--workspace-root', str(self.root)])
                    self.assertTrue(upgrade.managed_command(line), line); self.assertFalse(upgrade.managed_command(line + ' && echo mine'), line)
                    self.assertEqual(repo_setup._missing_in_hook(line, self.root), '')
        (self.bin / 'ws').unlink()
        self.assertEqual({repo_setup._missing_in_hook(line, self.root) for client in NOTES for _, line in self.notes_hooks(client)}, {str(self.kit / 'bin/ws')})

    def test_a_shell_that_does_not_know_the_tail_gets_the_plain_line(self):
        self.installed()
        for shell, tail in (('/bin/zsh', True), ('/opt/fish', True), ('', True), ('/opt/nu', False)):
            with self.subTest(shell), mock.patch.dict(os.environ, SHELL=shell): self.assertEqual('||' in dict(self.notes_hooks('codex'))['SessionStart'], tail)


@unittest.skipIf(os.name == 'nt', 'needs /bin/sh')
class RealSetupTests(unittest.TestCase):
    """The same with a real setup, started from a copy of this program that is moved away afterwards, as an update does it."""

    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix='moved-kit-')).resolve(); self.addCleanup(rmtree_owned, self.base, self.base); isolate_home(self, self.base)
        self.kit = self.base / "a kit's folder"
        for name in ('bin', 'ws', 'mcp', 'template', 'packs', 'skills', 'rules'): shutil.copytree(core.KIT / name, self.kit / name, ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copy(core.KIT / 'kit.json', self.kit / 'kit.json')
        self.repo = self.base / 'app'; self.repo.mkdir()
        for args in (('init', '-q', '-b', 'main'), ('config', 'user.name', 'T'), ('config', 'user.email', 't@example.invalid'), ('commit', '-q', '--allow-empty', '-m', 'x')):
            subprocess.run(['git', '-C', str(self.repo), *args], check=True, capture_output=True)

    def ws(self, *args, kit=None):
        run = subprocess.run([sys.executable, str((kit or self.kit) / 'bin/ws'), *args], cwd=self.repo, input='', capture_output=True, encoding='utf-8')
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr); return run.stdout + run.stderr

    def outdated(self):
        with mock.patch.object(core, 'KIT', self.kit): return repo_setup._outdated_here(self.repo)

    def lines(self, file): return commands(json.loads((self.repo / file).read_text(encoding='utf-8'))['hooks'])

    def test_brief_and_status_say_that_the_hooks_lost_their_program_and_start_repairs_it(self):
        self.ws('start', '--yes', '--no-import', '--assistants', 'claude,codex'); self.ws('remember', 'Money is integer cents')
        for command in ('brief', 'status'): self.assertNotIn('program that is gone', self.ws(command))
        self.kit.rename(self.base / 'kit-new'); new = self.base / 'kit-new'
        for command in ('brief', 'status'):
            said = self.ws(command, kit=new); self.assertIn('program that is gone', said); self.assertIn('`ws start`', said)
        for event, line in self.lines('.codex/hooks.json'):
            self.assertNotEqual(subprocess.run(['/bin/sh', '-c', line], cwd=self.repo, input='{}', capture_output=True, text=True).returncode, 2, line)
        self.ws('start', '--yes', '--no-import', kit=new)
        for command in ('brief', 'status'): self.assertNotIn('program that is gone', self.ws(command, kit=new))
        self.assertIn('Money is integer cents', self.ws('brief', kit=new))
        self.assertEqual(len(self.lines('.codex/hooks.json')), 4); self.assertEqual(len(self.lines('.claude/settings.local.json')), 4)

    def test_a_second_start_changes_nothing_and_undo_takes_all_lines_out(self):
        self.ws('start', '--yes', '--no-import', '--assistants', 'claude,codex'); before = (self.repo / '.codex/hooks.json').read_bytes()
        said = self.ws('start', '--yes', '--no-import'); self.assertEqual((self.repo / '.codex/hooks.json').read_bytes(), before)
        self.assertFalse(self.outdated()); self.assertNotIn('Refresh', said)
        self.ws('start', '--undo', '--yes'); self.assertFalse((self.repo / '.codex/hooks.json').exists())

    def test_the_lines_of_an_older_version_are_replaced_once(self):
        self.ws('start', '--yes', '--no-import', '--assistants', 'codex'); file = self.repo / '.codex/hooks.json'
        data = json.loads(file.read_text(encoding='utf-8'))
        for groups in data['hooks'].values():
            for group in groups:
                for hook in group['hooks']: hook['command'] = 'python3 ' + re.sub(r" \|\| echo '.*'$", '', hook['command'])
        file.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8'); self.assertTrue(all(line.startswith('python3 ') for _, line in self.lines('.codex/hooks.json')))
        self.ws('start', '--yes', '--no-import'); after = self.lines('.codex/hooks.json')
        self.assertEqual(len(after), 4); self.assertFalse([line for _, line in after if line.startswith('python3 ')])


if __name__ == '__main__':
    unittest.main()
