"""A task picked without an ID, while standing in another Git repository, is named as belonging elsewhere."""
import io
import json
import os
import shutil
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from test_ws import Base
from ws import cli, closed_followup, core

NOTE = 'not to the repository you are in. Run `ws start` here, or `unset WS_ROOT`.'


class ForeignTaskNoteTests(Base):
    def git(self, repo, *args):
        cmd = ['git', '-C', str(repo), '-c', 'user.name=Synthetic', '-c', 'user.email=synthetic@example.invalid', '-c', 'core.hooksPath=/dev/null', *args]
        subprocess.run(cmd, check=True, capture_output=True, text=True)

    def repo(self, name):
        path = self.root.parent / f'{self.root.name}-{name}'
        path.mkdir(); self.addCleanup(shutil.rmtree, path, True)
        self.git(path, 'init', '-q', '-b', 'main'); self.git(path, 'commit', '-qm', 'x', '--allow-empty'); self.git(path, 'switch', '-qc', 'fix')
        return path.resolve()

    def listed(self, *repos):
        path = self.root / 'workspace.json'
        config = json.loads(path.read_text()); config['repos'] = [str(r) for r in repos]; path.write_text(json.dumps(config))

    def setUp(self):
        super().setUp()
        self.addCleanup(os.chdir, os.getcwd())
        self.a, self.b, self.z = self.repo('a'), self.repo('b'), self.repo('z')
        self.listed(self.a)
        core.task_new(self.root, 'FT-1', 'Alpha work', repo=str(self.a), branch='fix')
        core.claim(self.root, 'FT-1', 'synthetic')
        os.chdir(self.a)
        core.checkpoint(self.root, 'FT-1', 'in_progress', 'Alpha next step.')

    def ws(self, cwd, *args, payload=None):
        os.chdir(cwd)
        out, err = io.StringIO(), io.StringIO()
        stdin = io.TextIOWrapper(io.BytesIO(json.dumps(payload or {}).encode()), encoding='utf-8')
        with redirect_stdout(out), redirect_stderr(err), mock.patch.object(sys, 'stdin', stdin), mock.patch.dict(os.environ, {'WS_ROOT': str(self.root)}):
            code = cli.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def hook(self, cwd, client='claude'):
        payload = {'hook_event_name': 'SessionStart', 'session_id': 's1', 'cwd': str(cwd), 'source': 'startup'}
        _, out, _ = self.ws(cwd, 'brief', '--hook', '--client', client, payload=payload)
        return json.loads(out)['hookSpecificOutput']['additionalContext']

    def record(self):
        return (self.root / 'vault/Tasks/FT-1.md').read_bytes()

    def one_and_two(self):
        for repos in ((self.a,), (self.a, self.b)):
            self.listed(*repos)
            with self.subTest(listed=len(repos)): yield

    def test_brief_and_hook_say_it_and_write_nothing(self):
        for _ in self.one_and_two():
            before = self.record()
            for text in (self.ws(self.z, 'brief')[1], self.hook(self.z), self.hook(self.z, 'codex')):
                self.assertIn(f'Note: task FT-1 belongs to {self.a}, {NOTE}', text)
                self.assertIn('Alpha next step.', text)
            self.assertEqual(self.record(), before)

    def test_saves_say_it(self):
        for _ in self.one_and_two():
            for args in (('remember', 'Beta decision'), ('checkpoint', '--status', 'in_progress', '--next', 'Beta step.'),
                         ('check', '--status', 'in_progress', '--next', 'Gamma step.'), ('check', '--', sys.executable, '-c', 'pass')):
                with self.subTest(command=args[0]):
                    code, _, err = self.ws(self.z, *args)
                    self.assertEqual(code, 0, err)
                    self.assertIn(NOTE, err)

    def test_reads_say_it_without_writing_and_json_still_parses(self):
        for _ in self.one_and_two():
            before = self.record()
            for args in (('resume',), ('export', '--handoff'), ('pr-notes', '--json')):
                with self.subTest(command=args[0]):
                    code, out, err = self.ws(self.z, *args)
                    self.assertEqual(code, 0, err)
                    self.assertIn(NOTE, err)
                    self.assertNotIn(NOTE, out)
                    if '--json' in args: self.assertEqual(json.loads(out)['task'], 'FT-1')
            self.assertEqual(self.record(), before)

    def test_long_record_keeps_its_lines_inside_the_limits(self):
        words = ' '.join(f'w{i:02d}' for i in range(40))
        core.checkpoint(self.root, 'FT-1', 'in_progress', 'Alpha next step ' + words[:200],
                        notes={'Blockers': 'Alpha blocker ' + words[:100], 'Do not redo': 'Alpha dead end', 'Objective': words,
                               'Evidence': '- Check passed (exit 0): true at 0000000 on 2026-12-15T10:00:00Z'})
        for form, decisions in (('short', 1), ('long', 8)):
            for n in range(decisions): core.remember(self.root, f'{form} rule {n}: {words}', 'FT-1')
            os.chdir(self.z)
            brief = core.brief_and_summary(self.root, hint=True)[0]
            self.assertEqual('older items' in brief, form == 'long', brief)
            hooked = self.hook(self.z).split('\n\nWorkspace rules')[0]
            for text, limit in ((brief, core.BRIEF_WORDS if form == 'short' else 194), (hooked, core.BRIEF_TOTAL_WORDS)):
                with self.subTest(form=form, limit=limit):
                    for part in (NOTE, 'Alpha next step', 'Alpha blocker', 'Alpha dead end', 'passing check'): self.assertIn(part, text)
                    self.assertLessEqual(len(text.replace('[truncated: see task record]', '').split()), limit, text)

    def test_recently_closed_task_of_another_repository(self):
        core.checkpoint(self.root, 'FT-1', 'done')
        path = self.root / 'vault/Tasks/FT-1.md'
        path.write_bytes(core.set_section(path.read_text(), closed_followup.SECTION, '> Ship the retry too.').encode())
        saved = core.section(path.read_text(), closed_followup.SECTION)
        state = {'followup_at': core.now(), 'followup_sha': core.digest_text(saved)}
        with mock.patch.object(closed_followup, '_state', return_value=state), mock.patch.object(closed_followup, '_path', return_value=path):
            for cwd, expected in ((self.z, True), (self.a, False)):
                os.chdir(cwd)
                brief = core.brief_and_summary(self.root, hint=True)[0]
                self.assertIn('Recently closed: FT-1', brief)
                self.assertEqual(NOTE in brief, expected, brief)

    def assert_quiet(self, cwd):
        os.chdir(cwd)
        self.assertEqual(core.foreign_task_note(self.root, 'FT-1'), '')

    def test_no_note_where_the_folder_is_the_tasks_own_or_unknown(self):
        sub = self.a / 'sub'; sub.mkdir()
        tree = self.root.parent / f'{self.root.name}-tree'; self.addCleanup(shutil.rmtree, tree, True)
        self.git(self.a, 'worktree', 'add', '-q', str(tree), '-b', 'other')
        plain = self.root.parent / f'{self.root.name}-plain'; plain.mkdir(); self.addCleanup(shutil.rmtree, plain, True)
        nested = self.a / 'nested'; nested.mkdir()  # like a submodule: another Git folder, but inside the task's own
        self.git(nested, 'init', '-q')
        for _ in self.one_and_two():
            for cwd in (self.a, sub, nested, tree, plain, self.root): self.assert_quiet(cwd)
            for text in (self.ws(self.a, 'brief')[1], self.hook(self.a), self.ws(self.a, 'remember', 'Own decision')[2]):
                self.assertNotIn(NOTE, text)
        self.git(self.root, 'init', '-q')
        self.assert_quiet(self.root); self.assert_quiet(self.root / 'vault')

    def test_no_note_without_a_saved_repository_or_after_it_moved(self):
        core.task_new(self.root, 'FT-2', 'Anywhere')
        path = self.root / 'vault/Tasks/FT-2.md'
        path.write_bytes(core.set_meta(path.read_text(), {'repo': ''}).encode())
        os.chdir(self.z)
        self.assertEqual(core.foreign_task_note(self.root, 'FT-2'), '')
        self.assertIn(NOTE, core.foreign_task_note(self.root, 'FT-1'))
        self.a.rename(self.a.with_name(self.a.name + '-moved')); self.addCleanup(shutil.rmtree, self.a.with_name(self.a.name + '-moved'), True)
        core._COMMON_DIRS.clear()
        self.assert_quiet(self.z)

    def test_a_failing_check_means_no_note(self):
        os.chdir(self.z)
        with mock.patch.object(core, '_common_dir', return_value=''):
            self.assertEqual(core.foreign_task_note(self.root, 'FT-1'), '')
        self.assertEqual(core.foreign_task_note(self.root, 'NOPE-1'), '')


if __name__ == '__main__':
    import unittest
    unittest.main()
