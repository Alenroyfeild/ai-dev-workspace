import contextlib
import importlib.machinery
import importlib.util
import io
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
LOADER = importlib.machinery.SourceFileLoader('lint_script', str(ROOT / 'scripts/lint'))
SPEC = importlib.util.spec_from_loader(LOADER.name, LOADER)
lint = importlib.util.module_from_spec(SPEC)
LOADER.exec_module(lint)

VERSION = '9.9.9'


def finding(path, code, row=1, col=1, message='msg'):
    return {'code': code, 'filename': str(ROOT / path), 'location': {'row': row, 'column': col}, 'message': message}


class LintLogicTests(unittest.TestCase):
    def test_counts_groups_by_relative_posix_path_and_code(self):
        found = [finding('ws/a.py', 'F401'), finding('ws/a.py', 'F401'), finding('ws/a.py', 'E701')]
        self.assertEqual(lint.counts(found, ROOT), {'ws/a.py': {'F401': 2, 'E701': 1}})

    def test_new_pair_fails_and_lists_the_finding(self):
        found = [finding('ws/a.py', 'F401', 3, 4, 'unused')]
        bad = lint.compare(lint.counts(found, ROOT), {}, found, ROOT)
        self.assertEqual(bad, ['ws/a.py:3:4: F401 unused'])

    def test_higher_count_fails(self):
        found = [finding('ws/a.py', 'F401', 1), finding('ws/a.py', 'F401', 2)]
        bad = lint.compare(lint.counts(found, ROOT), {'ws/a.py': {'F401': 1}}, found, ROOT)
        self.assertEqual(len(bad), 2)

    def test_equal_counts_pass(self):
        found = [finding('ws/a.py', 'F401')]
        self.assertEqual(lint.compare(lint.counts(found, ROOT), {'ws/a.py': {'F401': 1}}, found, ROOT), [])

    def test_lower_counts_pass(self):
        self.assertEqual(lint.compare({}, {'ws/a.py': {'F401': 1}}, [], ROOT), [])


class LintMainTests(unittest.TestCase):
    def run_main(self, found, baseline, version=VERSION, args=()):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'baseline.json'
            path.write_text(json.dumps({'ruff': VERSION, 'counts': baseline}), encoding='utf-8')
            out, err = io.StringIO(), io.StringIO()
            with mock.patch.object(lint, 'BASELINE', path), mock.patch.object(lint, 'ruff_version', lambda: version), \
                    mock.patch.object(lint, 'run_ruff', lambda root: found), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = lint.main(list(args))
            return code, out.getvalue() + err.getvalue(), json.loads(path.read_text(encoding='utf-8'))

    def test_new_pair_exits_1_with_finding_and_hint(self):
        code, out, _ = self.run_main([finding('ws/a.py', 'F401', 2, 5, 'unused import')], {})
        self.assertEqual(code, 1)
        self.assertIn('ws/a.py:2:5: F401 unused import', out)
        self.assertIn('scripts/lint --update', out)

    def test_equal_exits_0(self):
        code, out, _ = self.run_main([finding('ws/a.py', 'F401')], {'ws/a.py': {'F401': 1}})
        self.assertEqual(code, 0)
        self.assertNotIn('shrink', out)

    def test_lower_exits_0_with_shrink_note(self):
        code, out, _ = self.run_main([], {'ws/a.py': {'F401': 1}})
        self.assertEqual(code, 0)
        self.assertIn('scripts/lint --update', out)
        self.assertIn('shrink', out)

    def test_version_mismatch_exits_2_with_install_hint(self):
        code, out, _ = self.run_main([], {}, version='1.0.0')
        self.assertEqual(code, 2)
        self.assertIn('install ruff==' + VERSION, out)

    def test_missing_ruff_exits_2(self):
        code, out, _ = self.run_main([], {}, version=None)
        self.assertEqual(code, 2)
        self.assertIn('install ruff==' + VERSION, out)

    def test_update_rewrites_baseline_and_keeps_version(self):
        code, out, data = self.run_main([finding('ws/a.py', 'F401'), finding('ws/b.py', 'E701')], {}, args=['--update'])
        self.assertEqual(code, 0)
        self.assertEqual(data, {'ruff': VERSION, 'counts': {'ws/a.py': {'F401': 1}, 'ws/b.py': {'E701': 1}}})
        self.assertIn('2', out)


class LintBaselineFileTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / 'scripts/ruff-baseline.json').read_text(encoding='utf-8'))

    def test_workflow_pins_same_ruff_version(self):
        workflow = (ROOT / '.github/workflows/test.yml').read_text(encoding='utf-8')
        self.assertIn('ruff==' + self.data['ruff'], workflow)
        self.assertEqual(set(re.findall(r'ruff==([\w.]+)', workflow)), {self.data['ruff']})

    def test_ruff_targets_the_oldest_supported_python(self):
        # Without it, upgrade rules suggest APIs newer than python_requires (datetime.UTC needs 3.11).
        oldest = re.search(r"python_requires='>=3\.(\d+)'", (ROOT / 'setup.py').read_text(encoding='utf-8')).group(1)
        self.assertIn(f'target-version = "py3{oldest}"', (ROOT / 'pyproject.toml').read_text(encoding='utf-8'))

    def test_baseline_paths_exist(self):
        missing = [p for p in self.data['counts'] if not (ROOT / p).is_file()]
        self.assertEqual(missing, [])


if __name__ == '__main__':
    unittest.main()
