import json
import unittest
from unittest import mock

from test_ws import Base
from ws import core, upgrade


class UpgradeReportErrorTests(Base):
    def test_unreadable_workspace_json_is_named_not_hidden(self):
        (self.root / 'workspace.json').write_text('{not json SECRET-TOKEN')
        text = upgrade.migration_result(self.root, {})
        self.assertIn('Template version: unreadable (', text)
        self.assertNotIn('Template version: none', text)
        self.assertNotIn('SECRET-TOKEN', text)

    def test_non_object_workspace_json_is_named_not_a_traceback(self):
        for body in ('[]', 'null', '"x"'):
            with self.subTest(body=body):
                (self.root / 'workspace.json').write_text(body)
                text = upgrade.migration_result(self.root, {})
                self.assertIn('Template version: unreadable (', text)
                self.assertNotIn('Template version: none', text)

    def test_repo_list_that_cannot_be_read_is_reported(self):
        cfg = core.config(self.root)
        cfg['repos'] = 'not-a-list'
        (self.root / 'workspace.json').write_text(json.dumps(cfg))
        text = upgrade.migration_result(self.root, {})
        self.assertIn('Repo wiring kit_version: could not be read (', text)
        self.assertNotIn('no repos linked', text)

    def test_validate_crash_is_reported_as_failed(self):
        with mock.patch.object(core, 'validate', side_effect=OSError('disk gone')):
            text = upgrade.migration_result(self.root, {})
        self.assertIn('Offline config check: failed (disk gone)', text)
        self.assertNotIn('not checked', text)

    def test_unexpected_validate_error_is_named_and_the_report_still_prints(self):
        # The migration has already run when this report is built, so it must not crash.
        with mock.patch.object(core, 'validate', side_effect=TypeError('bad record shape')):
            text = upgrade.migration_result(self.root, {})
        self.assertIn('Offline config check: failed (TypeError: bad record shape)', text)


if __name__ == '__main__':
    unittest.main()
