"""A decision that sounds like a correction is saved beside the old one; the answer says how to replace it."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ws import cli, core

OLD = 'Catalogue cover color is violet.'


class CorrectionHintTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve() / 'w'
        env = mock.patch.dict(os.environ, {'HOME': folder.name, 'USERPROFILE': folder.name, 'WS_OFFLINE': '1'}); env.start(); self.addCleanup(env.stop)
        core.init(self.root, 'c')

    def task(self, name, *decisions):
        core.task_new(self.root, name, 'Cover', repo='', branch='')
        for text in decisions: core.remember(self.root, text, name)
        return name

    def test_ordinary_corrections_get_the_hint_and_nothing_is_replaced_by_itself(self):
        for n, text in enumerate(('No, use amber for the cover.', 'Forget violet; the cover is amber.', 'Actually, the cover must be amber.',
                                  'Change the cover from violet to amber.', 'Back to the first idea: amber cover.', 'We changed our mind: amber.',
                                  'I changed my mind: use amber.', 'Replace violet with amber.', 'Switch from violet to amber.', 'Revise the earlier colour choice to amber.', 'We decided against violet; use amber.')):
            with self.subTest(text=text):
                result = core.remember(self.root, text, self.task(f'C-{n}', OLD))
                self.assertIn('--replaces', result['if_it_corrects'])
                self.assertIn(OLD, core.task_path(self.root, f'C-{n}').read_text(encoding='utf-8'))

    def test_no_hint_without_an_earlier_decision_or_for_an_ordinary_one(self):
        self.assertNotIn('if_it_corrects', core.remember(self.root, 'No, use amber.', self.task('N-1')))
        name = self.task('N-2', OLD)
        for text in ('Use amber for the back.', 'Notes stay in cents.', 'Node 22 is the oldest version.', 'No external fonts'):
            self.assertNotIn('if_it_corrects', core.remember(self.root, text, name), text)
        self.assertNotIn('if_it_corrects', core.remember(self.root, 'No, amber.', name, replaces='violet'))
        self.assertNotIn('if_it_corrects', core.remember(self.root, 'No, amber.', name))  # saved already

    def test_the_terminal_says_it_beside_a_clean_answer_and_the_second_save_replaces(self):
        self.task('T-1', OLD); text = 'No, use amber for the cover.'
        def ws(*args):
            with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(cli.main(['--workspace-root', str(self.root), 'remember', '--task', 'T-1', *args]), 0)
            return json.loads(out.getvalue()), err.getvalue()
        answer, said = ws(text)
        self.assertEqual(answer, {'task': 'T-1', 'remembered': text}); self.assertIn('save it again with --replaces "<words of the old one>".', said)
        answer, said = ws('--replaces', 'violet', text)
        self.assertEqual(answer['replaced'], OLD); self.assertNotIn('--replaces', said)
        handoff = core.task_read(self.root, 'T-1', ['Handoff'])['sections']['Handoff']
        self.assertEqual(handoff.count(f'Decision: {text}'), 1); self.assertNotIn(f'Decision: {OLD}', handoff)


if __name__ == '__main__':
    unittest.main()
