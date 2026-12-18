import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_ws import Base
from ws import core, guards, repo as repo_setup

KIT = Path(__file__).resolve().parents[1]
LAUNCH = 'sh ./bin/ws-python ./bin/ws-plugin --client cursor'
# stop and subagentStop plugin hooks run from the workspace root, not the plugin folder, so they name the plugin root.
# One single-quoted word for sh: no inner double quotes and nothing the outer shell (sh or PowerShell) expands; empty IFS keeps a root with spaces whole.
ROOTED = "sh -c 'set -f; IFS=; exec sh ${CURSOR_PLUGIN_ROOT:-.}/bin/ws-python ${CURSOR_PLUGIN_ROOT:-.}/bin/ws-plugin --client cursor'"
FROM_WORKSPACE = ('stop', 'subagentStop')


def stop_command():
    return load('hooks/cursor-hooks.json')['hooks']['stop'][0]['command']


def load(path):
    return json.loads((KIT / path).read_text(encoding='utf-8'))


CURSOR_DESC = (
    'Local Markdown memory that Claude Code and Codex share; Cursor is fixture-tested (CI) in preview: a short brief at session start, '
    'saved decisions and dead ends, checkpoints, search and opt-in safety guards. '
    'Inactive until you run ws start in a repo.'
)


class CursorPluginTests(Base):
    def test_manifest_matches_the_kit(self):
        manifest = load('.cursor-plugin/plugin.json')
        claude = load('.claude-plugin/plugin.json')
        self.assertEqual(manifest['version'], core.kit_meta()['version'])  # a release bump must not miss the Cursor manifest
        self.assertRegex(manifest['name'], r'^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$')
        for key in ('name', 'homepage', 'repository', 'license', 'author'):
            self.assertEqual(manifest[key], claude[key], key)
        self.assertEqual(manifest['description'], CURSOR_DESC)
        self.assertEqual(manifest['description'], claude['description'].replace('Claude Code and Codex share', 'Claude Code and Codex share; Cursor is fixture-tested (CI) in preview'))
        self.assertEqual((manifest['rules'], manifest['skills'], manifest['hooks']), ('./rules/', './skills/', './hooks/cursor-hooks.json'))
        self.assertEqual(manifest['mcpServers']['ai-dev-workspace']['args'], ['${CURSOR_PLUGIN_ROOT}/mcp/server.py', '--plugin'])
        entry = load('.cursor-plugin/marketplace.json')['plugins'][0]
        self.assertEqual(entry['description'], CURSOR_DESC)
        self.assertEqual((entry['name'], entry['source'], entry['version']), (manifest['name'], './', manifest['version']))
        self.assertTrue(load('.cursor-plugin/marketplace.json')['owner']['name'])
        for path in manifest['rules'], manifest['skills']:  # paths stay inside the plugin
            self.assertTrue(path.startswith('./') and '..' not in path)

    def test_hooks_are_the_ws_start_events_plus_the_guard(self):
        data = load('hooks/cursor-hooks.json')
        self.assertEqual(data['version'], 1)
        self.assertEqual(set(data['hooks']), set(core.memory_hooks(self.root, 'cursor')['hooks']) | {'beforeSubmitPrompt', 'preToolUse'})
        for event, entries in data['hooks'].items():
            self.assertEqual(entries[0]['command'], ROOTED if event in FROM_WORKSPACE else LAUNCH, event)  # Cursor entries are flat, not nested like Claude and Codex

    @unittest.skipIf(os.name == 'nt' or not shutil.which('sh'), 'runs the hook command through POSIX sh')
    def test_stop_hook_command_runs_from_the_workspace_root(self):
        payload = json.dumps({'hook_event_name': 'stop', 'workspace_roots': []})
        for event, entries in load('hooks/cursor-hooks.json')['hooks'].items():
            if event not in FROM_WORKSPACE: continue
            with self.subTest(event), tempfile.TemporaryDirectory() as workspace:  # the folder Cursor opened, not the plugin
                env = dict(os.environ, HOME=workspace, USERPROFILE=workspace, WS_OFFLINE='1', CURSOR_PLUGIN_ROOT=str(KIT))
                result = subprocess.run(['sh', '-c', entries[0]['command']], cwd=workspace, env=env, input=payload, capture_output=True, text=True, timeout=60)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout or '{}'), {}, result.stdout)

    def _stub_plugin(self, parent):
        # A plugin copy whose launcher only reports which file it was given and with which arguments.
        bin_dir = Path(parent) / 'bin'; bin_dir.mkdir(parents=True)
        (bin_dir / 'ws-python').write_text('#!/bin/sh\nprintf "%s\\n" "$0" "$@"\n')
        (bin_dir / 'ws-plugin').write_text('')
        return bin_dir.parent

    def _rooted_args(self, root):
        return [str(root / 'bin/ws-python'), str(root / 'bin/ws-plugin'), '--client', 'cursor']

    @unittest.skipIf(os.name == 'nt' or not shutil.which('sh'), 'runs the hook command through POSIX sh')
    def test_stop_hook_keeps_a_plugin_root_with_spaces_quotes_and_globs_whole(self):
        for name in ('with space', "it's [a-z]* here", 'plain'):
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as workspace:
                root = self._stub_plugin(Path(tmp) / name)
                env = dict(os.environ, CURSOR_PLUGIN_ROOT=str(root))
                result = subprocess.run(['sh', '-c', stop_command()], cwd=workspace, env=env, capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.splitlines(), self._rooted_args(root))

    @unittest.skipIf(os.name == 'nt' or not shutil.which('sh'), 'runs the hook command through POSIX sh')
    def test_stop_hook_falls_back_to_the_plugin_folder_when_the_root_is_unset(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._stub_plugin(Path(tmp) / 'with space')
            for value in (None, ''):
                env = {k: v for k, v in os.environ.items() if k != 'CURSOR_PLUGIN_ROOT'}
                if value is not None: env['CURSOR_PLUGIN_ROOT'] = value
                result = subprocess.run(['sh', '-c', stop_command()], cwd=root, env=env, capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.splitlines(), ['./bin/ws-python', './bin/ws-plugin', '--client', 'cursor'])

    @unittest.skipUnless(os.name == 'nt' and shutil.which('powershell') and shutil.which('sh'), 'Windows CI only: needs PowerShell and Git sh')
    def test_stop_hook_command_survives_powershell(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as workspace:
            root = self._stub_plugin(Path(tmp) / 'First Last')
            env = dict(os.environ, CURSOR_PLUGIN_ROOT=str(root))
            result = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', stop_command()], cwd=workspace, env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)
            lines = [line.replace('\\', '/').lower() for line in result.stdout.splitlines()]  # MSYS sh may echo either slash
            self.assertEqual(lines, [a.replace('\\', '/').lower() for a in self._rooted_args(root)], result.stderr)

    def test_shipped_rule_is_the_generator_output(self):
        # So the plugin rule cannot drift from the text ws start writes into .cursor/rules.
        self.assertEqual((KIT / 'rules/ai-dev-workspace.mdc').read_text(encoding='utf-8'), repo_setup.plugin_cursor_rule())
        text = repo_setup.plugin_cursor_rule()
        self.assertTrue(text.startswith('---\ndescription: '))
        self.assertIn('\nalwaysApply: true\n---\n', text)
        self.assertIn(repo_setup.memory_instructions('X', 'ws'), text.replace(repo_setup.plugin_where(), 'X'))
        self.assertNotRegex(text, r'/Users/|/home/|[A-Z]:\\')

    def test_ws_start_rule_uses_the_same_instruction_text(self):
        command = core.command_line([core.python_command(), str(core.KIT / 'bin/ws'), '--workspace-root', str(self.root)])
        repo = self.root.parent / 'r'; repo.mkdir()
        import subprocess
        subprocess.run(['git', 'init', '-q', str(repo)], check=True)
        desired = repo_setup.render(repo, self.root, ['cursor'], lambda name: None)
        self.assertEqual(desired['.cursor/rules/ws-current-task.mdc'].decode(),
                         '---\nalwaysApply: true\n---\n' + repo_setup.memory_instructions(self.root, command))

    def test_cursor_guard_dialect(self):
        deny = guards.hook({'tool_name': 'Shell', 'tool_input': {'command': 'rm -rf ~'}}, client='cursor')
        self.assertEqual(deny['permission'], 'deny')
        self.assertIn('ws guards', deny['user_message']); self.assertEqual(deny['user_message'], deny['agent_message'])
        # Cursor blocks a permission hook that prints something it cannot read, so an allow must be explicit.
        self.assertEqual(guards.hook({'tool_name': 'Shell', 'tool_input': {'command': 'ls'}}, client='cursor'), {'permission': 'allow'})
        self.assertEqual(guards.hook('not a payload', client='cursor'), {'permission': 'allow'})

    def test_no_default_hooks_file_and_each_manifest_names_its_own(self):
        self.assertFalse((KIT / 'hooks/hooks.json').exists())
        self.assertEqual(load('.cursor-plugin/plugin.json')['hooks'], './hooks/cursor-hooks.json')
        self.assertEqual(load('.codex-plugin/plugin.json')['hooks'], './hooks/codex-hooks.json')
        self.assertEqual(load('.claude-plugin/plugin.json')['hooks'], './hooks/claude-hooks.json')

    def test_other_manifests_are_untouched_by_the_cursor_files(self):
        self.assertEqual(load('.claude-plugin/plugin.json')['mcpServers']['ai-dev-workspace']['args'], ['${CLAUDE_PLUGIN_ROOT}/mcp/server.py', '--plugin'])
        self.assertNotIn('cursor', json.dumps(load('.codex-plugin/plugin.json')).lower())
        self.assertNotIn('CURSOR_PLUGIN_ROOT', json.dumps(load('hooks/claude-hooks.json')) + json.dumps(load('hooks/codex-hooks.json')))


if __name__ == '__main__':
    unittest.main()
