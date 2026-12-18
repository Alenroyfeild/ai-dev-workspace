import re
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
EVALS = KIT / 'evals'
PROMPT_KEYS = {'schema_version', 'name', 'description', 'tags', 'plugins', 'runs', 'expected_outcome',
               'model', 'max_turns', 'timeout_seconds', 'allowed_tools', 'disallowed_tools',
               'append_system_prompt', 'env'}


def frontmatter(path):
    text = path.read_text(encoding='utf-8')
    head = text.split('---\n')[1]  # flat key: value lines only
    return dict(line.split(': ', 1) for line in head.strip().splitlines()), text


def cases():
    return sorted(p.parent for p in EVALS.rglob('prompt.md') if 'results' not in p.parts)


class SkillEvalTests(unittest.TestCase):
    def test_every_case_parses_and_names_an_existing_skill(self):
        skills = {p.parent.name for p in (KIT / 'skills').glob('*/SKILL.md')}
        found = set()
        for case in cases():
            meta, text = frontmatter(case / 'prompt.md')
            self.assertLessEqual(set(meta), PROMPT_KEYS, case.name)
            self.assertTrue(text.split('---\n', 2)[2].strip(), case.name)  # a prompt body
            graders = sorted((case / 'graders').glob('*.md'))
            self.assertTrue(graders, case.name)  # a case without a grader fails to load
            for g in graders:
                gmeta, _ = frontmatter(g)
                self.assertEqual(gmeta['type'], 'tool_used', g)
                skill = re.search(r'\(\?:\[\\w-\]\+:\)\?([\w-]+)"', gmeta['input_match']).group(1)
                self.assertIn(skill, skills, g)
                self.assertEqual(case.parent.name, skill, case.name)
                found.add(skill)
        self.assertEqual(found, skills)  # every skill is measured

    def test_each_skill_has_triggers_near_misses_and_held_out(self):
        by = {}
        for case in cases():
            tags = set(re.findall(r'[\w-]+', frontmatter(case / 'prompt.md')[0]['tags']))
            by.setdefault(case.parent.name, []).append(tags)
        for skill, all_tags in by.items():
            for kind in ('trigger', 'near-miss'):
                for split in ('train', 'held-out'):
                    self.assertTrue(any({kind, split} <= t for t in all_tags), (skill, kind, split))

    def test_near_misses_assert_no_call(self):
        for case in cases():
            meta, _ = frontmatter(case / 'prompt.md')
            gmeta, _ = frontmatter(case / 'graders' / 'skill-fired.md')
            if 'near-miss' in meta['tags']:
                self.assertEqual((gmeta['min'], gmeta['max'], gmeta['arm']), ('0', '0', 'both'), case.name)
            else:
                self.assertNotIn('max', gmeta, case.name)

    def test_case_names_are_unique(self):
        names = [c.name for c in cases()]
        self.assertEqual(len(names), len(set(names)))


if __name__ == '__main__':
    unittest.main()
