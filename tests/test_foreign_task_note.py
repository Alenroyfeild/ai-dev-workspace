"""Without a task ID, a Git repository the workspace does not list gets no task; a task picked from another
repository in the remaining cases is named as belonging elsewhere."""
import io
import json
import os
import shutil
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from mcp import server
from test_ws import Base
from ws import cli, closed_followup, core

NOTE = 'not to the repository you are in. Run `ws start` here, or `unset WS_ROOT`.'
REFUSAL = 'is not in the workspace'
SAID = 'We decided: always use Foreign words in the report.'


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

    def test_a_git_folder_that_git_does_not_accept_is_not_called_a_repository(self):
        above = self.root.parent / f'{self.root.name}-above'; (above / '.git').mkdir(parents=True); self.addCleanup(shutil.rmtree, above, True)
        for folder in (above, above / 'sub'):
            folder.mkdir(exist_ok=True)
            with self.subTest(folder=folder.name):
                before = self.saved()
                code, out, err = self.ws(folder, 'remember', 'Totals are cents')
                self.assertEqual(code, 2, out + err)
                self.assertIn(f'Git does not accept the `.git` in {above.resolve()}', err)
                self.assertIn('no task was picked and nothing was read or saved', err)
                self.assertNotIn('This Git repository', err)
                self.assertNotIn('ws start', err)  # it would stop here too
                self.assertEqual(self.saved(), before)
        with mock.patch.dict(os.environ, PATH=str(above)):  # without Git nobody can tell: the sentence of before
            os.chdir(self.z)
            self.assertIn('This Git repository is not in the workspace', core.unlisted_hint(self.root))

    def setUp(self):
        super().setUp()
        self.addCleanup(os.chdir, os.getcwd())
        self.a, self.b, self.z = self.repo('a'), self.repo('b'), self.repo('z')
        self.listed(self.a)
        core.task_new(self.root, 'FT-1', 'Alpha work', repo=str(self.a), branch='fix')
        core.claim(self.root, 'FT-1', 'synthetic')
        os.chdir(self.a)
        core.checkpoint(self.root, 'FT-1', 'in_progress', 'Alpha next step.')

    def ws(self, cwd, *args, payload=None, pinned=True):
        os.chdir(cwd)
        out, err = io.StringIO(), io.StringIO()
        stdin = io.TextIOWrapper(io.BytesIO(json.dumps(payload or {}).encode()), encoding='utf-8')
        with redirect_stdout(out), redirect_stderr(err), mock.patch.object(sys, 'stdin', stdin), mock.patch.dict(os.environ, {'WS_ROOT': str(self.root)}):
            if not pinned: del os.environ['WS_ROOT']  # patch.dict puts it back
            code = cli.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def hook(self, cwd, client='claude'):
        payload = {'hook_event_name': 'SessionStart', 'session_id': 's1', 'cwd': str(cwd), 'source': 'startup'}
        _, out, _ = self.ws(cwd, 'brief', '--hook', '--client', client, payload=payload)
        return json.loads(out)['hookSpecificOutput']['additionalContext'] if out.startswith('{') else out  # no summary: plain text

    def record(self):
        return (self.root / 'vault/Tasks/FT-1.md').read_bytes()

    def one_and_two(self):
        for repos in ((self.a,), (self.a, self.b)):
            self.listed(*repos)
            with self.subTest(listed=len(repos)): yield

    def saved(self):
        """Every task file with its bytes: a changed record and a new task both show."""
        return {p.name: p.read_bytes() for p in (self.root / 'vault/Tasks').glob('*.md')}

    def clone(self):
        path = self.root.parent / f'{self.root.name}-clone'; self.addCleanup(shutil.rmtree, path, True)
        subprocess.run(['git', 'clone', '-q', str(self.a), str(path)], check=True, capture_output=True)
        self.assertEqual(subprocess.run(['git', '-C', str(path), 'branch', '--show-current'], capture_output=True, text=True).stdout.strip(), 'fix')
        return path.resolve()

    def assert_no_task_text(self, *texts):
        for text in texts:
            self.assertNotIn('Alpha', text)
            self.assertNotIn('FT-1', text)

    def test_brief_and_hook_give_no_task_and_write_nothing(self):
        clone = self.clone()
        for _ in self.one_and_two():
            for cwd in (self.z, clone):
                with self.subTest(folder=cwd.name):
                    before = self.saved()
                    code, out, err = self.ws(cwd, 'brief')
                    self.assertEqual(code, 0, err)
                    for text in (out, self.hook(cwd), self.hook(cwd, 'codex')):
                        self.assertIn(REFUSAL, text)
                        self.assert_no_task_text(text)
                    self.assertEqual(self.saved(), before)

    def test_saves_are_refused(self):
        clone = self.clone()
        ran = self.root.parent / f'{self.root.name}-ran'
        for _ in self.one_and_two():
            for cwd in (self.z, clone):
                for args in (('remember', 'Beta decision'), ('checkpoint', '--status', 'in_progress', '--next', 'Beta step.'),
                             ('check', '--status', 'in_progress', '--next', 'Gamma step.'),
                             ('check', '--', sys.executable, '-c', f'open({str(ran)!r}, "w")')):
                    with self.subTest(command=args[:2], folder=cwd.name):
                        before = self.saved()
                        code, out, err = self.ws(cwd, *args)
                        self.assertEqual(code, 2, out + err)
                        self.assertIn(REFUSAL, err)
                        self.assertIn('no task was picked', err)
                        self.assert_no_task_text(out, err)
                        self.assertEqual(self.saved(), before)
                        self.assertFalse(ran.exists())

    def test_reads_find_no_task_and_say_why(self):
        for _ in self.one_and_two():
            before = self.saved()
            for args, expected in ((('resume',), 0), (('export', '--handoff'), 0), (('pr-notes', '--json'), 2)):
                with self.subTest(command=args[0]):
                    code, out, err = self.ws(self.z, *args)
                    self.assertEqual(code, expected, out + err)
                    self.assertIn(REFUSAL, err)
                    if args[0] == 'resume': self.assertIn(REFUSAL, out)
                    self.assert_no_task_text(out, err)
            self.assertEqual(self.saved(), before)

    def test_a_named_task_still_reads_and_writes_from_another_repository(self):
        for n, _ in enumerate(self.one_and_two()):
            for args in (('remember', '--task', 'FT-1', f'Named decision {n}'),
                         ('checkpoint', 'FT-1', '--status', 'in_progress', '--next', f'Named step {n}.')):
                before = self.record()
                code, _, err = self.ws(self.z, *args)
                self.assertEqual(code, 0, err)
                self.assertIn('not to the repository you are in.', err)
                self.assertNotEqual(self.record(), before)
            code, out, err = self.ws(self.z, 'resume', 'FT-1')
            self.assertEqual(code, 0, err)
            self.assertIn(f'Named step {n}.', out)

    def test_open_branchless_tasks_are_not_listed_from_another_repository(self):
        core.task_new(self.root, 'FT-3', 'Alpha open work', repo=str(self.a))
        core.checkpoint(self.root, 'FT-3', 'in_progress', 'Alpha open step.')
        self.git(self.a, 'switch', '-q', 'main')
        self.git(self.z, 'switch', '-q', 'main')
        before = self.saved()
        for args in (('checkpoint', '--status', 'in_progress', '--next', 'Beta.'), ('remember', 'Beta'), ('brief',), ('resume',)):
            with self.subTest(command=args[0]):
                _, out, err = self.ws(self.z, *args)
                self.assert_no_task_text(out, err)
                self.assertNotIn('FT-3', out + err)
        self.assertEqual(self.saved(), before)

    def test_moved_repository_keeps_its_brief(self):
        moved = self.a.with_name(self.a.name + '-moved'); self.addCleanup(shutil.rmtree, moved, True)
        os.chdir(self.root)
        self.a.rename(moved)
        core._COMMON_DIRS.clear()
        self.assertNotIn('Alpha next step.', self.ws(moved, 'brief')[1])  # listed by hand, no link: any folder could say so
        (moved / '.ws-start.json').write_text(json.dumps({'workspace': str(self.root)}))
        code, out, err = self.ws(moved, 'brief')
        self.assertEqual(code, 0, err)
        self.assertIn('Alpha next step.', out)
        self.assertNotIn(REFUSAL, out)

    def stop_and_compact(self, cwd, client, session):
        line = ({'type': 'response_item', 'payload': {'type': 'message', 'role': 'user', 'content': [{'type': 'input_text', 'text': SAID}]}}
                if client == 'codex' else {'type': 'user', 'message': {'role': 'user', 'content': SAID}})
        used = ({'type': 'response_item', 'payload': {'type': 'function_call', 'name': 'shell', 'call_id': 'x', 'arguments': '{}'}}
                if client == 'codex' else {'type': 'assistant', 'message': {'role': 'assistant', 'content': [{'type': 'tool_use', 'name': 'Edit', 'input': {}}]}})
        transcript = self.root.parent / f'{self.root.name}-{session}.jsonl'; self.addCleanup(transcript.unlink, True)
        transcript.write_text(json.dumps(line) + '\n' + json.dumps(used) + '\n')
        replies = []
        for command, event in (('brief', 'SessionStart'), ('nudge', 'PreCompact'), ('nudge', 'Stop')):
            payload = {'hook_event_name': event, 'session_id': session, 'cwd': str(cwd), 'transcript_path': str(transcript)}
            code, out, err = self.ws(cwd, command, '--hook', '--client', client, payload=payload)
            self.assertEqual(code, 0, err)
            replies.append(out + err)
        return replies

    def test_stop_and_precompact_hooks_capture_nothing_from_another_repository(self):
        clone = self.clone()
        for _ in self.one_and_two():
            for client in ('claude', 'codex'):
                for cwd in (self.z, clone):
                    with self.subTest(client=client, folder=cwd.name):
                        before = self.saved()
                        replies = self.stop_and_compact(cwd, client, f'{client}-{cwd.name}-{len(core.config(self.root)["repos"])}')
                        self.assert_no_task_text(*replies)
                        self.assertEqual(self.saved(), before)
        self.listed(self.a)
        for client in ('claude', 'codex'):  # the same input does capture in the task's repository
            self.stop_and_compact(self.a, client, f'own-{client}')
            self.assertIn(b'Foreign words', self.record())

    def test_the_hook_answers_for_the_folder_its_input_names(self):
        payload = lambda cwd: {'hook_event_name': 'SessionStart', 'session_id': 'n1', 'cwd': str(cwd)}
        before = self.saved()
        for _ in self.one_and_two():
            _, out, err = self.ws(self.a, 'brief', '--hook', payload=payload(self.z))
            self.assertIn(REFUSAL, out)
            self.assert_no_task_text(out, err)
            self.assertEqual(self.saved(), before)
            self.assertIn('Alpha next step.', self.ws(self.z, 'brief', '--hook', payload=payload(self.a))[1])

    def mcp(self, method, **params):
        return server.handle(self.root, {'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params})['result']

    def test_mcp_tools_without_a_task_are_refused(self):
        for _ in self.one_and_two():
            os.chdir(self.z)
            before = self.saved()
            for name, arguments in (('remember', {'text': 'Beta decision'}), ('checkpoint', {'status': 'in_progress', 'next': 'Beta step.'})):
                with self.subTest(tool=name):
                    result = self.mcp('tools/call', name=name, arguments=arguments)
                    self.assertTrue(result['isError'], result)
                    self.assertIn(REFUSAL, result['content'][0]['text'])
                    self.assert_no_task_text(result['content'][0]['text'])
            for name in ('brief', 'nudge'):
                with self.subTest(tool=name):
                    text = self.mcp('tools/call', name=name, arguments={})['content'][0]['text']
                    self.assertNotIn('Alpha', text)
                    if name == 'brief': self.assertIn(REFUSAL, text)
            self.assertNotIn('Alpha', self.mcp('resources/read', uri='workspace://brief')['contents'][0]['text'])
            self.assertEqual(self.saved(), before)

    def test_task_new_and_start_still_work_in_another_repository(self):
        for args in (('task', 'new', 'FT-9', 'Zeta work'), ('claim', 'FT-9'), ('checkpoint', '--status', 'in_progress', '--next', 'Zeta step.')):
            code, _, err = self.ws(self.z, *args)
            self.assertEqual(code, 0, f'{args}: {err}')
        with mock.patch('ws.setup.detect', return_value=[]):
            code, out, err = self.ws(self.z, 'start', '--yes', '--no-import')
        self.assertEqual(code, 0, out + err)
        self.assertTrue((self.z / '.ws-start.json').is_file())
        code, _, err = self.ws(self.z, 'remember', 'Zeta decision', pinned=False)
        self.assertEqual(code, 0, err)
        self.assertNotIn(b'Zeta', self.record())

    def test_a_task_without_a_project_stays_out_of_a_project_that_the_notes_do_not_list(self):
        """With two listed projects `ws task new` cannot know the project and saves none. Before, such a task was shown in a third one too, and saves there went into it."""
        self.listed(self.a, self.b); core.checkpoint(self.root, 'FT-1', 'done')
        for args in (('task', 'new', 'FT-8', 'Alpha words'), ('claim', 'FT-8'), ('remember', '--task', 'FT-8', 'Alpha decision')): self.assertEqual(self.ws(self.a, *args)[0], 0)
        self.assertNotIn('repo: /', core.task_read(self.root, 'FT-8')['text'])
        for folder, shown in ((self.a, True), (self.b, True), (self.z, False)):  # the two listed ones share the notes
            _, out, err = self.ws(folder, 'brief'); self.assertEqual('Alpha decision' in out + err, shown, folder)
        before = core.task_read(self.root, 'FT-8')['text']
        for args in (('remember', 'Zeta decision'), ('checkpoint', '--status', 'in_progress', '--next', 'Zeta step.'), ('resume',), ('check', '--', sys.executable, '-c', '')):
            code, out, err = self.ws(self.z, *args); self.assertNotIn('Alpha', out + err, args); self.assertIn('is not in the workspace', out + err, args)
        self.assertEqual(core.task_read(self.root, 'FT-8')['text'], before)
        self.assertIn('Alpha decision', self.ws(self.z, 'resume', 'FT-8')[1])  # whoever names it gets it

    def test_a_task_that_0_5_0_claimed_there_is_picked_again_after_a_second_claim(self):
        self.listed(self.a, self.b); core.checkpoint(self.root, 'FT-1', 'done')
        for args in (('task', 'new', 'FT-9', 'Zeta work'), ('claim', 'FT-9'), ('remember', 'Zeta decision')): self.assertEqual(self.ws(self.z, *args)[0], 0, args)
        path = core._local_claim_path(self.root, 'FT-9'); old = json.loads(path.read_text(encoding='utf-8')); path.write_text(json.dumps({key: old[key] for key in ('worker', 'token')}), encoding='utf-8')
        self.assertNotIn('Zeta decision', ''.join(map(str, self.ws(self.z, 'brief')))); self.assertIn('"resumed": true', self.ws(self.z, 'claim', 'FT-9')[1])
        self.assertIn('Zeta decision', self.ws(self.z, 'brief')[1]); self.assertEqual(json.loads(path.read_text(encoding='utf-8')), old)
        self.ws(self.repo('y'), 'claim', 'FT-9'); self.assertEqual(json.loads(path.read_text(encoding='utf-8')), old)  # it keeps its place

    def test_a_task_made_and_claimed_in_such_a_project_is_picked_there_alone(self):
        self.listed(self.a, self.b); core.checkpoint(self.root, 'FT-1', 'done')
        for args in (('task', 'new', 'FT-9', 'Zeta work'), ('claim', 'FT-9'), ('remember', 'Zeta decision')): self.assertEqual(self.ws(self.z, *args)[0], 0, args)
        self.assertIn('Zeta decision', self.ws(self.z, 'brief')[1])
        y = self.repo('y'); self.assertNotIn('Zeta decision', ''.join(map(str, self.ws(y, 'brief'))))
        core._local_claim_path(self.root, 'FT-9').write_text('[]', encoding='utf-8')  # broken: not proven to be from here
        self.assertNotIn('Zeta decision', ''.join(map(str, self.ws(self.z, 'brief'))))

    def test_long_record_keeps_its_lines_inside_the_limits(self):
        self.listed(self.a, self.a.with_name('gone'))  # z looks like the moved one
        (self.z / '.ws-start.json').write_text(json.dumps({'workspace': str(self.root)}))
        words = ' '.join(f'w{i:02d}' for i in range(40))
        core.checkpoint(self.root, 'FT-1', 'in_progress', 'Alpha next step ' + words[:200],
                        notes={'Blockers': 'Alpha blocker ' + words[:100], 'Do not redo': 'Alpha dead end', 'Objective': words,
                               'Evidence': '- Check passed (exit 0): true at 0000000 on 2026-12-15T10:00:00Z'})
        # No longer picked in z (test_unknown_branch); this test is about the lines and the limits when the note is there.
        picked = mock.patch.object(core._Elsewhere, '__call__', return_value=False); picked.start(); self.addCleanup(picked.stop)
        decided = mock.patch.object(core, '_checkout_here', return_value=None); decided.start(); self.addCleanup(decided.stop)
        for form, decisions in (('short', 1), ('long', 8)):
            for n in range(decisions): core.remember(self.root, f'{form} rule {n}: {words}', 'FT-1')
            os.chdir(self.z)
            brief = core.brief_and_summary(self.root, hint=True)[0]
            self.assertEqual('older items' in brief, form == 'long', brief)
            hooked = self.hook(self.z).split('\n\nWorkspace rules')[0]
            for text, limit in ((brief, core.BRIEF_TOTAL_WORDS - 20), (hooked, core.BRIEF_TOTAL_WORDS)):
                with self.subTest(form=form, limit=limit):
                    for part in (NOTE, 'Alpha next step', 'Alpha blocker', 'Alpha dead end', 'passing check'): self.assertIn(part, text)
                    self.assertLessEqual(len(text.replace('[truncated: see task record]', '').split()), limit, text)

    def test_recently_closed_task_of_another_repository(self):
        core.checkpoint(self.root, 'FT-1', 'done')
        path = self.root / 'vault/Tasks/FT-1.md'
        for branch in ('fix', ''):
            text = core.set_meta(path.read_text(), {'branch': branch})
            path.write_bytes(core.set_section(text, closed_followup.SECTION, '> Ship the retry too.').encode())
            saved = core.section(path.read_text(), closed_followup.SECTION)
            state = {'followup_at': core.now(), 'followup_sha': core.digest_text(saved)}
            with mock.patch.object(closed_followup, '_state', return_value=state), mock.patch.object(closed_followup, '_path', return_value=path):
                for cwd, shown in ((self.z, False), (self.a, True)):
                    with self.subTest(branch=branch, folder=cwd.name):
                        os.chdir(cwd)
                        brief = core.brief_and_summary(self.root, hint=True)[0]
                        self.assertEqual('Recently closed: FT-1' in brief, shown, brief)
                        self.assertNotIn(NOTE, brief)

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
        os.chdir(self.root)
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
