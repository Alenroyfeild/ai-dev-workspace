import sys
import unittest

from test_ws import Base
from testutil import run_ws
from ws import core

SECRET = 'sk-' + 'A' * 40


def _check(root, *args, code):
    return run_ws('--workspace-root', root, 'check', '--task', 'T-1', *args, '--', sys.executable, '-c', code)


class CheckFollowupTests(Base):
    def test_secret_shaped_claimant_still_saves_checkpoint(self):
        core.claim(self.root, 'T-1', SECRET)
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Run the focused check.')
        result = _check(self.root, code='print("ok")')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(result.stderr, 'checkpoint saved with status|status saved as review')
        self.assertNotIn(SECRET, result.stdout + result.stderr)

    def _split_cr(self, *args):
        core.claim(self.root, 'T-1', 'synthetic')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Run the focused check.')
        code = f'import sys; sys.stdout.write("key {SECRET[:20]}\\r{SECRET[20:]} end\\n")'
        return _check(self.root, *args, code=code)

    def test_lone_cr_inside_secret_hidden_in_plain_output(self):
        result = self._split_cr()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('A' * 18, result.stdout)  # the head before the CR is below any pattern and streams live; the tail must not

    def test_lone_cr_inside_secret_hidden_with_tail(self):
        result = self._split_cr('--tail', '5')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('A' * 10, result.stdout)
        (log,) = (core.vault(self.root) / 'Tasks' / 'logs').glob('T-1.check-*.txt')
        self.assertNotIn('A' * 10, log.read_text(encoding='utf-8'))


    def test_cr_before_word_boundary_secret_stays_hidden(self):
        token = 'A' * 40
        code = f'import sys; sys.stdout.write("done\\rBearer {token}\\n")'
        core.claim(self.root, 'T-1', 'synthetic')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Run the focused check.')
        for args in ((), ('--tail', '5')):
            with self.subTest(args=args):
                result = _check(self.root, *args, code=code)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn('A' * 10, result.stdout)
                self.assertIn('[REDACTED]', result.stdout)
        for log in (core.vault(self.root) / 'Tasks' / 'logs').glob('T-1.check-*.txt'):
            self.assertNotIn('A' * 10, log.read_text(encoding='utf-8'))

    def test_cr_split_secret_found_across_carry_segments(self):
        from ws import check
        jwt_head = 'eyJ' + 'a' * 3000
        for segments in (['done\r', 'Bearer ' + 'A' * 40 + '\n'], [jwt_head + '\r', '.' + 'b' * 8 + '\n'],
                         ['x' * 5000 + '\r', 'Bearer ' + 'B' * 40 + '\n'], ['API_KEY=\r', '"' + 'C' * 900 + '"\n']):
            redactor = check._Redactor()
            out = ''.join(redactor.feed(i) for i in segments) + redactor.finish()
            self.assertNotIn('A' * 10, out)
            self.assertNotIn('b' * 8, out)
            self.assertNotIn('B' * 10, out)
            self.assertIn('[REDACTED]', out)

    def _split(self, *segments):
        from ws import check
        redactor = check._Redactor()
        return ''.join(redactor.feed(i) for i in segments) + redactor.finish()

    def test_cr_split_secret_after_long_space_run_stays_hidden(self):
        gap = ' ' * 700
        for head in ('password:', 'api_key:', 'Bearer', 'authorization: bearer'):
            with self.subTest(head=head):
                out = self._split(head + gap + '\r', 'Zq8' + 'K' * 30 + '\n')
                self.assertNotIn('K' * 10, out)

    def test_cr_split_url_user_and_env_name_stay_hidden(self):
        out = self._split('https://' + 'u' * 700 + '\r', ':' + 'P' * 12 + '@host\n')
        self.assertNotIn('P' * 8, out)
        out = self._split('https://user:' * 1 + 'u' * 700 + '\r', ':' + 'P' * 12 + '@host\n')
        self.assertNotIn('P' * 8, out)
        out = self._split('MY_TOKEN' + ' ' * 700 + '\r', '= ' + 'V' * 30 + '\n')
        self.assertNotIn('V' * 10, out)

    def test_cr_after_redacted_first_half_hides_the_rest(self):
        out = self._split('x' * 30 + '\r', 'sk-ant-api03-' + 'a' * 10 + '\r', 'b' * 30 + '\n')
        self.assertNotIn('b' * 8, out)

    def test_cr_lines_without_secret_are_unchanged(self):
        from ws import check
        for segments in (['10%\r', '20%\r', '30%\n'], ['10%\r20%\r30%\n'], ['abc\r', 'def\n'], ['abc\rdef\n']):
            redactor = check._Redactor()
            out = ''.join(redactor.feed(i) for i in segments) + redactor.finish()
            self.assertEqual(out, ''.join(segments))

    def test_tail_keeps_crs_of_secret_free_line_in_log(self):
        core.claim(self.root, 'T-1', 'synthetic')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Run the focused check.')
        result = _check(self.root, '--tail', '5', code='import sys; sys.stdout.write("10%\\r20%\\r30%\\n")')
        self.assertEqual(result.returncode, 0, result.stderr)
        (log,) = (core.vault(self.root) / 'Tasks' / 'logs').glob('T-1.check-*.txt')
        self.assertEqual(log.read_bytes(), b'10%\n20%\n30%\n')  # emit() splits lines on CR


if __name__ == '__main__':
    unittest.main()
