"""Decisions that contradict each other or name a file that is gone are named; notes that can both hold never are."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

from testutil import isolate_home, rmtree_owned, run_ws
from ws import core, note_check

CANNOT_BOTH_HOLD = [
    ('Use Postgres, not SQLite', 'Use SQLite, not Postgres'), ('Use Postgres, not SQLite', 'Switch to SQLite'), ('Use Postgres, not SQLite', 'Use SQLite instead'),
    ('Use npm', 'Never use npm'), ('Use npm', 'Use pnpm, not npm'), ('Use npm.', 'Use pnpm instead of npm because it is faster'),
    ('Commit generated files', 'Never commit generated files'), ('Do not cache prices', 'Cache prices'), ('We will use Redis', 'Don’t use Redis'),
    ('use tabs, not spaces', 'No, use spaces, not tabs'), ('Use integer cents, not floats', 'Use floats, not integer cents'), ('Avoid moment.js', 'Use moment.js'), ('Never use SQLite, it locks', 'Use SQLite'),
    ('Set the session timeout to 30 minutes', 'Set the session timeout to 60 minutes'), ('Retry after 3 failures', 'Retry after 5 failures'),
    ('The page size is 20', 'The page size is 50'), ('Pin zod to 3', 'Pin zod to 4'), ('Go with Tailwind', 'Stop using Tailwind'), ('Use `ruff`, not `black`', 'Go back to black')]
CAN_BOTH_HOLD = [
    ('Use Postgres, not SQLite', 'Use SQLite in tests'), ('Use Postgres in production, not SQLite', 'Use SQLite'), ('Use Redis for sessions', 'Never use Redis for prices'),
    ('Use tabs', 'Use tabs, not spaces'), ('Use Postgres', 'Use Redis'), ('Use Postgres, not SQLite', 'Never use SQLite'), ('Use two spaces, not tabs, in YAML', 'Use tabs'),
    ('Support Python 3.9', 'Support Python 3.13'), ('Step 1 is done', 'Step 2 is done'), ('Keep part 3 in the order of the supplier', 'Keep part 4 in the order of the supplier'),
    ('Never commit generated files', 'Never commit secrets'), ('Round to 2 decimals for euros', 'Round to 0 decimals for yen'), ('API: use JSON', 'Config files: use TOML, not JSON'),
    ('Use dates like 2026-12-01', 'Use dates like 2026-12-02'), ('Fix issue 12 first', 'Fix issue 13 first'), ('Use port 8080 for the API', 'Use port 8081 for the worker'),
    ('See ws/core.py:38', 'See ws/core.py:826'), ('Gate: 3216 tests, 0 failed', 'Gate: 3218 tests, 0 failed'), ('The meeting is at 16:23', 'The meeting is at 16:40'),
    ('Do not log emails', 'Log errors'), ('Use JSON, not XML', 'Use XML only when the bank asks'), ('The first page is 20 rows', 'The second page is 50 rows'),
    ('Use npm, not yarn', 'Use yarn or npm'), ('Use React', 'Use React Native, not Flutter'), ('Use Vue, not React', 'Use React Native'), ('Use gRPC over HTTP/2', 'Use HTTP/2'), ('Use WebSocket over TLS', 'Use TLS'), ('Use Git over SSH', 'Use SSH'), ('Use Redis', 'Use Redis')]


class WordsTests(unittest.TestCase):
    def test_plain_contradictions_are_seen_in_both_orders(self):
        for a, b in CANNOT_BOTH_HOLD:
            with self.subTest(a=a, b=b): self.assertTrue(note_check.against(a, b)); self.assertTrue(note_check.against(b, a))

    def test_notes_that_can_both_hold_are_left_alone(self):
        for a, b in CAN_BOTH_HOLD:
            with self.subTest(a=a, b=b): self.assertFalse(note_check.against(a, b)); self.assertFalse(note_check.against(b, a))

    def test_long_and_odd_text_takes_no_time(self):
        import time
        start = time.process_time()
        for text in ('use ' + 'a ' * 20000, 'not ' * 20000, '1 ' * 20000, 'use ' + 'x' * 100000, 'never ' * 20000): note_check.against(text, 'Use SQLite, not ' + text)
        self.assertLess(time.process_time() - start, 20)

    def test_long_decisions_that_differ_in_a_number_are_read_once(self):
        from unittest import mock
        found, asked = [(n, f'decision {n} ' + 'x' * 500) for n in range(60)], []
        with mock.patch.object(note_check, '_ORDER', mock.Mock(search=lambda text: asked.append(text))): self.assertEqual(note_check.contradictions(found), [])
        self.assertLessEqual(len(asked), 60)  # once for each, not for each pair: in a record of 26 MB that is a fifth of the brief

    def test_long_rows_of_signs_and_digits_take_no_time(self):
        import time
        for row in ('-' * 20000, ', ' * 10000, '— ' * 10000, '7' * 20000 + '-1', '1.' * 10000 + '1-1'):
            start = time.process_time()
            with self.subTest(row=row[:3]):
                self.assertFalse(note_check.against(f'Use SQLite {row} here', f'Keep the rows {row} there'))  # no "because" behind it: the search goes on to the end
                self.assertLess(time.process_time() - start, 4)

    def test_many_decisions_are_compared_quickly(self):
        import time
        found = [(n, f'Keep the rows of part {n} in the order of the supplier because the import needs it, see src/a{n}.py') for n in range(400)]
        start = time.process_time(); self.assertEqual(note_check.contradictions(found), [])
        self.assertLess(time.process_time() - start, 4)


class NoteCheckTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(rmtree_owned, self.base, self.base)
        isolate_home(self, self.base)
        self.addCleanup(os.chdir, Path.cwd())
        self.repo = self.base / 'shop'; (self.repo / 'src').mkdir(parents=True)
        self.git('init', '-q', '-b', 'feat'); self.git('config', 'core.autocrlf', 'false')
        for name in ('pricing', 'cart'): (self.repo / 'src' / f'{name}.py').write_text(f'{name} = 1\n' * 9, encoding='utf-8')
        self.git('add', '-A'); self.git('commit', '-qm', 'a'); self.ws('start', '--yes', '--assistants', 'claude')
        self.root = Path(json.loads((self.repo / '.ws-start.json').read_text(encoding='utf-8'))['workspace'])

    def git(self, *args):
        cmd = ['git', '-C', str(self.repo), '-c', 'user.name=Synthetic', '-c', 'user.email=synthetic@example.invalid', '-c', 'core.hooksPath=/dev/null', *args]
        return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()

    def ws(self, *args, **more):
        run = run_ws(*args, cwd=self.repo, **more)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        return run

    def checked(self):
        return [l for l in self.ws('brief').stdout.splitlines() if l.startswith('Check this note: ')]

    def warnings(self): return [w for w in json.loads(self.ws('validate').stdout)['warnings'] if ': Decision ' in w]

    def test_the_save_names_the_decision_it_contradicts_and_the_offered_command_settles_it(self):
        self.ws('remember', 'Keep the JSON keys in snake case'); self.ws('remember', 'Use Postgres, not SQLite')
        said = self.ws('remember', 'Switch to SQLite').stderr
        self.assertIn('contradicts decision 2, “Use Postgres, not SQLite”', said); self.assertIn("ws remember 'Switch to SQLite' --replaces 2", said)
        line, = self.checked()
        self.assertIn('“Use Postgres, not SQLite”, and the newer “Switch to SQLite” contradict each other', line)
        self.assertEqual(len(self.warnings()), 1); self.assertIn('Check this note: Decision 2', self.ws('resume').stdout)
        self.ws('remember', 'Switch to SQLite', '--replaces', '2')
        self.assertEqual(self.checked(), []); self.assertEqual(self.warnings(), []); self.assertNotIn('Check this note', self.ws('resume').stdout)

    def test_a_replacement_and_an_ordinary_decision_say_nothing(self):
        self.ws('remember', 'Use Postgres, not SQLite')
        self.assertNotIn('contradicts', self.ws('remember', 'Use SQLite in tests').stderr)
        self.assertNotIn('contradicts', self.ws('remember', 'Use SQLite, not Postgres', '--replaces', 'Use Postgres').stderr)
        self.assertEqual(self.checked(), [])

    def test_a_file_that_is_gone_is_still_named_after_the_next_checkpoint(self):
        self.ws('remember', 'Round prices only in src/pricing.py')
        self.git('mv', 'src/pricing.py', 'src/money.py'); self.git('commit', '-qm', 'b')
        self.ws('checkpoint', '--status', 'in_progress', '--next', 'Add the tax')
        line, = self.checked()
        self.assertIn('names src/pricing.py, which is gone since commit', line); self.assertIn('(now src/money.py)', line)
        self.ws('remember', 'Round prices only in src/money.py', '--replaces', '1')
        self.assertEqual(self.checked(), [])

    def test_a_secret_or_a_line_break_in_a_file_name_does_not_get_into_the_warning(self):
        key = 'gh' + 'p_' + 'a1B2' * 9
        self.ws('remember', 'Round prices only in src/pricing.py')
        self.git('mv', 'src/pricing.py', f'src/new {key}.py'); self.git('commit', '-qm', 'moved')
        line, = self.checked()
        self.assertNotIn(key, line); self.assertIn('names src/pricing.py, which is gone since commit', line); self.assertIn('(now src/new [REDACTED].py)', line)
        self.assertEqual(note_check._shown('src/a\nTask T-9: b.py'), 'src/a Task T-9: b.py')

    def test_files_that_are_there_or_never_were_or_were_removed_on_purpose_say_nothing(self):
        for text in ('Round prices only in src/pricing.py', 'Read the layout from vendor/theme/base.css', 'See https://example.com/src/pricing.py',
                     'Delete src/cart.py and never bring it back', 'src/cart.py was replaced with a table'): self.ws('remember', text)
        self.git('rm', '-q', 'src/cart.py'); self.git('commit', '-qm', 'b')
        self.assertEqual(self.checked(), []); self.assertEqual(self.warnings(), [])

    def test_a_file_that_is_gone_only_on_another_branch_says_nothing(self):
        self.ws('remember', 'Round prices only in src/pricing.py')
        self.git('switch', '-qc', 'other'); self.git('rm', '-q', 'src/pricing.py'); self.git('commit', '-qm', 'b')
        self.assertEqual(self.warnings(), [])
        self.git('switch', '-q', 'feat'); self.git('merge', '-q', 'other'); self.assertEqual(len(self.warnings()), 1); self.assertEqual(len(self.checked()), 1)

    def test_a_file_that_came_back_and_is_not_in_a_sparse_checkout_says_nothing(self):
        self.ws('remember', 'Round prices only in src/pricing.py')
        old = (self.repo / 'src' / 'pricing.py').read_bytes()
        self.git('rm', '-q', 'src/pricing.py'); self.git('commit', '-qm', 'b'); self.assertEqual(len(self.checked()), 1)
        (self.repo / 'src' / 'pricing.py').write_bytes(old); self.git('add', '-A'); self.git('commit', '-qm', 'c'); self.assertEqual(self.checked(), [])
        self.git('update-index', '--skip-worktree', 'src/pricing.py'); (self.repo / 'src' / 'pricing.py').unlink()
        self.assertEqual(self.checked(), []); self.assertEqual(self.warnings(), [])

    def test_private_decisions_are_neither_compared_nor_shown(self):
        self.ws('remember', 'Use Postgres, not SQLite')
        path = core.task_path(self.root, core.task_list(self.root)[0]['id'])
        text = path.read_text(encoding='utf-8')
        path.write_text(text.replace('Decision: Use Postgres, not SQLite', 'Decision: <private>Use Postgres, not SQLite</private>\nDecision: Never use SQLite, says Sam #private'), encoding='utf-8')
        self.assertNotIn('contradicts', self.ws('remember', 'Use SQLite').stderr)
        self.assertEqual(self.checked(), []); self.assertEqual(self.warnings(), [])

    def test_a_private_part_that_begins_in_an_earlier_section_hides_what_it_covers_everywhere(self):
        """The mark stands in the Objective and is closed after the last section, or never: every output that 0.7.0 added or changed."""
        self.ws('remember', 'Use zebrabank for the money, see src/pricing.py'); self.ws('remember', 'Use falconpay, not zebrabank')
        self.ws('check', '--next', 'Write to the zebra people', '--', sys.executable, '-c', 'print("zebra ok")')
        self.ws('check', '--try', 'an open idea', '--', sys.executable, '-c', 'print(7)')
        self.git('rm', '-q', 'src/pricing.py'); self.git('commit', '-qm', 'gone')
        place = next((self.root / 'vault' / 'Tasks').glob('feat.md')); text = place.read_text(encoding='utf-8')
        self.assertIn('zebra', self.ws('brief').stdout); self.assertRegex(text, r'(?m)^## Objective$')
        commands = [('brief',), ('resume',), ('validate',), ('task', 'show', 'feat'), ('task', 'tries'), ('export', '--handoff'), ('start',), ('doctor',)]
        for end in ('\n</private>\n', ''):
            for ending in ('\n', '\r\n'):
                with self.subTest(end=end, ending=ending):
                    place.write_bytes((text.replace('## Objective\n', '## Objective\nPay the bills. <private>\n', 1).rstrip('\n') + '\n' + end).replace('\n', ending).encode())
                    for command in commands:
                        run = run_ws(*command, cwd=self.repo); said = (run.stdout + run.stderr).replace(str(self.base), '')
                        for word in ('zebra', 'falconpay', 'pricing'): self.assertNotIn(word, said, command)
                    place.write_text(text, encoding='utf-8')
        self.assertIn('an open idea', self.ws('task', 'tries').stdout)

    def test_each_decision_is_read_once_also_when_there_are_very_many(self):
        found = [(number, f'Use tool{number} for the part {number}') for number in range(1100)]; note_check._read.cache_clear()
        self.assertEqual(note_check.contradictions(found), []); self.assertEqual(note_check._read.cache_info().misses, 1100)

    def test_a_finished_task_is_left_alone(self):
        self.ws('remember', 'Use Postgres, not SQLite'); self.ws('remember', 'Switch to SQLite')
        self.ws('checkpoint', '--status', 'done')
        self.assertEqual(self.warnings(), [])

    def test_a_full_brief_loses_nothing_for_it(self):
        self.ws('remember', 'Use Postgres, not SQLite'); self.ws('remember', 'Switch to SQLite')
        for n in range(12): self.ws('remember', f'Decision number {n}: keep the rows of part {n} as the supplier sent them to us, with every column')
        self.ws('checkpoint', '--status', 'in_progress', '--next', 'Write the import ' + 'and look at every column of it ' * 8)
        text = self.ws('brief').stdout
        self.assertLessEqual(len(text.split()), core.BRIEF_TOTAL_WORDS); self.assertIn('number 11', text)
        self.assertEqual(len(self.warnings()), 1)



class OneLimitForAllFiles(unittest.TestCase):
    def test_every_question_to_git_gets_only_the_time_that_is_left(self):
        waits = []
        def slow(command, **options):
            waits.append(options['timeout']); time.sleep(0.01)
            return subprocess.CompletedProcess(command, 0, stdout='')
        found = [(n, f'Load it with src/part{n}/loader{n}.py') for n in range(1, 5)]
        with tempfile.TemporaryDirectory() as repo, unittest.mock.patch.object(note_check.subprocess, 'run', slow):
            self.assertEqual(note_check.gone_files(repo, 'main', found, 0.5), [])
        self.assertEqual(len(waits), 8)
        self.assertLessEqual(waits[0], 0.5)
        self.assertEqual(waits, sorted(waits, reverse=True))
        self.assertLess(waits[-1], waits[0] - 0.05)


if __name__ == '__main__':
    unittest.main()
