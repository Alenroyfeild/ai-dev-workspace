import json

from test_ws import Base
from ws import core


class CaptureOrderTests(Base):
    OLD = 'We decided to use lane-5584; only approval receipt 25fcb0fbe45454c7fb37eae0535ab7fc is valid initially.'
    NEW = ('Correction after the failed retry: we decided to use lane-7253 instead of the earlier lane; '
           'only replacement approval receipt b97ff887820462d7871c6e5addb193dd is valid.')

    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'fixture')

    def transcript(self, name):
        path = self.root / name
        rows = [{'type': 'user', 'message': {'content': self.OLD}},
                {'type': 'user', 'message': {'content': self.NEW}},
                {'type': 'assistant', 'message': {'content': [
                    {'type': 'tool_use', 'name': 'Read'},
                    {'type': 'text', 'text': 'Next step: finish repo/release.json with lane 7253.'},
                ]}}]
        path.write_text('\n'.join(json.dumps(row) for row in rows), encoding='utf-8')
        return path

    def test_capture_stores_oldest_first_with_override_label(self):
        path = self.transcript('seed1.jsonl')
        self.assertTrue(core.capture_decisions(self.root, str(path), 'claude'))
        handoff = core.task_read(self.root, 'T-1', ['Handoff'])['sections']['Handoff']
        label = 'User constraints (oldest first; later lines override earlier):'
        self.assertIn(label, handoff)
        self.assertLess(handoff.index(self.OLD), handoff.index(self.NEW))
        self.assertNotIn('(superseded)', handoff)
        self.assertIn(self.NEW, handoff)

    def test_brief_leads_with_the_latest_correction_and_keeps_the_old_constraint(self):
        path = self.transcript('seed1.jsonl')
        self.assertTrue(core.capture_decisions(self.root, str(path), 'claude'))
        brief = core.brief(self.root)
        label = 'Captured last session (unverified): User constraints (oldest first; later lines override earlier):'
        self.assertIn(label, brief)
        self.assertIn(f'{core.CAPTURE_CORRECTION_LABEL} “{self.NEW}”', brief)
        self.assertLess(brief.index(self.NEW), brief.index(self.OLD))
        self.assertEqual(brief.count(self.NEW), 1)
        self.assertNotIn('(superseded)', brief)

    def test_legacy_newest_first_block_keeps_older_constraints_chronological(self):
        middle = 'Always preserve the manifest rows.'
        block = ('<!-- ws:captured:legacy -->\n### Captured 2026-11-29 (unverified transcript)\n'
                 'User constraints:\n- ' + self.NEW + '\n- ' + middle + '\n- ' + self.OLD + '\n'
                 'Last assistant summary / next step: Next step: finish repo/release.json.\n'
                 '<!-- /ws:captured -->')
        path = core.task_path(self.root, 'T-1')
        path.write_text(core.set_section(path.read_text(encoding='utf-8'), 'Handoff', block), encoding='utf-8')
        brief = core.brief(self.root)
        self.assertIn('User constraints (oldest first; later lines override earlier):', brief)
        self.assertIn(f'{core.CAPTURE_CORRECTION_LABEL} “{self.NEW}”', brief)
        self.assertLess(brief.index(self.NEW), brief.index(self.OLD))
        self.assertEqual(brief.count(self.NEW), 1)
        self.assertLess(brief.index(self.OLD), brief.index(middle))
        self.assertNotIn('(superseded)', brief)

    def test_unrelated_lane_clause_is_not_marked_superseded(self):
        older = 'We decided to use lane-5584 initially.'
        later = 'Do not delete lane files instead of archiving them.'
        path = self.transcript_messages('unrelated-instead.jsonl', older, later)
        self.assertTrue(core.capture_decisions(self.root, str(path), 'claude'))
        handoff = core.task_read(self.root, 'T-1', ['Handoff'])['sections']['Handoff']
        self.assertIn(older, handoff)
        self.assertIn(later, handoff)
        self.assertNotIn('(superseded)', handoff)

    def test_correction_of_footer_does_not_hide_older_rule(self):
        older = 'Do not touch the footer.'
        later = 'Correction: the footer has a typo.'
        block = ('<!-- ws:captured:legacy-correction -->\n### Captured 2026-11-29 (unverified transcript)\n'
                 + core.CAPTURE_CONSTRAINT_LABEL + '\n- ' + older + '\n- ' + later + '\n'
                 'Last assistant summary / next step: Review the footer.\n<!-- /ws:captured -->')
        path = core.task_path(self.root, 'T-1')
        path.write_text(core.set_section(path.read_text(encoding='utf-8'), 'Handoff', block), encoding='utf-8')
        brief = core.brief(self.root)
        self.assertIn(f'{core.CAPTURE_CORRECTION_LABEL} “{later}”', brief)
        self.assertLess(brief.index(later), brief.index(older))
        self.assertIn(older, brief)
        self.assertNotIn('(superseded)', brief)

    def transcript_messages(self, name, older, later):
        path = self.root / name
        rows = [
            {'type': 'user', 'message': {'content': older}},
            {'type': 'user', 'message': {'content': later}},
            {'type': 'assistant', 'message': {'content': [
                {'type': 'tool_use', 'name': 'Read'},
                {'type': 'text', 'text': 'Next step: review the synthetic task.'},
            ]}},
        ]
        path.write_text('\n'.join(json.dumps(row) for row in rows), encoding='utf-8')
        return path

    def test_compact_brief_does_not_repeat_labelled_captured_constraints(self):
        long_decision = 'Decision: keep the release script as is. ' + ' '.join(f'word{i}' for i in range(90))
        path = core.task_path(self.root, 'T-1')
        path.write_text(core.set_section(path.read_text(encoding='utf-8'), 'Handoff', long_decision), encoding='utf-8')
        self.assertTrue(core.capture_decisions(self.root, str(self.transcript('compact.jsonl')), 'claude'))
        self.assertGreaterEqual(len(core.task_items(self.root, 'T-1')), 2)
        brief = core.brief(self.root)
        self.assertNotIn('Captured last session (unverified): User constraints', brief)
