"""scripts/release-prep: RC, dating and --dry-run modes on a small fixed fixture tree (not the live repo)."""
import hashlib
import json
import os
import re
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
OLD = '0.2.0'
FRAGMENTS = {'a-first.md': 'Added: First new thing.', 'b-second.md': 'Changed: Second thing now differs.',
             'c-third.md': 'Fixed: Third thing no longer breaks.', 'd-fourth.md': 'Added: Fourth new thing.'}
PLUGIN_JSON = '{\n  "name": "x",\n  "version": "0.2.0"\n}\n'
SERVER_JSON = '{\n  "version": "0.2.0",\n  "packages": [{"version": "0.2.0"}]\n}\n'
PACKAGING_TEST = ("self.assertEqual(packaging.package_version(version), '0.2.0')\n"
                  "self.assertEqual(output, 'ws 0.2.0')\n"
                  "self.assertIn('Version: 0.2.0\\n', metadata)\n"
                  "self.assertIn('Version: 0.2.0\\n', body)\n")
LLMS = '## Stable - published 0.2.0\n\n## Released in 0.2.0\n\nLabels in the release sections below stay.\n\n- Old line.\n'
ROADMAP = ('# Roadmap\n\nIntro.\n\n## 0.2.0 (released)\n\nSee [the 0.2.0 changelog](../CHANGELOG.md#020-2026-01-01) for the full '
           'release and its limits.\n\n- [x] Old line.\n')
SUMMARY = '<!-- summary: write 2-3 sentences -->'


def build_fixture(root):
    """Write the minimal tree release-prep reads, at kit version 0.2.0 with four known fragments."""
    files = {
        'kit.json': '{\n  "version": "0.2.0"\n}\n',
        'server.json': SERVER_JSON,
        'CHANGELOG.md': '# Changelog\n\n## 0.2.0 (2026-01-01)\n\nOld summary.\n\n### New\n\n- Old bullet.\n',
        'changelog.d/README.md': 'Fragments.\n',
        'tests/test_packaging.py': PACKAGING_TEST,
        'README.md': ('[![PyPI version](https://img.shields.io/badge/pypi-v0.2.0-blue)](https://pypi.org/)\n\n'
                      '`pkg` is pre-1.0 (v0.2.0 on PyPI).\n'),
        'llms.txt': LLMS,
        'llms-full.txt': LLMS,
        'docs/ROADMAP.md': ROADMAP,
        'docs/DISCOVERY.md': ('The published 0.2.0 package metadata.\n'
                              '[PyPI](https://pypi.org/project/ai-dev-workspace/0.2.0/)\n'),
        'tests/test_published_docs.py': "PUBLISHED_VERSION = '0.2.0'\n",
    }
    for rel in MANIFESTS[2:]:
        files[rel] = PLUGIN_JSON
    for name, text in FRAGMENTS.items():
        files['changelog.d/' + name] = text + '\n'
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')


def fragments(root):
    out = {}
    for path in sorted((root / 'changelog.d').glob('*.md')):
        if path.name != 'README.md':
            out[path.name] = path.read_text(encoding='utf-8').rstrip('\n')
    return out


def tree_hashes(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob('*')) if p.is_file()}


class ReleasePrepTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'repo'
        build_fixture(self.root)

    def run_prep(self, *args, root=None):
        return subprocess.run([sys.executable, str(SCRIPT), '--root', str(root or self.root),
                               '--allow-dirty', *args], capture_output=True, text=True)

    def text(self, rel):
        return (self.root / rel).read_text(encoding='utf-8')

    def candidate(self, version=VERSION):
        """The first step, and the summary that a person writes after it."""
        result = self.run_prep(version)
        self.assertEqual(result.returncode, 0, result.stderr)
        path = self.root / 'CHANGELOG.md'
        path.write_text(self.text('CHANGELOG.md').replace(SUMMARY, 'Two sentences by a person. They say what is new.'), encoding='utf-8')
        return result

    def test_the_first_step_writes_the_roadmap_and_the_released_sections(self):
        notes = {'a-first.md': 'Added: `ws first` says it, e.g. `a. b`; the rest is detail. More words.',
                 'b-second.md': 'Changed: the second thing differs (see x. y) now. It was slow.',
                 'e-fifth.md': 'Added: A thing without a name. Only here stands `ws fifth --all`. The end.'}
        for name, line in notes.items(): (self.root / 'changelog.d' / name).write_text(line + '\n', encoding='utf-8')
        self.assertEqual(self.run_prep(VERSION).returncode, 0)
        lines = ['`ws first` says it, e.g. `a. b`.', 'Fourth new thing.', 'A thing without a name. Only here stands `ws fifth --all`.',
                 'The second thing differs (see x. y) now.']
        roadmap = self.text('docs/ROADMAP.md')
        self.assertEqual(roadmap, ROADMAP.replace('## 0.2.0 (released)', '## 9.9.0 (in release candidate)\n\nSee [the 9.9.0 changelog]'
                         '(../CHANGELOG.md#990-unreleased) for the full release and its limits.\n\n'
                         + ''.join(f'- [x] {line}\n' for line in lines) + '\n## 0.2.0 (released)', 1))
        for name in ('llms.txt', 'llms-full.txt'):
            self.assertEqual(self.text(name), LLMS.replace('## Released in 0.2.0', '## Released in 9.9.0\n\nLabels in the release sections below stay.\n\n'
                             + ''.join(f'- {line}\n' for line in lines) + '- Full list: [CHANGELOG](https://github.com/Alenroyfeild/ai-dev-workspace/blob/main/CHANGELOG.md).\n'
                             '\n## Released in 0.2.0', 1))
        sync.verify_roadmap_contains_new_features(self.text('CHANGELOG.md'), roadmap, VERSION)  # the check that was red before every release
        sync.verify_llms_released_sections(self.root, VERSION)

    def test_a_release_with_repairs_only_lists_them(self):
        for name in ('a-first.md', 'b-second.md', 'd-fourth.md'): (self.root / 'changelog.d' / name).unlink()
        self.assertEqual(self.run_prep(VERSION).returncode, 0)
        self.assertIn('- [x] Third thing no longer breaks.\n\n## 0.2.0', self.text('docs/ROADMAP.md'))

    def test_the_date_step_marks_the_roadmap_as_released(self):
        for version, anchor in ((VERSION, '990'), ('9.9.0-beta.2', '990-beta2')):
            with self.subTest(version=version):
                build_fixture(self.root); self.candidate(version)
                self.assertIn(f'#{anchor}-unreleased', self.text('docs/ROADMAP.md'))
                result = self.run_prep(version, '--date', '2030-01-02')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f'## {version} (released)\n\nSee [the {version} changelog](../CHANGELOG.md#{anchor}-2030-01-02)', self.text('docs/ROADMAP.md'))
                self.assertNotIn('candidate', self.text('docs/ROADMAP.md'))

    def test_the_date_step_refuses_an_unwritten_summary(self):
        self.assertEqual(self.run_prep(VERSION).returncode, 0)  # `ws update` shows this summary to every user
        before = tree_hashes(self.root)
        result = self.run_prep(VERSION, '--date', '2030-01-02')
        self.assertEqual(result.returncode, 1); self.assertIn('summary', result.stderr); self.assertEqual(tree_hashes(self.root), before)

    def test_the_date_step_lists_the_lines_that_still_name_the_old_version(self):
        (self.root / 'docs/guides').mkdir()
        (self.root / 'docs/guides/one.md').write_text('# One\n\nWith a `ws` newer than 0.2.0 it works.\nNot 10.2.0, not 0.2.01.\n', encoding='utf-8')
        self.candidate()
        said = self.run_prep(VERSION, '--date', '2030-01-02').stdout
        block = said.split('Lines that still name 0.2.0')[1].split('\n\n')[0]
        self.assertEqual(block.splitlines()[1:], ['  docs/guides/one.md:3'])  # not the old release sections, not what was moved just now

    def test_rc_mode_folds_fragments_and_bumps_versions(self):
        frags = fragments(self.root)
        self.assertEqual(frags, FRAGMENTS)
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
            self.assertNotIn(f'"{OLD}"', (self.root / rel).read_text(encoding='utf-8'), rel)
        self.assertEqual(sync.get_kit_version(self.root), VERSION)
        self.assertEqual(len(frags), 4)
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
        self.candidate()
        result = self.run_prep(VERSION, '--date', '2030-01-02')
        self.assertEqual(result.returncode, 0, result.stderr)
        changelog = (self.root / 'CHANGELOG.md').read_text(encoding='utf-8')
        self.assertIn('## 9.9.0 (2030-01-02)\n', changelog)
        self.assertNotIn('(Unreleased)', changelog.split(f'## {OLD}')[0])
        self.assertIn('v9.9.0 on PyPI', (self.root / 'README.md').read_text(encoding='utf-8'))
        self.assertIn('/badge/pypi-v9.9.0-blue', (self.root / 'README.md').read_text(encoding='utf-8'))
        for name in ('llms.txt', 'llms-full.txt'):
            text = (self.root / name).read_text(encoding='utf-8')
            self.assertIn('published 9.9.0', text)
            self.assertNotIn(f'published {OLD}', text)
        discovery = (self.root / 'docs/DISCOVERY.md').read_text(encoding='utf-8')
        self.assertIn('https://pypi.org/project/ai-dev-workspace/9.9.0/', discovery)
        self.assertIn("PUBLISHED_VERSION = '9.9.0'",
                      (self.root / 'tests/test_published_docs.py').read_text(encoding='utf-8'))
        sync.verify_release_section_is_dated(changelog, VERSION, release_check=True)
        sync.verify_published_version_matches_kit(self.root, VERSION, release_check=True)
        sync.verify_changelog_section_and_fragments(changelog, self.root / 'changelog.d', VERSION, release_check=True)

    def test_date_mode_beta_uses_canonical_pypi_form(self):
        self.candidate('9.9.0-beta.2')
        self.assertEqual(self.run_prep('9.9.0-beta.2', '--date', '2030-01-02').returncode, 0)
        self.assertIn('published 9.9.0b2', (self.root / 'llms.txt').read_text(encoding='utf-8'))
        self.assertIn('ai-dev-workspace/9.9.0b2/', (self.root / 'docs/DISCOVERY.md').read_text(encoding='utf-8'))
        self.assertIn('v9.9.0-beta.2 on PyPI', (self.root / 'README.md').read_text(encoding='utf-8'))
        self.assertIn('/badge/pypi-v9.9.0b2-blue', (self.root / 'README.md').read_text(encoding='utf-8'))

    def test_rc_mode_moves_the_client_verification_version_texts(self):
        path = self.root / 'docs/CLIENT-VERIFICATION.md'
        path.write_text('## 0.2.0 release coverage\n\nThe check was not repeated for 0.2.0.\n'
                        'The hook added in 0.2.0 is fixture-tested.\n', encoding='utf-8')
        result = self.run_prep(VERSION)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(path.read_text(encoding='utf-8'),
                         '## 9.9.0 release coverage\n\nThe check was not repeated for 9.9.0.\n'
                         'The hook added in 0.2.0 is fixture-tested.\n')
        self.assertIn('  docs/CLIENT-VERIFICATION.md\n', result.stdout)

    def test_to_do_lists_name_the_files_left_to_a_person(self):
        rc = self.candidate().stdout.split('Manual steps that remain:')[1]
        for name in ('README.md', 'llms.txt', 'docs/ROADMAP.md', 'docs/CLIENT-VERIFICATION.md',
                     'docs/SETUP.md', 'docs/DISCOVERY.md', 'docs/video/'):
            self.assertIn(name, rc)
        dated = self.run_prep(VERSION, '--date', '2030-01-02').stdout.split('Manual steps that remain:')[1]
        for text in ('Live-checked', 'README.md', 'llms-full.txt', 'docs/CLIENT-VERIFICATION.md',
                     'docs/video/videos.json', 'docs/ROADMAP.md', 'scripts/release-verify --wait 30m'):
            self.assertIn(text, dated)

    def test_date_mode_refuses_a_readme_without_the_version_badge(self):
        self.candidate()
        (self.root / 'README.md').write_text('`pkg` is pre-1.0 (v0.2.0 on PyPI).\n', encoding='utf-8')
        before = tree_hashes(self.root)
        result = self.run_prep(VERSION, '--date', '2030-01-02')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('pypi-v0.2.0-blue', result.stderr)
        self.assertEqual(tree_hashes(self.root), before)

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
        self.candidate()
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
        self.assertTrue((self.root / 'changelog.d' / 'a-first.md').exists())

    # --dry-run: same validation, no writes.
    def test_dry_run_rc_lists_changes_and_writes_nothing(self):
        before = tree_hashes(self.root)
        result = self.run_prep(VERSION, '--dry-run')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(tree_hashes(self.root), before)
        self.assertIn('Dry run', result.stdout)
        self.assertIn('4 fragments folded into ## 9.9.0 (Unreleased)', result.stdout)
        for rel in MANIFESTS + ('CHANGELOG.md', 'tests/test_packaging.py'):
            self.assertIn(rel, result.stdout)
        self.assertIn('version 0.2.0 -> 9.9.0', result.stdout)
        for name in FRAGMENTS:
            self.assertIn(f'changelog.d/{name} (deleted)', result.stdout)
        self.assertIn('tests/test_release_sync.py', result.stdout)  # manual steps still listed

    def test_dry_run_lists_the_files_the_real_run_changes(self):
        def changed(stdout):
            return sorted(re.findall(r'(?m)^  (\S+)', stdout.split('Manual steps')[0]))
        dry = self.run_prep(VERSION, '--dry-run')
        real = self.run_prep(VERSION)
        self.assertEqual(real.returncode, 0, real.stderr)
        self.assertEqual(changed(dry.stdout), changed(real.stdout))

    def test_dry_run_date_mode_lists_changes_and_writes_nothing(self):
        self.candidate()
        before = tree_hashes(self.root)
        result = self.run_prep(VERSION, '--date', '2030-01-02', '--dry-run')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(tree_hashes(self.root), before)
        self.assertIn('## 9.9.0 (2030-01-02)', result.stdout)
        for rel in ('CHANGELOG.md', 'README.md', 'llms.txt', 'llms-full.txt', 'docs/DISCOVERY.md',
                    'tests/test_published_docs.py'):
            self.assertIn(rel, result.stdout)

    def test_dry_run_needs_no_write_access(self):
        if hasattr(os, 'geteuid') and os.geteuid() == 0:
            self.skipTest('root ignores file modes')
        paths = sorted(self.root.rglob('*'), reverse=True) + [self.root]
        for path in paths:
            path.chmod(0o555 if path.is_dir() else 0o444)

        def restore():
            for path in [self.root] + sorted(self.root.rglob('*')):
                path.chmod(0o755 if path.is_dir() else 0o644)
        self.addCleanup(restore)
        result = self.run_prep(VERSION, '--dry-run')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_dry_run_fails_validation_exactly_like_the_real_run(self):
        (self.root / 'changelog.d' / 'zz-bad.md').write_text('Removed: nope\n', encoding='utf-8')
        cases = [(VERSION,), ('0.2.0',), ('09.9.0',), (VERSION, '--date', '2030-02-30'), (VERSION, '--date', '2030-01-02')]
        for args in cases:
            before = tree_hashes(self.root)
            real = self.run_prep(*args)
            dry = self.run_prep(*args, '--dry-run')
            self.assertNotEqual(dry.returncode, 0, args)
            self.assertEqual((dry.returncode, dry.stderr), (real.returncode, real.stderr), args)
            self.assertEqual(tree_hashes(self.root), before)

    def test_dry_run_refuses_already_prepared_and_dirty_tree(self):
        self.assertEqual(self.run_prep(VERSION).returncode, 0)
        before = tree_hashes(self.root)
        result = self.run_prep(VERSION, '--dry-run')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('already prepared', result.stderr)
        subprocess.run(['git', 'init', '-q'], cwd=self.root, check=True)
        dirty = subprocess.run([sys.executable, str(SCRIPT), '--root', str(self.root), VERSION, '--dry-run'],
                               capture_output=True, text=True)
        self.assertNotEqual(dirty.returncode, 0)
        self.assertIn('dirty', dirty.stderr)
        self.assertEqual({k: v for k, v in tree_hashes(self.root).items() if not k.startswith('.git/')},
                         before)

    def test_posix_listing_of_windows_style_relative_path(self):
        from pathlib import PureWindowsPath
        self.assertEqual(PureWindowsPath('changelog.d\\a-first.md').as_posix(), 'changelog.d/a-first.md')


if __name__ == '__main__':
    unittest.main()
