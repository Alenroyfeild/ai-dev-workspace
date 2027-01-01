"""`ws check --try`: every measured try keeps its result, also after `git reset`, and Git says whether it was kept."""
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from testutil import isolate_home, rmtree_owned, run_ws
from ws import core, tries

SHOW = 'print("loading"); print("seconds:", open("n.txt").read().strip()); print("done")'


class TryTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(rmtree_owned, self.base, self.base)
        isolate_home(self, self.base)
        self.addCleanup(os.chdir, Path.cwd())
        self.repo = self.base / 'shop'; self.repo.mkdir()
        self.git('init', '-q', '-b', 'main'); self.git('config', 'core.autocrlf', 'false')
        self.commit(90); self.git('switch', '-qc', 'night')
        self.ws('start', '--yes', '--assistants', 'claude')
        self.root = Path(json.loads((self.repo / '.ws-start.json').read_text(encoding='utf-8'))['workspace'])
        self.task = core.task_list(self.root)[0]['id']

    def git(self, *args, clock=0):
        env = dict(os.environ, **({'GIT_AUTHOR_DATE': f'@{clock} +0000', 'GIT_COMMITTER_DATE': f'@{clock} +0000'} if clock else {}))
        cmd = ['git', '-C', str(self.repo), '-c', 'user.name=Synthetic', '-c', 'user.email=synthetic@example.invalid', '-c', 'core.hooksPath=/dev/null', *args]
        return subprocess.run(cmd, check=True, capture_output=True, text=True, env=env).stdout.strip()

    def ws(self, *args, code=0, **more):
        run = run_ws(*args, cwd=self.repo, **more)
        self.assertEqual(run.returncode, code, run.stdout + run.stderr)
        return run

    def commit(self, number, name='n.txt'):
        (self.repo / name).write_text(f'{number}\n', encoding='utf-8')
        self.git('add', name); self.git('commit', '-qm', f'try {number}')

    def attempt(self, number, tried, commit=True, code=0, keep=True):
        if commit: self.commit(number)
        run = self.ws('check', '--try', tried, '--result', 'seconds', '--', sys.executable, '-c', SHOW if not code else f'raise SystemExit({code})', code=code)
        if not keep: self.git('reset', '-q', '--hard', 'HEAD~1')
        return run

    def states(self): return [(row['tried'], row['result'], row['state']) for row in tries.with_state(self.root, self.task)]

    def record(self): return core.task_path(self.root, self.task).read_text(encoding='utf-8')

    def test_kept_undone_and_failed_tries_are_told_apart_after_a_reset(self):
        first = self.attempt(80, 'index')
        self.assertIn('Try 1 saved: seconds: 80. Nothing was kept before it.', first.stdout)
        second = self.attempt(85, 'threads', keep=False)
        self.assertIn('Try 2 saved: seconds: 85. Kept before it: index (seconds: 80).', second.stdout)
        self.assertNotIn('Last kept:', second.stdout)
        self.attempt(1, 'no cache', code=3, keep=False); self.attempt(70, 'batches')
        self.assertEqual(self.states(), [('index', 'seconds: 80', 'kept'), ('threads', 'seconds: 85', 'undone'),
                                         ('no cache', '', 'failed'), ('batches', 'seconds: 70', 'kept')])
        table = self.ws('task', 'tries').stdout
        self.assertIn('4 tries on', table); self.assertIn('2 kept, 1 undone, 1 failed', table)
        self.assertRegex(table, r'2  undone +seconds: 85 +[0-9a-f]{7}  threads\n')
        self.assertRegex(table, r'batches  <- last kept')

    def test_the_next_session_reads_the_last_kept_number_and_what_was_undone(self):
        self.attempt(80, 'index'); self.attempt(70, 'batches'); self.attempt(85, 'threads', keep=False)
        for text in (self.ws('brief').stdout, self.ws('resume').stdout):
            line = next(l for l in text.splitlines() if l.startswith('Tries: '))
            self.assertIn('3 measured, 2 kept, 1 undone', line)
            self.assertIn('Last kept: batches (seconds: 70); the one before: seconds: 80.', line)
            self.assertIn('Do not try again without a new reason: threads (seconds: 85).', line)
            self.assertIn(f'ws task tries {self.task}', line)
        payload = {'hook_event_name': 'SessionStart', 'cwd': str(self.repo), 'session_id': 's', 'source': 'startup'}
        reply = json.loads(self.ws('brief', '--hook', '--client', 'claude', input=json.dumps(payload)).stdout)
        self.assertIn('3 measured tries: ws task tries', reply['systemMessage'])
        self.assertNotIn('No saved memory yet', reply['systemMessage'])
        self.assertIn('Last kept: batches', reply['hookSpecificOutput']['additionalContext'])

    def test_a_revert_is_undone_and_a_reverted_revert_is_kept(self):
        self.attempt(80, 'index'); self.git('revert', '--no-edit', 'HEAD')
        self.assertEqual([s for *_, s in self.states()], ['undone'])
        self.git('revert', '--no-edit', 'HEAD')
        self.assertEqual([s for *_, s in self.states()], ['kept'])

    def test_a_rebase_keeps_the_answers(self):
        self.attempt(80, 'index'); self.attempt(85, 'threads', keep=False); self.attempt(70, 'batches')
        old = self.git('rev-parse', 'HEAD')
        self.git('switch', '-q', 'main'); self.commit(1, 'other.txt'); self.git('switch', '-q', 'night'); self.git('rebase', '-q', 'main')
        self.assertNotEqual(self.git('rev-parse', 'HEAD'), old)
        self.assertEqual([s for *_, s in self.states()], ['kept', 'undone', 'kept'])

    def rebase(self, name):
        self.git('switch', '-q', 'main'); self.commit(1, name); self.git('switch', '-q', 'night'); self.git('rebase', '-q', 'main', clock=int(time.time()) + 5)

    def test_a_revert_that_names_the_commit_in_short_is_seen(self):
        self.attempt(80, 'index')
        self.git('revert', '--no-commit', 'HEAD'); self.git('commit', '-qm', f'Revert the index\n\nThis reverts commit {self.git("rev-parse", "--short", "HEAD")} (try 80, 2026-12-30).')  # git revert --reference
        self.assertEqual([s for *_, s in self.states()], ['undone'])

    def test_a_rebase_before_and_after_a_revert_keeps_the_answers(self):
        self.attempt(80, 'index'); self.attempt(70, 'batches'); self.rebase('one.txt')
        self.git('revert', '--no-edit', 'HEAD'); self.assertEqual([s for *_, s in self.states()], ['kept', 'undone'])
        self.rebase('two.txt'); self.assertEqual([s for *_, s in self.states()], ['kept', 'undone'])
        self.git('reflog', 'expire', '--expire=now', '--all'); self.git('update-ref', '-d', 'ORIG_HEAD'); self.git('gc', '-q', '--prune=now')
        self.assertEqual([s for *_, s in self.states()], ['kept', 'undone'])  # the old commits are gone, and so are their names
        self.git('revert', '--no-edit', 'HEAD'); self.assertEqual([s for *_, s in self.states()], ['kept', 'kept'])
        self.rebase('three.txt'); self.assertEqual([s for *_, s in self.states()], ['kept', 'kept'])

    def test_the_same_change_tried_again_after_a_revert_is_kept(self):
        self.attempt(80, 'index'); self.git('revert', '--no-edit', 'HEAD'); time.sleep(1.1); self.attempt(80, 'index again')
        self.assertEqual([s for *_, s in self.states()], ['undone', 'kept'])
        self.rebase('one.txt'); self.rebase('two.txt'); self.assertEqual([s for *_, s in self.states()], ['undone', 'kept'])

    def test_colours_and_diff_settings_of_git_change_nothing(self):
        for name, value in (('color.ui', 'always'), ('diff.noprefix', 'true'), ('diff.context', '0'), ('diff.external', 'false')): self.git('config', name, value)
        self.attempt(80, 'index'); self.rebase('one.txt')
        self.assertEqual([s for *_, s in self.states()], ['kept'])

    def test_an_amended_try_is_undone_and_an_amended_message_is_not(self):
        self.attempt(80, 'index')
        self.git('commit', '-q', '--amend', '-m', 'better words'); self.assertEqual([s for *_, s in self.states()], ['kept'])
        (self.repo / 'n.txt').write_text('75\n', encoding='utf-8'); self.git('commit', '-qa', '--amend', '--no-edit')
        self.assertEqual([s for *_, s in self.states()], ['undone'])

    def test_undone_commits_that_git_threw_away_stay_undone(self):
        self.attempt(80, 'index'); self.attempt(85, 'threads', keep=False)
        self.git('reflog', 'expire', '--expire=now', '--all'); self.git('update-ref', '-d', 'ORIG_HEAD'); self.git('gc', '-q', '--prune=now')
        self.assertEqual([s for *_, s in self.states()], ['kept', 'undone'])

    def test_a_try_measured_before_its_commit_is_never_called_kept(self):
        (self.repo / 'n.txt').write_text('60\n', encoding='utf-8')
        run = self.attempt(60, 'index', commit=False)
        self.assertIn('Commit each try first', run.stderr)
        self.assertEqual([s for *_, s in self.states()], ['not committed'])
        self.assertIn('ws cannot tell whether it was kept', self.ws('task', 'tries').stdout)

    def test_new_untracked_files_such_as_a_results_file_do_not_count(self):
        (self.repo / 'results.tsv').write_text('x', encoding='utf-8')
        self.assertNotIn('not committed', self.attempt(80, 'index').stderr)
        self.assertEqual([s for *_, s in self.states()], ['kept'])

    def test_a_deleted_branch_is_not_known(self):
        self.attempt(80, 'index'); self.git('switch', '-q', 'main'); self.git('branch', '-qD', 'night')
        self.assertEqual([s for *_, s in self.states()], ['not known'])
        self.assertIn('Not known', self.ws('task', 'tries', self.task).stdout)

    def test_the_task_its_status_and_its_checks_stay_as_they_are(self):
        self.ws('checkpoint', '--status', 'in_progress', '--next', 'Make it faster')
        self.ws('check', '--next', 'Make it faster', '--', sys.executable, '-c', 'pass')
        before = self.record()
        self.attempt(80, 'index'); self.attempt(1, 'no cache', code=3, keep=False)
        self.assertEqual(self.record(), before)

    def test_the_first_try_on_a_new_branch_makes_its_task(self):
        self.git('switch', '-qc', 'second')
        self.attempt(80, 'index')
        made = next(t for t in core.task_list(self.root) if t['branch'] == 'second')
        self.assertEqual(len(tries.rows(self.root, made['id'])), 1); self.assertEqual(tries.rows(self.root, self.task), [])

    def test_the_result_is_the_last_line_unless_a_text_is_given(self):
        self.ws('check', '--try', 'a', '--', sys.executable, '-c', SHOW)
        run = self.ws('check', '--try', 'b', '--result', 'metres', '--', sys.executable, '-c', SHOW)
        self.assertIn('no line of the output has "metres"', run.stderr)
        self.assertEqual([r['result'] for r in tries.rows(self.root, self.task)], ['done', ''])

    def test_a_failed_command_shows_its_last_lines_and_gives_its_exit_code_back(self):
        run = self.ws('check', '--try', 'a', '--', sys.executable, '-c', 'print("one", flush=True); raise ValueError("two")', code=1)
        self.assertIn('ValueError: two', run.stdout)
        self.assertEqual(tries.rows(self.root, self.task)[0]['result'], 'ValueError: two')

    def test_a_command_that_cannot_start_saves_nothing(self):
        self.ws('check', '--try', 'a', '--', 'no-such-program-here', code=127)
        self.assertEqual(tries.rows(self.root, self.task), [])

    def test_secrets_and_private_text_stay_out(self):
        key = 'sk-' + 'ant-api03-' + 'A1b2C3d4' * 6
        self.ws('check', '--try', f'use {key} <private>my note</private> now', '--', sys.executable, '-c', f'print("token={key}")')
        text = tries.path(self.root, self.task).read_text(encoding='utf-8')
        self.assertNotIn(key, text); self.assertNotIn('my note', text)
        self.assertNotEqual(run_ws('check', '--try', 'secret plan #private', '--', sys.executable, '-c', 'pass', cwd=self.repo).returncode, 0)
        self.assertEqual(len(tries.rows(self.root, self.task)), 1)

    def test_tabs_and_line_breaks_cannot_break_the_file(self):
        self.ws('check', '--try', 'one\ttwo\nthree', '--', sys.executable, '-c', 'print("a\\tb")')
        self.assertEqual([(r['tried'], r['result']) for r in tries.rows(self.root, self.task)], [('one two three', 'a b')])

    def test_a_line_that_somebody_marked_private_is_not_shown(self):
        self.attempt(80, 'index'); self.attempt(70, 'the plan of Sam')
        file = tries.path(self.root, self.task); file.write_text(file.read_text(encoding='utf-8').replace('the plan of Sam', 'the plan of Sam #private'), encoding='utf-8')
        for text in (self.ws('brief').stdout, self.ws('resume').stdout, self.ws('task', 'tries').stdout):
            self.assertNotIn('plan of Sam', text); self.assertNotIn('seconds: 70', text); self.assertIn('2 kept', text)
        self.assertIn('Last kept: (private)', self.ws('brief').stdout)
        run = self.ws('check', '--try', 'a', '--', sys.executable, '-c', 'print("seconds: 5 for Sam #private")')
        self.assertIn('marked private', run.stderr); self.assertNotIn('Sam', run.stdout); self.assertEqual(tries.rows(self.root, self.task)[-1]['result'], '')

    def test_rows_inside_a_private_part_are_not_shown(self):
        self.attempt(80, 'index'); self.attempt(70, 'the zebra plan'); self.attempt(60, 'batches'); place = tries.path(self.root, self.task); text = place.read_text(encoding='utf-8')
        for end, ending in (('</private>\n', '\n'), ('', '\n'), ('</private>\n', '\r\n')):
            with self.subTest(end=end, ending=ending):
                lines = text.splitlines(keepends=True); place.write_bytes(''.join([*lines[:2], '<private>\n', lines[2], end, *lines[3:]]).replace('\n', ending).encode())
                shown = self.ws('task', 'tries').stdout + self.ws('brief').stdout + self.ws('resume').stdout
                self.assertNotIn('zebra', shown); self.assertNotIn('seconds: 70', shown); self.assertIn('index', shown); self.assertEqual('batches' in shown, bool(end))

    def test_a_row_that_was_cut_off_takes_no_other_one_with_it(self):
        self.attempt(80, 'index')
        with tries.path(self.root, self.task).open('a', encoding='utf-8') as out: out.write('2026-01-01T00:00:00+00:00\t12')
        self.attempt(70, 'batches')
        self.assertEqual([name for name, *_ in self.states()], ['index', 'batches'])

    def test_the_result_comes_from_the_output_and_not_from_a_log_that_is_full(self):
        from ws import check
        code = 'for n in range(200): print("line", n)\nprint("seconds: 5")\nprint("bye")'
        with mock.patch.object(check, 'LOG_CAP', 300):
            self.ws('check', '--try', 'a', '--result', 'seconds', '--', sys.executable, '-c', code)
            self.ws('check', '--try', 'b', '--', sys.executable, '-c', code)
        self.ws('check', '--try', 'c', '--result', 'seconds', '--', sys.executable, '-c', 'print("." * 300 + "seconds: 6")')
        self.assertEqual([r['result'] for r in tries.rows(self.root, self.task)], ['seconds: 5', 'bye', 'seconds: 6'])

    def test_many_tries_leave_the_log_of_the_last_check_alone(self):
        self.ws('check', '--next', 'x', '--tail', '1', '--', sys.executable, '-c', 'print("the check")')
        for n in range(7): self.ws('check', '--try', f't{n}', '--', sys.executable, '-c', f'print({n})')
        logs = tries.path(self.root, self.task).parent
        self.assertEqual([p.read_text(encoding='utf-8') for p in logs.glob('*.check-*')], ['the check\n'])
        self.assertEqual(len(list(logs.glob('*.try-*'))), 5)

    def test_a_damaged_line_is_left_out_and_the_others_stay(self):
        self.attempt(80, 'index')
        with tries.path(self.root, self.task).open('a', encoding='utf-8') as out: out.write('half a li\n2026\t--upload-pack=x\t\t0\tr\tt\n')
        self.assertEqual(len(self.states()), 1); self.ws('brief')

    def test_it_takes_no_options_of_a_checkpoint(self):
        for more in (('--next', 'x'), ('--tail', '3'), ('--full',), ('--note', 'Risks=x'), ('--status', 'review')):
            run = run_ws('check', '--try', 'a', *more, '--', sys.executable, '-c', 'pass', cwd=self.repo)
            self.assertNotEqual(run.returncode, 0); self.assertIn('--try saves only the try', run.stderr)
        self.assertNotEqual(run_ws('check', '--try', 'a', cwd=self.repo).returncode, 0)
        self.assertNotEqual(run_ws('check', '--result', 'a', '--', sys.executable, '-c', 'pass', cwd=self.repo).returncode, 0)
        self.assertNotEqual(run_ws('check', '--try', ' ', '--', sys.executable, '-c', 'pass', cwd=self.repo).returncode, 0)
        self.assertEqual(tries.rows(self.root, self.task), [])

    def test_two_tries_at_once_are_both_saved(self):
        done = []
        def one(name): done.append(run_ws('check', '--try', name, '--', sys.executable, '-c', 'print(1)', cwd=self.repo).returncode)
        threads = [threading.Thread(target=one, args=(f't{n}',)) for n in range(4)]
        for t in threads: t.start()
        for t in threads: t.join()
        self.assertEqual(done, [0] * 4); self.assertEqual(len(tries.rows(self.root, self.task)), 4)
        self.assertEqual(tries.path(self.root, self.task).read_text(encoding='utf-8').count('time\tcommit'), 1)

    def test_a_full_brief_still_names_the_tries_and_only_old_items_give_way(self):
        for n in range(12): self.ws('remember', f'Decision number {n}: keep the rows of part {n} in the order in which the supplier sent them to us')
        self.ws('checkpoint', '--status', 'in_progress', '--next', 'Write the import ' + 'and check every column of it ' * 8, '--note', 'Blockers=' + 'waiting for the file of the supplier ' * 8)
        before = [line for line in self.ws('brief').stdout.splitlines() if not re.match(r'\[\d+\]|\(cut|\(\+', line)]
        for n in range(6): self.attempt(80 + n, f'a longer sentence that says what was tried in try number {n} and why it could have been faster', keep=False)
        after = self.ws('brief').stdout
        for line in before: self.assertIn(line, after)
        self.assertRegex(after, r'\n\[11\] .*number 10'); self.assertRegex(after, r'\(\+\d+ older items: ws task show')
        self.assertLessEqual(len(after.split()), core.BRIEF_TOTAL_WORDS)
        self.assertIn('Tries: 6 measured, 6 undone', after)
        self.assertIn('Tries: 6 measured', self.ws('resume').stdout)

    def test_a_record_with_very_long_notes_still_gives_a_brief(self):
        self.attempt(80, 'index')
        self.ws('checkpoint', '--status', 'in_progress', '--next', 'x' * 390, *(part for name in ('Handoff', 'Evidence', 'Blockers') for part in ('--note', f'{name}=' + 'word ' * 2000)))
        text = self.ws('brief').stdout
        self.assertIn('Tries: 1 measured', text); self.assertLessEqual(len(text.split()), core.BRIEF_TOTAL_WORDS)

    def test_many_tries_are_read_quickly_and_the_oldest_are_named(self):
        rows = [f'2026-01-01T00:00:00+00:00\t{n:040x}\t\t0\tseconds: {n}\ttry {n}\n' for n in range(1, 251)]
        tries.path(self.root, self.task).parent.mkdir(parents=True, exist_ok=True)
        tries.path(self.root, self.task).write_text(tries.HEAD + ''.join(rows), encoding='utf-8')
        table = self.ws('task', 'tries').stdout
        self.assertIn('250 tries', table); self.assertIn('(1 to 150: ', table); self.assertIn('250 undone', table)

    def test_the_list_is_there_in_the_morning_when_the_task_was_finished_at_night(self):
        self.ws('checkpoint', '--status', 'done'); self.assertNotIn('ws task tries', self.ws('brief').stdout)
        self.ws('checkpoint', self.task, '--status', 'in_progress', '--next', 'Try more'); self.attempt(80, 'index')
        listed = self.ws('task', 'tries').stdout
        self.ws('checkpoint', '--status', 'done')
        self.assertEqual(self.ws('task', 'tries').stdout, listed)
        self.assertIn(f'Its measured tries: ws task tries {self.task}.', self.ws('brief').stdout)
        self.git('switch', '-q', '--detach'); self.assertIn('No task is selected here', self.ws('task', 'tries', code=2).stderr)

    def test_no_tries_says_how_to_save_one(self):
        self.assertIn('ws check --try', self.ws('task', 'tries').stdout)
        self.assertNotIn('Tries:', self.ws('brief').stdout)


if __name__ == '__main__':
    unittest.main()
