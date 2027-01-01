"""A check that failed stays named until its command passes, or one that covers it, also when another check passed after it."""
import contextlib
import io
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
                             ('npm test', 'npm test -- login'), ('npm test', 'npm test -- -v'), ('pytest tests/test_a.py', 'pytest tests/test_a.py --verbose'),
                             # the same tests, only with more or less printed
                             ('python3 -m unittest tests.test_a', 'python3 -m unittest -v tests.test_a'), ('python3 -m unittest -v tests.test_a', 'python3 -m unittest tests.test_a'), ('go test ./...', 'go test -v ./...'), ('mypy src', 'mypy -v src'), ('ruff check -q .', 'ruff check .'), ('go vet ./...', 'go vet -v ./...'), ('cargo -q clippy', 'cargo clippy'), ('uv run -q pytest', 'uv run pytest'), ('cargo test', 'cargo test -q'), ('npm run test --quiet', 'npm run test'), ('tox -q', 'tox -v'), ('A=1 pytest', 'A=1 pytest tests/test_a.py'), ('env CI=1 uv run pytest', 'env CI=1 uv run pytest -k login'), ('cargo test', 'cargo test login'), ('python manage.py test', 'python manage.py test cart'),
                             ('cd cart && pytest', 'cd cart && pytest tests/test_a.py'), ('npm run test', 'npm run test -- login'), ('bundle exec rspec', 'bundle exec rspec spec/a.rb')):
            with self.subTest(wide=wide, narrow=narrow): self.assertEqual(self.earlier('-' + narrow, '+' + wide, '+true'), [])

    def test_a_command_that_does_not_cover_it_settles_nothing(self):
        for other, failed in (('pytest tests/test_b.py', 'pytest tests/test_a.py'), ('pytest -k login', 'pytest tests/test_a.py'), ('pytest tests/test_a.py', 'pytest'), ('ruff', 'pytest'), ('ruff check', 'ruff format --check'), ('py', 'pytest tests'), ('pytest tests/test_a', 'pytest tests/test_a.py'),
                              ('make', 'make lint'), ('make -C app', 'make -C app lint'), ('./gradlew', './gradlew test'), ('go test', 'go test ./cart'), ('yarn', 'yarn lint'), ('npm run build', 'npm run lint'), ('A=1 make', 'A=1 make lint'), ("sh -c 'pytest'", "sh -c 'pytest tests'"),
                              ('env CI=1 make', 'env CI=1 make integration'), ('bundle exec rake', 'bundle exec rake integration'), ('zig build', 'zig build test'), ('./run', './run integration'), ('npx nx', 'npx nx test'), ('uv run', 'uv run pytest'),
                              ('pytest', 'cd cart && pytest'), ('cd shop && pytest', 'cd cart && pytest'), ('cd cart && make', 'cd cart && make lint'), ('npm run', 'npm run test'), ('cargo', 'cargo test'),
                              # one place more is more, also a place outside the folder in which it ran; of two `-k` the last one counts
                              ('pytest tests/a', 'pytest tests/a tests/b'), ('cargo test cart', 'cargo test cart shop'), ('python3 -m unittest tests.a', 'python3 -m unittest tests.a tests.b'), ('npm test -- a', 'npm test -- a b'),
                              ('pytest -k login', 'pytest -k login -k refund'), ('pytest', 'pytest ../shop'), ('pytest', 'pytest /srv/shop'),
                              # it finds no test in a folder without `__init__.py`, and ends well all the same
                              ('python3 -m unittest', 'python3 -m unittest tests.test_a'),
                              # what is quiet for a test program is another question for others
                              ('git diff', 'git diff --quiet'), ('npm test -v', 'npm test'), ('jest -v', 'jest'), ('gradle test -v', 'gradle test'), ('python3 manage.py check_data --quiet', 'python3 manage.py check_data'), ('yarn lint --quiet', 'yarn lint'), ('go run . -v', 'go run .'), ('cargo run -q', 'cargo run'), ('cargo run test -q', 'cargo run test'), ('go test', 'go test ./...'), ('grep -v TODO app.py', 'grep TODO app.py'), ('make -q', 'make')):
            with self.subTest(other=other, failed=failed): self.assertEqual(self.earlier('-' + failed, '+' + other, '+true'), [failed])

    def test_plain_pytest_settles_no_file_outside_the_testpaths_of_the_project(self):
        """pytest reads `testpaths` when no path is named: then a plain run never touches the other folders."""
        narrow = 'pytest tests/integration/test_pay.py::test_card'; folder = self.repo / 'app'; folder.mkdir()
        def runs(failed, *passed): return '\n'.join([f'- Check failed (exit 1): {failed} at abcdef1 on 2026-12-01'] + [f'- Check passed (exit 0): {c} at abcdef1 on 2026-12-02' for c in passed])
        def left(failed, *passed): return core.failed_earlier(runs(failed, *passed, 'true'), lambda: self.repo) == [failed]
        for name, settings, outside in (('pytest.ini', '[pytest]\ntestpaths = tests/unit\n', True), ('pyproject.toml', '[tool.pytest.ini_options]\ntestpaths = [\n  "tests/unit",\n  "docs",\n]\n', True),
                                        ('tox.ini', '[pytest]\ntestpaths =\n    docs\n    tests/unit\naddopts = -q\n', True), ('setup.cfg', '[tool:pytest]\ntestpaths = tests/un*\n', True),
                                        ('pytest.ini', '[pytest]\ntestpaths = tests\n', False), ('pytest.ini', '[pytest]\ntestpaths = ./tests/integration/ tests/unit\n', False),
                                        ('pytest.ini', '[pytest]\naddopts = -m "not slow"\n', False), ('pyproject.toml', '[tool.other]\n# testpaths = tests/unit\n', False)):
            with self.subTest(name=name, settings=settings):
                (self.repo / name).write_text(settings, encoding='utf-8')
                self.assertEqual([left(narrow, 'pytest'), left('python3 -m ' + narrow, 'python3 -m pytest -q')], [outside, outside])
                self.assertEqual([left('pytest tests/unit/test_a.py', 'pytest'), left(narrow, 'pytest', narrow), left('pytest -k card', 'pytest')], [False, False, False])  # inside; the same again; no path is named
                (folder / name).write_text(settings, encoding='utf-8'); (self.repo / name).unlink()
                self.assertEqual([left(narrow, 'pytest'), left('cd app && ' + narrow, 'cd app && pytest')], [False, outside]); (folder / name).unlink()  # the settings of the folder in which it ran
        self.assertFalse(left(narrow, 'pytest'))  # without settings a plain run takes every folder
        (self.repo / 'pytest.ini').write_text('[pytest]\ntestpaths = tests/unit\n', encoding='utf-8'); text = core.task_path(self.root, 'N-1')
        text.write_text(core.set_section(text.read_text(encoding='utf-8'), 'Evidence', runs(narrow, 'pytest')), encoding='utf-8')
        self.assertEqual(self.lines(), {view: [LINE + narrow + '.'] for view in self.lines()}); self.assertIn(', 1 earlier failed check not run again since', self.start())

    def test_a_failed_file_outside_the_testpaths_stays_in_the_record_after_many_plain_runs(self):
        """The record keeps the last ten checks and every open failure: it has to ask for `testpaths` too, or it forgets what the brief still names."""
        (self.repo / 'pytest.ini').write_text('[pytest]\ntestpaths = tests/unit\n', encoding='utf-8'); narrow = 'pytest tests/integration/test_pay.py'
        with mock.patch.object(check, '_stream', lambda root, task_id, command, live: (int(len(command) > 1), '')), contextlib.redirect_stderr(io.StringIO()):  # stands in for pytest: the named file fails, a plain run passes
            for command in (narrow, *['pytest'] * (check.MAX_CHECK_LINES + 2)): check.run(self.root, 'N-1', command.split())
        lines = self.evidence().splitlines(); self.assertEqual(len(lines), check.MAX_CHECK_LINES); self.assertIn(f'- Check failed (exit 1): {narrow} at ', lines[0])
        self.assertEqual(self.lines(), {view: [LINE + narrow + '.'] for view in self.lines()}); self.assertIn(', 1 earlier failed check not run again since', self.start())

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

    # ---- nothing takes an open failure out of sight, and nothing else is lost beside it
    def evidence(self): return core.task_read(self.root, 'N-1', ['Evidence'])['sections']['Evidence']

    def test_a_note_about_the_evidence_replaces_your_text_and_keeps_the_checks(self):
        """The handoff skill saves `--note "Evidence=..."` at the end of a session."""
        self.fails('unit'); self.passes('lint'); checks = self.evidence().splitlines()
        self.ws('checkpoint', 'N-1', '--status', 'in_progress', '--next', 'Go on.', '--note', 'Evidence=Read the form twice.'); self.said('unit')
        self.assertEqual(self.evidence().splitlines(), [*checks, 'Read the form twice.'])  # in the order in which it came
        self.ws('checkpoint', 'N-1', '--status', 'in_progress', '--next', 'Go on.', '--note', 'Evidence=Read it again.\n' + checks[-1]); self.said('unit')
        self.assertEqual(self.evidence().splitlines(), [*checks, 'Read it again.'])  # a check that the text repeats stands once, in its place
        self.assertEqual(self.start(), 'Remembered: last recorded check still counts, 1 earlier failed check not run again since · next: go')

    def test_a_check_with_a_note_about_the_evidence_saves_both(self):
        self.fails('unit'); (self.repo / 'lint').write_text('x\n'); self.git('add', 'lint')
        self.ws('check', '--task', 'N-1', '--next', 'Go on.', '--note', 'Evidence=Screenshot 14 shows the form.', '--', 'git', 'ls-files', '--error-unmatch', 'lint'); self.said('unit')
        lines = self.evidence().splitlines(); self.assertEqual((lines[1], len(lines)), ('Screenshot 14 shows the form.', 3), lines)

    def test_a_note_about_the_evidence_stands_in_the_brief_and_stays_in_the_task(self):
        self.passes('lint'); self.passes('style'); self.fails('unit'); self.passes('types')
        self.ws('checkpoint', 'N-1', '--status', 'in_progress', '--next', 'Go on.', '--note', 'Evidence=Customer 18 confirmed by phone.')
        for text in (core.brief(self.root, 'N-1'), resume.build(self.root, 'N-1')): self.assertIn('Customer 18 confirmed by phone.', text); self.assertIn(LINE + self.command('unit') + '.', text)
        for n in range(12): self.passes(f'more{n}')
        self.ws('checkpoint', 'N-1', '--status', 'in_progress', '--next', 'Go on.', '--note', 'Evidence=Customer 19 confirmed by phone.'); core.task_split_log(self.root, 'N-1')
        self.assertEqual(self.evidence().splitlines()[-1], 'Customer 19 confirmed by phone.'); self.assertNotIn('Customer 18', self.evidence()); self.said('unit')

    def test_a_pass_in_the_main_checkout_does_not_settle_what_fails_in_the_worktree_of_the_task(self):
        self.ws('task', 'new', 'W-1', 'Form', '--branch', 'form', '--repo', str(self.repo)); tree = self.repo.parent / 'form tree'; self.git('worktree', 'add', '-q', '-b', 'form', str(tree)); test = ('git', 'ls-files', '--error-unmatch', 'a.txt')
        run = lambda folder, code, *command: self.assertEqual(run_ws('--workspace-root', self.root, 'check', '--task', 'W-1', '--', *command, cwd=folder).returncode, code)
        evidence = lambda: core.task_read(self.root, 'W-1', ['Evidence'])['sections']['Evidence']
        def add(folder): (folder / 'a.txt').write_text('x\n'); subprocess.run(['git', 'add', '.'], cwd=folder, check=True)
        run(tree, 1, *test); add(self.repo); run(self.repo, 0, *test); self.assertEqual(core.failed_earlier(evidence()), ['git ls-files --error-unmatch a.txt'], evidence())
        add(tree); run(tree, 0, *test); self.assertEqual(core.failed_earlier(evidence()), [])
        run(self.repo, 1, 'git', 'ls-files', '--error-unmatch', 'b.txt'); (tree / 'b.txt').write_text('x\n'); subprocess.run(['git', 'add', '.'], cwd=tree, check=True); run(tree, 0, 'git', 'ls-files', '--error-unmatch', 'b.txt'); self.assertEqual(len(core.failed_earlier(evidence())), 1, evidence())

    def test_no_command_is_offered_for_a_check_in_another_checkout(self):
        """`ws check -- cd ../app && test` runs the test outside `ws check`: a failure would not be recorded, and `cd` would count as passed."""
        self.ws('task', 'new', 'W-1', 'Form', '--branch', 'form', '--repo', str(self.repo)); tree = self.repo.parent / 'tree'; self.git('worktree', 'add', '-q', '-b', 'form', str(tree)); core.claim(self.root, 'W-1', 'synthetic')
        self.assertEqual(run_ws('--workspace-root', self.root, 'check', '--task', 'W-1', '--next', 'Go on.', '--', 'git', 'diff', '--stat', cwd=self.repo).returncode, 0)
        self.git('worktree', 'remove', '--force', str(tree)); self.git('switch', '-q', 'form'); (self.repo / 'code.py').write_text('changed\n')
        with mock.patch('ws.core.shutil.which', return_value='/bin/ws'): text = core.brief(self.root, 'W-1')
        self.assertIn('cd ../', text); self.assertNotIn('ws check -- cd', text); self.assertNotIn('First: run', text)

    def test_a_pass_in_another_checkout_does_not_settle_it(self):
        test = ('git', 'ls-files', '--error-unmatch', 'a.txt'); other = self.repo.parent / 'other tree'; self.git('worktree', 'add', '-q', '-b', 'other', str(other)); alone = self.repo.parent / 'alone'; alone.mkdir()
        run = lambda folder, code, *command: self.assertEqual(run_ws('--workspace-root', self.root, 'check', '--task', 'N-1', '--', *command, cwd=folder).returncode, code)
        run(self.repo, 1, *test); (other / 'a.txt').write_text('x\n'); subprocess.run(['git', 'add', '.'], cwd=other, check=True); run(other, 0, *test)
        self.assertIn(LINE + 'git ls-files --error-unmatch a.txt.', core.brief(self.root, 'N-1')); self.assertIn("cd '../other tree' && git ls-files", self.evidence())
        run(alone, 128, *test); run(other, 0, *test); self.assertIn('cd ../alone && git ls-files --error-unmatch a.txt, git ls-files', core.brief(self.root, 'N-1'))

    def test_the_same_command_in_two_folders_is_two_checks(self):
        for name in ('cart', 'shop floor'): (self.repo / name).mkdir()
        (self.repo / 'shop floor/a.txt').write_text('x\n'); self.git('add', '.'); test = ('git', 'ls-files', '--error-unmatch', 'a.txt')
        run = lambda folder, code: self.assertEqual(run_ws('--workspace-root', self.root, 'check', '--task', 'N-1', '--', *test, cwd=self.repo / folder).returncode, code)
        run('cart', 1); run('shop floor', 0)
        self.assertIn(LINE + 'cd cart && git ls-files --error-unmatch a.txt.', core.brief(self.root, 'N-1')); self.assertIn("cd 'shop floor' && git ls-files", self.evidence())
        (self.repo / 'cart/a.txt').write_text('x\n'); self.git('add', '.'); run('cart', 0); self.said()

    def test_two_long_commands_that_differ_at_their_end_are_two_checks(self):
        many = [f'tests.test_a_long_module_name_{n}' for n in range(6)]; ran = ['git', 'ls-files', *many]
        self.ws('check', '--task', 'N-1', '--', *ran, '--error-unmatch', 'unit', code=1); self.ws('check', '--task', 'N-1', '--', *ran); self.ws('check', '--task', 'N-1', '--', 'git', 'status')
        self.assertEqual(len(core.failed_earlier(self.evidence())), 1, self.evidence())
        for line in self.evidence().splitlines(): self.assertLessEqual(len(core._CHECK_EVIDENCE_RE.match(line)['cmd']), core.CHECK_COMMAND_CHARS)
        long = lambda sign, end: sign + check.kept_command(' '.join(['pytest', *(f'tests/test_{n:03}.py' for n in range(20)), end]))
        self.assertEqual(self.earlier(long('-', 'a'), long('+', 'b'), '+true'), [long('', 'a')]); self.assertEqual(self.earlier(long('-', 'a'), long('+', 'a'), '+true'), [])
        self.assertEqual(self.earlier(long('-', 'a'), '+pytest', '+true'), [long('', 'a')])  # nobody can see whether its end asks for more
        old = ' '.join(['pytest', *(f'tests/test_{n:03}.py' for n in range(20)), 'a'])[:core.CHECK_COMMAND_CHARS]
        self.assertEqual(self.earlier('-' + old, long('+', 'a'), '+true'), [])  # 0.4.2 kept the beginning only

    def test_a_slow_check_does_not_settle_a_failure_that_came_while_it_ran(self):
        """It tested the files as they were when it started."""
        real, ran = check._stream, []
        def slow(root, task_id, command, live):
            ran.append(command)
            if len(ran) == 1: self.fails('unit')  # in another terminal
            return real(root, task_id, command, live)
        with mock.patch.object(check, '_stream', slow), mock.patch.object(core, '_covers', lambda wide, narrow: True):
            self.assertEqual(check.run(self.root, 'N-1', ['git', 'status']), 0)
            kinds = [m['kind'] for m in map(core._CHECK_EVIDENCE_RE.match, self.evidence().splitlines())]
            self.assertEqual(kinds, ['passed', 'failed'])  # in the order in which they started
        self.passes('lint'); self.said('unit')

    def test_every_open_failure_is_counted(self):
        for n in range(12): self.fails(f'part{n}')
        self.passes('lint'); self.assertIn('12 earlier failed checks not run again since', self.start())
        for n in range(3): self.passes('lint')
        self.assertEqual(len(core.failed_earlier(self.evidence())), 12); self.assertEqual(len([l for l in self.evidence().splitlines() if 'passed' in l]), 1)

    def test_a_task_without_a_branch_is_compared_with_the_files_that_are_open(self):
        self.git('branch', '-M', 'main'); self.passes('lint'); self.git('commit', '-qm', 'lint'); still = 'last recorded check still counts'
        def start(): core.brief(self.root, 'N-1'); return self.start()  # as the hook does it
        self.assertIn(still, start()); self.git('switch', '-qc', 'refund'); self.assertIn(still, start())
        (self.repo / 'code.py').write_text('a = 2\n')
        for step in ('changed', 'committed'):
            with self.subTest(step):
                if step == 'committed': self.git('commit', '-qam', 'two')
                self.assertNotIn(still, start())
        self.git('switch', '-q', 'main'); self.assertIn(still, start())
