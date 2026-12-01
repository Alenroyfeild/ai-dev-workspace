"""A display budget must not cut the ownership warning."""
from test_ws import Base
from ws import core


class ClaimSafetyWordsTests(Base):
    def test_long_claimed_elsewhere_name_keeps_safety_words_whole(self):
        for index, worker in enumerate(('team. ' * 9 + 'agent.', 'team ' * 11 + 'agent', 'w' * 60)):
            with self.subTest(worker=worker):
                self.assertEqual(len(worker), 60)
                task = 'CLAIM-' + str(index)
                core.task_new(self.root, task, 'Inspect fixture')
                core.claim(self.root, task, 'fixture')
                core.checkpoint(self.root, task, 'in_progress', 'Inspect fixture')
                path = core.task_path(self.root, task)
                # Imported/hand-edited metadata may contain a multiword owner label.
                path.write_text(core.set_meta(path.read_text(), {'claimed_by': worker}))
                (self.root / '.ws/claims' / (task + '.json')).unlink()
                before = path.read_bytes()
                brief = core.brief(self.root, task)
                line = next(line for line in brief.splitlines() if line.startswith('Claim:'))
                self.assertTrue(line.endswith('ask before taking over'), line)
                self.assertIn('…', line)
                self.assertNotIn('[…]', line)
                self.assertTrue(line.startswith('Claim: claimed elsewhere by '))
                self.assertNotIn('claimed in this workspace', line)
                self.assertLessEqual(len(line.split()) - 1, 12)
                self.assertEqual(path.read_bytes(), before)

    def test_name_is_sanitized_before_abbreviation(self):
        worker = 'gh' + 'p_' + 'A7b9' * 14
        core.claim(self.root, 'T-1', 'fixture')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Inspect fixture')
        path = core.task_path(self.root, 'T-1')
        path.write_text(core.set_meta(path.read_text(), {'claimed_by': worker}))
        (self.root / '.ws/claims/T-1.json').unlink()
        before = path.read_bytes()
        line = next(line for line in core.brief(self.root, 'T-1').splitlines() if line.startswith('Claim:'))
        self.assertIn('[REDACTED]', line)
        self.assertNotIn(worker[:31], line)
        self.assertTrue(line.endswith('ask before taking over'))
        self.assertEqual(path.read_bytes(), before)
