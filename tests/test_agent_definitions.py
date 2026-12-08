"""Contracts for the repo's Claude subagent definitions in .claude/agents/."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AGENTS = ROOT / '.claude' / 'agents'
WRITE_TOOLS = {'Edit', 'Write', 'NotebookEdit', 'Bash'}
EXPECTED = {'ws-explorer': 'explorer', 'ws-reviewer': 'reviewer', 'ws-builder': 'worker'}
READ_ONLY = {'ws-explorer', 'ws-reviewer'}
FORBIDDEN_WRITE_STEPS = ('git commit', 'git push', 'gh')


def parse(path):
    text = path.read_text(encoding='utf-8')
    match = re.match(r'---\n(.*?)\n---\n(.*)', text, re.S)
    if not match:
        raise AssertionError(f'{path.name}: missing front matter')
    fields = {}
    for line in match.group(1).splitlines():
        key, sep, value = line.partition(':')
        if not sep or not key.strip():
            raise AssertionError(f'{path.name}: bad front matter line {line!r}')
        fields[key.strip()] = value.strip()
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

    def test_builder_is_isolated_and_never_publishes(self):
        fields, body = self.parsed['ws-builder']
        self.assertEqual(fields.get('isolation'), 'worktree')
        self.assertNotEqual(fields.get('permissionMode'), 'bypassPermissions')
        self.assertIn('Never run', body)
        for step in FORBIDDEN_WRITE_STEPS:
            self.assertIn(f'`{step}', body)

    def test_reviewer_uses_the_ws_delegate_finding_format(self):
        source = (ROOT / 'ws' / 'orchestration.py').read_text()
        self.assertIn('UNVERIFIED file:line: problem. fix.', source)
        self.assertIn('UNVERIFIED file:line: problem. fix.', self.parsed['ws-reviewer'][1])

    def test_reviewer_is_independent_of_the_author(self):
        body = self.parsed['ws-reviewer'][1]
        self.assertIn('independent', body)
        self.assertIn("Do not trust the author's summary", body)

    def test_agent_docs_list_every_agent(self):
        team = (ROOT / 'docs' / 'AGENT-TEAM.md').read_text()
        glossary = (ROOT / 'docs' / 'GLOSSARY.md').read_text()
        for stem in EXPECTED:
            self.assertIn(f'`{stem}`', team)
        for term in ('Agent', 'Lead', 'Orchestrator', 'Harness', 'Subagent', 'Skill', 'Hook', 'MCP server', 'Eval'):
            self.assertIn(f'| {term} |', glossary)


if __name__ == '__main__':
    unittest.main()
