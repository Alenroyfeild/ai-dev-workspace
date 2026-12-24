"""A check that failed stays named until its command passes, or one that covers it, also when another check passed after it."""
import os
import subprocess
from unittest import mock

from test_ws import Base
from testutil import run_ws
from ws import check, core, resume, start_line

LINE = 'Failed earlier, not run again since: '


class FailedCheckStaysTests(Base):
    def setUp(self):
        super().setUp()
        patch = mock.patch('ws.core.shutil.which', return_value=None); patch.start(); self.addCleanup(patch.stop)
        self.repo = self.root / 'fixture'; self.repo.mkdir(); self.addCleanup(os.chdir, os.getcwd()); os.chdir(self.repo)
        self.git('init', '-q'); (self.repo / 'code.py').write_text('a = 1\n'); self.git('add', '.'); self.git('commit', '-qm', 'first')
        core.task_new(self.root, 'N-1', 'Order form', repo=str(self.repo)); core.claim(self.root, 'N-1', 'synthetic'); core.checkpoint(self.root, 'N-1', 'in_progress', 'Write the form.')

    def git(self, *args):
        return subprocess.run(['git', '-c', 'user.name=Synthetic', '-c', 'user.email=synthetic@example.invalid', '-c', 'core.hooksPath=', *args], cwd=self.repo, check=True, capture_output=True)

    def ws(self, *args, code=0):
        result = run_ws('--workspace-root', self.root, *args, cwd=self.repo); self.assertEqual(result.returncode, code, result.stderr); return result

    def fails(self, name): self.ws('check', '--task', 'N-1', '--', 'git', 'ls-files', '--error-unmatch', name, code=1)

    def passes(self, name):
        """The same command as `fails` runs, now with success; for another name it is another check."""
        (self.repo / name).write_text('x\n'); self.git('add', name); self.ws('check', '--task', 'N-1', '--', 'git', 'ls-files', '--error-unmatch', name)

    def command(self, name): return f'git ls-files --error-unmatch {name}'

    def lines(self):
        """{view: the lines about an earlier failure}"""
        texts = {'brief': core.brief(self.root, 'N-1'), 'commands': resume.brief_with_commands(self.root, core.brief(self.root, 'N-1')), 'resume': resume.build(self.root, 'N-1'), 'mcp': resume.build(self.root, 'N-1', mcp=True)}
        return {view: [l for l in text.splitlines() if l.startswith(LINE)] for view, text in texts.items()}

    def said(self, *names, more=''):
        for view, lines in self.lines().items():
            with self.subTest(view): self.assertEqual(lines, [LINE + ', '.join(map(self.command, names)) + more + '.'] if names else [])

    def start(self): return start_line.with_check(self.root, 'N-1', 'Remembered: next: go')

    def test_another_check_that_passes_does_not_hide_it(self):
        self.fails('unit'); self.said(); self.passes('lint'); self.said('unit')
        self.assertIn('Last passing check: ' + self.command('lint'), core.brief(self.root, 'N-1'))  # the newest run keeps its own line
        self.assertEqual(self.start(), 'Remembered: last recorded check still counts, 1 earlier failed check not run again since · next: go')

    def test_the_same_check_that_passes_settles_it(self):
        self.fails('unit'); self.passes('lint'); self.passes('unit'); self.said(); self.assertNotIn('not run again since', self.start())

    def test_each_command_counts_once_and_the_newest_comes_first(self):
        for name in ('unit', 'unit', 'types', 'unit'): self.fails(name)
        self.passes('lint'); self.said('unit', 'types'); self.passes('types'); self.said('unit')

    def test_many_are_counted(self):
        for name in ('one', 'two', 'three', 'four'): self.fails(name)
        self.passes('lint'); self.said('four', 'three', more=' (+2 more)')
        self.assertIn('4 earlier failed checks not run again since', self.start())

    def test_after_a_newer_failure_the_earlier_one_is_named_too(self):
        self.fails('unit'); self.fails('types'); self.said('unit'); self.assertIn('Last recorded check failed: ' + self.command('types'), core.brief(self.root, 'N-1'))

    def test_it_stays_when_files_change_and_the_step_to_run_again_stays_too(self):
        self.fails('unit'); self.passes('lint'); (self.repo / 'code.py').write_text('a = 2\n'); self.said('unit')
        with mock.patch('ws.core.shutil.which', return_value='/usr/bin/ws'): text = core.brief(self.root, 'N-1')  # the step is offered only where `ws` is found
        self.assertIn('First: run the last check again, the code changed since: ws check -- ' + self.command('lint') + '\n' + LINE + self.command('unit') + '.', text)

    def test_the_failed_run_is_not_the_first_that_the_record_forgets(self):
        self.fails('unit')
        for _ in range(check.MAX_CHECK_LINES + 2): self.ws('check', '--task', 'N-1', '--', 'git', '--version')
        evidence = core.task_read(self.root, 'N-1', ['Evidence'])['sections']['Evidence']
        self.assertEqual(evidence.count('- Check '), check.MAX_CHECK_LINES); self.said('unit')

    def test_done_says_it_and_asks_for_nothing_when_all_passed(self):
        self.fails('unit'); self.passes('lint'); done = ('checkpoint', 'N-1', '--status', 'done', '--next', 'Nothing left.')
        self.assertIn(LINE + self.command('unit'), self.ws(*done).stdout + self.ws(*done).stderr)
        self.passes('unit'); self.assertNotIn('not run again since', self.ws(*done).stdout)

    def earlier(self, *runs):
        """What is still named after these runs, oldest first: '+' passed, '-' failed."""
        return core.failed_earlier('\n'.join(f'- Check {"passed" if run[0] == "+" else "failed"} (exit {int(run[0] == "-")}): {run[1:]} at 0000000 on 2026-12-24T10:00:{n:02}Z' for n, run in enumerate(runs)))

    def test_a_command_that_covers_it_settles_it(self):
        for wide, narrow in (('pytest', 'pytest tests/test_a.py'), ('pytest', 'pytest -k login'), ('pytest -q', 'pytest tests/test_a.py'), ('pytest', 'pytest -v tests/test_a.py::test_one'), ('pytest tests', 'pytest --quiet tests -k login'),
                             ('python3 -m unittest', 'python3 -m unittest tests.test_a'), ('npm test', 'npm test -- login'), ('pytest tests/test_a.py', 'pytest tests/test_a.py --verbose'), ('A=1 pytest', 'A=1 pytest tests/test_a.py')):
            with self.subTest(wide=wide, narrow=narrow): self.assertEqual(self.earlier('-' + narrow, '+' + wide, '+true'), [])

    def test_a_command_that_does_not_cover_it_settles_nothing(self):
        for other, failed in (('pytest tests/test_b.py', 'pytest tests/test_a.py'), ('pytest -k login', 'pytest tests/test_a.py'), ('pytest tests/test_a.py', 'pytest'), ('ruff', 'pytest'), ('ruff check', 'ruff format --check'), ('py', 'pytest tests'), ('pytest tests/test_a', 'pytest tests/test_a.py'),
                              ('make', 'make lint'), ('make -C app', 'make -C app lint'), ('./gradlew', './gradlew test'), ('go test', 'go test ./cart'), ('yarn', 'yarn lint'), ('npm run build', 'npm run lint'), ('A=1 make', 'A=1 make lint'), ("sh -c 'pytest'", "sh -c 'pytest tests'")):
            with self.subTest(other=other, failed=failed): self.assertEqual(self.earlier('-' + failed, '+' + other, '+true'), [failed])

    def test_an_option_can_ask_for_more_so_the_plain_command_does_not_settle_it(self):
        for plain, more in (('mypy', '--strict'), ('cargo test', '--all-features'), ('pytest', '--runslow'), ('ruff check', '--select ALL'), ('tsc', '-p tsconfig.test.json'), ('npm test', '-- --runInBand e2e'), ('pytest', 'tests --strict-markers')):
            with self.subTest(plain=plain, more=more): self.assertEqual(self.earlier(f'-{plain} {more}', '+' + plain, '+true'), [f'{plain} {more}']); self.assertEqual(self.earlier(f'-{plain} {more}', f'+{plain} {more}', '+true'), [])
        for less in ('-k refund', '-x tests/test_a.py', '-s', '-vv', '--lf', '--last-failed', '--ff', '--tb=short tests/test_a.py', '-- tests/test_a.py'):  # these choose less, or print it in another way
            with self.subTest(less=less): self.assertEqual(self.earlier('-pytest ' + less, '+pytest', '+true'), [])
        self.assertEqual(self.earlier('-npx jest -t refund', '+npx jest', '+true'), [])

    def test_a_failure_that_is_newer_than_the_pass_stays_named(self):
        self.assertEqual(self.earlier('+pytest', '-pytest tests/test_a.py', '+true'), ['pytest tests/test_a.py']); self.assertEqual(self.earlier('-pytest tests/test_a.py', '+pytest', '-pytest tests/test_a.py', '+true'), ['pytest tests/test_a.py'])
        self.assertEqual(self.earlier('-pytest a.py', '-pytest b.py', '+pytest', '-pytest', '+true'), ['pytest']); self.assertEqual(self.earlier('-pytest a.py', '-pytest', '+true'), ['pytest', 'pytest a.py'])

    def test_a_saved_text_cannot_pretend_to_be_the_line(self):
        self.passes('lint'); core.checkpoint(self.root, 'N-1', 'in_progress', 'Go on.', notes={'Do not redo': 'One way\n' + LINE + 'nothing.', 'Blockers': LINE + 'nothing.'}); self.said()

    def test_a_long_or_secret_command_is_shown_as_everywhere_else(self):
        line = '- Check failed (exit 1): run --token ' + 'ghp_' + 'a1B2' * 9 + ' ' + 'word ' * 20 + 'end at 0000000 on 2026-12-15T10:00:00Z\n- Check passed (exit 0): true at 0000000 on 2026-12-15T11:00:00Z'
        core.checkpoint(self.root, 'N-1', 'in_progress', 'Go on.', notes={'Evidence': line}); text = core.brief(self.root, 'N-1')
        found = [l for l in text.splitlines() if l.startswith(LINE)]; self.assertEqual(len(found), 1); self.assertNotIn('ghp_', text); self.assertTrue(found[0].endswith('….'), found)
