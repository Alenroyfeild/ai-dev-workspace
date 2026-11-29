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

    def test_capture_stores_oldest_first_labels_override_and_marks_old_clause(self):
        path = self.transcript('seed1.jsonl')
        self.assertTrue(core.capture_decisions(self.root, str(path), 'claude'))
        handoff = core.task_read(self.root, 'T-1', ['Handoff'])['sections']['Handoff']
        label = 'User constraints (oldest first; later lines override earlier):'
        self.assertIn(label, handoff)
        self.assertLess(handoff.index(self.OLD), handoff.index(self.NEW))
        self.assertIn(self.OLD + ' (superseded)', handoff)
        self.assertIn(self.NEW, handoff)

    def test_brief_renders_seed1_order_and_label(self):
        path = self.transcript('seed1.jsonl')
        self.assertTrue(core.capture_decisions(self.root, str(path), 'claude'))
        brief = core.brief(self.root)
        label = 'Captured last session (unverified): User constraints (oldest first; later lines override earlier):'
        self.assertIn(label, brief)
        self.assertLess(brief.index(self.OLD), brief.index(self.NEW))
        self.assertIn(self.OLD + ' (superseded)', brief)

    def test_legacy_newest_first_unlabeled_block_renders_in_chronological_order(self):
        block = ('<!-- ws:captured:legacy -->\n### Captured 2026-11-29 (unverified transcript)\n'
                 'User constraints:\n- ' + self.NEW + '\n- ' + self.OLD + '\n'
                 'Last assistant summary / next step: Next step: finish repo/release.json.\n'
                 '<!-- /ws:captured -->')
        path = core.task_path(self.root, 'T-1')
        path.write_text(core.set_section(path.read_text(encoding='utf-8'), 'Handoff', block), encoding='utf-8')
        brief = core.brief(self.root)
        self.assertIn('User constraints (oldest first; later lines override earlier):', brief)
        self.assertLess(brief.index(self.OLD), brief.index(self.NEW))
        self.assertIn(self.OLD + ' (superseded)', brief)
