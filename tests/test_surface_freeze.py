"""Surface freeze: a new top-level command is a deliberate, reviewed change, not a side effect."""
import re
import unittest

from testutil import run_ws as ws

# 56 top-level commands on dev 536eb26. To add one, add it here in the same PR and name in the PR body
# the 1.0 bar line or measured user need it serves; new commands start Experimental and stay out of daily help.
FROZEN = frozenset('''
assist audit brief check checkpoint claim connect delegate demo digest digest-hint discipline doctor export
feedback guard import init know lesson map needs-you next notices nudge pack packs paste pr-notes recap
release remember resume route run scope search sessions setup share stage-hunk start stats status sync task team tools
trace trace-check unshare update upgrade validate version worker
'''.split())


class SurfaceFreezeTests(unittest.TestCase):
    def test_top_level_commands_match_the_frozen_list(self):
        result = ws('help', 'all')
        self.assertEqual(result.returncode, 0, result.stderr)
        actual = {m.group(1) for m in re.finditer(r'^    ([a-z][a-z-]*)\b', result.stdout, re.M)}
        added, removed = sorted(actual - FROZEN), sorted(FROZEN - actual)
        self.assertFalse(added, f'New top-level command(s) {added}: add them to FROZEN in this test and name in the PR '
                                'the 1.0 bar line or measured need they serve; start them as Experimental.')
        self.assertFalse(removed, f'Removed command(s) {removed}: drop them from FROZEN in this test.')


if __name__ == '__main__':
    unittest.main()
