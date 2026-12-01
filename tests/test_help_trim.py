import re
import unittest
from testutil import run_ws


class HelpTrimTests(unittest.TestCase):
    def test_common_pages_are_example_first_and_bounded(self):
        for path in ((), ('task',), ('checkpoint',)):
            with self.subTest(path=path):
                result = run_ws(*path, '--help')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue(result.stdout.startswith('Examples:'), result.stdout[:100])
                self.assertLessEqual(len(result.stdout), 1250)
                self.assertIn('ws help all', result.stdout)
                self.assertGreaterEqual(len(re.findall(r'^  ws ',result.stdout,re.M)),3)

    def test_full_help_keeps_options_and_command_paths(self):
        cases = [(('checkpoint',), ('--status','--next','--note','--expected-sha','--worker','--token')),
                 (('task','show'), ('--section','--start-here','--item')),
                 (('task',), ('new','list','next','find','fix-status','criteria','sha','show','depend','import')),
                 ((), ('--workspace-root','--version'))]
        for path, words in cases:
            with self.subTest(path=path):
                result=run_ws('help','all',*path)
                self.assertEqual(result.returncode,0,result.stderr)
                for word in words:self.assertIn(word,result.stdout)
