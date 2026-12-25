import contextlib
import io
import json
import unittest
from unittest import mock
from test_ws import Base
from ws import cli, core


class SearchCompactTests(Base):
    def test_terminal_preview_preserves_order_and_full_output(self):
        hits = [{'path': f'vault/Notes/{i}.md', 'score': 20-i,
                 'lines': [f'1: sample result {i}', f'2: more detail {i}']}
                for i in range(20)]
        args = ['--workspace-root', str(self.root), 'search', 'sample']
        def run(extra, tty):
            out = io.StringIO()
            with mock.patch.object(core, 'search', return_value=hits), mock.patch.object(cli, 'human', return_value=tty), contextlib.redirect_stdout(out):
                self.assertEqual(cli.main([*args, *extra]), 0)
            return out.getvalue()
        small = run([], True)
        self.assertIn('5 of 20 returned hits', small)
        self.assertIn('--full', small)
        self.assertIn('sample result 0', small)
        self.assertIn('sample result 4', small)
        self.assertNotIn('sample result 5', small)
        self.assertNotIn('more detail', small)
        self.assertIn('sample result 19', run(['--full'], True))
        self.assertEqual(json.loads(run([], False)), hits)


if __name__ == '__main__':
    unittest.main()
