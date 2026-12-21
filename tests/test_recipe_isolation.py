"""Copy-paste recipes in the docs must not touch the reader's repos, workspaces or venvs (behaviour, not strings)."""
import hashlib
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / 'bin/ws'
SHELLS = [s for s in ('bash', 'sh', 'dash', 'zsh') if any((Path(d) / s).exists() for d in ('/usr/bin', '/bin'))]
GUIDES = (('docs/guides/keep-decisions-without-background-ai.md', '## Try the explicit way', 'Next action: Add the rate limit to /login'),
          ('docs/guides/stop-retrying-failed-approaches.md', '## Try it safely', 'Do not redo: Tried X; it fails'))


def fenced(rel, anchor, lang='sh'):
    text = (ROOT / rel).read_text()
    start = text.index(f'```{lang}\n', text.index(anchor)) + len(lang) + 4
    return text[start:text.index('\n```', start)] + '\n'


def clean_git(*args, cwd):
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env['GIT_OPTIONAL_LOCKS'] = '0'
    result = subprocess.run(['git', *args], cwd=cwd, env=env, text=True, capture_output=True)
    return result.stdout.strip() or result.stderr.strip()


def tree_hashes(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(Path(root).rglob('*')) if p.is_file()}


def script(path, body):
    path.write_text('#!/bin/sh\n' + body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def no_pipx_recipe():
    """The command the tutorial offers readers without pipx: its shell block (or the inline command it replaced)."""
    text = (ROOT / 'docs/TUTORIAL.md').read_text()
    section = text[text.index('*No pipx?*'):text.index('Now make a fresh demo repo')]
    if '```sh\n' in section: return fenced('docs/TUTORIAL.md', '*No pipx?*')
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

    def test_guide_blocks_ignore_inherited_git_and_ws_root(self):
        for rel, anchor, expected in GUIDES:
            for shell in SHELLS:
                for kind in ('git', 'ws_root'):
                    with self.subTest(guide=Path(rel).name, shell=shell, inherited=kind):
                        repo, workspace = self.sentinels()
                        extra = ({'GIT_DIR': str(repo / '.git'), 'GIT_WORK_TREE': str(repo), 'GIT_INDEX_FILE': str(repo / '.git/index')}
                                 if kind == 'git' else {'WS_ROOT': str(workspace)})
                        before = self.snapshot(repo, workspace)
                        result = self.run_shell(shell, fenced(rel, anchor), extra)
                        detail = f'{shell} rc={result.returncode}\nstdout={result.stdout}\nstderr={result.stderr}'
                        self.assertEqual(before, self.snapshot(repo, workspace), f'sentinel changed under {shell} ({kind})\n{detail}')
                        self.assertEqual(result.returncode, 0, detail)
                        self.assertIn(expected, result.stdout, detail)

    def break_mktemp(self):
        script(self.bin / 'mktemp', 'echo "mktemp: cannot create a temp folder" >&2\nexit 1\n')

    def assert_nothing_written(self, result, detail):
        self.assertNotEqual(result.returncode, 0, detail)
        self.assertEqual([p.name for p in self.work.iterdir() if p.name != 'bin'], [], detail)
        self.assertEqual(list(self.home.iterdir()), [], detail)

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

    def test_no_pipx_venv_line_never_touches_an_unrelated_dot_ws(self):
        block = no_pipx_recipe()
        calls = self.tmp / 'calls'
        script(self.bin / 'python3', f'echo "python3 $*" >> "{calls}"\nexit 0\n')
        unrelated = self.home / '.ws'
        unrelated.mkdir()
        (unrelated / 'pyvenv.cfg').write_text('home = /somewhere/else\n')
        before = tree_hashes(self.home)
        for shell in SHELLS:
            with self.subTest(shell=shell):
                result = self.run_shell(shell, block)
                detail = f'{shell} rc={result.returncode}\nstdout={result.stdout}\nstderr={result.stderr}'
                self.assertNotEqual(result.returncode, 0, detail)
                self.assertEqual(before, tree_hashes(self.home), detail)
                self.assertFalse(calls.exists(), detail)
                self.assertIn('Stop', result.stderr, detail)

    def test_no_pipx_venv_line_stops_on_an_unrelated_environment_with_its_own_ws(self):
        calls = self.tmp / 'calls'
        (self.home / '.ws/bin').mkdir(parents=True)
        script(self.home / '.ws/bin/ws', 'exit 0\n')
        script(self.home / '.ws/bin/pip', f'[ "$1" = show ] && exit 1\necho "pip $*" >> "{calls}"\n')
        script(self.bin / 'python3', f'echo "python3 $*" >> "{calls}"\n')
        before = tree_hashes(self.home)
        for shell in SHELLS:
            with self.subTest(shell=shell):
                result = self.run_shell(shell, no_pipx_recipe())
                detail = f'{shell} rc={result.returncode}\nstdout={result.stdout}\nstderr={result.stderr}'
                self.assertFalse(calls.exists(), f'something was installed\n{detail}')
                self.assertNotEqual(result.returncode, 0, detail)
                self.assertEqual(before, tree_hashes(self.home), detail)
                self.assertIn('Stop', result.stderr, detail)

    def test_no_pipx_venv_line_stops_on_a_dangling_dot_ws_symlink(self):
        calls, target = self.tmp / 'calls', self.tmp / 'nowhere'
        (self.home / '.ws').symlink_to(target)
        script(self.bin / 'python3', f'echo "python3 $*" >> "{calls}"\n')
        for shell in SHELLS:
            with self.subTest(shell=shell):
                result = self.run_shell(shell, no_pipx_recipe())
                detail = f'{shell} rc={result.returncode}\nstdout={result.stdout}\nstderr={result.stderr}'
                self.assertFalse(calls.exists(), f'a venv was created through the link\n{detail}')
                self.assertNotEqual(result.returncode, 0, detail)
                self.assertTrue((self.home / '.ws').is_symlink(), detail)
                self.assertFalse(target.exists(), detail)
                self.assertIn('Stop', result.stderr, detail)

    def test_no_pipx_venv_line_reuses_and_creates(self):
        block = no_pipx_recipe()
        calls = self.tmp / 'calls'
        script(self.bin / 'python3', f'echo "python3 $*" >> "{calls}"\nmkdir -p "$3/bin"\nprintf "#!/bin/sh\\necho pip \\"\\$@\\" >> {calls}\\n" > "$3/bin/pip"\nchmod +x "$3/bin/pip"\n')
        result = self.run_shell(SHELLS[0], block)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('python3 -m venv', calls.read_text())
        self.assertIn('pip install ai-dev-workspace', calls.read_text())
        calls.unlink()
        (self.home / '.ws/bin').mkdir(parents=True, exist_ok=True)
        script(self.home / '.ws/bin/pip', f'[ "$1" = show ] && exit 0\necho "pip $*" >> "{calls}"\n')
        result = self.run_shell(SHELLS[0], block)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls.read_text().strip(), 'pip install --upgrade ai-dev-workspace')


if __name__ == '__main__':
    unittest.main()
