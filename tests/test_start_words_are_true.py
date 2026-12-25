"""The brief and the user's line at the start say nothing about saved notes that is not so."""
import unittest

from ws import closed_followup, core
from test_ws import Base
import test_branch_name_again
import test_branch_task_on_save as base
import test_d278_chat_context

B = base.BranchTaskOnSaveTests
CHAT = 'Chat context only (unverified)'
POINT = 'Refund totals match the invoice'


class SavedPartsTests(Base):
    capture = test_d278_chat_context.ChatContextTests.capture

    def setUp(self):
        super().setUp(); core.claim(self.root, 'T-1', 'synthetic')

    def put(self, name, text):
        path = core.task_path(self.root, 'T-1'); path.write_text(core.set_section(path.read_text(encoding='utf-8'), name, text), encoding='utf-8')

    def test_a_saved_criterion_is_not_only_chat(self):
        self.capture(); self.assertIn(CHAT, core.brief(self.root, 'T-1'))
        core.task_criteria(self.root, 'T-1', 'add', POINT); text = core.brief(self.root, 'T-1')
        self.assertIn(POINT, text); self.assertNotIn(CHAT, text)

    def test_a_lesson_is_not_only_chat(self):
        self.capture(); title = core.task_list(self.root)[0]['title']
        core.lesson_add(self.root, f'{title}: run the slow test alone'); text = core.brief(self.root, 'T-1')
        self.assertIn('\nLesson:', text); self.assertNotIn(CHAT, text)

    def test_a_saved_criterion_is_not_called_nothing(self):
        self.assertTrue(core.memory_summary(self.root).startswith('No saved memory yet for T-1 · next: ws remember '))
        core.task_criteria(self.root, 'T-1', 'add', POINT)
        self.assertTrue(core.memory_summary(self.root).startswith('No decision or next step saved yet for T-1 · next: ws remember '), core.memory_summary(self.root))

    def test_private_words_alone_are_not_called_nothing(self):
        for name, words in (('Blockers', 'Waiting for Ann'), ('Handoff', 'Decision: pay Ann')):
            with self.subTest(name):
                self.put('Blockers', ''); self.put('Handoff', ''); self.put(name, f'<private>{words}</private>')
                line = core.memory_summary(self.root); self.assertEqual(line, 'Remembered: text hidden by private markers · next not saved'); self.assertNotIn('Ann', core.brief(self.root, 'T-1'))
        self.put('Blockers', 'Waiting for the bank <private>Ann</private>'); self.put('Handoff', '')
        self.assertEqual(core.memory_summary(self.root), 'Remembered: saved blockers · next not saved')


class BranchWordsTests(unittest.TestCase):
    begin, run_ws, started = B.setUp, B.run_ws, B.started
    setUp = test_branch_name_again.BranchNameAgainTests.setUp
    git, ws = test_branch_name_again.BranchNameAgainTests.git, test_branch_name_again.BranchNameAgainTests.ws

    def new(self, task, *args, branch=''):
        self.ws('task', 'new', task, *args, *(('--branch', branch) if branch else ())); self.ws('claim', task)

    def test_a_task_that_holds_nothing_is_not_said_to_have_notes(self):
        self.git('switch', '-qc', 'main'); self.new('T-9', 'Older work'); self.ws('checkpoint', 'T-9', '--status', 'in_progress', '--next', 'Look at the older work')
        self.new('T-1', 'Refund totals', branch='main'); said = core.brief(self.root)
        self.assertIn('Task T-1 belongs to this branch too: `ws resume T-1`. ', said); self.assertNotIn('saved notes', said)

    def test_a_task_that_somebody_else_holds_is_not_promised(self):
        self.git('switch', '-qc', 'refunds'); self.ws('task', 'new', 'T-1', 'Refund totals', '--branch', 'refunds'); self.ws('claim', 'T-1', '--worker', 'other')
        proof = self.root / '.ws/claims/T-1.json'; self.assertTrue(proof.exists(), list((self.root / '.ws').iterdir())); proof.rename(self.root / 'kept.json')
        said = core.brief(self.root)
        self.assertIn('Branch refunds has task T-1, claimed by other: `ws claim T-1` says how to take it over.', said); self.assertNotIn('claims it', said)
        code, _, err = self.run_ws('claim', 'T-1'); self.assertNotEqual(code, 0); self.assertIn('Ask them to release it', err)

    def test_a_renamed_branch_is_not_a_saved_handoff(self):
        self.git('switch', '-qc', 'tmp'); task = core.session_task(self.root, str(self.repo)); self.git('branch', '-m', 'refunds')
        self.assertEqual(core.session_task(self.root, str(self.repo)), task)
        self.assertIn('Branch renamed tmp to refunds', core.read_exact(core.task_path(self.root, task)))
        for said in core.brief_and_summary(self.root): self.assertNotIn('saved handoff', said); self.assertNotIn('Remembered: saved', said)
        row = next(t for t in core.task_list(self.root) if t['id'] == task); self.assertTrue(closed_followup.empty_branch(self.root, row))
        self.ws('remember', 'Use whole cents'); text, line = core.brief_and_summary(self.root)
        self.assertIn('Use whole cents', text); self.assertIn('1 decision', line); self.assertFalse(closed_followup.empty_branch(self.root, row))
        self.assertIn('Branch renamed tmp to refunds', core.read_exact(core.task_path(self.root, task)))


if __name__ == '__main__': unittest.main()
