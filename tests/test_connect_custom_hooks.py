import json
from types import MappingProxyType
from test_ws import Base
from ws import core, upgrade


class ConnectCustomHookTests(Base):
    """`ws connect` must not add our reminder beside a user wrapper that already runs it, in each client's own hook schema."""
    CASES = MappingProxyType({'codex': ('.codex/hooks.json', 'UserPromptSubmit', 'paste', True), 'cursor': ('.cursor/hooks.json', 'beforeSubmitPrompt', 'paste', False),
             'vscode': ('.github/hooks/ai-dev-workspace.json', 'Stop', 'nudge', False), 'antigravity': ('.agents/hooks.json', 'SessionStart', 'brief', False)})

    def commands(self, path, event):
        out = []
        for g in json.loads(path.read_text())['hooks'][event]:
            out += [h['command'] for h in g.get('hooks', [g])]
        return out

    def test_wrapper_stays_the_only_reminder(self):
        for client, (name, event, sub, nested) in self.CASES.items():
            with self.subTest(client=client):
                (self.root / 'wrap.sh').write_text(f'#!/bin/sh\nexec python3 /k/bin/ws {sub} --hook --client {client}\n')
                core.connect(self.root, client)
                path = self.root / name; data = json.loads(path.read_text())
                mine = {'type': 'command', 'command': 'sh wrap.sh'}
                data['hooks'][event] = [{'hooks': [mine]} if nested else mine]
                path.write_text(json.dumps(data, indent=2) + '\n')
                result = core.connect(self.root, client)
                self.assertEqual(self.commands(path, event), ['sh wrap.sh'], result)
                self.assertFalse(path.with_name(path.name + '.ws-new').exists())

    def test_no_wrapper_still_gets_ours(self):
        core.connect(self.root, 'codex')
        path = self.root / '.codex/hooks.json'; data = json.loads(path.read_text())
        data['hooks']['UserPromptSubmit'] = [{'hooks': [{'type': 'command', 'command': 'echo hi'}]}]
        path.write_text(json.dumps(data, indent=2) + '\n')
        core.connect(self.root, 'codex')
        commands = self.commands(path, 'UserPromptSubmit')
        self.assertEqual(commands[0], 'echo hi'); self.assertTrue(any('paste --hook' in c for c in commands[1:]))

    def test_guard_lookalike_never_suppresses_our_guard(self):
        want = {'hooks': {'PreToolUse': [{'hooks': [{'type': 'command', 'command': 'python3 /k/bin/ws --workspace-root /w guard --hook --client codex'}]}]}}
        for command in ('true # ws guard --hook', 'echo "ws guard --hook"'):
            old = json.dumps({'hooks': {'PreToolUse': [{'hooks': [{'type': 'command', 'command': command}]}]}})
            merged = upgrade.hooks(old, json.dumps(want), allow_new=('PreToolUse',), root=str(self.root))
            self.assertTrue(merged is None or any('guard --hook --client codex' in c and c != command for c in
                                                  (h['command'] for g in json.loads(merged)['hooks']['PreToolUse'] for h in g['hooks'])), merged)
        old = json.dumps({'hooks': {}})
        self.assertIn('guard --hook', upgrade.hooks(old, json.dumps(want), allow_new=('PreToolUse',), root=str(self.root)))

    def test_upgrade_keeps_the_wrapper_the_only_reminder(self):
        (self.root / 'wrap.sh').write_text('#!/bin/sh\nexec python3 /k/bin/ws paste --hook --client codex\n')
        core.connect(self.root, 'codex')
        path = self.root / '.codex/hooks.json'; data = json.loads(path.read_text())
        data['hooks']['UserPromptSubmit'] = [{'hooks': [{'type': 'command', 'command': 'sh wrap.sh'}]}]
        path.write_text(json.dumps(data, indent=2) + '\n')
        for dry in (True, False):
            upgrade.upgrade(self.root, dry_run=dry)
            self.assertEqual(self.commands(path, 'UserPromptSubmit'), ['sh wrap.sh'])
            self.assertEqual(list(self.root.glob('.codex/*.ws-new*')), [])
