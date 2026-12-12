"""A `uv tool install` gets the uv upgrade command; other package installs keep pipx."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from ws import cli, core, support


class UvToolUpgradeTests(unittest.TestCase):
    def test_receipt_in_the_environment_selects_uv(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(core.package_upgrade_command(tmp), 'pipx upgrade ai-dev-workspace')
            (Path(tmp) / 'uv-receipt.toml').write_text('[tool]\n', encoding='utf-8')
            self.assertEqual(core.package_upgrade_command(tmp), 'uv tool upgrade ai-dev-workspace')

    def test_update_check_and_update_and_release_notice_name_uv(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'uv-receipt.toml').write_text('[tool]\n', encoding='utf-8')
            with mock.patch.object(core, 'PACKAGED', True), mock.patch.object(core.sys, 'prefix', tmp):
                with contextlib.redirect_stdout(io.StringIO()) as stdout:
                    self.assertEqual(cli.main(['update', '--check']), 0)
                choices = ' '.join(json.loads(stdout.getvalue())['preflight']['choices'])
                self.assertIn('For uv, run uv tool upgrade ai-dev-workspace outside ws.', choices)
                self.assertNotIn('pipx', choices)
                self.assertEqual(core.update_kit()['command'], 'uv tool upgrade ai-dev-workspace')
                url = 'https://github.com/Alenroyfeild/ai-dev-workspace/issues/37'
                evidence = {'version': '99.0.0', 'url': 'https://github.com/Alenroyfeild/ai-dev-workspace/releases/tag/v99.0.0'}
                notice = support.feedback_notice(url, evidence)
                self.assertIn('For uv, run `uv tool upgrade ai-dev-workspace`.', notice['message'])


if __name__ == '__main__':
    unittest.main()
