"""Copy-paste recipes in the docs must not touch the reader's repos, workspaces or venvs (behaviour, not strings)."""
import hashlib
import os
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from testutil import QUIET_GIT


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / 'bin/ws'
SHELLS = [s for s in ('bash', 'sh', 'dash', 'zsh') if any((Path(d) / s).exists() for d in ('/usr/bin', '/bin'))]
GUIDES = (('docs/guides/keep-decisions-without-background-ai.md', '## Try the explicit way', 'Next action: Add the rate limit to /login'),
          ('docs/guides/stop-retrying-failed-approaches.md', '## Try it safely', 'Do not redo: Tried X; it fails'))
STEP_ONE = ('docs/TUTORIAL.md', 'Now make a fresh demo repo')
# Settings the shims look for. The recipes clear every GIT_ variable by rule, so the last name is invented on purpose.
CLEARED = ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_OBJECT_DIRECTORY', 'GIT_ALTERNATE_OBJECT_DIRECTORIES',
           'GIT_COMMON_DIR', 'GIT_NAMESPACE', 'GIT_CEILING_DIRECTORIES', 'WS_ROOT', 'GIT_REFERENCE_BACKEND',
           'GIT_SOME_FUTURE_SETTING', 'GIT_Mixed_Case')


def fenced(rel, anchor, lang='sh'):
    text = (ROOT / rel).read_text()
    start = text.index(f'```{lang}\n', text.index(anchor)) + len(lang) + 4
    return text[start:text.index('\n```', start)] + '\n'


def clean_git(*args, cwd):
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env['GIT_OPTIONAL_LOCKS'] = '0'
    result = subprocess.run(['git', *QUIET_GIT, *args], cwd=cwd, env=env, text=True, capture_output=True)
    return result.stdout.strip() or result.stderr.strip()


def tree_hashes(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(Path(root).rglob('*')) if p.is_file()}


def script(path, body):
    path.write_text('#!/bin/sh\n' + body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


NO_PIPX = (('docs/TUTORIAL.md', '*No pipx?*', 'Now make a fresh demo repo'),
           ('docs/guides/share-memory-claude-code-codex.md', '*Without pipx:*', 'After your yes, `ws start` creates'))


def no_pipx_recipe(rel, marker, end):
    """The command a doc offers readers without pipx: its shell block (or the inline command it replaced)."""
    text = (ROOT / rel).read_text()
    section = text[text.index(marker):text.index(end)]
    if '```sh\n' in section: return fenced(rel, marker)
    return next(part for part in section.split('`') if part.startswith('python3 -m venv')) + '\n'


class RecipeIsolationTests(unittest.TestCase):
    def setUp(self):
        if not SHELLS: self.skipTest('no POSIX shell found')
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name).resolve()
        self.addCleanup(self._tmp.cleanup)
        self.bin, self.home, self.work = self.tmp / 'bin', self.tmp / 'home', self.tmp / 'work'
        for folder in (self.bin, self.home, self.work): folder.mkdir()
        script(self.bin / 'ws', f'exec "{sys.executable}" "{CLI}" "$@"\n')
        # macOS `mktemp -d` ignores TMPDIR; keep the recipes' folders inside this test's directory.
        script(self.bin / 'mktemp', f'exec /usr/bin/mktemp -d "{self.tmp}/tmp.XXXXXXXX"\n')
        self.path = os.pathsep.join([str(self.bin), '/usr/bin', '/bin', str(Path(sys.executable).resolve().parent)])

    def sentinels(self):
        repo, workspace = self.tmp / 'sentinel', self.tmp / 'sentinel-ws'
        for folder in (repo, workspace, self.home):
            shutil.rmtree(folder, ignore_errors=True)
            folder.mkdir()
        (repo / 'keep.txt').write_text('keep\n'); (repo / 'staged.txt').write_text('staged\n')
        clean_git('init', '-q', '-b', 'main', cwd=repo)
        clean_git('add', 'keep.txt', cwd=repo)
        clean_git('-c', 'user.name=S', '-c', 'user.email=s@example.invalid', '-c', 'commit.gpgSign=false', 'commit', '-q', '-m', 'Sentinel', cwd=repo)
        clean_git('add', 'staged.txt', cwd=repo)
        (workspace / 'workspace.json').write_text('{"name": "sentinel", "repos": []}\n')
        (workspace / 'notes.md').write_text('# sentinel notes\n')
        return repo, workspace

    def snapshot(self, repo, workspace):
        return (clean_git('rev-parse', 'HEAD', cwd=repo), clean_git('symbolic-ref', '--short', 'HEAD', cwd=repo),
                clean_git('ls-files', '-s', cwd=repo), tree_hashes(repo), tree_hashes(workspace))

    def run_shell(self, shell, code, env_extra=None, cwd=None):
        env = {'PATH': self.path, 'HOME': str(self.home), 'TMPDIR': str(self.tmp), 'LANG': 'C.UTF-8', **(env_extra or {})}
        return subprocess.run([shell, '-c', code], cwd=cwd or self.work, env=env, text=True, capture_output=True)

    def test_recipes_ignore_inherited_git_and_ws_root(self):
        for rel, anchor, expected in ((*STEP_ONE, 'Demo ready: '), *GUIDES):
            for shell in SHELLS:
                for kind in ('git', 'ws_root', 'reftable', 'files'):
                    with self.subTest(doc=Path(rel).name, shell=shell, inherited=kind):
                        repo, workspace = self.sentinels()
                        if kind == 'git':
                            extra = {'GIT_DIR': str(repo / '.git'), 'GIT_WORK_TREE': str(repo), 'GIT_INDEX_FILE': str(repo / '.git/index')}
                        elif kind == 'ws_root':
                            extra = {'WS_ROOT': str(workspace)}
                        else:  # an older Git ignores this one; the sentinel must be unchanged either way
                            extra = {'GIT_REFERENCE_BACKEND': f'{kind}://{repo / ".git"}'}
                        before = self.snapshot(repo, workspace)
                        result = self.run_shell(shell, fenced(rel, anchor), extra)
                        detail = f'{shell} rc={result.returncode}\nstdout={result.stdout}\nstderr={result.stderr}'
                        self.assertEqual(before, self.snapshot(repo, workspace), f'sentinel changed under {shell} ({kind})\n{detail}')
                        self.assertEqual(result.returncode, 0, detail)
                        self.assertIn(expected, result.stdout, detail)

    def test_guide_blocks_leave_the_starting_home_empty(self):
        for rel, anchor, _ in GUIDES:
            for shell in SHELLS:
                with self.subTest(guide=Path(rel).name, shell=shell):
                    result = self.run_shell(shell, fenced(rel, anchor))
                    detail = f'{shell} rc={result.returncode}\nstdout={result.stdout}\nstderr={result.stderr}'
                    self.assertEqual(result.returncode, 0, detail)
                    self.assertEqual([p.name for p in self.home.iterdir()], [], f'the block used the reader HOME\n{detail}')

    def recording_shims(self, git_dir_answer=None):
        """`git` and `ws` shims that log their calls and which cleared settings they can see."""
        git_log, ws_log, seen = self.tmp / 'git-calls', self.tmp / 'ws-calls', self.tmp / 'seen'
        for log in (git_log, ws_log, seen): log.unlink(missing_ok=True)
        look = ''.join(f'[ -z "${{{name}+x}}" ] || echo {name} >> "{seen}"\n' for name in CLEARED)
        fake = (f'if [ "$1 $2" = "rev-parse --git-dir" ]; then echo "{git_dir_answer}"; exit 0; fi\n'
                if git_dir_answer else '')
        script(self.bin / 'git', f'{look}echo "$*" >> "{git_log}"\n{fake}exec "{shutil.which("git")}" "$@"\n')
        script(self.bin / 'ws', f'{look}echo "$*" >> "{ws_log}"\n')
        return git_log, ws_log, seen

    def test_recipes_stop_when_git_uses_another_repository(self):
        for rel, anchor in (STEP_ONE, *(guide[:2] for guide in GUIDES)):
            for shell in SHELLS:
                with self.subTest(doc=Path(rel).name, shell=shell):
                    git_log, ws_log, _ = self.recording_shims(git_dir_answer=self.tmp / 'another' / '.git')
                    result = self.run_shell(shell, fenced(rel, anchor))
                    detail = f'{shell} rc={result.returncode}\nstdout={result.stdout}\nstderr={result.stderr}'
                    self.assertNotEqual(result.returncode, 0, detail)
                    self.assertIn('Stop', result.stderr, detail)
                    self.assertNotIn(' commit ', git_log.read_text(), detail)
                    self.assertFalse(ws_log.exists(), f'ws ran\n{detail}')

    def test_recipes_clear_every_inherited_setting(self):
        inherited = {name: str(self.tmp / 'elsewhere' / name) for name in CLEARED if name != 'GIT_Mixed_Case'}
        inherited['MULTI_LINE_SETTING'] = 'first line\nGIT_NOT_A_VAR=1'  # looks like a variable to a line-based reader
        # each of these once broke or weakened the line that collects the names
        variants = {'plain': {}, 'mixed case name': {'GIT_Mixed_Case': 'x'},
                    'grep colours': {'GREP_OPTIONS': '--color=always'}, 'grep quiet': {'GREP_OPTIONS': '-q'}}
        if os.supports_bytes_environ: variants['bytes that are not UTF-8'] = {'SOME_BYTES': b'\xff\xfe'}
        for rel, anchor in (STEP_ONE, *(guide[:2] for guide in GUIDES)):
            for shell in SHELLS:
                for variant, extra in variants.items():
                    with self.subTest(doc=Path(rel).name, shell=shell, variant=variant):
                        git_log, ws_log, seen = self.recording_shims()
                        result = self.run_shell(shell, fenced(rel, anchor), {**inherited, **extra})
                        detail = f'{shell} rc={result.returncode}\nstdout={result.stdout}\nstderr={result.stderr}'
                        visible = sorted(set(seen.read_text().split())) if seen.exists() else []
                        self.assertEqual(visible, [], detail)
                        self.assertEqual(result.returncode, 0, detail)
                        self.assertTrue(git_log.exists(), detail)
                        self.assertEqual(ws_log.exists(), (rel, anchor) != STEP_ONE, detail)

    def test_step_one_clears_settings_past_the_readers_aliases_and_functions(self):
        """Step 1 runs in the reader's own shell, where `sed` or `env` may be redefined."""
        inherited = {name: str(self.tmp / 'elsewhere' / name) for name in CLEARED}
        wrappers = {'sed alias': "alias sed='sed -E'", 'sed function': 'sed() { echo wrapped; }',
                    'env alias': "alias env='env -0'", 'env function': 'env() { echo wrapped; }'}
        for shell in SHELLS:
            for wrapper, define in wrappers.items():
                with self.subTest(shell=shell, wrapper=wrapper):
                    git_log, _, seen = self.recording_shims()
                    # `eval` parses the block after the alias exists; bash (also as sh) needs expand_aliases too
                    code = ('if command -v shopt >/dev/null 2>&1; then shopt -s expand_aliases; fi\n'
                            f'{define}\neval {shlex.quote(fenced(*STEP_ONE))}')
                    result = self.run_shell(shell, code, inherited)
                    detail = f'{shell} rc={result.returncode}\nstdout={result.stdout}\nstderr={result.stderr}'
                    visible = sorted(set(seen.read_text().split())) if seen.exists() else []
                    self.assertEqual(visible, [], detail)
                    self.assertEqual(result.returncode, 0, detail)
                    self.assertTrue(git_log.exists(), detail)

    def test_recipes_ignore_the_readers_git_template(self):
        """A template can point the new repo at another one while `rev-parse --git-dir` still prints .git."""
        template = self.tmp / 'template'
        for rel, anchor in (STEP_ONE, *(guide[:2] for guide in GUIDES)):
            for shell in SHELLS:
                for kind in ('commondir', 'core.worktree', 'init.templateDir'):
                    with self.subTest(doc=Path(rel).name, shell=shell, template=kind):
                        repo, workspace = self.sentinels()
                        shutil.rmtree(template, ignore_errors=True)
                        template.mkdir()
                        if kind == 'commondir': (template / 'commondir').write_text(f'{repo / ".git"}\n')
                        else: (template / 'config').write_text(f'[core]\n\tworktree = {repo}\n')
                        if kind == 'init.templateDir':  # in ~/.gitconfig, which clearing variables cannot reach
                            (self.home / '.gitconfig').write_text(f'[init]\n\ttemplateDir = {template}\n')
                            extra = {}
                        else:
                            extra = {'GIT_TEMPLATE_DIR': str(template)}
                        code = fenced(rel, anchor)
                        if (rel, anchor) == STEP_ONE: code += 'ws start --yes\n'  # where a moved work tree shows
                        before = self.snapshot(repo, workspace)
                        result = self.run_shell(shell, code, extra)
                        detail = f'{shell} rc={result.returncode}\nstdout={result.stdout}\nstderr={result.stderr}'
                        self.assertEqual(before, self.snapshot(repo, workspace), f'sentinel changed ({kind})\n{detail}')
                        self.assertEqual(result.returncode, 0, detail)

    def break_mktemp(self):
        script(self.bin / 'mktemp', 'echo "mktemp: cannot create a temp folder" >&2\nexit 1\n')

    def assert_nothing_written(self, result, detail):
        self.assertNotEqual(result.returncode, 0, detail)
        self.assertEqual([p.name for p in self.work.iterdir() if p.name != 'bin'], [], detail)
        self.assertEqual(list(self.home.iterdir()), [], detail)

    def test_tutorial_stops_before_mkdir_when_mktemp_fails(self):
        self.break_mktemp()
        called = self.tmp / 'mkdir-called'
        script(self.bin / 'mkdir', f'touch "{called}"\nexit 1\n')
        for shell in SHELLS:
            with self.subTest(shell=shell):
                called.unlink(missing_ok=True)
                git_log, ws_log, _ = self.recording_shims()
                result = self.run_shell(shell, fenced(*STEP_ONE))
                self.assert_nothing_written(result, result.stderr)
                self.assertFalse(called.exists(), 'mkdir ran after mktemp failed')
                self.assertFalse(git_log.exists())
                self.assertFalse(ws_log.exists())

    def test_guide_unset_uses_real_env_and_sed_inside_the_inner_shell(self):
        # The script is evaluated after a harmless alias or function exists in the inner shell.
        shim = r"""test "$1" = -c || exit 2
exec "$WS_TEST_SHELL" -c "$WS_TEST_PRELUDE
eval \"\$1\"" fixture "$2"
"""
        script(self.bin / 'sh', shim)
        wrappers = ("alias sed='sed -E'", 'sed() { echo wrapped; }',
                    "alias env='env -0'", 'env() { echo wrapped; }')
        for rel, anchor, _ in GUIDES:
            for shell in SHELLS:
                for wrapper in wrappers:
                    with self.subTest(guide=Path(rel).name, shell=shell, wrapper=wrapper):
                        git_log, ws_log, seen = self.recording_shims()
                        prelude = 'if command -v shopt >/dev/null 2>&1; then shopt -s expand_aliases; fi\n' + wrapper
                        actual = shutil.which(shell)
                        res = self.run_shell(actual, fenced(rel, anchor),
                                             {'WS_TEST_SHELL': actual, 'WS_TEST_PRELUDE': prelude,
                                              'GIT_SOME_FUTURE_SETTING': 'benign fixture'})
                        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                        self.assertTrue(git_log.exists())
                        self.assertTrue(ws_log.exists())
                        self.assertFalse(seen.exists(), seen.read_text() if seen.exists() else '')

    def test_guide_blocks_stop_when_mktemp_fails(self):
        self.break_mktemp()
        for rel, anchor, _ in GUIDES:
            for shell in SHELLS:
                with self.subTest(guide=Path(rel).name, shell=shell):
                    result = self.run_shell(shell, fenced(rel, anchor))
                    self.assert_nothing_written(result, f'{shell} rc={result.returncode}\nstdout={result.stdout}\nstderr={result.stderr}')

    def test_frameworks_block_stops_when_mktemp_fails(self):
        rel = 'docs/examples/frameworks/README.md'
        code = fenced(rel, 'From a kit clone, this POSIX example')
        self.break_mktemp()
        (self.work / 'bin').mkdir()
        (self.work / 'bin/ws').write_text('import pathlib\npathlib.Path("ran").write_text("x")\n')
        for shell in SHELLS:
            with self.subTest(shell=shell):
                result = self.run_shell(shell, code)
                detail = f'{shell} rc={result.returncode}\nstdout={result.stdout}\nstderr={result.stderr}'
                self.assert_nothing_written(result, detail)
                self.assertEqual([l for l in result.stderr.splitlines() if 'mktemp' not in l], [], detail)

    def existing_dot_ws(self, state, calls):
        """Put one kind of existing ~/.ws in the test HOME; its pip records every call."""
        shutil.rmtree(self.home)
        self.home.mkdir()
        dot = self.home / '.ws'
        if state == 'plain file': return dot.write_text('mine\n')
        if state == 'dangling symlink': return dot.symlink_to(self.tmp / 'nowhere')
        (dot / 'bin').mkdir(parents=True)
        (dot / 'pyvenv.cfg').write_text('home = /somewhere/else\n')
        if state == 'unrelated venv': return
        if state != 'pip show succeeds': script(dot / 'bin/ws', 'exit 0\n')
        if state == 'own bin/ws': script(dot / 'bin/pip', f'echo "pip $*" >> "{calls}"\n[ "$1" != show ]\n')
        # the package is visible to this pip, whether installed here or somewhere else on its search path
        else: script(dot / 'bin/pip', f'echo "pip $*" >> "{calls}"\n')

    def test_no_pipx_block_changes_nothing_when_dot_ws_exists(self):
        calls = self.tmp / 'calls'
        script(self.bin / 'python3', f'echo "python3 $*" >> "{calls}"\n')
        states = ('unrelated venv', 'own bin/ws', 'pip show succeeds', 'earlier install', 'plain file', 'dangling symlink')
        for doc in NO_PIPX:
            for state in states:
                for shell in SHELLS:
                    with self.subTest(doc=Path(doc[0]).name, state=state, shell=shell):
                        calls.unlink(missing_ok=True)
                        self.existing_dot_ws(state, calls)
                        before = tree_hashes(self.home)
                        result = self.run_shell(shell, no_pipx_recipe(*doc))
                        detail = f'{shell} rc={result.returncode}\nstdout={result.stdout}\nstderr={result.stderr}'
                        self.assertFalse(calls.exists(), f'python3 or pip ran for: {state}\n{detail}')
                        self.assertNotEqual(result.returncode, 0, detail)
                        self.assertEqual(before, tree_hashes(self.home), detail)
                        self.assertEqual((self.home / '.ws').is_symlink(), state == 'dangling symlink', detail)
                        self.assertFalse((self.tmp / 'nowhere').exists(), detail)
                        self.assertIn('Stop', result.stderr, detail)

    def test_no_pipx_block_confirms_the_new_environment_has_its_own_ws(self):
        calls = self.tmp / 'calls'
        script(self.bin / 'ws', 'exit 0\n')  # an unrelated ws on PATH is not proof
        for installed in (True, False):
            launcher = 'touch "$3/bin/ws" && chmod +x "$3/bin/ws"\n' if installed else ''
            script(self.bin / 'python3', f'echo "python3 $*" >> "{calls}"\nmkdir -p "$3/bin"\n'
                   f'printf \'#!/bin/sh\\necho "pip $*" >> "{calls}"\\n\' > "$3/bin/pip"\n'
                   'chmod +x "$3/bin/pip"\n' + launcher)
            for doc in NO_PIPX:
                for shell in SHELLS:
                    with self.subTest(doc=Path(doc[0]).name, shell=shell, installed=installed):
                        calls.unlink(missing_ok=True)
                        shutil.rmtree(self.home / '.ws', ignore_errors=True)
                        result = self.run_shell(shell, no_pipx_recipe(*doc))
                        self.assertEqual(calls.read_text().splitlines(),
                                         [f'python3 -m venv {self.home}/.ws', 'pip install ai-dev-workspace'])
                        self.assertTrue((self.home / '.ws/bin/pip').is_file())
                        if installed:
                            self.assertEqual(result.returncode, 0, result.stderr)
                        else:
                            self.assertNotEqual(result.returncode, 0)
                            self.assertIn('~/.ws/bin/ws is missing or not executable', result.stderr)
                            self.assertIn('Move the ~/.ws this run just created to an unused name', result.stderr)
                            self.assertIn('PYTHONPATH unset or use pipx', result.stderr)


if __name__ == '__main__':
    unittest.main()
