"""A test result comes from `ws check`: what an assistant says about tests is not kept as the next step, and the reminder at the end
of a turn says when the last check ran before the edits."""
import time
from unittest import mock

import test_captured_sessions_shown as shown
import test_failed_check_stays as failed
from ws import cli, core

LABEL = 'Captured next step (unverified): '


class SaidResultsTests(shown.CapturedSessionsShownTests):
    def step(self, answer):
        """(what the brief gives as the captured next step after one session that ended with these words, '' without that line; the record)"""
        case = type(self)(); case.setUp(); self.addCleanup(case.doCleanups); self.addCleanup(case.tearDown)
        case.session(shown.CENTS, answer=answer); text = core.brief(case.root, 'T-1'); self.assertIn(shown.CENTS, text)
        return next((l.removeprefix(LABEL) for l in text.splitlines() if l.startswith(LABEL)), ''), core.task_path(case.root, 'T-1').read_text(encoding='utf-8')

    def test_a_result_that_was_only_said_is_no_next_step(self):
        for answer in ('All tests pass.', 'All 214 tests are passing now.', 'The whole suite is green.', 'Done! All unit tests passed.', 'Next step: all tests pass.', '**All checks are green** ✅', 'The build succeeded and all tests pass.',
                       'Lint is green. All tests pass.'):
            with self.subTest(answer):
                step, record = self.step(answer); self.assertEqual(step, ''); self.assertNotRegex(record, '(?i)tests? (are |now )*pass|green|succeeded')

    def test_what_else_was_said_stays(self):
        for answer, kept in (('I added the guard in cart.py, and all 12 tests pass.', 'I added the guard in cart.py.'), ('All tests pass. The export still needs a header line.', 'The export still needs a header line.'),
                             ('All tests pass. Next step: add the header line to the export.', 'Next step: add the header line to the export.'),
                             ('All tests pass — ready for a second look.', 'ready for a second look.'), ('I added the guard and all tests pass.', 'I added the guard.')):
            with self.subTest(answer): self.assertEqual(self.step(answer)[0], kept)

    def test_a_step_or_a_failure_about_tests_stays_whole(self):
        for answer in ('Next step: run the tests until all of them pass.', 'Next step: make sure the tests pass on Windows.', 'Next step: find out why the tests are not green.', 'Two tests fail in cart.py.', 'Next step: once the tests pass, write the change log.',
                       'The build passes the flag to the linker.', 'Next step: check that all tests pass without the network.', 'I made the build green again by pinning the version.', 'All tests pass except the two slow ones.',
                       'The tests passed before my change, now two of them fail.', 'Tests: 14 passed, 2 failed.', 'All tests pass but the lint step fails.'):
            with self.subTest(answer): self.assertEqual(self.step(answer)[0], answer)

    def test_a_record_of_an_older_version_does_not_show_it_either(self):
        self.session(shown.CENTS, answer='Changed one file.'); path = core.task_path(self.root, 'T-1'); text = path.read_text(encoding='utf-8'); self.assertEqual(text.count('Changed one file.'), 1)
        path.write_text(text.replace('Changed one file.', 'All tests pass.'), encoding='utf-8'); self.assertNotIn('tests pass', core.brief(self.root, 'T-1'))

    def turn(self, *said, answer):
        """The end of one more turn in the same session: its log has grown, and the same block is written again."""
        self.count = 0; self.session(*said, answer=answer)

    def test_a_result_that_was_said_later_does_not_leave_the_older_step_standing(self):
        self.turn('Please add the header line.', answer='Next step: add the header line to the export.'); self.assertIn('header line to the export', core.brief(self.root, 'T-1'))
        path = self.root / 'session-1.jsonl'; path.write_text(path.read_text(encoding='utf-8').replace('Next step: add the header line to the export.', 'All tests pass.'), encoding='utf-8')
        core.capture_decisions(self.root, str(path), 'claude'); text = core.brief(self.root, 'T-1')
        self.assertNotIn('header line to the export', text); self.assertNotIn('tests pass', text); self.assertNotIn(LABEL.strip(), text); self.assertNotIn('Captured', text)

    def test_a_session_with_nothing_but_such_a_result_leaves_no_block(self):
        before = core.task_path(self.root, 'T-1').read_text(encoding='utf-8'); path = self.root / 'only.jsonl'; self.session(shown.CENTS)
        text = (self.root / 'session-1.jsonl').read_text(encoding='utf-8').replace(shown.CENTS, 'Please look at it.').replace('Changed one file.', 'All tests pass.'); path.write_text(text, encoding='utf-8')
        core.atomic_write(core.task_path(self.root, 'T-1'), before); core.capture_decisions(self.root, str(path), 'claude'); self.assertEqual(core.task_path(self.root, 'T-1').read_text(encoding='utf-8'), before)

    def test_odd_text_is_read_as_fast_as_any_other(self):
        for text in ('a' + ' ' * 20000 + 'b tests pass', 'and ' * 5000 + 'green', '*' * 20000 + 'pass', '1 ' * 8000 + 'pass', 'all tests ' * 3000 + 'pass', ', ' * 8000 + 'green', 'I changed the file and all tests pass. ' * 2000):
            with self.subTest(text[:20]):
                start = time.process_time(); core._without_said_results(text); self.assertLess(time.process_time() - start, 2)


class ReminderNamesTheCheckTests(failed.FailedCheckStaysTests):
    SAID = ' The last check that passed ran before the newest edits; run it again: `ws check -- git ls-files --error-unmatch unit`.'

    def reminder(self, *commands):
        use = lambda name, **data: {'type': 'tool_use', 'name': name, 'input': data}
        with mock.patch('ws.core.shutil.which', return_value='/usr/bin/ws'): return cli.unrecorded_work(self.root, [use('Edit', file_path='code.py'), *(use('Bash', command=c) for c in commands)])

    def edit(self): (self.repo / 'code.py').write_text('a = 2\n')

    def test_the_reminder_names_a_check_that_is_older_than_the_edits(self):
        self.passes('unit'); before = self.reminder(); self.assertTrue(before); self.assertNotIn('ran before', before)
        self.edit(); self.assertEqual(self.reminder(), before + self.SAID)

    def test_also_when_only_the_next_step_is_missing(self):
        path = core.task_path(self.root, 'N-1'); self.passes('unit'); path.write_text(core.set_section(path.read_text(encoding='utf-8'), 'Next action', ''), encoding='utf-8')
        before = self.reminder('ws check -- pytest'); self.assertIn('has no next step yet', before); self.edit(); self.assertEqual(self.reminder('ws check -- pytest'), before + self.SAID)

    def test_nothing_is_added_without_a_check_that_ran_here_and_no_new_reminder_appears(self):
        before = self.reminder(); self.edit(); self.assertEqual(self.reminder(), before)
        self.passes('unit'); self.edit(); (self.repo / 'code.py').write_text('a = 3\n'); core._check_run_file(self.root, 'N-1').unlink(); self.assertEqual(self.reminder(), before)
        self.assertEqual(self.reminder('ws checkpoint N-1 --status in_progress --next "x"'), '')

    def test_a_check_that_cannot_be_compared_does_not_take_the_reminder_away(self):
        before = self.reminder(); self.passes('unit'); self.edit()
        with mock.patch.object(core, '_check_freshness', side_effect=core.WsError('no Git')): self.assertEqual(self.reminder(), before)


for own, base in ((SaidResultsTests, shown.CapturedSessionsShownTests), (ReminderNamesTheCheckTests, failed.FailedCheckStaysTests)):
    for name in [n for n in dir(base) if n.startswith('test_')]: setattr(own, name, None)  # only their helpers
