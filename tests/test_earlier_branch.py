"""A new branch shows the newest decisions of the branches it was made from: under their names, and none from anywhere else."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from testutil import isolate_home, rmtree_owned, run_ws
from ws import answers, core, earlier_branch, resume

CENTS, HALF, SNAKE = 'Use integer cents, not Decimal.', 'Round half up, as the bank does.', 'Keep the JSON keys in snake case.'


class EarlierBranchTests(unittest.TestCase):
    """`feat` is the branch that setup claimed; every other one is made here."""

    def setUp(self):
        self.base = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(rmtree_owned, self.base, self.base)
        isolate_home(self, self.base)
        self.addCleanup(os.chdir, Path.cwd())
        self.repo = self.base / 'shop'; self.repo.mkdir()
        self.git(self.repo, 'init', '-q', '-b', 'feat'); self.git(self.repo, 'config', 'core.autocrlf', 'false')
        self.commit('a'); self.ws(self.repo, 'start', '--yes', '--assistants', 'claude')

    def git(self, repo, *args):
        cmd = ['git', '-C', str(repo), '-c', 'user.name=Synthetic', '-c', 'user.email=synthetic@example.invalid', '-c', 'core.hooksPath=/dev/null', *args]
        return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()

    def ws(self, repo, *args, **more):
        run = run_ws(*args, cwd=repo, **more)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        return run

    def start(self, repo=None):
        """(what the user reads, what the assistant gets) at a session start."""
        payload = {'hook_event_name': 'SessionStart', 'cwd': str(repo or self.repo), 'session_id': 's1', 'source': 'startup'}
        reply = json.loads(self.ws(repo or self.repo, 'brief', '--hook', '--client', 'claude', input=json.dumps(payload)).stdout)
        return reply.get('systemMessage', ''), reply['hookSpecificOutput']['additionalContext']

    def root(self, repo=None): return Path(json.loads(((repo or self.repo) / '.ws-start.json').read_text(encoding='utf-8'))['workspace'])

    def remember(self, *texts, repo=None):
        for text in texts: self.ws(repo or self.repo, 'remember', text)

    def commit(self, name='x', repo=None):
        repo = repo or self.repo
        (repo / f'{name}.py').write_text(f'{name} = 1\n', encoding='utf-8')
        self.git(repo, 'add', f'{name}.py'); self.git(repo, 'commit', '-qm', name)

    def branch(self, name, *decisions, commit=True, repo=None):
        """A branch made from the current one, with decisions and one commit."""
        self.git(repo or self.repo, 'switch', '-qc', name)
        self.remember(*decisions, repo=repo)
        if commit: self.commit(re.sub(r'\W', '_', name), repo)

    def new(self, name='two', *start, repo=None): self.git(repo or self.repo, 'switch', '-qc', name, *start)

    def shown(self, repo=None):
        """The lines from earlier branches; the same ones in the hook's text, `ws brief` and `ws resume`."""
        repo = repo or self.repo
        pick = lambda text: [l for l in text.splitlines() if l.startswith(('From branch ', '(+')) and 'branch' in l]
        by_hand = pick(self.ws(repo, 'brief').stdout)
        _, given = self.start(repo)
        self.assertEqual(pick(given), by_hand); self.assertEqual(pick(self.ws(repo, 'resume').stdout), by_hand)
        self.assertEqual(earlier_branch.HEADING in given, bool(by_hand))
        self.assertLess(len(given.split()), core.BRIEF_TOTAL_WORDS); self.assertLess(len(given), answers.LIMIT + 400)
        return by_hand

    def task(self, branch, repo=None):
        return next(t['id'] for t in core.task_list(self.root(repo)) if t['branch'] == branch)

    def record_of(self, branch): return core.task_path(self.root(), self.task(branch))

    # --- where it comes from ---

    def test_the_branch_it_was_made_from(self):
        self.branch('one', CENTS, HALF); self.new()
        self.assertEqual(self.shown(), [f'From branch one: {HALF}', f'From branch one: {CENTS}'])

    def test_it_needs_no_commit_when_git_names_the_branch(self):
        self.branch('one', CENTS, commit=False)
        for name, start in (('two', ()), ('three', ('one',))):
            self.new(name, *start); self.assertEqual(self.shown(), [f'From branch one: {CENTS}'], name); self.git(self.repo, 'switch', '-q', 'one')
        self.git(self.repo, 'branch', 'four'); self.git(self.repo, 'switch', '-q', 'feat'); self.git(self.repo, 'switch', '-q', 'four')
        self.assertEqual(self.shown(), [f'From branch one: {CENTS}'])  # made on `one`, opened from `feat`

    def test_a_merged_branch_also_when_it_is_deleted(self):
        for number, merge in enumerate((('--ff-only',), ('--no-ff', '-m', 'merge'))):
            with self.subTest(merge=merge[0]):
                name = f'one-{number}'
                self.branch(name, f'{CENTS} {number}'); self.git(self.repo, 'switch', '-q', 'feat'); self.git(self.repo, 'merge', '-q', *merge, name)
                self.new(f'kept-{number}'); self.assertIn(f'From branch {name}: {CENTS} {number}', self.shown())
                self.git(self.repo, 'switch', '-q', 'feat'); self.git(self.repo, 'branch', '-D', name)
                self.new(f'gone-{number}'); self.assertIn(f'From branch {name}: {CENTS} {number}', self.shown())
                self.git(self.repo, 'switch', '-q', 'feat')

    def test_a_finished_task_still_counts(self):
        self.branch('one', CENTS); self.ws(self.repo, 'checkpoint', '--status', 'done'); self.new()
        self.assertEqual(self.shown(), [f'From branch one: {CENTS}'])

    def test_the_branch_it_was_made_from_stands_before_merged_ones(self):
        self.remember('Ask before a release.')
        self.branch('one', CENTS, HALF, SNAKE); self.git(self.repo, 'switch', '-q', 'feat'); self.git(self.repo, 'merge', '-q', 'one'); self.new()
        lines = self.shown()
        self.assertEqual(lines[:3], ['From branch feat: Ask before a release.', f'From branch one: {SNAKE}', f'From branch one: {HALF}'])
        self.assertEqual(lines[3], f'(+1 from branch one: ws task show {self.task("one")})')

    def test_a_decision_saved_there_later_says_so(self):
        self.branch('one', CENTS); self.new(); self.git(self.repo, 'switch', '-q', 'one')
        with mock.patch.object(core, 'now', return_value='2099-01-01T00:00:00+00:00'): self.remember(HALF)
        self.git(self.repo, 'switch', '-q', 'two')
        self.assertEqual(self.shown(), [f'From branch one (last decision newer than this branch): {text}' for text in (HALF, CENTS)])

    def test_a_remote_branch_and_a_name_with_a_slash(self):
        self.branch('fix/one', CENTS); self.branch('one', HALF)
        copy = self.base / 'server.git'; self.git(self.repo, 'clone', '-q', '--bare', '.', str(copy)); self.git(self.repo, 'remote', 'add', 'origin', str(copy)); self.git(self.repo, 'fetch', '-q', 'origin')
        self.new('two', '--no-track', 'origin/fix/one'); self.assertEqual(self.shown(), [f'From branch fix/one: {CENTS}'])

    def test_a_linked_worktree(self):
        self.branch('one', CENTS); self.git(self.repo, 'switch', '-q', 'feat'); self.git(self.repo, 'merge', '-q', 'one'); self.git(self.repo, 'branch', '-d', 'one')
        side = self.base / 'side'; self.git(self.repo, 'worktree', 'add', '-q', '-b', 'two', str(side)); self.ws(side, 'start', '--yes', '--assistants', 'claude')
        self.assertEqual(self.shown(side), [f'From branch one: {CENTS}'])
        # and the other way round: decided and committed in the worktree
        time.sleep(1.1)  # saved times are whole seconds; on a fast machine both decisions fell into the same one
        self.commit('side_file', side); self.remember(HALF, repo=side); self.git(self.repo, 'merge', '-q', 'two'); self.new('three')
        self.assertEqual(self.shown(), [f'From branch two: {HALF}', f'From branch one: {CENTS}'])

    # --- what must never be shown ---

    def test_a_branch_beside_it_is_not_shown(self):
        self.branch('idea', 'Drop the command line.', commit=False); self.git(self.repo, 'switch', '-q', 'feat')  # same commit, never merged
        self.new(); self.assertEqual(self.shown(), [])
        self.git(self.repo, 'switch', '-q', 'feat'); self.branch('other', CENTS); self.git(self.repo, 'switch', '-q', 'feat')  # own commit, never merged
        self.new('three'); self.assertEqual(self.shown(), [])

    def test_a_merge_after_the_start_is_not_what_it_was_made_from(self):
        self.new(); self.git(self.repo, 'switch', '-q', 'feat'); self.branch('one', CENTS); self.git(self.repo, 'switch', '-q', 'feat'); self.git(self.repo, 'merge', '-q', 'one')
        self.git(self.repo, 'switch', '-q', 'two'); self.assertEqual(self.shown(), [])

    def test_work_that_went_on_after_the_merge_is_not_shown(self):
        self.branch('one', CENTS); self.git(self.repo, 'switch', '-q', 'feat'); self.git(self.repo, 'merge', '-q', 'one')
        self.git(self.repo, 'switch', '-q', 'one'); self.commit('later'); self.git(self.repo, 'switch', '-q', 'feat'); self.new()
        self.assertEqual(self.shown(), [])

    def test_a_dropped_branch_with_the_name_of_a_merged_one_is_not_shown(self):
        self.branch('one', CENTS); self.ws(self.repo, 'checkpoint', '--status', 'done'); self.git(self.repo, 'switch', '-q', 'feat'); self.git(self.repo, 'branch', '-D', 'one')
        time.sleep(1.1); self.branch('one', HALF, commit=False); self.commit('again'); self.ws(self.repo, 'checkpoint', '--status', 'in_progress', '--next', 'Merge it')
        self.git(self.repo, 'switch', '-q', 'feat'); self.git(self.repo, 'merge', '-q', '--no-ff', '-m', 'm', 'one'); self.git(self.repo, 'branch', '-d', 'one'); self.new()
        self.assertEqual(self.shown(), [f'From branch one: {HALF}'])

    def test_a_later_branch_with_the_name_of_the_one_it_was_made_from_is_not_shown(self):
        self.branch('one', CENTS); self.new(); self.assertEqual(self.shown(), [f'From branch one: {CENTS}']); self.git(self.repo, 'switch', '-q', 'feat'); self.git(self.repo, 'branch', '-D', 'one')
        time.sleep(2.1); self.git(self.repo, 'switch', '-qc', 'one'); self.git(self.repo, 'switch', '-q', 'two')
        self.assertEqual(self.shown(), [f'From branch one: {CENTS}'])  # nobody saved on the later one: these are still the notes of the first
        self.git(self.repo, 'switch', '-q', 'one'); self.remember(HALF); self.git(self.repo, 'switch', '-q', 'two')
        self.assertEqual(self.shown(), [])

    def test_a_used_branch_name_goes_by_its_newest_start(self):
        self.branch('one', CENTS); self.new(); self.git(self.repo, 'switch', '-q', 'feat'); self.git(self.repo, 'branch', '-D', 'two')
        start = self.git(self.repo, 'rev-parse', 'feat')
        log = [(start, 100, 'checkout: moving from one to two'), (start, 200, 'checkout: moving from feat to two')]
        own = [(start, 199, 'branch: Created from HEAD')]
        self.assertEqual(earlier_branch._made(self.repo, 'two', own, log), (start, 199, ('feat',)))
        self.assertEqual(earlier_branch._made(self.repo, 'two', own, log[:1]), (start, 199, ()))  # opened long before: names nothing

    def test_a_rebase_alone_is_no_commit(self):
        rows = [('a' * 40, 1, 'checkout: moving from main to one'), ('b' * 40, 2, 'rebase (finish): returning to refs/heads/one')]
        self.assertEqual(earlier_branch._last_commits(rows), {})
        self.assertEqual(earlier_branch._last_commits([rows[0], ('c' * 40, 1, 'commit: x'), rows[1]]), {'one': (2, 'b' * 40)})

    def test_another_project_in_the_same_workspace(self):
        other = self.base / 'other'; other.mkdir(); self.git(other, 'init', '-q', '-b', 'feat')
        (other / 'b.py').write_text('b = 1\n', encoding='utf-8'); self.git(other, 'add', 'b.py'); self.git(other, 'commit', '-qm', 'one')
        root = self.root(); settings = json.loads((root / 'workspace.json').read_text(encoding='utf-8'))
        settings['repos'].append(str(other)); (root / 'workspace.json').write_text(json.dumps(settings), encoding='utf-8')
        core.task_new(root, 'OTHER', 'Work there', branch='one', repo=str(other)); core.claim(root, 'OTHER', 'local'); core.remember(root, 'Only for the other project.', 'OTHER')
        self.branch('one', CENTS); self.new()
        self.assertEqual(self.shown(), [f'From branch one: {CENTS}'])

    def test_a_copy_of_the_repository_is_another_place(self):
        self.branch('one', CENTS); copy = self.base / 'copy'; shutil.copytree(self.repo, copy)
        for left in ('.ws-start.json', '.claude'): (shutil.rmtree if (copy / left).is_dir() else Path.unlink)(copy / left)
        self.git(copy, 'switch', '-qc', 'two')
        self.assertEqual(earlier_branch.sources(self.root(), copy.resolve(), 'two'), [])

    def test_only_what_somebody_saved_as_a_decision(self):
        self.branch('one', CENTS); path = self.record_of('one'); text = path.read_text(encoding='utf-8')
        chat = '<!-- ws:captured:0123 -->\n### Captured 2026-12-24 (unverified transcript)\nDecision: from the chat\n<!-- /ws:captured -->'
        native = '### Imported 2026-12-24 (unverified)\nDecision: from an import\n<!-- /ws:imported -->'
        handoff = core.section(text, 'Handoff')
        path.write_text(core.set_section(text, 'Handoff', f'{handoff}\nReplaced 2026-12-24 by: x | was: old one\nDecision: a hint #private\nDecision: a colour\n  /private the word is amber\n<private>Decision: hidden</private>\nA note.\n\n{native}\n\n{chat}'), encoding='utf-8')
        self.new(); self.assertEqual(self.shown(), [f'From branch one: {CENTS}'])

    def test_a_task_with_a_conflict_is_left_out(self):
        self.branch('one', CENTS); path = self.record_of('one'); text = path.read_text(encoding='utf-8')
        path.write_text(core.set_section(text, 'Findings', '<<<<<<< ours\na\n=======\nb\n>>>>>>> theirs'), encoding='utf-8'); self.new()
        self.assertEqual(self.shown(), [])

    def test_without_a_reflog_nothing_is_guessed(self):
        self.git(self.repo, 'config', 'core.logAllRefUpdates', 'false'); shutil.rmtree(self.repo / '.git/logs')
        self.branch('one', CENTS); self.new()
        self.assertEqual(self.shown(), [])

    # --- never as the new branch's own ---

    def test_the_new_record_stays_empty_and_nothing_is_counted_as_its_own(self):
        self.branch('one', CENTS, HALF); self.new()
        said, given = self.start()
        new = self.task('two')
        self.assertEqual(said, f'No saved memory yet for {new} · 2 decisions from earlier branches shown · next: ws remember "<decision>" or /handoff')
        self.assertNotIn(CENTS, core.task_path(self.root(), new).read_text(encoding='utf-8'))
        for line in given.splitlines():
            if CENTS in line or HALF in line: self.assertTrue(line.startswith('From branch one: '), line)
        self.assertNotIn(CENTS, self.ws(self.repo, 'pr-notes').stdout + self.ws(self.repo, 'export', '--handoff').stdout)
        self.assertIn(resume.SAFETY, given)

    def test_the_safety_line_stands_before_them_without_a_task_too(self):
        self.branch('one', CENTS); self.new()
        text = self.ws(self.repo, 'brief').stdout
        self.assertIn('has no task yet', text); self.assertLess(text.index(resume.SAFETY), text.index(earlier_branch.HEADING))

    def test_it_ends_with_the_first_decision_of_the_branch(self):
        own = {'a decision': ('remember', SNAKE), 'private': None}
        self.branch('one', CENTS)
        for number, (what, command) in enumerate(own.items()):
            with self.subTest(what):
                self.new(f'new-{number}', 'one'); self.assertEqual(len(self.shown()), 1)
                if command: self.ws(self.repo, *command)
                else:
                    path = self.record_of(f'new-{number}'); path.write_text(core.set_section(path.read_text(encoding='utf-8'), 'Handoff', '<private>mine</private>'), encoding='utf-8')
                self.assertEqual(self.shown(), [])

    def test_a_next_step_and_a_rejected_approach_are_no_decision(self):
        self.branch('one', CENTS); self.new()
        self.ws(self.repo, 'checkpoint', '--status', 'in_progress', '--note', 'Do not redo=Floats', '--next', 'Write the test')
        self.assertEqual(self.shown(), [f'From branch one: {CENTS}'])
        given = self.start()[1]; self.assertIn('Next action: Write the test', given); self.assertIn('Do not redo: Floats', given)

    def test_a_captured_chat_is_no_note(self):
        self.branch('one', CENTS); self.new(); self.start()
        path = self.record_of('two'); text = path.read_text(encoding='utf-8')
        chat = f'<!-- ws:captured:0123 -->\n### Captured 2026-12-24 (unverified transcript)\n{core.CAPTURE_CONSTRAINT_LABEL} Use floats here.\n<!-- /ws:captured -->'
        path.write_text(core.set_section(text, 'Handoff', chat), encoding='utf-8')
        self.assertEqual(self.shown(), [f'From branch one: {CENTS}'])

    def test_the_branch_itself_and_a_renamed_one(self):
        self.branch('one', CENTS); self.assertEqual(self.shown(), [])
        self.git(self.repo, 'branch', '-m', 'one', 'uno'); self.assertEqual(self.shown(), [])  # its own notes follow it

    # --- room ---

    def test_whole_or_only_counted(self):
        long = 'Never ' + 'really ' * 60 + 'round.'
        self.branch('one', CENTS, long); self.new()
        self.assertEqual(self.shown(), [f'From branch one: {CENTS}', f'(+1 from branch one: ws task show {self.task("one")})'])
        self.git(self.repo, 'switch', '-q', 'feat'); self.branch('three', long); self.new('four')
        self.assertEqual(self.shown(), [f'(+1 from branch three: ws task show {self.task("three")})'])

    def test_no_line_of_the_brief_gives_way(self):
        found = [('one', 'BR-1', '', [CENTS, HALF, SNAKE])]
        for words in range(120):
            text = ' '.join([resume.SAFETY] + ['word'] * words)
            longer = earlier_branch.add(text, found, 120, 1000)
            self.assertTrue(longer.startswith(text)); self.assertLessEqual(len(longer.split()), max(120, len(text.split())))
        self.assertEqual(earlier_branch.add('x', found, 500, 100), 'x')  # characters count too
        self.branch('one', CENTS, HALF, SNAKE); self.new(); self.start()
        for number in range(3): self.ws(self.repo, 'lesson', 'add', f'Rule {number}: ' + 'word ' * 12, '--always')
        with_them = self.ws(self.repo, 'brief').stdout.splitlines()
        with mock.patch.object(earlier_branch, 'sources', return_value=[]): without = self.ws(self.repo, 'brief').stdout.splitlines()
        self.assertEqual([l for l in with_them if l in without], without); self.assertGreater(len(with_them), len(without))

    def test_the_same_words_stand_once_and_old_ones_say_their_age(self):
        self.branch('one', CENTS); self.branch('mid', CENTS, HALF); self.new()
        self.assertEqual(self.shown(), [f'From branch mid: {HALF}', f'From branch mid: {CENTS}'])
        path = self.record_of('mid'); text = path.read_text(encoding='utf-8')
        path.write_text(core.set_meta(text, {'remembered_at': '2020-01-01T00:00:00+00:00', 'checkpoint_at': '2020-01-01T00:00:00+00:00'}), encoding='utf-8')
        self.assertRegex(self.shown()[0], r'^From branch mid \(last saved \d+ days ago\): ')

    def test_an_mcp_answer_names_no_shell_command(self):
        self.branch('one', CENTS, HALF, SNAKE, 'One table per currency.'); self.new(); self.start()
        page = resume.build(self.root(), self.task('two'), notices=[], mcp=True)
        self.assertIn(f'(+1 from branch one: read_task tool, {self.task("one")})', page)


if __name__ == '__main__':
    unittest.main()
