"""scripts/release-prep: RC and dating modes on a temp copy of the repo."""
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import test_release_sync as sync

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts' / 'release-prep'
VERSION = '9.9.0'
MANIFESTS = ('kit.json', 'server.json', '.claude-plugin/plugin.json', '.claude-plugin/marketplace.json',
             '.codex-plugin/plugin.json', '.cursor-plugin/plugin.json', '.cursor-plugin/marketplace.json')
KIND_HEADING = {'Added': 'New', 'Changed': 'Improved', 'Fixed': 'Fixed'}


def fragments(root):
    out = {}
    for path in sorted((root / 'changelog.d').glob('*.md')):
        if path.name != 'README.md':
            out[path.name] = path.read_text(encoding='utf-8').rstrip('\n')
    return out


def tree_hashes(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob('*')) if p.is_file()}


class ReleasePrepTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'repo'
        # ai-dev-workspace-*: test_packaging's sdist folder, created and removed in ROOT while tests run in parallel.
        shutil.copytree(ROOT, self.root, ignore=shutil.ignore_patterns(
            '.git', 'build', 'dist', '__pycache__', '*.egg-info', '.venv', 'ai-dev-workspace-*'))

    def run_prep(self, *args, root=None):
        return subprocess.run([sys.executable, str(SCRIPT), '--root', str(root or self.root),
                               '--allow-dirty', *args], capture_output=True, text=True)

    def test_rc_mode_folds_fragments_and_bumps_versions(self):
        frags = fragments(self.root)
        self.assertTrue(frags)
        result = self.run_prep(VERSION)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sorted(p.name for p in (self.root / 'changelog.d').iterdir()), ['README.md'])
        changelog = (self.root / 'CHANGELOG.md').read_text(encoding='utf-8')
        self.assertTrue(changelog.startswith('# Changelog\n\n## 9.9.0 (Unreleased)\n'))
        date, section = sync.extract_changelog_section(changelog, VERSION)
        self.assertEqual(date, 'Unreleased')
        self.assertIn('<!-- summary:', section)
        for kind, heading in KIND_HEADING.items():
            expected = [t.split(': ', 1)[1] for t in frags.values() if t.startswith(kind + ':')]
            block = re.search(rf'(?ms)^### {heading}\n\n(.*?)(?=^### |\Z)', section)
            bullets = [l[2:] for l in block.group(1).splitlines() if l.startswith('- ')] if block else []
            self.assertEqual(len(bullets), len(expected), heading)
            self.assertEqual(bullets, expected)  # verbatim and in fragment filename order
        for rel in MANIFESTS:
            self.assertIn(VERSION, (self.root / rel).read_text(encoding='utf-8'), rel)
            self.assertNotIn('"0.2.0"', (self.root / rel).read_text(encoding='utf-8'), rel)
        self.assertEqual(sync.get_kit_version(self.root), VERSION)
        server = json.loads((self.root / 'server.json').read_text(encoding='utf-8'))
        self.assertEqual([server['version']] + [p['version'] for p in server['packages']],
                         [VERSION] * (1 + len(server['packages'])))
        packaging_test = (self.root / 'tests/test_packaging.py').read_text(encoding='utf-8')
        self.assertIn(f"'ws {VERSION}'", packaging_test)
        self.assertIn(f"Version: {VERSION}\\n", packaging_test)
        sync.verify_changelog_section_and_fragments(changelog, self.root / 'changelog.d', VERSION, release_check=False)
        sync.verify_release_section_has_no_future_phrases(changelog, VERSION)
        self.assertEqual(sync.release_label(VERSION), VERSION)
        # Remaining manual steps are printed, each with its checking test.
        self.assertIn('1.', result.stdout)
        self.assertIn('tests/test_release_sync.py', result.stdout)

    def test_date_mode_dates_changelog_and_moves_published_text(self):
        self.assertEqual(self.run_prep(VERSION).returncode, 0)
        result = self.run_prep(VERSION, '--date', '2030-01-02')
        self.assertEqual(result.returncode, 0, result.stderr)
        changelog = (self.root / 'CHANGELOG.md').read_text(encoding='utf-8')
        self.assertIn('## 9.9.0 (2030-01-02)\n', changelog)
        self.assertNotIn('(Unreleased)', changelog.split('## 0.2.0')[0])
        self.assertIn('v9.9.0 on PyPI', (self.root / 'README.md').read_text(encoding='utf-8'))
        for name in ('llms.txt', 'llms-full.txt'):
            text = (self.root / name).read_text(encoding='utf-8')
            self.assertIn('published 9.9.0', text)
            self.assertNotIn('published 0.2.0', text)
        discovery = (self.root / 'docs/DISCOVERY.md').read_text(encoding='utf-8')
        self.assertIn('https://pypi.org/project/ai-dev-workspace/9.9.0/', discovery)
        self.assertIn("PUBLISHED_VERSION = '9.9.0'",
                      (self.root / 'tests/test_published_docs.py').read_text(encoding='utf-8'))
        sync.verify_release_section_is_dated(changelog, VERSION, release_check=True)
        sync.verify_published_version_matches_kit(self.root, VERSION, release_check=True)
        sync.verify_changelog_section_and_fragments(changelog, self.root / 'changelog.d', VERSION, release_check=True)

    def test_date_mode_beta_uses_canonical_pypi_form(self):
        self.assertEqual(self.run_prep('9.9.0-beta.2').returncode, 0)
        self.assertEqual(self.run_prep('9.9.0-beta.2', '--date', '2030-01-02').returncode, 0)
        self.assertIn('published 9.9.0b2', (self.root / 'llms.txt').read_text(encoding='utf-8'))
        self.assertIn('ai-dev-workspace/9.9.0b2/', (self.root / 'docs/DISCOVERY.md').read_text(encoding='utf-8'))
        self.assertIn('v9.9.0-beta.2 on PyPI', (self.root / 'README.md').read_text(encoding='utf-8'))

    def test_refuses_version_not_greater(self):
        before = tree_hashes(self.root)
        for bad in ('0.2.0', '0.1.9', '0.2.0-beta.1'):
            result = self.run_prep(bad)
            self.assertNotEqual(result.returncode, 0, bad)
            self.assertIn('greater', result.stderr)
        self.assertEqual(tree_hashes(self.root), before)

    def test_refuses_leading_zero_versions_and_writes_nothing(self):
        before = tree_hashes(self.root)
        for bad in ('09.9.0', '9.09.0', '9.9.00', '9.9.0-beta.01',
                    '9٩.0.0', '1.0.0-beta.٣'):
            result = self.run_prep(bad)
            self.assertNotEqual(result.returncode, 0, bad)
            self.assertIn('release-prep:', result.stderr, bad)
        self.assertEqual(tree_hashes(self.root), before)

    def test_refuses_impossible_date_and_writes_nothing(self):
        self.assertEqual(self.run_prep(VERSION).returncode, 0)
        before = tree_hashes(self.root)
        for bad in ('2030-99-99', '2030-02-30', '2030-01-0٣'):
            result = self.run_prep(VERSION, '--date', bad)
            self.assertNotEqual(result.returncode, 0, bad)
            self.assertIn('--date', result.stderr, bad)
        self.assertEqual(tree_hashes(self.root), before)

    def test_refuses_malformed_fragment_and_writes_nothing(self):
        (self.root / 'changelog.d' / 'zz-bad.md').write_text('Removed: nope\n', encoding='utf-8')
        before = tree_hashes(self.root)
        result = self.run_prep(VERSION)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('zz-bad.md', result.stderr)
        self.assertEqual(tree_hashes(self.root), before)

    def test_second_rc_run_refuses_cleanly(self):
        self.assertEqual(self.run_prep(VERSION).returncode, 0)
        before = tree_hashes(self.root)
        result = self.run_prep(VERSION)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('already prepared', result.stderr)
        self.assertEqual(tree_hashes(self.root), before)

    def test_second_date_run_refuses_cleanly(self):
        self.run_prep(VERSION)
        self.assertEqual(self.run_prep(VERSION, '--date', '2030-01-02').returncode, 0)
        before = tree_hashes(self.root)
        result = self.run_prep(VERSION, '--date', '2030-01-02')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('already prepared', result.stderr)
        self.assertEqual(tree_hashes(self.root), before)

    def test_dirty_git_tree_is_refused_without_allow_dirty(self):
        subprocess.run(['git', 'init', '-q'], cwd=self.root, check=True)
        result = subprocess.run([sys.executable, str(SCRIPT), '--root', str(self.root), VERSION],
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('dirty', result.stderr)
        self.assertTrue((self.root / 'changelog.d' / 'claude-ws-stats.md').exists())


if __name__ == '__main__':
    unittest.main()
