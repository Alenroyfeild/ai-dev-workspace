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
        self.assertEqual(self.states(), [('index', 'seconds: 80', 'kept'), ('threads', 'seconds: 85', 'not known'),
                                         ('no cache', '', 'failed'), ('batches', 'seconds: 70', 'kept')])
        table = self.ws('task', 'tries').stdout
        self.assertIn('4 tries on', table); self.assertIn('2 kept, 1 failed, 1 not known', table)
        self.assertRegex(table, r'2  not known +seconds: 85 +[0-9a-f]{7}  threads\n')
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
        self.assertEqual([s for *_, s in self.states()], ['kept', 'not known', 'kept'])  # the line of the second one was changed again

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

    def test_a_try_amended_with_another_number_is_not_known_and_an_amended_message_changes_nothing(self):
        self.attempt(80, 'index')
        self.git('commit', '-q', '--amend', '-m', 'better words'); self.assertEqual([s for *_, s in self.states()], ['kept'])
        time.sleep(1.1); (self.repo / 'n.txt').write_text('75\n', encoding='utf-8'); self.git('commit', '-qa', '--amend', '--no-edit')
        self.assertEqual([s for *_, s in self.states()], ['not known']); self.assertEqual(self.not_again(), '')

    def idea(self, tried, keep=True, name='app.py', **lines):
        """One try that sets lines of a file with twelve: `f='3'` makes the line `f = 3`. `None` takes the line out."""
        text = (self.repo / name).read_text(encoding='utf-8')
        for key, value in lines.items():
            text, hits = re.subn(rf'(?m)^{key} = .*\n', '' if value is None else f'{key} = {value}\n', text)
            if not hits: text += f'{key} = {value}\n'
        (self.repo / name).write_text(text, encoding='utf-8'); self.git('add', name); self.git('commit', '-qm', tried)
        self.attempt(0, tried, commit=False)
        if not keep: self.git('reset', '-q', '--hard', 'HEAD~1')

    def twelve_lines(self, name='app.py'):
        (self.repo / name).write_text(''.join(f'{key} = {number}\n' for number, key in enumerate('abcdefghijkl', 1)), encoding='utf-8')
        self.git('add', name); self.git('commit', '-qm', 'twelve lines'); self.git('branch', '-f', 'main')

    def squash(self): self.git('reset', '-q', '--soft', 'main'); self.git('commit', '-qm', 'the ideas of the night', clock=int(time.time()) + 120)  # in the morning, not in the same second

    def by_state(self): return {tried: state for tried, _, state in self.states()}

    def not_again(self): return next(line for line in self.ws('brief').stdout.splitlines() if line.startswith('Tries: ')).partition('Do not try again')[2]

    def test_a_rebase_over_an_edit_beside_it_keeps_the_answers(self):
        self.twelve_lines(); self.idea('f is 3', f=3); self.idea('i is 0', i=0, keep=False)
        self.git('switch', '-q', 'main'); text = (self.repo / 'app.py').read_text(encoding='utf-8'); (self.repo / 'app.py').write_text(text.replace('d = 4', 'd = 44'), encoding='utf-8')
        self.git('commit', '-qam', 'beside it'); self.git('switch', '-q', 'night'); self.git('rebase', '-q', 'main')
        self.assertEqual(self.by_state(), {'f is 3': 'kept', 'i is 0': 'undone'})

    def test_squashed_tries_stay_kept_and_the_undone_ones_undone(self):
        self.twelve_lines(); self.idea('f is 3', f=3); self.idea('a is 9', a=9, keep=False); self.idea('l is 9', l=9); self.squash()
        self.assertEqual(self.by_state(), {'f is 3': 'kept', 'a is 9': 'undone', 'l is 9': 'kept'})
        self.assertIn('a is 9', self.not_again()); self.assertNotIn('f is 3', self.not_again()); self.assertNotIn('l is 9', self.not_again())

    def test_a_file_added_to_the_commit_of_a_try_leaves_it_kept(self):
        self.twelve_lines(); self.idea('f is 3', f=3)
        (self.repo / 'README.md').write_text('About it.\n', encoding='utf-8'); self.git('add', 'README.md'); self.git('commit', '-q', '--amend', '--no-edit')
        self.assertEqual(self.by_state(), {'f is 3': 'kept'})

    def test_a_try_of_which_only_a_part_is_left_is_not_known_and_not_named_as_undone(self):
        self.twelve_lines(); self.idea('two at once', b=20, j=100); self.idea('j is 7', j=7); self.squash()
        self.assertEqual(self.by_state(), {'two at once': 'not known', 'j is 7': 'kept'})
        self.assertEqual(self.not_again(), ''); self.assertIn('Not known', self.ws('task', 'tries').stdout)

    def test_a_reset_try_of_which_a_later_one_has_a_line_is_not_known(self):
        self.twelve_lines(); self.idea('two at once', b=20, j=100, keep=False); self.idea('only b', b=20)
        self.assertEqual(self.by_state(), {'two at once': 'not known', 'only b': 'kept'}); self.assertEqual(self.not_again(), '')

    def test_a_try_that_only_takes_lines_out_is_told_apart_too(self):
        self.twelve_lines(); self.idea('without c', c=None); self.idea('without k', k=None, keep=False); self.squash()
        self.assertEqual(self.by_state(), {'without c': 'kept', 'without k': 'undone'})

    def test_new_moved_and_binary_files_of_squashed_tries(self):
        self.twelve_lines(); new = self.repo / 'größe mit leer.py'; new.write_text('fast = 1\n', encoding='utf-8'); self.git('add', '-A'); self.git('commit', '-qm', 'new file'); self.attempt(0, 'new file', commit=False)
        (self.repo / 'w.bin').write_bytes(b'\0\1\2'); self.git('add', '-A'); self.git('commit', '-qm', 'weights'); self.attempt(0, 'weights', commit=False)
        (self.repo / 'other.py').write_text('slow = 1\n', encoding='utf-8'); self.git('add', '-A'); self.git('commit', '-qm', 'other'); self.attempt(0, 'other', commit=False)
        self.git('mv', 'other.py', 'renamed.py'); self.squash()
        self.assertEqual(self.by_state(), {'new file': 'kept', 'weights': 'not known', 'other': 'not known'})

    def test_a_reset_try_that_was_put_back_by_hand_is_kept(self):
        self.twelve_lines(); self.idea('f is 3', f=3, keep=False); self.assertEqual(self.by_state(), {'f is 3': 'undone'})
        text = (self.repo / 'app.py').read_text(encoding='utf-8'); (self.repo / 'app.py').write_text(text.replace('f = 6', 'f = 3'), encoding='utf-8'); self.git('commit', '-qam', 'again, by hand')
        self.assertEqual(self.by_state(), {'f is 3': 'kept'})

    def test_squashed_commits_that_git_threw_away_are_not_called_undone(self):
        self.twelve_lines(); self.idea('f is 3', f=3); self.idea('l is 9', l=9); self.squash()
        self.git('reflog', 'expire', '--expire=now', '--all'); self.git('update-ref', '-d', 'ORIG_HEAD'); self.git('gc', '-q', '--prune=now')
        self.assertNotIn('undone', self.by_state().values()); self.assertEqual(self.not_again(), '')

    def test_a_loop_that_was_cleaned_up_keeps_its_answers(self):
        """One idea between two kept ones is reverted; in the morning it and its revert are dropped, so the lines around the last one are others."""
        self.twelve_lines(); self.idea('d is 1', d=1); self.idea('f is 1', f=1); self.idea('h is 1', h=1); self.git('revert', '--no-edit', 'HEAD~1')
        want = {'d is 1': 'kept', 'f is 1': 'undone', 'h is 1': 'kept'}; self.assertEqual(self.by_state(), want)
        kept = self.git('rev-parse', 'HEAD~3', 'HEAD~1').split(); self.git('reset', '-q', '--hard', 'main')
        for commit in kept: self.git('cherry-pick', commit)
        self.assertEqual(self.by_state(), want); self.assertNotIn('h is 1', self.not_again())

    def test_a_fixup_with_another_file_keeps_the_answers(self):
        self.twelve_lines(); self.idea('f is 3', f=3); (self.repo / 'README.md').write_text('About it.\n', encoding='utf-8'); self.git('add', 'README.md'); self.git('commit', '-qm', 'fixup! f is 3')
        self.git('-c', 'sequence.editor=true', 'rebase', '-q', '-i', '--autosquash', 'main'); self.assertEqual(self.git('rev-list', '--count', 'main..'), '1')
        self.assertEqual(self.by_state(), {'f is 3': 'kept'})

    def test_a_try_that_was_built_upon_is_kept_and_not_known_after_a_squash(self):
        self.twelve_lines(); self.idea('f is 3', f=3); self.idea('f is 2', f=2); self.assertEqual(self.by_state(), {'f is 3': 'kept', 'f is 2': 'kept'})
        self.squash(); self.assertEqual(self.by_state(), {'f is 3': 'not known', 'f is 2': 'kept'}); self.assertEqual(self.not_again(), '')

    SHOP = 'def load():\n    return read()\n\ndef parse():\n    return split()\n\nLIMIT = 10\nSLOW = True\nEND = 1\n'

    def change(self, tried, old, new, keep=True, name='app.py'):
        """One try that replaces a piece of a small program."""
        text = (self.repo / name).read_text(encoding='utf-8'); self.assertIn(old, text)
        (self.repo / name).write_text(text.replace(old, new, 1), encoding='utf-8'); self.git('commit', '-qam', tried); self.attempt(0, tried, commit=False)
        if not keep: self.git('reset', '-q', '--hard', 'HEAD~1')

    def shop(self):
        (self.repo / 'app.py').write_text(self.SHOP, encoding='utf-8'); self.git('add', 'app.py'); self.git('commit', '-qm', 'a small program'); self.git('branch', '-f', 'main')

    def test_the_same_line_at_another_place_does_not_make_an_undone_try_kept(self):
        self.shop(); self.change('cache parse', 'def parse', '@lru_cache\ndef parse', keep=False); self.change('cache load', 'def load', '@lru_cache\ndef load')
        self.assertIn(self.by_state().pop('cache parse'), ('undone', 'not known')); self.assertEqual(self.by_state()['cache load'], 'kept')
        self.squash(); self.assertIn(self.by_state().pop('cache parse'), ('undone', 'not known')); self.assertEqual(self.by_state()['cache load'], 'kept')

    def test_a_line_taken_out_and_reset_is_not_kept_when_a_later_try_changes_it(self):
        self.shop(); self.change('without SLOW', 'SLOW = True\n', '', keep=False); self.change('SLOW is False', 'SLOW = True', 'SLOW = False')
        self.assertEqual(self.by_state(), {'without SLOW': 'not known', 'SLOW is False': 'kept'})

    def test_a_new_line_that_the_next_try_tunes_is_not_undone_after_a_squash(self):
        self.shop(); self.change('a cache', 'LIMIT = 10\n', 'LIMIT = 10\nCACHE = 100\n'); self.change('a bigger cache', 'CACHE = 100', 'CACHE = 500'); self.squash()
        self.assertEqual(self.by_state(), {'a cache': 'not known', 'a bigger cache': 'kept'}); self.assertEqual(self.not_again(), '')

    def test_work_that_is_no_try_but_built_upon_one_counts_too(self):
        self.shop(); self.change('a cache', 'LIMIT = 10\n', 'LIMIT = 10\nCACHE = 100\n')
        text = (self.repo / 'app.py').read_text(encoding='utf-8'); (self.repo / 'app.py').write_text(text.replace('CACHE = 100', 'CACHE = 500'), encoding='utf-8'); self.git('commit', '-qam', 'tidy'); self.squash()
        self.assertEqual(self.by_state(), {'a cache': 'not known'}); self.assertEqual(self.not_again(), '')

    def test_a_setting_that_is_measured_after_a_revert_is_not_known(self):
        self.shop(); self.change('limit 20', 'LIMIT = 10', 'LIMIT = 20'); self.git('revert', '--no-edit', 'HEAD'); self.attempt(0, 'with eight workers', commit=False)
        self.assertEqual(self.by_state(), {'limit 20': 'undone', 'with eight workers': 'not known'}); self.assertNotIn('Last kept', self.ws('brief').stdout)
        self.git('revert', '--no-edit', 'HEAD'); self.attempt(0, 'with nine workers', commit=False)
        self.assertEqual(self.by_state(), {'limit 20': 'kept', 'with eight workers': 'not known', 'with nine workers': 'not known'})

    def test_a_reverted_try_that_was_picked_again_is_not_called_undone(self):
        self.shop(); self.change('limit 20', 'LIMIT = 10', 'LIMIT = 20'); commit = self.git('rev-parse', 'HEAD'); time.sleep(1.1)
        self.git('revert', '--no-edit', 'HEAD'); self.assertEqual(self.by_state(), {'limit 20': 'undone'}); self.git('cherry-pick', commit); self.assertEqual(self.by_state(), {'limit 20': 'not known'})
        self.git('commit', '-q', '--amend', '-m', 'limit again', '--date', '2020-01-01T00:00:00Z'); self.assertEqual(self.by_state(), {'limit 20': 'not known'}); self.assertEqual(self.not_again(), '')

    def test_a_new_file_of_a_reset_try_is_undone_and_a_file_mode_is_not_known(self):
        self.shop(); (self.repo / 'fast.py').write_text('x = 1\n', encoding='utf-8'); self.git('add', '-A'); self.git('commit', '-qm', 'new'); self.attempt(0, 'a new file', commit=False); self.git('reset', '-q', '--hard', 'HEAD~1')
        self.git('update-index', '--chmod=+x', 'app.py'); self.git('commit', '-qm', 'mode'); self.git('reset', '-q', '--hard'); self.attempt(0, 'can be started', commit=False); self.git('reset', '-q', '--hard', 'HEAD~1')
        self.assertEqual(self.by_state(), {'a new file': 'undone', 'can be started': 'not known'}); self.change('limit 20', 'LIMIT = 10', 'LIMIT = 20')
        self.assertEqual(self.by_state(), {'a new file': 'undone', 'can be started': 'not known', 'limit 20': 'kept'})

    def test_lines_that_moved_to_another_place_or_file_are_not_called_undone(self):
        self.shop(); self.change('a fast way', 'LIMIT = 10\n', 'LIMIT = 10\ndef fast():\n    return 1\n'); text = (self.repo / 'app.py').read_text(encoding='utf-8')
        (self.repo / 'app.py').write_text(text.replace('def fast():\n    return 1\n', ''), encoding='utf-8'); (self.repo / 'fast.py').write_text('def fast():\n    return 1\n', encoding='utf-8')
        self.git('add', '-A'); self.git('commit', '-qm', 'a file of its own'); self.assertEqual(self.by_state(), {'a fast way': 'kept'}); self.squash()
        self.assertEqual(self.by_state(), {'a fast way': 'not known'}); self.assertEqual(self.not_again(), '')

    def test_history_and_files_that_contradict_each_other_prove_nothing(self):
        self.shop(); self.change('limit 20', 'LIMIT = 10', 'LIMIT = 20'); self.assertEqual(self.by_state(), {'limit 20': 'kept'})
        self.git('revert', '--no-commit', 'HEAD'); self.git('commit', '-qm', 'back to ten'); self.assertEqual(self.by_state(), {'limit 20': 'not known'}); self.assertNotIn('Last kept', self.ws('brief').stdout)

    def test_two_tries_on_one_line_that_are_both_reset_are_not_kept(self):
        self.shop(); self.change('limit 20', 'LIMIT = 10', 'LIMIT = 20'); self.change('no limit', 'LIMIT = 20\n', ''); self.git('reset', '-q', '--hard', 'HEAD~2')
        self.assertEqual(self.by_state(), {'limit 20': 'undone', 'no limit': 'not known'})

    @unittest.skipIf(os.name == 'nt', 'Windows has no such file names')
    def test_a_file_name_with_a_line_break_is_compared_too(self):
        name = 'a\nb "c".py'; (self.repo / name).write_text('x = 1\ny = 1\n', encoding='utf-8'); self.git('add', '-A'); self.git('commit', '-qm', 'an odd name'); self.git('branch', '-f', 'main')
        self.change('x is 2', 'x = 1', 'x = 2', name=name); self.change('x is 3', 'x = 2', 'x = 3', name=name); self.squash()
        self.assertEqual(self.by_state(), {'x is 2': 'not known', 'x is 3': 'kept'})

    def test_a_line_that_moved_to_another_file_does_not_make_a_deletion_kept(self):
        self.shop(); self.change('without SLOW', 'SLOW = True\n', '', keep=False); text = (self.repo / 'app.py').read_text(encoding='utf-8')
        (self.repo / 'app.py').write_text(text.replace('SLOW = True\n', ''), encoding='utf-8'); (self.repo / 'slow.py').write_text('SLOW = True\n', encoding='utf-8'); self.git('add', '-A'); self.git('commit', '-qm', 'a file of its own')
        self.assertEqual(self.by_state(), {'without SLOW': 'not known'})

    def test_a_reverted_try_that_was_picked_again_and_moved_is_not_called_undone(self):
        self.shop(); self.change('a cache', 'LIMIT = 10\n', 'LIMIT = 10\nCACHE = 100\n'); commit = self.git('rev-parse', 'HEAD'); time.sleep(1.1); self.git('revert', '--no-edit', 'HEAD'); self.git('cherry-pick', commit)
        text = (self.repo / 'app.py').read_text(encoding='utf-8'); (self.repo / 'app.py').write_text(text.replace('CACHE = 100\n', ''), encoding='utf-8'); (self.repo / 'cache.py').write_text('CACHE = 100\n', encoding='utf-8')
        self.git('add', '-A'); self.git('commit', '-qm', 'a file of its own'); self.assertEqual(self.by_state(), {'a cache': 'not known'})

    def test_a_picked_try_is_found_beside_an_earlier_one_with_the_same_change_and_after_a_rebase(self):
        self.shop(); self.change('first time', 'SLOW = True\n', '', keep=False); time.sleep(1.1); self.change('second time', 'SLOW = True\n', ''); commit = self.git('rev-parse', 'HEAD'); time.sleep(1.1)
        self.git('revert', '--no-edit', 'HEAD'); self.assertEqual(self.by_state(), {'first time': 'undone', 'second time': 'undone'}); self.git('cherry-pick', commit); self.assertNotIn('undone', self.by_state().values())
        self.rebase('one.txt'); self.assertNotIn('undone', self.by_state().values()); self.assertEqual(self.not_again(), '')

    def test_a_picked_try_that_was_changed_after_a_rebase_is_not_called_undone(self):
        self.shop(); self.change('limit 20', 'LIMIT = 10', 'LIMIT = 20'); commit = self.git('rev-parse', 'HEAD'); time.sleep(1.1); self.git('revert', '--no-edit', 'HEAD'); self.git('cherry-pick', commit); self.rebase('one.txt')
        text = (self.repo / 'app.py').read_text(encoding='utf-8'); (self.repo / 'app.py').write_text(text.replace('SLOW = True', 'SLOW = 0'), encoding='utf-8'); self.git('commit', '-qam', 'beside it')
        self.assertEqual(self.by_state(), {'limit 20': 'not known'})

    def edit(self, title, *pairs):
        """A commit that is no try."""
        text = (self.repo / 'app.py').read_text(encoding='utf-8')
        for old, new in pairs: self.assertIn(old, text); text = text.replace(old, new)
        (self.repo / 'app.py').write_text(text, encoding='utf-8'); self.edits = getattr(self, 'edits', 0) + 1; self.git('commit', '-qam', title, clock=int(time.time()) + 120 * self.edits)  # no two in one second

    def test_a_try_that_was_taken_out_by_hand_beside_another_change_is_not_called_kept(self):
        self.shop(); self.change('limit 20', 'LIMIT = 10', 'LIMIT = 20'); self.edit('back, and not slow', ('LIMIT = 20', 'LIMIT = 10'), ('SLOW = True', 'SLOW = False'))
        self.assertEqual(self.by_state(), {'limit 20': 'not known'}); self.assertNotIn('limit 20', self.ws('brief').stdout)

    def code_with_its_start(self):
        """The start was measured on the commit that added the code, and a line of it stands twice."""
        (self.repo / 'app.py').write_text(self.SHOP + '\ndef other():\n    LIMIT = 10\n', encoding='utf-8'); self.git('add', 'app.py'); self.git('commit', '-qm', 'the code'); self.git('branch', '-f', 'main'); self.attempt(1, 'baseline', commit=False)

    def test_lines_from_before_a_try_do_not_look_moved_after_a_squash(self):
        self.code_with_its_start(); self.change('limit 20', 'LIMIT = 10', 'LIMIT = 20'); self.change('end 2', 'END = 1', 'END = 2'); self.squash()
        self.assertEqual(self.by_state(), {'baseline': 'kept', 'limit 20': 'kept', 'end 2': 'kept'})

    def test_lines_from_before_a_try_do_not_look_moved_after_a_reset(self):
        self.code_with_its_start(); self.change('second limit', 'return split()', 'LIMIT = 10', keep=False); self.change('end 2', 'END = 1', 'END = 2')
        self.assertEqual(self.by_state(), {'baseline': 'kept', 'second limit': 'undone', 'end 2': 'kept'})

    def test_a_reverted_try_that_came_back_beside_another_change_is_not_called_undone(self):
        self.shop(); self.change('limit 20', 'LIMIT = 10', 'LIMIT = 20'); self.git('revert', '--no-edit', 'HEAD'); self.assertEqual(self.by_state(), {'limit 20': 'undone'})
        self.edit('back again, and not slow', ('LIMIT = 10', 'LIMIT = 20'), ('SLOW = True', 'SLOW = False')); self.assertEqual(self.by_state(), {'limit 20': 'not known'})
        self.edit('another limit', ('LIMIT = 20', 'LIMIT = 30')); self.assertEqual(self.by_state(), {'limit 20': 'undone'})

    def test_an_answer_of_git_that_nobody_can_read_stops_nothing(self):
        self.shop(); self.change('limit 20', 'LIMIT = 10', 'LIMIT = 20'); self.change('end 2', 'END = 1', 'END = 2', keep=False); real = tries._raw
        def odd(repo, *args, **more):
            said = real(repo, *args, **more)
            return b'\n'.join(line for line in said.split(b'\n') if not line.startswith(b'diff --git ')) if '-U0' in args else said
        with mock.patch.object(tries, '_raw', odd): self.assertEqual(self.by_state(), {'limit 20': 'kept', 'end 2': 'not known'})

    def test_an_idea_taken_out_by_hand_with_each_next_one_is_not_called_kept(self):
        """Lines that stand side by side: the change of each commit is one place, and only a part of it is taken back."""
        self.shop(); self.change('limit 20', 'LIMIT = 10', 'LIMIT = 20'); self.change('limit back, not slow', 'LIMIT = 20\nSLOW = True', 'LIMIT = 10\nSLOW = False'); self.change('slow again, end 2', 'SLOW = False\nEND = 1', 'SLOW = True\nEND = 2')
        self.assertEqual(self.by_state(), {'limit 20': 'not known', 'limit back, not slow': 'not known', 'slow again, end 2': 'kept'})

    def test_a_revert_that_a_squash_swallowed_beside_another_change_is_not_called_kept(self):
        self.shop(); self.change('limit 20', 'LIMIT = 10', 'LIMIT = 20'); commit = self.git('rev-parse', 'HEAD'); self.git('revert', '--no-edit', 'HEAD'); self.edit('not slow', ('SLOW = True', 'SLOW = False'))
        self.git('reset', '-q', '--soft', commit); self.git('commit', '-qm', 'both in one'); self.assertEqual(self.by_state(), {'limit 20': 'not known'})

    def test_a_try_of_which_one_of_two_places_was_taken_out_by_hand_is_not_called_kept(self):
        self.shop(); self.edit('two places', ('LIMIT = 10', 'LIMIT = 20'), ('def parse', '@cache\ndef parse')); self.attempt(0, 'two places', commit=False)
        self.assertEqual(self.by_state(), {'two places': 'kept'}); self.edit('one out', ('LIMIT = 20', 'LIMIT = 10')); self.assertEqual(self.by_state(), {'two places': 'not known'})

    def test_a_revert_that_left_a_part_of_the_try_is_not_called_undone(self):
        self.shop(); self.edit('two places', ('LIMIT = 10', 'LIMIT = 20'), ('def parse', '@cache\ndef parse')); self.attempt(0, 'two places', commit=False); self.git('revert', '--no-edit', 'HEAD')
        self.assertEqual(self.by_state(), {'two places': 'undone'}); self.edit('one in again', ('LIMIT = 10', 'LIMIT = 20')); self.assertEqual(self.by_state(), {'two places': 'not known'})

    def test_a_revert_and_its_revert_in_one_commit_with_both_messages_leave_it_open(self):
        self.shop(); self.change('limit 20', 'LIMIT = 10', 'LIMIT = 20'); commit = self.git('rev-parse', 'HEAD'); said = []
        for _ in range(2): self.git('revert', '--no-edit', 'HEAD'); said.append(self.git('log', '-1', '--format=%B'))
        self.edit('not slow', ('SLOW = True', 'SLOW = False')); self.git('reset', '-q', '--soft', commit); self.git('commit', '-qm', '\n\n'.join([*said, 'not slow']))
        self.assertEqual(self.by_state(), {'limit 20': 'not known'}); self.assertEqual(self.not_again(), '')

    def test_a_blank_line_of_a_try_that_was_changed_since_leaves_it_open(self):
        two = self.SHOP.replace('LIMIT = 10', 'LIMIT = 20').replace('def load():\n', 'def load():\n\n')
        self.shop(); self.change('two places', self.SHOP, two); self.change('fill it', 'def load():\n\n', 'def load():\n    x = 1\n'); self.squash()
        self.assertEqual(self.by_state()['two places'], 'not known')

    def test_all_answers_of_git_together_have_one_time_limit(self):
        self.shop(); self.change('limit 20', 'LIMIT = 10', 'LIMIT = 20'); real = tries.subprocess.run
        def slow(*args, **more): time.sleep(.3); return real(*args, **more)
        with mock.patch.object(tries.subprocess, 'run', slow), mock.patch.object(tries, 'ALL', .8): begun = time.monotonic(); states = self.by_state(); took = time.monotonic() - begun
        self.assertEqual(states, {'limit 20': 'not known'}); self.assertLess(took, 2.5); self.assertEqual(self.by_state(), {'limit 20': 'kept'})

    def test_two_tries_with_the_same_words_are_judged_apart(self):
        self.twelve_lines(); self.idea('tune f', f=3, keep=False); self.idea('tune f', f=2); self.squash()
        self.assertEqual([state for *_, state in self.states()], ['not known', 'kept']); self.assertEqual(self.not_again(), '')

    def test_a_try_that_is_only_on_another_branch_is_undone_here(self):
        self.twelve_lines(); self.idea('f is 3', f=3); self.git('branch', 'aside'); self.git('reset', '-q', '--hard', 'HEAD~1'); self.assertEqual(self.by_state(), {'f is 3': 'undone'})
        self.git('merge', '-q', 'aside'); self.assertEqual(self.by_state(), {'f is 3': 'kept'})

    def test_a_branch_that_was_merged_and_deleted_is_not_known(self):
        self.twelve_lines(); self.idea('f is 3', f=3); self.git('switch', '-q', 'main'); self.git('merge', '-q', 'night'); self.git('branch', '-d', 'night')
        self.assertEqual(self.by_state(), {'f is 3': 'not known'})

    def test_an_idea_that_is_in_no_commit_is_never_kept(self):
        self.attempt(80, 'index'); self.attempt(0, 'with eight threads', commit=False); self.attempt(0, 'index', commit=False)
        self.assertEqual([state for *_, state in self.states()], ['kept', 'not known', 'kept'])  # a setting of the command is in no file; the same try measured again is
        (self.repo / 'fast.txt').write_text('10\n', encoding='utf-8'); self.attempt(0, 'a new file', commit=False)
        self.assertEqual(self.states()[-1][2], 'not committed'); self.assertRegex(self.ws('task', 'tries').stdout, r'index  <- last kept')

    def test_the_first_try_in_a_new_file_that_is_not_in_git_is_not_kept(self):
        (self.repo / 'fast.txt').write_text('10\n', encoding='utf-8'); self.attempt(0, 'a new file', commit=False)  # its commit is the one of main
        self.assertEqual(self.states()[-1][2], 'not committed')

    def test_a_commit_that_was_pushed_before_it_is_measured_counts_as_its_own(self):
        (self.repo / 'results.tsv').write_text('x', encoding='utf-8'); self.commit(80); self.git('update-ref', 'refs/remotes/origin/night', 'HEAD')
        self.attempt(0, 'index', commit=False); self.assertEqual(self.states()[-1][2], 'kept')

    def test_git_that_does_not_answer_makes_no_try_undone(self):
        self.twelve_lines(); self.idea('f is 3', f=3); self.idea('l is 9', l=9, keep=False); self.squash(); real = tries._raw
        for slow in ('diff-tree', 'cat-file', 'rev-list', 'log'):
            def ask(repo, *args, slow=slow, **more):
                if args[0] == slow: raise subprocess.TimeoutExpired('git', 2)
                return real(repo, *args, **more)
            with self.subTest(slow=slow), mock.patch.object(tries, '_raw', ask): self.assertEqual(set(self.by_state().values()), {'not known'})

    def test_a_hundred_lost_tries_are_judged_in_a_fixed_number_of_git_calls(self):
        self.twelve_lines(); base = self.git('rev-parse', 'HEAD'); rows = []
        git = lambda *args, data=b'': subprocess.run(['git', '-C', str(self.repo), *args], input=data, check=True, capture_output=True).stdout  # bytes: Windows writes other line ends
        text = git('cat-file', 'blob', f'{base}:app.py')
        for number in range(100):
            blob = git('hash-object', '-w', '--stdin', data=text.replace(b'f = 6', b'f = %d' % (number + 100))).decode().strip()
            tree = git('mktree', data=(self.git('ls-tree', base).replace(self.git('rev-parse', f'{base}:app.py'), blob) + '\n').encode()).decode().strip()
            rows.append(f'{core.now()}\t{self.git("commit-tree", tree, "-p", base, "-m", "try")}\t\t0\tseconds: {number}\tf is {number + 100}\n')
        tries.path(self.root, self.task).parent.mkdir(parents=True, exist_ok=True); tries.path(self.root, self.task).write_text(tries.HEAD + ''.join(rows), encoding='utf-8')
        (self.repo / 'app.py').write_bytes(text.replace(b'a = 1', b'a = 0')); self.git('commit', '-qam', 'the one that stays')
        with mock.patch.object(subprocess, 'run', wraps=subprocess.run) as asked: states = self.by_state()
        self.assertEqual(set(states.values()), {'undone'}); self.assertLess(asked.call_count, 16)
        (self.repo / 'app.py').write_bytes(text.replace(b'f = 6', b'f = 142')); self.git('commit', '-qam', 'one of them'); states = self.by_state()
        self.assertEqual((states.pop('f is 142'), set(states.values())), ('kept', {'not known'}))

    def test_many_squashed_tries_ask_git_a_few_times(self):
        self.twelve_lines()
        for number in range(6): self.idea(f'f is {number + 20}', f=number + 20, a=number, keep=number % 2 == 0)
        self.squash()
        with mock.patch.object(subprocess, 'run', wraps=subprocess.run) as asked: self.by_state()
        self.assertLess(asked.call_count, 14)

    def test_a_new_file_that_is_not_in_git_is_named_when_it_is_measured(self):
        (self.repo / 'fast.txt').write_text('10\n', encoding='utf-8')
        said = self.attempt(80, 'index').stderr
        self.assertIn('not in Git: fast.txt.', said); self.assertEqual(len(said.strip().splitlines()), 1); self.assertEqual(self.states()[-1][2], 'kept')
        self.git('add', 'fast.txt'); self.git('commit', '-qm', 'fast'); self.assertEqual(self.attempt(70, 'batches').stderr, '')

    def test_undone_commits_that_git_threw_away_are_not_known(self):
        self.attempt(80, 'index'); self.attempt(85, 'threads', keep=False)
        self.git('reflog', 'expire', '--expire=now', '--all'); self.git('update-ref', '-d', 'ORIG_HEAD'); self.git('gc', '-q', '--prune=now')
        self.assertEqual([s for *_, s in self.states()], ['kept', 'not known']); self.assertEqual(self.not_again(), '')

    def test_a_try_measured_before_its_commit_is_never_called_kept(self):
        (self.repo / 'n.txt').write_text('60\n', encoding='utf-8')
        run = self.attempt(60, 'index', commit=False)
        self.assertIn('Commit each try first', run.stderr)
        self.assertEqual([s for *_, s in self.states()], ['not committed'])
        self.assertIn('ws cannot tell whether it was kept', self.ws('task', 'tries').stdout)
        self.git('checkout', '--', 'n.txt'); self.attempt(0, 'the start', commit=False); self.assertEqual([s for *_, s in self.states()], ['not committed', 'kept'])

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

    def test_a_private_mark_at_any_place_of_a_row_hides_it(self):
        self.attempt(80, 'the zebra plan'); self.attempt(70, 'index'); place = tries.path(self.root, self.task); head, first, second = place.read_text(encoding='utf-8').splitlines(); cells = first.split('\t')
        for name, row in (('at the end', first + ' #private'), ('at the start', '#private ' + first), ('a command', '/private ' + first), ('over two cells', '\t'.join([*cells[:4], '<private>' + cells[4], cells[5] + '</private>'])),
                          ('around it', '<private>' + first + '</private>'), ('begun and never closed', '\t'.join([*cells[:4], '<private>' + cells[4], cells[5]]))):
            with self.subTest(name):
                place.write_text(f'{head}\n{second}\n{row}\n', encoding='utf-8'); self.assertEqual([state for *_, state in self.states()], ['kept', 'kept'])
                for command in (('task', 'tries'), ('brief',), ('resume',)): self.assertNotIn('zebra', self.ws(*command).stdout, command)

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
        self.assertIn('250 tries', table); self.assertIn('(1 to 150: ', table); self.assertIn('250 not known', table)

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
