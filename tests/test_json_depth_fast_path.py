import json
import unittest
from unittest import mock

from ws import core


class JsonDepthFastPathTests(unittest.TestCase):
    def test_depth_at_limit_is_accepted(self):
        n = core.MAX_JSON_DEPTH
        self.assertEqual(core.json_loads('[' * n + ']' * n), json.loads('[' * n + ']' * n))

    def test_depth_over_limit_raises(self):
        n = core.MAX_JSON_DEPTH + 1
        with self.assertRaises(core.JsonTooDeep) as cm:
            core.json_loads('[' * n + ']' * n)
        self.assertEqual(str(cm.exception), f'nested too deeply (more than {core.MAX_JSON_DEPTH} levels)')

    def test_brackets_inside_string_are_not_nesting(self):
        text = json.dumps({'k': '[' * 1000 + '{' * 1000})
        self.assertEqual(core.json_loads(text), json.loads(text))

    def test_small_payload_skips_depth_scan(self):
        with mock.patch.object(core, '_check_json_depth') as scan:
            self.assertEqual(core.json_loads('{"a": [1, 2]}'), {'a': [1, 2]})
        scan.assert_not_called()

    def test_bracket_count_just_over_limit_still_scans(self):
        n = core.MAX_JSON_DEPTH + 1
        with mock.patch.object(core, '_check_json_depth') as scan:
            core.json_loads('[' * n + ']' * n)
        scan.assert_called_once()

    def test_bracket_count_at_limit_skips_scan(self):
        n = core.MAX_JSON_DEPTH
        with mock.patch.object(core, '_check_json_depth') as scan:
            core.json_loads('[' * n + ']' * n)
        scan.assert_not_called()


if __name__ == '__main__':
    unittest.main()
