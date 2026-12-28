"""An approach under Do not redo that is right today is replaced by a decision, like an older decision, and stays in the history."""
from test_ws import Base
from ws import core


class RetiredDeadEndTests(Base):
    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'synthetic'); core.remember(self.root, 'the form checks each field in the browser', 'T-1')
        self.save('Do not redo', 'zod: it cannot check a field with a request\n- yup: too slow with 300 fields\n  measured twice')

    def save(self, name, text):
        core.checkpoint(self.root, 'T-1', 'in_progress', 'go on', notes={name: text})

    def replace(self, text, words):
        return core.remember(self.root, text, 'T-1', replaces=words).get('replaced')

    def part(self, name):
        return core.section(core.task_path(self.root, 'T-1').read_text(encoding='utf-8'), name)

    def flat(self):
        return ' '.join(core.brief(self.root, 'T-1').split())

    def refused(self, words):
        before = core.task_path(self.root, 'T-1').read_bytes()
        with self.assertRaises(core.WsError) as said: self.replace('new', words)
        self.assertEqual(core.task_path(self.root, 'T-1').read_bytes(), before); return str(said.exception)

    def test_one_is_replaced_and_the_other_stays(self):
        self.assertEqual(self.replace('use zod 4, it can wait for a request now', 'ZOD'), 'Do not redo: zod: it cannot check a field with a request')
        self.assertEqual(self.part('Do not redo').split('\n'), ['- yup: too slow with 300 fields', '  measured twice'])
        self.assertRegex(self.part('Handoff'), r'(?m)^Replaced \d{4}-\d\d-\d\d by: use zod 4, it can wait for a request now \| was: Do not redo: zod: it cannot check a field with a request \| at \d\d:\d\d:\d\dZ\nDecision: use zod 4')
        brief = self.flat(); self.assertNotIn('it cannot check', brief); self.assertIn('yup: too slow', brief); self.assertIn('use zod 4', brief)
        self.save('Do not redo', 'joi: not for the browser'); self.assertNotIn('zod', self.part('Do not redo')); self.assertIn('yup', self.part('Do not redo'))  # a later note brings nothing back
        self.assertEqual(self.replace('use yup 2', 'yup'), 'Do not redo: yup: too slow with 300 fields measured twice')  # with the lines that belong to it
        self.assertEqual(self.replace('use joi', 'joi'), 'Do not redo: joi: not for the browser'); self.assertEqual(self.part('Do not redo'), '')

    def test_a_decision_comes_first_and_an_unclear_text_changes_nothing(self):
        self.assertEqual(self.replace('the server checks each field', 'field'), 'the form checks each field in the browser')
        core.remember(self.root, 'zod stays out of the server', 'T-1'); self.assertEqual(self.replace('zod checks on the server', 'zod'), 'zod stays out of the server')
        core.remember(self.root, 'the first field has the focus', 'T-1'); self.assertIn('matches several decisions', self.refused('field'))  # never one of the approaches then

    def test_the_answer_names_what_there_is(self):
        self.assertRegex(self.refused(': '), r'matches several rejected approaches; nothing saved\. Use longer text\. Do not redo: zod: .*\. Do not redo: yup: '); said = self.refused('moment.js'); self.assertIn('matches no decision', said)
        for words in ('1. the form checks each field in the browser', 'zod: it cannot', 'yup: too slow'): self.assertIn(words, said)
        self.assertIn('matches no decision', self.refused('300'))  # a number is the number of a decision

    def test_a_failure_that_a_person_wrote_and_not_one_of_a_check(self):
        self.save('Failures', 'the mock server drops every tenth request')
        self.assertEqual(self.replace('the mock server is repaired', 'tenth request'), 'Failures: the mock server drops every tenth request')
        self.save('Failures', core.CHECK_FAILURE + '1: `make unit`'); self.assertIn('matches no decision', self.refused('make unit'))

    def test_one_with_private_words_stays_for_your_own_hand(self):
        path = core.task_path(self.root, 'T-1'); path.write_text(path.read_text(encoding='utf-8').replace('zod: it cannot', 'zod <private>hush</private>: it cannot'), encoding='utf-8')
        said = self.refused('zod'); self.assertIn('words marked private; nothing saved', said); self.assertNotIn('hush', said); self.assertNotIn('hush', self.refused('nothing like it')); self.assertIn('matches no decision', self.refused('hush'))
