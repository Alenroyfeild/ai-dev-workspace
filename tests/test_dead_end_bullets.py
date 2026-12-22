from test_ws import Base
from ws import core, portable_export


class DeadEndBulletTests(Base):
    def test_two_plain_notes_are_two_bullets_with_reason(self):
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Retry safely.',
                        notes={'Do not redo':'Raw polling because it hits quota.'})
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Retry safely.',
                        notes={'Do not redo':'Blind retry because it duplicates writes.'})
        text=core.task_read(self.root,'T-1',['Do not redo'])['sections']['Do not redo']
        self.assertEqual(text,'- Raw polling because it hits quota.\n- Blind retry because it duplicates writes.')

    def test_already_bulleted_and_literal_flag_are_not_double_prefixed(self):
        core.checkpoint(self.root,'T-1','in_progress','Fix fixture.',
                       notes={'Do not redo':'- First approach: fails.\n- --unsafe flag: fails too.'})
        core.checkpoint(self.root,'T-1','in_progress','Fix fixture.',
                       notes={'Do not redo':'First approach: fails.\n* Next attempt: repeats work.'})
        text=core.task_read(self.root,'T-1',['Do not redo'])['sections']['Do not redo']
        self.assertEqual(text,'- --unsafe flag: fails too.\n- First approach: fails.\n- Next attempt: repeats work.')

    def test_capture_stays_unverified_and_cannot_remove_saved_item(self):
        core.checkpoint(self.root,'T-1','in_progress','Fix fixture.',notes={'Do not redo':'Known dead end.'})
        core.checkpoint(self.root,'T-1','in_progress','Fix fixture.',
                       notes={'Do not redo':'<!-- ws:captured:2026-10-16 -->\nKnown dead end.\nCaptured guess.\n<!-- /ws:captured -->'})
        brief=core.brief(self.root,'T-1')
        self.assertIn('Known dead end.',brief)
        self.assertNotIn('Captured guess.',brief)

    def test_private_span_across_capture_and_placeholder_does_not_leak_or_add_bullet(self):
        core.checkpoint(self.root,'T-1','in_progress','Fix fixture.',notes={'Do not redo':'Known dead end.'})
        core.checkpoint(self.root,'T-1','in_progress','Fix fixture.',
                       notes={'Do not redo':'<private>\n<!-- ws:captured:2026-10-16 -->\nPRIVATE_FIXTURE\n<!-- /ws:captured -->\n</private>'})
        core.checkpoint(self.root,'T-1','in_progress','Fix fixture.',notes={'Do not redo':'None yet.'})
        text=core.task_read(self.root,'T-1',['Do not redo'])['sections']['Do not redo']
        self.assertEqual(text,'- Known dead end.')
        self.assertNotIn('PRIVATE_FIXTURE',text+core.brief(self.root,'T-1'))

    def shown(self):
        return core.brief(self.root, 'T-1'), portable_export.render_handoff(self.root, 'T-1')

    def test_a_single_dead_end_is_displayed_without_its_marker(self):
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Retry later.', notes={'Do not redo': 'Tried X; it fails'})
        self.assertEqual(core.task_read(self.root, 'T-1', ['Do not redo'])['sections']['Do not redo'], '- Tried X; it fails')
        brief, export = self.shown()
        self.assertIn('Do not redo: Tried X; it fails\n', brief + '\n')
        self.assertIn('Tried X; it fails', export)
        self.assertNotIn('- Tried X', brief + export)

    def test_several_dead_ends_stay_separate_items(self):
        for note in ('Raw polling hits quota.', '--unsafe flag: fails too.'):
            core.checkpoint(self.root, 'T-1', 'in_progress', 'Retry later.', notes={'Do not redo': note})
        for text in self.shown():
            self.assertIn('- Raw polling hits quota.\n', text)
            self.assertIn('- --unsafe flag: fails too.', text)

    def test_continuation_lines_stay_with_their_item(self):
        note = '- Skip the global retry.\n  It repeats the failing request.'
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Retry later.', notes={'Do not redo': note})
        self.assertEqual(core.task_read(self.root, 'T-1', ['Do not redo'])['sections']['Do not redo'], note)
        self.assertIn('Do not redo:\n' + note, core.brief(self.root, 'T-1'))
