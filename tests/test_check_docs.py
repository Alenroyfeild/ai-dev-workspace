"""When only documents changed since a passed `ws check`, every view names them and still calls the result old. Any other change is worded as before.
Everything runs `ws` as a program, except where a test changes a saved file."""
import json
import os
import re
import shlex
import subprocess
import sys
import unittest
from pathlib import Path

from test_ws import Base

WS = Path(__file__).resolve().parents[1] / 'bin/ws'
TEST = ('git', 'diff', '--stat')
INFO = 'Last passing check (possibly outdated): git diff --stat at '


class CheckDocsTests(Base):
    def setUp(self):
        super().setUp()
        self.repo = self.root / 'fixture'; self.repo.mkdir()
        self.git('init', '-q', '-b', 'main')
        self.git('config', 'core.autocrlf', 'false')  # a Windows runner's own setting would put restored files back with other line ends
        for name in ('app.py', 'README.md', 'docs/guide.md', 'docs/setup.rst', 'requirements.txt'): self.write(name, 'one\n')
        self.git('add', '-A'); self.git('commit', '-qm', 'first')
        tools = self.root / 'tools'; tools.mkdir()  # `ws` as an installed one: a step is offered only when it can run
        if os.name == 'nt': (tools / 'ws.cmd').write_text(f'@"{sys.executable}" "{WS}" %*\n')
        else: (tools / 'ws').write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} {shlex.quote(str(WS))} "$@"\n'); (tools / 'ws').chmod(0o755)
        self.env = {**os.environ, 'WS_OFFLINE': '1', 'PATH': f'{tools}{os.pathsep}{os.environ.get("PATH", "")}'}
        self.ws('task', 'new', 'DO-1', 'Publish daily output', '--repo', str(self.repo))
        self.ws('claim', 'DO-1', '--worker', 'synthetic')
        self.ws('checkpoint', 'DO-1', '--status', 'in_progress', '--next', 'Finish the output.')
        self.check()

    def git(self, *args):
        return subprocess.run(['git', '-C', str(self.repo), '-c', 'user.name=Synthetic', '-c', 'user.email=synthetic@example.invalid', '-c', 'core.hooksPath=', *args],
                              check=True, capture_output=True, text=True).stdout.strip()

    def write(self, name, body='two\n'):
        (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / name).write_bytes(body.encode())

    def ws(self, *args, code=0, input=None):
        result = subprocess.run([sys.executable, str(WS), '--workspace-root', str(self.root), *args], cwd=self.repo, env=self.env, input=input,
                                capture_output=True, encoding='utf-8', timeout=120)
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stdout + result.stderr

    def check(self, *command): return self.ws('check', '--task', 'DO-1', '--', *(command or TEST))

    def line(self, view='brief'):
        found = [l for l in self.ws(view).splitlines() if l.startswith(('Last passing check', 'First: run the last check again'))]
        self.assertEqual(len(found), 1, found)
        return found[0]

    def named(self, docs, does):
        for view, lead in (('brief', INFO), ('resume', INFO.replace(' (possibly outdated)', ''))):
            self.assertRegex(self.line(view), rf'^{re.escape(lead)}[0-9a-f]+, only {re.escape(docs)} changed since; run it again with `ws check` if it uses {does}\.$')

    def code_changed(self):
        self.assertTrue(self.line().startswith('First: run the last check again, the code changed since: ws check -- git diff --stat'), self.line())
        self.assertNotIn(' only ', self.line('resume'))

    def note(self): return self.root / '.ws/check-docs/DO-1.json'

    def test_one_two_and_more_documents(self):
        self.write('README.md'); self.named('README.md', 'that file')
        self.git('commit', '-qam', 'docs'); self.named('README.md', 'that file')
        self.write('docs/setup.rst'); self.named('README.md and docs/setup.rst', 'one of them')
        self.write('docs/guide.md'); self.named('README.md, docs/guide.md and 1 more document', 'one of them')
        self.write('docs/new.md'); self.named('README.md, docs/guide.md and 2 more documents', 'one of them')

    def test_a_new_a_deleted_and_a_renamed_document(self):
        self.write('NEW.md'); self.named('NEW.md', 'that file'); (self.repo / 'NEW.md').unlink()
        (self.repo / 'README.md').unlink(); self.named('README.md', 'that file'); self.git('checkout', '-q', 'README.md')
        self.git('mv', 'README.md', 'START.md'); self.named('README.md and START.md', 'one of them')

    def test_the_result_is_never_called_current(self):
        self.write('README.md')
        for view in ('brief', 'resume'): self.assertNotIn('still current', self.ws(view))
        self.write('README.md', 'one\n')
        for view in ('brief', 'resume'): self.assertTrue(self.line(view).endswith('still current.'))

    def test_code_beside_a_document_is_worded_as_before(self):
        self.write('README.md'); self.write('app.py'); self.code_changed()
        self.write('app.py', 'one\n'); self.named('README.md', 'that file')
        self.write('README.md', 'one\n'); self.write('requirements.txt'); self.code_changed()
        self.write('requirements.txt', 'one\n'); self.git('mv', 'app.py', 'app.md'); self.code_changed()

    def test_a_command_from_another_computer_is_not_offered(self):
        for note in Path(self.env.get('HOME') or self.env['USERPROFILE']).glob('.cache/ai-dev-workspace/check-runs/*.json'): note.unlink()
        self.write('README.md')
        self.assertRegex(self.line(), rf'^{re.escape(INFO)}[0-9a-f]+, only README\.md changed since; not verified now\.$')

    def test_a_note_that_does_not_fit_the_line_names_nothing(self):
        self.write('README.md'); self.named('README.md', 'that file')
        good = self.note().read_text(); data = json.loads(good)
        for bad in ('', '{', '[]', json.dumps({**data, 'line': 'x'}), json.dumps({**data, 'files': {}}), json.dumps({**data, 'files': []}),
                    json.dumps({**data, 'files': {**data['files'], 'README.md': 'zz'}}), json.dumps({**data, 'files': {**data['files'], 'app.py': data['files']['README.md']}})):
            with self.subTest(bad[:40]): self.note().write_text(bad); self.code_changed()
        self.note().unlink(); self.code_changed()

    def test_after_a_failed_check(self):
        self.write('README.md'); self.ws('check', '--task', 'DO-1', '--', 'git', 'no-such-word', code=1)
        self.assertRegex(self.line(), r', only README\.md changed since; not verified now; the last recorded check failed: git no-such-word\.$')

    def test_lists_pull_request_notes_and_done(self):
        self.write('README.md')
        self.assertIn('The last recorded check is older than README.md, the only change: git diff --stat', self.ws('recap'))
        self.assertIn('Files changed since: yes (only in README.md)', self.ws('pr-notes', 'DO-1', '--recorded-check'))
        self.write('app.py')
        self.assertIn('The last recorded check is older than the code', self.ws('recap'))
        self.assertIn('Files changed since: yes (recorded project files differ)', self.ws('pr-notes', 'DO-1', '--recorded-check'))
        self.write('app.py', 'one\n')
        self.assertIn('only README.md changed since; run it again', self.ws('checkpoint', 'DO-1', '--status', 'done'))

    def test_the_line_at_session_start_in_both_assistants(self):
        self.write('README.md')
        for client in ('claude', 'codex'):
            said = self.ws('brief', '--hook', '--client', client, input=json.dumps({'cwd': str(self.repo), 'hook_event_name': 'SessionStart', 'source': 'startup'}))
            self.assertIn('only README.md changed since the last recorded check', said)
            self.assertIn('only README.md changed since; run it again with `ws check` if it uses that file.', said)


if __name__ == '__main__':
    unittest.main()
