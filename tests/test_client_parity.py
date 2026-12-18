"""Every mechanism the kit installs has a Claude Code form, a Codex form or a recorded gap in docs/CLIENT-PARITY.md."""
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ws import core, plugin_runtime, repo

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / 'docs/CLIENT-PARITY.md'
CLIENTS = ('claude', 'codex')
COMPONENTS = ('hooks', 'mcpServers', 'skills', 'rules', 'agents', 'commands', 'lspServers', 'outputStyles', 'apps')
HOOK_WORD = re.compile(r'\s"?([a-z][a-z-]*)"? --hook\b')  # Windows quotes every argument: "guard" --hook
FIX = 'Add or fix the row in docs/CLIENT-PARITY.md: name the form, or write "Gap: <why, and what covers it>".'


def rows():
    """Table rows keyed by the backticked id in the first cell: {'claude': cell, 'codex': cell}."""
    found = {}
    for line in DOC.read_text(encoding='utf-8').splitlines():
        cells = [c.strip() for c in re.split(r'(?<!\\)\|', line.strip())[1:-1]]
        match = re.match(r'`([a-z]+:[\w.-]+)`', cells[0]) if len(cells) >= 4 else None
        if match: found[match.group(1)] = {'claude': cells[1], 'codex': cells[2]}
    return found


def is_gap(cell):
    return cell.startswith('Gap:')


def hook_mechanisms():
    """{ws hook command: {client: events}} from the plugin hook files and the repo hooks ws start writes (every hook pack on)."""
    found = {}
    def add(command, client, event): found.setdefault(command, {}).setdefault(client, set()).add(event)
    for client in CLIENTS:
        for event in json.loads((ROOT / f'hooks/{client}-hooks.json').read_text(encoding='utf-8'))['hooks']:
            add(plugin_runtime.EVENTS[event], client, event)
    with tempfile.TemporaryDirectory() as tmp, mock.patch.object(core, 'needs_encoded_launcher', return_value=False):
        root = Path(tmp)
        (root / 'workspace.json').write_text(json.dumps({'packs': list(core.HOOK_PACKS)}), encoding='utf-8')
        for client in CLIENTS:
            hooks = {event: list(groups) for event, groups in core.memory_hooks(root, client)['hooks'].items()}
            for event, groups in core.pack_hooks(root, client).items(): hooks.setdefault(event, []).extend(groups)
            for event, groups in hooks.items():
                for group in groups:
                    for hook in group.get('hooks', [group]):
                        command = HOOK_WORD.search(hook['command'])
                        if command is None: raise AssertionError(f'Cannot read the ws command of a {client} {event} hook: {hook["command"]}')
                        add(command.group(1), client, event)
    return found


def plugin_components():
    """{component key: clients whose plugin ships it}; Claude lists its skills in the marketplace entry."""
    claude = set(json.loads((ROOT / '.claude-plugin/plugin.json').read_text(encoding='utf-8')))
    marketplace = json.loads((ROOT / '.claude-plugin/marketplace.json').read_text(encoding='utf-8'))
    claude |= {key for entry in marketplace.get('plugins', []) for key in entry}
    codex = set(json.loads((ROOT / '.codex-plugin/plugin.json').read_text(encoding='utf-8')))
    return {key: {c for c, keys in (('claude', claude), ('codex', codex)) if key in keys} for key in COMPONENTS if key in claude | codex}


class ClientParityTests(unittest.TestCase):
    def setUp(self):
        self.rows = rows()

    def test_every_row_names_a_form_or_a_gap(self):
        self.assertGreater(len(self.rows), 5)
        for name, cells in self.rows.items():
            for client in CLIENTS:
                with self.subTest(row=name, client=client):
                    cell = cells[client]
                    self.assertTrue(cell and cell not in ('-', 'none', 'n/a'), f'{name}: empty {client} cell. {FIX}')
                    if is_gap(cell): self.assertGreater(len(cell), len('Gap: ') + 10, f'{name}: a gap needs its reason. {FIX}')

    def test_every_hook_names_its_events_or_a_gap(self):
        for command, clients in hook_mechanisms().items():
            name = 'hook:' + command
            with self.subTest(row=name):
                self.assertIn(name, self.rows, f'The {command} hook has no row. {FIX}')
                for client in CLIENTS:
                    cell = self.rows[name][client]
                    if clients.get(client):
                        self.assertFalse(is_gap(cell), f'{name}: {client} has this hook ({sorted(clients[client])}); the row still says gap. {FIX}')
                        for event in clients[client]: self.assertIn(f'`{event}`', cell, f'{name}: the {client} cell must name `{event}`. {FIX}')
                    else:
                        self.assertTrue(is_gap(cell), f'{name}: {client} has no such hook; record a gap. {FIX}')

    def test_every_plugin_component_has_a_form_or_a_gap(self):
        for key, clients in plugin_components().items():
            name = 'plugin:' + key
            with self.subTest(row=name):
                self.assertIn(name, self.rows, f'The plugin component {key} has no row. {FIX}')
                for client in CLIENTS:
                    self.assertEqual(is_gap(self.rows[name][client]), client not in clients, f'{name}: the {client} cell does not match its plugin manifest. {FIX}')

    def test_repo_rows_name_files_ws_start_tracks(self):
        tracked = set(repo.FILES)
        for name, cells in self.rows.items():
            if not name.startswith('repo:'): continue
            for client in CLIENTS:
                if is_gap(cells[client]): continue
                path = re.search(r'`([^`]+)`', cells[client])  # a repo cell starts with the file ws start writes
                with self.subTest(row=name, client=client):
                    self.assertIsNotNone(path, f'{name}: the {client} cell must start with the file name in backticks. {FIX}')
                    self.assertIn(path.group(1), tracked, f'{name}: {path.group(1)} is not a file ws start writes (ws/repo.py FILES). {FIX}')

    def test_no_stale_rows(self):
        hooks, components = hook_mechanisms(), plugin_components()
        for name in self.rows:
            kind, _, key = name.partition(':')
            with self.subTest(row=name):
                if kind == 'hook': self.assertIn(key, hooks, f'{name}: no client installs this hook any more; remove the row.')
                if kind == 'plugin': self.assertIn(key, components, f'{name}: no plugin ships this component any more; remove the row.')


if __name__ == '__main__':
    unittest.main()
