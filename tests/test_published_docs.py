"""Release-copy contracts; fixture coverage is not live-client proof."""
import re
import unittest
from pathlib import Path

from ws import packaging

ROOT = Path(__file__).resolve().parents[1]
FILES = ('README.md', 'docs/ADVANCED.md', 'docs/OVERVIEW.md', 'docs/SETUP.md',
         'docs/PACKS.md', 'docs/CLIENT-VERIFICATION.md', 'llms.txt', 'llms-full.txt')

# The version currently published on PyPI. Bumped after PyPI publish.
PUBLISHED_VERSION = '0.7.0'
PUBLISHED_CANONICAL = packaging.package_version(PUBLISHED_VERSION)
PUBLISHED_BETA = PUBLISHED_VERSION.split('-')[-1] if '-' in PUBLISHED_VERSION else PUBLISHED_VERSION


class PublishedDocsTests(unittest.TestCase):
    def test_released_features_are_not_still_marked_as_future(self):
        pattern = rf'(?i)coming (?:in |next \(){re.escape(PUBLISHED_BETA)}|merged on dev, not released|not released yet'
        for name in FILES:
            with self.subTest(file=name):
                text = (ROOT / name).read_text(encoding='utf-8')
                self.assertNotRegex(text, pattern)
        self.assertIn(f'v{PUBLISHED_VERSION} on PyPI', (ROOT / 'README.md').read_text())

    def test_pasted_shell_blocks_work_in_zsh_and_stop_on_a_failed_step(self):
        # Interactive zsh, the Mac default, passes "# note" to the command; and ws must not run after a failed cd or git switch.
        for path in [ROOT / 'README.md', *sorted((ROOT / 'docs').rglob('*.md'))]:
            for block in re.findall(r'(?ms)^```(?:sh|bash|shell|zsh)\n(.*?)^```', path.read_text(encoding='utf-8')):
                loose = step = ''  # loose: a line since the cd or switch that does not hand its failure on
                for line in block.splitlines():
                    with self.subTest(file=path.relative_to(ROOT).as_posix(), line=line):
                        self.assertNotRegex(line, r'^\s*[^#\s].*\s#\s')
                        self.assertFalse(loose and line.startswith('ws '), 'join the lines with &&: ' + loose)
                    step = step or re.match(r'(cd|git switch|git worktree add) ', line)
                    if step and line.strip() and not line.startswith('#') and not line.rstrip().endswith(('&&', '\\')): loose = loose or line

    def test_readme_badge_names_the_same_version_as_the_text(self):
        # A badge that asks PyPI for the version was served six hours old after 0.4.1.
        text = (ROOT / 'README.md').read_text(encoding='utf-8')
        self.assertNotIn('img.shields.io/pypi/v', text)
        self.assertEqual(re.findall(r'img\.shields\.io/badge/pypi-v([0-9][0-9a-z.]*)-blue', text), [PUBLISHED_CANONICAL])

    def test_pypi_readme_passes_the_final_release_metadata_gate(self):
        text = (ROOT / 'README.md').read_text().casefold()
        self.assertNotIn(f'coming in {PUBLISHED_BETA}'.casefold(), text)
        self.assertNotIn('not released', text)
        self.assertNotIn('## coming next', text)  # the README names what works; parked ideas stand in docs/INSTALL-BY-CLIENT.md

    def test_readme_plugins_keep_preview_and_their_distinct_limits(self):
        # Claude Code plugin and the Experimental table for Codex and Cursor live in docs/ADVANCED.md.
        readme = (ROOT / 'README.md').read_text()
        text = readme + '\n' + (ROOT / 'docs/ADVANCED.md').read_text()
        expected = {'Claude Code plugin': ('ws start', 'directory', 'Windows'),
                    'Codex plugin': ('trusted', 'desktop', 'no MCP'),
                    'Cursor plugin': ('fixture-tested', 'not submitted')}
        for name, limits in expected.items():
            row = next((line for line in text.splitlines() if line.startswith('| ' + name + ' |')), '')
            with self.subTest(plugin=name):
                self.assertIn('| Preview |', row)
                for limit in limits:
                    self.assertIn(limit.casefold(), row.casefold())
        parked = (ROOT / 'docs/INSTALL-BY-CLIENT.md').read_text(encoding='utf-8').split('## Parked plugin experiments', 1)[1].split('\n## ', 1)[0]
        for name in ('PLG3', 'PLG5'):
            self.assertNotIn(name, readme)
            self.assertIn('is parked', next(line for line in parked.splitlines() if line.startswith(f'- {name}:')))
        self.assertIn('These are unavailable paths', parked)
        for released in ('Gateway provider', 'Behavior pack', 'Digest MCP', 'Skills packaging'):
            self.assertNotIn(released, parked)

    def test_antigravity_hooks_are_fixture_tested_not_live_or_capture(self):
        for name in ('docs/OVERVIEW.md', 'docs/SETUP.md'):
            text = (ROOT / name).read_text()
            hooks = next(line for line in text.splitlines() if line.startswith('| Hooks |'))
            self.assertIn('fixture-tested; SessionStart/PreToolUse', hooks)
            capture = next(line for line in text.splitlines() if line.startswith('| Automatic capture |'))
            self.assertTrue(capture.endswith('| not wired |'))
        text = (ROOT / 'docs/SETUP.md').read_text()
        self.assertIn('a signed-in native session is not yet proved', text)

    def test_summaries_keep_all_plugin_limits_and_released_guide_links(self):
        for name in ('llms.txt', 'llms-full.txt'):
            text = (ROOT / name).read_text()
            with self.subTest(file=name):
                self.assertIn(f'published {PUBLISHED_CANONICAL}', text)
                for limit in ('trusted manual desktop install', 'no MCP', 'not submitted', 'fixture-tested'):
                    self.assertIn(limit, text)
                self.assertNotIn('/blob/dev/docs/guides/', text)

    def test_release_labels_follow_the_candidate_changelog(self):
        # Each row may sit in the README (1.0 promise) or the Experimental section of ADVANCED, with the same label.
        text = (ROOT / 'README.md').read_text() + '\n' + (ROOT / 'docs/ADVANCED.md').read_text().split('## Experimental features\n', 1)[1].split('\n## ', 1)[0] + '\n' + (ROOT / 'docs/OVERVIEW.md').read_text()
        for name, label in (('Lesson promotion', 'Stable'), ('Skills packaging', 'Stable'),
                            ('`digest_file` MCP tool', 'Preview')):
            with self.subTest(feature=name):
                self.assertIn('| ' + name + ' | ' + label + ' |', text)
