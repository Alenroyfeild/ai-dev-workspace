"""Contracts for the repo's Claude subagent definitions in .claude/agents/."""
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AGENTS = ROOT / '.claude' / 'agents'
WRITE_TOOLS = {'Edit', 'Write', 'NotebookEdit', 'Bash'}
EXPECTED = {'ws-explorer': 'explorer', 'ws-reviewer': 'reviewer', 'ws-builder': 'worker'}
READ_ONLY = {'ws-explorer', 'ws-reviewer'}
GUARD = ROOT / '.claude' / 'hooks' / 'agent_memory_only.py'
FORBIDDEN_WRITE_STEPS = ('git commit', 'git push', 'gh')


def parse(path):
    text = path.read_text(encoding='utf-8')
    match = re.match(r'---\n(.*?)\n---\n(.*)', text, re.S)
    if not match:
        raise AssertionError(f'{path.name}: missing front matter')
    fields, last = {}, None
    for line in match.group(1).splitlines():
        if line.startswith((' ', '-')) and last:  # nested YAML (hooks): keep it as raw text under its key
            fields[last] += '\n' + line
            continue
        key, sep, value = line.partition(':')
        if not sep or not key.strip():
            raise AssertionError(f'{path.name}: bad front matter line {line!r}')
        last = key.strip()
        fields[last] = value.strip()
    return fields, match.group(2)


def tools(value):
    return {t.strip() for t in value.split(',') if t.strip()}


class AgentDefinitionTests(unittest.TestCase):
    def setUp(self):
        self.files = sorted(AGENTS.glob('*.md'))
        self.parsed = {p.stem: parse(p) for p in self.files}

    def test_expected_agents_exist_and_name_matches_file(self):
        self.assertEqual(set(self.parsed), set(EXPECTED))
        for stem, (fields, body) in self.parsed.items():
            with self.subTest(agent=stem):
                self.assertEqual(fields.get('name'), stem)
                self.assertTrue(fields.get('description'))
                self.assertLess(len(fields['description']), 300, 'keep descriptions short; they load every session')
                self.assertIn('tools', fields, 'list tools explicitly so the agent does not inherit all of them')
                self.assertTrue(body.strip())

    def test_agents_map_to_ws_routing_roles(self):
        roles = json.loads((ROOT / 'template' / 'routing.json').read_text())['_ws_managed']['roles']
        for stem, role in EXPECTED.items():
            with self.subTest(agent=stem):
                self.assertIn(role, roles)
                self.assertIn(f'`{role}` role', self.parsed[stem][1])

    def test_read_only_agents_cannot_write(self):
        for stem in READ_ONLY:
            with self.subTest(agent=stem):
                fields = self.parsed[stem][0]
                self.assertFalse(tools(fields['tools']) & WRITE_TOOLS)
                self.assertNotEqual(fields.get('permissionMode'), 'bypassPermissions')

    def test_agent_memory_is_local_and_guarded(self):
        for stem in READ_ONLY:
            with self.subTest(agent=stem):
                fields, body = self.parsed[stem]
                self.assertEqual(fields.get('memory'), 'local', 'project memory would be committed to a public repo')
                self.assertNotIn('hooks', fields, 'front-matter hooks stop some setups from loading the agent; wire them in .claude/settings.json')
                self.assertIn(f'.claude/agent-memory-local/{stem}/', body)
        self.assertEqual(set(self.guard_agents()), READ_ONLY)
        settings = json.loads((ROOT / '.claude' / 'settings.json').read_text(encoding='utf-8'))
        wired = [e for e in settings['hooks']['PreToolUse'] if 'agent_memory_only.py' in json.dumps(e)]
        self.assertEqual(len(wired), 1)
        self.assertEqual(set(wired[0]['matcher'].split('|')), {'Write', 'Edit', 'NotebookEdit'})
        for stem, (fields, _) in self.parsed.items():
            if 'memory' in fields:
                self.assertEqual(fields['memory'], 'local', stem)

    def guard_agents(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('agent_memory_only', GUARD)
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        return module.READ_ONLY_AGENTS

    @unittest.skipUnless(shutil.which('git'), 'git not installed')
    def test_agent_memory_folders_are_git_ignored(self):
        for path in ('.claude/agent-memory-local/ws-explorer/MEMORY.md', '.claude/agent-memory/ws-reviewer/MEMORY.md'):
            with self.subTest(path=path):
                result = subprocess.run(['git', '-C', str(ROOT), 'check-ignore', '-q', '--no-index', path])
                self.assertEqual(result.returncode, 0, f'{path} is not ignored')

    def test_builder_is_isolated_and_never_publishes(self):
        fields, body = self.parsed['ws-builder']
        self.assertEqual(fields.get('isolation'), 'worktree')
        self.assertNotEqual(fields.get('permissionMode'), 'bypassPermissions')
        self.assertIn('Never run', body)
        for step in FORBIDDEN_WRITE_STEPS:
            self.assertIn(f'`{step}', body)

    def test_reviewer_uses_the_ws_delegate_finding_format(self):
        source = (ROOT / 'ws' / 'orchestration.py').read_text()
        self.assertIn('file:line: problem. fix.', source)
        self.assertIn('file:line: problem. fix.', self.parsed['ws-reviewer'][1])
        self.assertIn('only for claims you did not read', self.parsed['ws-reviewer'][1])
        self.assertIn('behavior regressions and breaks of the listed repo rules', self.parsed['ws-reviewer'][1])

    def test_reviewer_is_independent_of_the_author(self):
        body = self.parsed['ws-reviewer'][1]
        self.assertIn('independent', body)
        self.assertIn("Do not trust the author's summary", body)

    def test_agent_docs_list_every_agent(self):
        team = (ROOT / 'docs' / 'AGENT-TEAM.md').read_text()
        glossary = (ROOT / 'docs' / 'GLOSSARY.md').read_text()
        for stem in EXPECTED:
            self.assertIn(f'`{stem}`', team)
        for heading in ('### Keep or revert', '### Protected benchmark files', '### Loop protocol template'):
            self.assertIn(heading, team)
        for field in ('May change:', 'Must not change: bench/checks/', 'Budget:', 'Crash or timeout:', 'Stop when:'):
            self.assertIn(field, team)
        for term in ('Agent', 'Lead', 'Orchestrator', 'Harness', 'Subagent', 'Skill', 'Hook', 'MCP server', 'Eval'):
            self.assertIn(f'| {term} |', glossary)



class AgentMemoryGuardTests(unittest.TestCase):
    def setUp(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('agent_memory_only', GUARD)
        self.guard = importlib.util.module_from_spec(spec); spec.loader.exec_module(self.guard)
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.project = Path(self.tmp.name).resolve()
        (self.project / '.claude' / 'agent-memory-local' / 'ws-explorer').mkdir(parents=True)

    def decide(self, agent, tool_input, raw=None):
        event = {'tool_name': 'Write', 'tool_input': tool_input}
        if agent is not None: event['agent_type'] = agent
        stdin = io.StringIO(raw if raw is not None else json.dumps(event))
        stderr = io.StringIO()
        import contextlib
        with contextlib.redirect_stderr(stderr):
            code = self.guard.main(stdin, {'CLAUDE_PROJECT_DIR': str(self.project)})
        return code, stderr.getvalue()

    def test_main_session_and_other_agents_are_not_limited(self):
        for agent in (None, '', 'ws-builder', 'Explore'):
            with self.subTest(agent=agent):
                self.assertEqual(self.decide(agent, {'file_path': 'ws/core.py'})[0], 0)

    def test_allows_writes_inside_own_memory_folder(self):
        for target in ('.claude/agent-memory-local/ws-explorer/MEMORY.md',
                       str(self.project / '.claude/agent-memory-local/ws-explorer/notes/paths.md')):
            with self.subTest(target=target):
                self.assertEqual(self.decide('ws-explorer', {'file_path': target})[0], 0)

    def test_blocks_writes_anywhere_else(self):
        for target in ('ws/core.py', str(self.project / 'AGENTS.md'),
                       '.claude/agent-memory-local/ws-reviewer/MEMORY.md',
                       '.claude/agent-memory-local/ws-explorer/../../agents/ws-explorer.md',
                       '.claude/agent-memory-local/ws-explorer-evil/MEMORY.md'):
            with self.subTest(target=target):
                code, message = self.decide('ws-explorer', {'file_path': target})
                self.assertEqual(code, 2)
                self.assertIn('read-only', message)
        self.assertEqual(self.decide('ws-explorer', {'notebook_path': 'nb.ipynb'})[0], 2)

    @unittest.skipIf(os.name == 'nt', 'symlinks need extra rights on Windows')
    def test_blocks_symlink_escape_from_memory_folder(self):
        link = self.project / '.claude' / 'agent-memory-local' / 'ws-explorer' / 'out'
        link.symlink_to(self.project, target_is_directory=True)
        self.assertEqual(self.decide('ws-explorer', {'file_path': str(link / 'AGENTS.md')})[0], 2)

    def test_fails_closed_on_bad_input(self):
        self.assertEqual(self.decide('ws-explorer', None, raw='{not json')[0], 2)
        self.assertEqual(self.decide('ws-explorer', {})[0], 2)
        self.assertEqual(self.decide('ws-reviewer', {'file_path': '.claude/agent-memory-local/ws-explorer/M.md'})[0], 2)


if __name__ == '__main__':
    unittest.main()
