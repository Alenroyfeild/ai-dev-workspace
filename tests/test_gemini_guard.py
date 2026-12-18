"""Gemini CLI BeforeTool guard; payload shape from geminicli.com/docs/hooks/reference and /docs/reference/tools. No Gemini process."""
import json
import shlex

from test_ws import Base
from ws import core, guards, packs

SECRET = 'sk-' + 'synthetic1234567890' * 3


def call(tool, args, cwd=None):
    return guards.hook({'hook_event_name': 'BeforeTool', 'tool_name': tool, 'tool_input': args, 'cwd': cwd}, client='gemini')


class GeminiGuardTests(Base):
    def test_denies_risky_shell_commands_and_secret_writes(self):
        for command in ('git push -f origin main', 'git push --force', 'git reset --hard', 'rm -rf ~'):
            with self.subTest(command=command):
                result = call('run_shell_command', {'command': command, 'description': 'x'}, str(self.root))
                self.assertEqual(result['decision'], 'deny', result); self.assertIn('ws guards', result['reason'])
        for tool, args in (('write_file', {'file_path': 'app.py', 'content': SECRET}),
                           ('replace', {'file_path': 'app.py', 'old_string': 'a', 'new_string': SECRET})):
            with self.subTest(tool=tool):
                self.assertEqual(call(tool, args, str(self.root))['decision'], 'deny')

    def test_allows_harmless_and_unknown_calls(self):
        self.assertEqual(call('run_shell_command', {'command': 'git status'}), {'decision': 'allow'})
        self.assertEqual(call('write_file', {'file_path': 'a.txt', 'content': 'public'}), {'decision': 'allow'})
        self.assertEqual(call('read_file', {'command': 'git push -f'}), {'decision': 'allow'})  # not a tool the matcher selects
        for payload in ({}, {'tool_name': 'run_shell_command'}, {'tool_name': 'run_shell_command', 'tool_input': 'git push -f'}, [], None, 'x'):
            with self.subTest(payload=payload):
                self.assertEqual(guards.hook(payload, client='gemini'), {'decision': 'allow'} if isinstance(payload, dict) else {})

    def test_connect_adds_before_tool_only_with_guards_and_removes_it(self):
        target = self.root / '.gemini/settings.json'
        core.connect(self.root, 'gemini')
        self.assertNotIn('BeforeTool', json.loads(target.read_text())['hooks'])
        core.pack_add(self.root, 'guards'); core.connect(self.root, 'gemini')
        group = json.loads(target.read_text())['hooks']['BeforeTool'][0]
        self.assertEqual(group['matcher'], 'run_shell_command|write_file|replace')
        handler = group['hooks'][0]
        self.assertEqual((handler['type'], handler['timeout']), ('command', 10000))
        self.assertEqual(shlex.split(handler['command'])[-4:], ['guard', '--hook', '--client', 'gemini'])
        before = target.read_bytes(); core.connect(self.root, 'gemini')
        self.assertEqual(target.read_bytes(), before)
        data = json.loads(before); user = {'type': 'command', 'command': 'echo user-hook'}
        data['hooks']['BeforeTool'].append({'hooks': [user]}); target.write_text(json.dumps(data))
        packs.remove(self.root, 'guards'); core.connect(self.root, 'gemini')
        self.assertEqual(json.loads(target.read_text())['hooks']['BeforeTool'], [{'hooks': [user]}])
        self.assertIn('SessionStart', json.loads(target.read_text())['hooks'])
        data = json.loads(target.read_text()); data['hooks']['BeforeTool'] = []; target.write_text(json.dumps(data))
        core.connect(self.root, 'gemini'); self.assertNotIn('BeforeTool', json.loads(target.read_text())['hooks'])


GUARD = {'matcher': 'run_shell_command|write_file|replace', 'hooks': [{'type': 'command', 'command': 'ws guard --hook'}]}


class GeminiHookFileProtectionTests(Base):
    def setUp(self):
        super().setUp()
        (self.root / '.gemini').mkdir(exist_ok=True)
        self.path = self.root / '.gemini/settings.json'
        self.before = json.dumps({'mcpServers': {}, 'hooks': {'BeforeTool': [GUARD]}}, indent=2)
        self.path.write_text(self.before)

    def write(self, data):
        return call('write_file', {'file_path': '.gemini/settings.json', 'content': json.dumps(data)}, str(self.root))['decision']

    def test_dropping_or_narrowing_the_guard_is_denied(self):
        self.assertEqual(self.write({'hooks': {}}), 'deny')
        self.assertEqual(self.write({'hooks': {'BeforeTool': []}}), 'deny')
        narrow = {'matcher': 'write_file', 'hooks': GUARD['hooks']}
        self.assertEqual(self.write({'hooks': {'BeforeTool': [narrow]}}), 'deny')
        edit = {'file_path': '.gemini/settings.json', 'old_string': 'ws guard --hook', 'new_string': 'true'}
        self.assertEqual(call('replace', edit, str(self.root))['decision'], 'deny')

    def test_keeping_the_guard_or_unrelated_edits_is_allowed(self):
        self.assertEqual(self.write({'mcpServers': {'x': {}}, 'hooks': {'BeforeTool': [GUARD]}}), 'allow')
        edit = {'file_path': '.gemini/settings.json', 'old_string': '"mcpServers": {}', 'new_string': '"mcpServers": {"a": {}}'}
        self.assertEqual(call('replace', edit, str(self.root))['decision'], 'allow')

    def test_claude_behaviour_unchanged(self):
        (self.root / '.claude').mkdir(exist_ok=True)
        (self.root / '.claude/settings.json').write_text(json.dumps({'hooks': {'PreToolUse': [{'matcher': 'Bash', 'hooks': [{'type': 'command', 'command': 'ws guard --hook'}]}]}}))
        self.assertTrue(guards.reason('Write', {'file_path': '.claude/settings.json', 'content': '{}'}, str(self.root)))

    def test_moving_the_guard_to_the_wrong_event_key_is_denied_both_ways(self):
        self.assertEqual(self.write({'hooks': {'PreToolUse': [GUARD]}}), 'deny')
        (self.root / '.claude').mkdir(exist_ok=True)
        claude = {'hooks': {'PreToolUse': [GUARD]}}
        (self.root / '.claude/settings.json').write_text(json.dumps(claude))
        moved = json.dumps({'hooks': {'BeforeTool': [GUARD]}})
        self.assertTrue(guards.reason('Write', {'file_path': '.claude/settings.json', 'content': moved}, str(self.root)))
        self.assertFalse(guards.reason('Write', {'file_path': '.claude/settings.json', 'content': json.dumps(claude)}, str(self.root)))

    def test_gemini_hooks_config_switches_are_denied(self):
        base = {'hooks': {'BeforeTool': [GUARD]}}
        self.assertEqual(self.write(dict(base, hooksConfig={'enabled': False})), 'deny')
        self.assertEqual(self.write(dict(base, hooksConfig={'disabled': ['ws guard --hook']})), 'deny')
        self.assertEqual(self.write(dict(base, hooksConfig={'enabled': True, 'disabled': ['other'], 'notifications': False})), 'allow')
