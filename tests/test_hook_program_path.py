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

    def names_of(self, python, prefix=None, base='/usr'):
        """The interpreter in the Claude hooks and in the tool server when ws runs with this Python of the folder."""
        with mock.patch.object(core.sys, 'executable', str(self.bin / python)), mock.patch.object(core.sys, 'prefix', prefix or str(self.bin.parent)), mock.patch.object(core.sys, 'base_prefix', base):
            lines = [line for _, line in self.notes_hooks('claude')]; server = core.mcp_command(self.root)['command']
            names = {core.shlex.split(core.MISSING_WS_GUARD.sub('', line))[0] for line in lines} | {server}
        self.assertEqual(len(names), 1, names); return Path(names.pop())

    def test_in_an_environment_no_line_names_the_version_of_python(self):
        """An environment made with pip starts ws with `python3.12`: the only name in it that is gone after a rebuild with another Python."""
        self.installed()
        for name in ('python3', 'python3.12'): (self.bin / name).symlink_to(PYTHON)
        self.assertEqual(self.names_of('python3.12'), self.bin / 'python3')
        for name in ('python', 'python3'): self.assertEqual(self.names_of(name), self.bin / name)  # these stay: no line changes

    def test_the_version_stays_where_another_name_may_be_another_python(self):
        self.installed(); (self.bin / 'python3.12').symlink_to(PYTHON)
        self.assertEqual(self.names_of('python3.12'), self.bin / 'python3.12')  # no `python3` beside it
        (self.bin / 'python3').write_text('#!/bin/sh\n')
        self.assertEqual(self.names_of('python3.12'), self.bin / 'python3.12')  # another program
        (self.bin / 'python3').unlink(); (self.bin / 'python3').symlink_to(PYTHON)
        self.assertEqual(self.names_of('python3.12', prefix='/usr'), self.bin / 'python3.12')  # no environment: `python3` can become a Python without ws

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


@unittest.skipIf(os.name == 'nt', 'on Windows an environment has no name with a version')
class RebuiltEnvironmentTests(unittest.TestCase):
    """A real environment, set up as pip does it, and rebuilt at the same place with another Python: only the name with the version is another one."""

    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix='rebuilt-')).resolve(); self.addCleanup(rmtree_owned, self.base, self.base); isolate_home(self, self.base)
        patch = mock.patch.dict(os.environ); patch.start(); self.addCleanup(patch.stop); os.environ.pop('PYTHONPATH', None)  # scripts/test-parallel sets it: ws would come from this checkout
        self.env = self.base / 'env'; subprocess.run([PYTHON, '-m', 'venv', '--without-pip', '--symlinks', str(self.env)], check=True, capture_output=True); self.bin = self.env / 'bin'
        real = (self.bin / 'python3').resolve(); (self.bin / 'python3').unlink(); (self.bin / 'python3').symlink_to(real)  # started as python3.12, venv links python3 to that name, which goes now
        for name in self.bin.glob('python3.*'): name.unlink()
        site, = self.env.glob('lib/python3*/site-packages'); package = site / 'ws'; leave = shutil.ignore_patterns('__pycache__')
        shutil.copytree(core.KIT / 'ws', package, ignore=leave); shutil.copy(core.KIT / 'kit.json', package / 'kit.json')
        for name in ('bin', 'mcp', 'template', 'packs', 'skills', 'rules'): shutil.copytree(core.KIT / name, package / name, ignore=leave)
        self.install('python3.77'); self.repo = self.base / 'app'; self.repo.mkdir()
        for args in (('init', '-q', '-b', 'main'), ('config', 'user.name', 'T'), ('config', 'user.email', 't@example.invalid'), ('commit', '-q', '--allow-empty', '-m', 'x')):
            subprocess.run(['git', '-C', str(self.repo), *args], check=True, capture_output=True)
        self.ws('start', '--yes', '--no-import', '--assistants', 'claude,codex'); self.ws('remember', 'Money is integer cents')

    def install(self, python):
        for name in self.bin.glob('python3.*'): name.unlink()
        (self.bin / python).symlink_to('python3')
        for name, start in (('ws', 'from ws.cli import main'), ('ai-dev-workspace', 'from ws.cli import mcp_main as main')):
            (self.bin / name).write_text(f'#!{self.bin / python}\nimport sys\n{start}\nif __name__ == "__main__":\n    sys.exit(main())\n', encoding='utf-8'); (self.bin / name).chmod(0o755)

    def ws(self, *args):
        run = subprocess.run([str(self.bin / 'ws'), *args], cwd=self.repo, input='', capture_output=True, encoding='utf-8')
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr); return run.stdout + run.stderr

    def files(self): return {name: (self.repo / name).read_bytes() for name in ('.claude/settings.local.json', '.codex/hooks.json', '.mcp.json', '.codex/config.toml', '.claude/rules/ai-dev-workspace.md')}

    def all_start(self):
        """Every written hook ends well, the session starts bring the notes, and both tool servers answer."""
        for file in ('.claude/settings.local.json', '.codex/hooks.json'):
            for event, line in commands(json.loads((self.repo / file).read_text(encoding='utf-8'))['hooks']):
                with self.subTest(file=file, event=event):
                    run = subprocess.run(['/bin/sh', '-c', line], cwd=self.repo, input=json.dumps({'hook_event_name': event, 'session_id': 's', 'cwd': str(self.repo)}), capture_output=True, encoding='utf-8')
                    self.assertEqual(run.returncode, 0, run.stderr)
                    if event == 'SessionStart': self.assertIn('Money is integer cents', run.stdout)
        entry = json.loads((self.repo / '.mcp.json').read_text(encoding='utf-8'))['mcpServers']['ai-dev-workspace']; toml = (self.repo / '.codex/config.toml').read_text(encoding='utf-8')
        ask = json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2024-11-05', 'capabilities': {}, 'clientInfo': {'name': 't', 'version': '1'}}}) + '\n'
        self.assertIn(json.dumps(entry['command']), toml)  # Codex starts the same one
        self.assertTrue(Path(entry['command']).exists(), entry['command'])
        self.assertIn('ai-dev-workspace', subprocess.run([entry['command'], *entry['args']], cwd=self.repo, input=ask, capture_output=True, encoding='utf-8').stdout)

    def test_everything_starts_after_a_rebuild_and_a_new_start_changes_nothing(self):
        self.all_start(); before = self.files(); self.install('python3.88'); self.all_start()
        self.assertNotIn('Refresh', self.ws('start', '--yes', '--no-import')); self.assertEqual(self.files(), before)

    def test_a_line_with_the_version_is_replaced_once(self):
        after = self.files(); old, new = str(self.bin / 'python3.77').encode(), str(self.bin / 'python3').encode()
        self.assertFalse([name for name in after if old in after[name]])
        for name in after: (self.repo / name).write_bytes(after[name].replace(new, old))  # as the version before wrote them
        link = self.repo / repo_setup.LINK; state = json.loads(link.read_text(encoding='utf-8'))
        for name, data in self.files().items():
            if name in state['files']: state['files'][name]['sha'] = core.hashlib.sha256(data).hexdigest()
        link.write_text(json.dumps(state), encoding='utf-8'); self.assertNotEqual(self.files(), after)
        self.assertIn('Refresh', self.ws('start', '--yes', '--no-import')); self.assertEqual(self.files(), after)
        self.assertNotIn('Refresh', self.ws('start', '--yes', '--no-import')); self.assertEqual(self.files(), after)


#               the environment is rebuilt with another Python | no `python3` in the PATH of the assistant | a `python3` there that is too old
STARTS = {'pipx': (True, True, True), 'uv tool': (True, True, True), 'own environment': (True, True, True),
          'pip install --user': (False, True, True),  # its Python has a version in its name and its site-packages too: `ws start` again
          'source checkout': (True, False, False)}  # its lines say `python3`, as in 0.4.2


@unittest.skipIf(os.name == 'nt', 'hooks of other shapes, see test_hook_missing_ws')
class InstallationTableTests(unittest.TestCase):
    """Each way to install ws, and what can happen to Python afterwards: which hooks still start, and that none stops a prompt."""
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix='ws-layouts-')).resolve(); self.addCleanup(rmtree_owned, self.base, self.base); isolate_home(self, self.base)
        self.root = self.base / 'notes'; self.root.mkdir(); (self.root / 'workspace.json').write_text('{}')
        self.none = self.base / 'none'; self.none.mkdir(); self.old = self.base / 'old'; self.old.mkdir(); self.now = self.base / 'now'; self.now.mkdir()
        self.program(self.old / 'python3', '#!/bin/sh\nexit 1\n'); (self.now / 'python3').symlink_to(PYTHON)

    def program(self, file, text): file.parent.mkdir(parents=True, exist_ok=True); file.write_text(text); file.chmod(0o755)

    def pythons(self, bin, *names):
        bin.mkdir(parents=True, exist_ok=True)
        for file in bin.glob('python*'): file.unlink()
        for name in names: (bin / name).symlink_to(PYTHON)

    def install(self, layout):
        """(the packaged kit or checkout, the Python that runs ws, its prefix, what a new Python does to the files)."""
        home = self.base / layout.replace(' ', '-'); said = 'print("ws ran")\n'
        if layout == 'source checkout':
            for name in ('bin/ws', 'mcp/server.py'): self.program(home / name, '#!/usr/bin/env python3\n' + said)
            return home, PYTHON, sys.prefix, lambda: None
        kit = home / 'lib/python3.12/site-packages/ws'
        for name in ('bin/ws', 'mcp/server.py'): self.program(kit / name, '#!/usr/bin/env python3\n' + said)
        bin = home / 'bin'
        if layout == 'pip install --user': self.pythons(bin, 'python3.12')
        else:
            self.pythons(bin, 'python', 'python3', 'python3.12')
            for name in ('ws', 'ai-dev-workspace'): self.program(bin / name, f'#!{bin / "python"}\n# from ws.cli import main\n' + said)
        def rebuilt(): self.pythons(bin, *(('python3.13',) if layout == 'pip install --user' else ('python', 'python3', 'python3.13'))); (home / 'lib/python3.12').rename(home / 'lib/python3.13')
        return kit, str(bin / {'pipx': 'python', 'uv tool': 'python3'}.get(layout, 'python3.12')), '/usr' if layout == 'pip install --user' else str(home), rebuilt

    def test_no_line_of_this_version_counts_as_old(self):
        """Else every `ws start` writes the hooks again: it asks each time, and takes back what somebody changed by hand."""
        project = self.base / 'app'; files = {'codex': '.codex/hooks.json', 'cursor': '.cursor/hooks.json', 'gemini': '.gemini/settings.json', 'claude': '.claude/settings.local.json'}
        for layout in STARTS:
            kit, python, prefix, _ = self.install(layout)
            with self.subTest(layout), mock.patch.dict(os.environ, SHELL='/bin/sh'), mock.patch.object(core, 'PACKAGED', layout != 'source checkout'), mock.patch.object(core, 'KIT', kit), \
                    mock.patch.object(core.sys, 'executable', python), mock.patch.object(core.sys, 'prefix', prefix), mock.patch.object(core.sys, 'base_prefix', '/usr'):
                for client, name in files.items(): (project / name).parent.mkdir(parents=True, exist_ok=True); (project / name).write_text(json.dumps(core.memory_hooks(self.root, client)), encoding='utf-8')
                with mock.patch.object(repo_setup, 'load', return_value={'files': dict.fromkeys(files.values())}): self.assertFalse(repo_setup._outdated_here(project))

    def test_which_hooks_start_after_a_change_of_python(self):
        for layout, works in STARTS.items():
            kit, python, prefix, rebuilt = self.install(layout)
            with mock.patch.dict(os.environ, SHELL='/bin/sh'), mock.patch.object(core, 'PACKAGED', layout != 'source checkout'), mock.patch.object(core, 'KIT', kit), \
                    mock.patch.object(core.sys, 'executable', python), mock.patch.object(core.sys, 'prefix', prefix), mock.patch.object(core.sys, 'base_prefix', '/usr'):
                hooks = {client: commands(core.memory_hooks(self.root, client)['hooks']) for client in ('claude', 'codex', 'cursor', 'gemini')}; server = core.mcp_command(self.root)
                before = [core.command_line([core.python_command() if layout == 'source checkout' else python, str(kit / 'bin/ws')])]
            for event, line in hooks['codex']:  # each line differs from the one of 0.4.2, so Codex asks for approval once, as the change list says
                self.assertFalse(line.startswith(before[0]) and '||' not in line, line)
            # In this order: the rebuild comes last and stays.
            for path, answer, change in ((self.none, works[1], None), (self.old, works[2], None), (self.now, True, None), (self.now, works[0], rebuilt)):
                if change: change()
                for client, lines in hooks.items():
                    for event, line in lines:
                        with self.subTest(layout, path=path.name, rebuilt=bool(change), client=client, event=event):
                            run = subprocess.run(['/bin/sh', '-c', line], input='', capture_output=True, text=True, env={'PATH': str(path)})
                            self.assertEqual((run.returncode, run.stdout) == (0, 'ws ran\n'), answer, (line, run)); self.assertNotEqual(run.returncode, 2, line)
                            if not answer and (client, event) == ('codex', 'SessionStart'): self.assertIn('notes were not loaded', run.stdout)
                with self.subTest(layout, path=path.name, rebuilt=bool(change), what='tool server'):
                    found = shutil.which(server['command'], path=str(path)); run = found and subprocess.run([found, *server['args']], input='', capture_output=True, text=True, env={'PATH': str(path)})
                    self.assertEqual(bool(run) and run.stdout == 'ws ran\n', answer, server)


if __name__ == '__main__':
    unittest.main()
