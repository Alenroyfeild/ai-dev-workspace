"""Instructions shipped to assistants stay free of emphasis boosters.

Anthropic's "Unhobbling agent harnesses" (December 2026) measured all-caps
boosters and "double-check" rituals raising cost with no accuracy gain on
current models. This guards every instruction file the kit installs or loads.
"""
import re
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]

BOOSTER = re.compile(r'\b(MUST|MUST NOT|CRITICAL|IMPORTANT|NEVER|ALWAYS|MANDATORY)\b')
RITUAL = re.compile(r'double[- ]check', re.IGNORECASE)


def instruction_files(root=KIT):
    patterns = (
        'template/AGENTS.md',
        'template/CLAUDE.md',
        'rules/*.mdc',
        'skills/*/SKILL.md',
        'packs/*/AGENTS.snippet.md',
        '.claude/agents/*.md',
    )
    files = []
    for pattern in patterns:
        files.extend(sorted(root.glob(pattern)))
    return files


def style_problems(text):
    problems = []
    for number, line in enumerate(text.splitlines(), 1):
        for match in BOOSTER.finditer(line):
            problems.append(f'{number}: all-caps booster {match.group(0)!r}')
        if RITUAL.search(line):
            problems.append(f'{number}: "double-check" ritual')
    return problems


class InstructionStyleTests(unittest.TestCase):
    def test_glob_finds_every_kind_of_instruction_file(self):
        names = {p.relative_to(KIT).as_posix() for p in instruction_files()}
        for expected in ('template/AGENTS.md', 'rules/ai-dev-workspace.mdc',
                         'skills/thinkbeforeact/SKILL.md',
                         'packs/behavior/AGENTS.snippet.md',
                         '.claude/agents/ws-reviewer.md'):
            self.assertIn(expected, names)

    def test_shipped_instructions_have_no_boosters_or_rituals(self):
        found = {}
        for path in instruction_files():
            problems = style_problems(path.read_text(encoding='utf-8'))
            if problems:
                found[path.relative_to(KIT).as_posix()] = problems
        self.assertEqual(found, {}, 'Write these in plain case and state the reason instead; '
                         'see docs/AGENT-TEAM.md "Harness rules".')

    def test_checker_flags_boosters_and_rituals(self):
        self.assertEqual(len(style_problems('You MUST run tests.\nIMPORTANT: stop.')), 2)
        self.assertEqual(len(style_problems('Double-check the output.')), 1)
        self.assertEqual(style_problems('Run the MCP server and check the API once.'), [])
        self.assertEqual(style_problems('You must not push.'), [])


if __name__ == '__main__':
    unittest.main()
