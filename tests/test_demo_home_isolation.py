"""Run the actual demo recipes with a synthetic caller home on POSIX and Git Bash."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_recipe_isolation import GUIDES, ROOT, fenced, script


def demo_shell():
    if os.name != 'nt':
        return shutil.which('bash')
    git = shutil.which('git')
    candidates = [Path(os.environ.get('ProgramFiles', 'C:/Program Files')) / 'Git/bin/bash.exe']
    if git:
        candidates.append(Path(git).resolve().parent.parent / 'bin/bash.exe')
    return next((str(path) for path in candidates if path.is_file()), None)


class DemoHomeIsolationTests(unittest.TestCase):
    def test_the_demo_page_names_the_python3_requirement(self):
        intro = (ROOT / 'docs/DEMO.md').read_text(encoding='utf-8').split('```', 1)[0]
        self.assertIn('needs a `python3` command on `PATH`', intro)

    def test_demo_commands_use_only_the_throwaway_home(self):
        bash = demo_shell()
        if not bash and os.name == 'nt' and os.environ.get('GITHUB_ACTIONS') == 'true':
            self.fail('Git Bash is required for this Windows CI check')
        if not bash:
            self.skipTest('Bash unavailable')
        recipes = [(doc, ['-c', fenced(doc, anchor)], marker) for doc, anchor, marker in GUIDES]
        recipes.append(('scripts/demo.sh', [(ROOT / 'scripts/demo.sh').as_posix()], 'no model was called'))
        for label, args, marker in recipes:
            with self.subTest(recipe=label), tempfile.TemporaryDirectory(prefix='ws home test ') as tmp:
                root = Path(tmp)
                home, temp, bin_dir = (root / n for n in ('caller-home', 'temporary', 'bin'))
                for p in (home, temp, bin_dir):
                    p.mkdir()
                sentinel = home / 'sentinel'
                sentinel.write_text('keep\n', encoding='utf-8')
                script(bin_dir / 'python3', """case "$(uname -s)" in
  MINGW*|MSYS*|CYGWIN*) expected=$(command cygpath -w "$HOME") || exit 1 ;;
  *) expected=$HOME ;;
esac
"$WS_TEST_PYTHON" -c 'import os,sys; from pathlib import Path
want=Path(sys.argv[1]).resolve()
if Path.home().resolve() != want or Path(os.environ["USERPROFILE"]).resolve()!=want:
    sys.exit("demo used the caller home instead of its temporary profile")
' "$expected" || exit 1
exec "$WS_TEST_PYTHON" "$@"
""")
                script(bin_dir / 'ws', 'exec python3 "$WS_TEST_CLI" "$@"\n')
                env = {**os.environ, 'HOME': home.as_posix(), 'USERPROFILE': home.as_posix(),
                       'TMPDIR': temp.as_posix(), 'WS_OFFLINE': '1', 'USER': 'runner',
                       'WS_TEST_PYTHON': Path(sys.executable).as_posix(),
                       'WS_TEST_CLI': (ROOT / 'bin/ws').as_posix(),
                       'PATH': str(bin_dir) + os.pathsep + os.environ.get('PATH', '')}
                # Disable init files in both test platforms so the fixture is deterministic.
                env.pop('BASH_ENV', None)
                env.pop('ENV', None)
                proc = subprocess.run([bash, '--noprofile', '--norc', *args], cwd=root, env=env,
                                      capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=45)
                self.assertEqual(sorted(p.name for p in home.iterdir()), ['sentinel'])
                self.assertEqual(sentinel.read_text(encoding='utf-8'), 'keep\n')
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                self.assertIn(marker, proc.stdout)
