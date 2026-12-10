import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Claude Code puts a plugin's bin/ folder on the user's PATH, and this plugin is the whole repo root.
# Only commands a user may run belong here; maintainer tools live in scripts/.
USER_FACING_BIN = {
    'ws': 'the CLI users run',
    'ws-plugin': 'called by the plugin hooks (hooks/*.json)',
    'ws-python': 'interpreter picker that the plugin hooks call before ws-plugin',
}
MAINTAINER_SCRIPTS = ('make-video', 'normalize-sdist', 'publish-release', 'release-smoke', 'release-verify',
                      'test-parallel', 'verify-publish-tag', 'windows-preflight')


class PluginBinScopeTests(unittest.TestCase):
    def test_bin_holds_only_user_facing_commands(self):
        found = {path.name for path in (ROOT / 'bin').iterdir() if path.name != '__pycache__'}
        self.assertEqual(found, set(USER_FACING_BIN),
                         'bin/ is on the plugin user PATH; put maintainer tools in scripts/ (allowed: %s)' % sorted(USER_FACING_BIN))

    def test_maintainer_scripts_live_in_scripts_and_stay_executable(self):
        for name in MAINTAINER_SCRIPTS:
            path = ROOT / 'scripts' / name
            self.assertTrue(path.is_file(), name + ' should be in scripts/')
            self.assertTrue(os.access(path, os.X_OK), name + ' should stay executable')
            self.assertFalse((ROOT / 'bin' / name).exists(), name + ' must not be on the plugin PATH')


if __name__ == '__main__':
    unittest.main()
