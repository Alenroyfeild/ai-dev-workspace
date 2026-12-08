"""The repo's Claude Code hook that keeps agents from changing benchmark cases, graders and results."""
import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / '.claude' / 'hooks' / 'protect_bench.py'


class ProtectBenchHookTests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('protect_bench', HOOK)
        self.hook = importlib.util.module_from_spec(spec); spec.loader.exec_module(self.hook)
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.project = Path(self.tmp.name).resolve()
        for name in ('bench/checks', 'bench/scenarios', 'bench/results', 'ws'):
            (self.project / name).mkdir(parents=True)

    def decide(self, tool_input, env=None, raw=None):
        stdin = io.StringIO(raw if raw is not None else json.dumps({'tool_input': tool_input}))
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = self.hook.main(stdin, dict({'CLAUDE_PROJECT_DIR': str(self.project)}, **(env or {})))
        return code, stderr.getvalue()

    def test_settings_wire_the_hook_for_file_tools_and_bash(self):
        settings = json.loads((ROOT / '.claude' / 'settings.json').read_text(encoding='utf-8'))
        entries = settings['hooks']['PreToolUse']
        wired = [e for e in entries if 'protect_bench.py' in json.dumps(e)]
        self.assertEqual(len(wired), 1)
        self.assertEqual(set(wired[0]['matcher'].split('|')), {'Write', 'Edit', 'NotebookEdit', 'Bash'})

    def test_file_tools_cannot_touch_protected_folders(self):
        for target in ('bench/checks/decisions.py', 'bench/scenarios/resume.json', str(self.project / 'bench/results/r.json'),
                       'ws/../bench/checks/lessons.py', 'bench/checks'):
            with self.subTest(target=target):
                code, message = self.decide({'file_path': target})
                self.assertEqual(code, 2)
                self.assertIn('WS_BENCH_EDIT=1', message)
        self.assertEqual(self.decide({'notebook_path': 'bench/results/n.ipynb'})[0], 2)

    def test_file_tools_may_edit_everything_else(self):
        for target in ('ws/core.py', 'bench/README.md', 'bench/run.py', 'bench/checks-notes.md', 'tests/test_bench.py'):
            with self.subTest(target=target):
                self.assertEqual(self.decide({'file_path': target})[0], 0)

    @unittest.skipIf(os.name == 'nt', 'symlinks need extra rights on Windows')
    def test_symlink_into_protected_folder_is_blocked(self):
        (self.project / 'ws' / 'alias').symlink_to(self.project / 'bench' / 'checks', target_is_directory=True)
        self.assertEqual(self.decide({'file_path': 'ws/alias/decisions.py'})[0], 2)

    def test_bash_writes_to_protected_folders_are_blocked(self):
        for command in ("sed -i 's/a/b/' bench/checks/decisions.py", 'echo x > bench/scenarios/resume.json',
                        'rm -rf bench/results', 'cp /tmp/x bench/checks/lessons.py', 'git checkout -- bench/checks',
                        'cd bench/checks && sed -i s/a/b/ lessons.py', "python3 -c 'open(\"bench/results/a\",\"w\")'",
                        'cat bench/checks/a.py | tee bench/checks/b.py'):
            with self.subTest(command=command):
                self.assertEqual(self.decide({'command': command})[0], 2)

    def test_bash_reads_and_unrelated_commands_are_allowed(self):
        for command in ('cat bench/checks/decisions.py', 'grep -rn score bench/checks 2>&1 | head', 'git diff -- bench/scenarios',
                        'ls bench/results >/dev/null', 'python3 -m unittest tests.test_bench', 'sed -i s/a/b/ ws/core.py',
                        'python3 bench/run.py --help'):
            with self.subTest(command=command):
                self.assertEqual(self.decide({'command': command})[0], 0)

    def test_maintainer_override(self):
        self.assertEqual(self.decide({'file_path': 'bench/checks/decisions.py'}, env={'WS_BENCH_EDIT': '1'})[0], 0)
        self.assertEqual(self.decide({'file_path': 'bench/checks/decisions.py'}, env={'WS_BENCH_EDIT': 'yes'})[0], 2)

    def test_bad_input_fails_closed(self):
        self.assertEqual(self.decide(None, raw='not json')[0], 2)
        self.assertEqual(self.decide({})[0], 2)


if __name__ == '__main__':
    unittest.main()
