import contextlib
import io
import unittest
from ws import cli, core
import test_start


class SeveralClaimsTests(unittest.TestCase):
    setUp = test_start.StartTests.setUp

    def run_ws(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try: code = cli.main(list(args))
            except core.WsError as exc: return 1, out.getvalue(), str(exc)
        return code, out.getvalue(), err.getvalue()

    def two_claims(self):
        code, _, err = test_start.StartTests.start(self, '--yes')
        self.assertEqual(code, 0, err)
        self.root = core.find_root(None)
        first = core.sole_local_claim(self.root)
        self.assertTrue(first)
        self.assertEqual(self.run_ws('remember', 'The first task is in use')[0], 0)  # an untouched setup task is no second claim
        core.task_new(self.root, 'by-hand', 'By hand', branch='feature/synthetic', repo=str(self.repo))
        self.assertEqual(self.run_ws('claim', 'by-hand', '--worker', 'fixture')[0], 0)
        return first

    def test_save_names_the_claimed_tasks(self):
        first = self.two_claims()
        code, out, err = self.run_ws('remember', 'Which task?')
        self.assertNotEqual(code, 0)
        self.assertIn('No single claimed task', err)
        self.assertRegex(err, rf'this branch has 2 claimed tasks \((by-hand, {first}|{first}, by-hand)\); choose one')
        self.assertIn('--task <id>', err)

    def test_checkpoint_names_them_with_its_own_form(self):
        first = self.two_claims()
        code, out, err = self.run_ws('checkpoint', '--status', 'in_progress', '--next', 'Step')
        self.assertNotEqual(code, 0)
        self.assertRegex(err, rf'this branch has 2 claimed tasks \((by-hand, {first}|{first}, by-hand)\); choose one')
        self.assertIn('ws checkpoint <id>', err)

    def test_one_claim_is_unchanged(self):
        code, _, err = test_start.StartTests.start(self, '--yes')
        self.assertEqual(code, 0, err)
        self.root = core.find_root(None)
        self.assertEqual(self.run_ws('remember', 'Fine')[0], 0)


if __name__ == '__main__':
    unittest.main()
