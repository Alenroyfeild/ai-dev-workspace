"""`ws check` must not save or print the value of a secret command option. All values are synthetic."""
import os
import shlex
import sys
import unittest
import unittest.mock
from pathlib import Path

from test_ws import Base
from testutil import run_ws
from ws import core

SECRET = 'zz-synthetic-value'


class CheckSecretOptionTests(Base):
    def setUp(self):
        super().setUp()
        patch = unittest.mock.patch.dict(os.environ, WS_ROOT=str(self.root))
        patch.start()
        self.addCleanup(patch.stop)
        core.claim(self.root, 'T-1', 'synthetic')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Run the focused check.')

    def assert_hidden(self, *results):
        for result in results:
            self.assertNotIn(SECRET, result.stdout + result.stderr)
        for command in (('brief', 'T-1'), ('brief', 'T-1', '--json'), ('recap',), ('pr-notes', 'T-1'),
                        ('task', 'show', 'T-1')):
            shown = run_ws('--workspace-root', self.root, *command)
            self.assertNotIn(SECRET, shown.stdout + shown.stderr, command)
        for path in Path(self.tmp.name).rglob('*'):  # the workspace and HOME
            if path.is_file():
                self.assertNotIn(SECRET.encode(), path.read_bytes(), path.name)

    def check(self, *command, tail=()):
        return run_ws('--workspace-root', self.root, 'check', '--task', 'T-1', *tail, '--', *command)

    def saved(self):
        sections = core.task_read(self.root, 'T-1', ['Evidence', 'Failures'])['sections']
        return sections['Evidence'] + '\n' + sections['Failures']

    def words(self):
        return [['tool', '--password', SECRET], ['tool', '--password=' + SECRET], ['tool', '--token', SECRET],
                ['tool', '--api-key', SECRET], ['tool', '--secret', SECRET], ['curl', '-u', 'name:' + SECRET],
                ['curl', '--user', 'name:' + SECRET], ['curl', '--user=name:' + SECRET], ['curl', '-uname:' + SECRET],
                ['curl', '-sSu', 'name:' + SECRET], ['curl', '--proxy-user', 'name:' + SECRET],
                ['curl', '-U', 'name:' + SECRET], ['docker', 'login', '-p', SECRET], ['mysql', '-p' + SECRET],
                ['sshpass', '-p', SECRET], ['redis-cli', '-a', SECRET, 'PING'], ['redis-cli', '--pass', SECRET],
                ['openssl', 'enc', '-pass', 'pass:' + SECRET], ['openssl', 'rsa', '-passin', 'pass:' + SECRET],
                ['gpg', '--passphrase', SECRET], ['sh', '-c', 'openssl enc -pass pass:' + SECRET + " 'open"],
                ['sh', '-c', 'redis-cli -a ' + SECRET + " 'open"], ['sh', '-c', 'redis-cli -a ' + SECRET + ' PING']]

    def test_passing_check(self):
        for words in self.words():
            with self.subTest(words=words[:-1]):
                result = self.check(sys.executable, '-c', 'pass', *words)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('[REDACTED]', self.saved())
                self.assert_hidden(result)

    def test_failing_check_and_tail(self):
        for tail in ((), ('--tail', '5')):
            result = self.check(sys.executable, '-c', 'raise SystemExit(3)', 'curl', '-u', 'name:' + SECRET,
                                '--password', SECRET, tail=tail)
            self.assertEqual(result.returncode, 3, result.stderr)
            self.assertIn('name:[REDACTED]', self.saved())
            self.assert_hidden(result)

    def test_command_not_found(self):
        for command in (['no-such-tool-zz', '--password', SECRET], ['no-such-tool-zz --password ' + SECRET],
                        ['curl -u name:' + SECRET]):
            result = self.check(*command)
            self.assertEqual(result.returncode, 127)
            self.assert_hidden(result)

    def test_shell_script_argument(self):
        script = 'curl -u name:' + SECRET + ' x; tool --token ' + SECRET
        result = self.check(sys.executable, '-c', 'pass', 'sh', '-c', script)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_hidden(result)

    def test_a_script_whose_only_blank_is_no_ordinary_space_is_saved(self):
        # str.isspace() takes these for blanks and shlex does not: reading the script again and again ended in a RecursionError, after the test had run.
        for blank in '\v\f\x1c\x85\xa0\u2003\u2028\u3000':
            with self.subTest(blank=ascii(blank)):
                self.assertEqual(core.hide_argv(['sh', '-c', f'./run{blank}all']), ['sh', '-c', f'./run{blank}all'])
                self.assertEqual(core.hide_argv([f"'a{blank}b'"]), [f"'a{blank}b'"])
                for script in (f'tool{blank}--token{blank}{SECRET}', f'--token={SECRET}{blank}{SECRET}', f'curl{blank}-u{blank}name:{SECRET}',
                               *(f'tool{blank}{flag}{blank}{SECRET}' for flag in ('--pass', '-pass', '--pwd', '--passin', '--PASS'))):
                    self.assertNotIn(SECRET, core.command_text(['sh', '-c', script]))
        for blank in '\v\xa0':
            result = self.check(sys.executable, '-c', 'pass', '-c', f'./run{blank}all')
            self.assertEqual(result.returncode, 0, result.stderr); self.assertNotIn('Traceback', result.stderr)
            self.assertIn('Check passed', self.saved())
        self.assertEqual(self.saved().count('Check passed (exit 0)'), 2)

    def test_a_script_with_an_open_quote_is_hidden_whole(self):
        for flag in ('--pass', '--pwd', '--passout', '--token'):
            for script in (f"tool {flag} {SECRET} 'open", f'tool "{flag}" {SECRET} "open', f"tool;run {flag}={SECRET} 'open"):
                with self.subTest(script=script.replace(SECRET, '...')): self.assertNotIn(SECRET, core.command_text(['sh', '-c', script]))
        self.assertEqual(core.hide_argv(['sh', '-c', "./bypass --passing 'open"]), ['sh', '-c', "./bypass --passing 'open"])

    def test_command_really_run_is_unchanged(self):
        code = 'import sys; raise SystemExit(0 if sys.argv[1:] == ["--password", "%s"] else 9)' % SECRET
        self.assertEqual(self.check(sys.executable, '-c', code, '--password', SECRET).returncode, 0)

    def test_readable_options_stay_readable(self):
        for words in (['--password-file', '/x/pw'], ['--token-limit', '4000'], ['--max-tokens', '100'],
                      ['--key-type', 'rsa'], ['--author', 'name'], ['--secret-name', 'foo'],
                      ['pytest', '-k', 'key'], ['sort', '-k', '2'], ['ssh', '-i', 'key'], ['mkdir', '-p', 'dir'],
                      ['python', '-p', 'x'], ['docker', 'run', '-p', '80:80'], ['mysql', '-p', 'dbname'],
                      ['curl', '-u', 'name', 'url'], ['git', 'push', '-u', 'origin', 'a:b'],
                      ['--password-stdin', 'registry'], ['docker', 'run', '-u', '1000:1000']):
            with self.subTest(words=words):
                self.assertEqual(core.command_text(words), shlex.join(words))

    def test_harmless_options_with_secret_like_names_stay_readable(self):
        for words in (['pip', 'install', '--keyring-provider', 'disabled', 'pkg'], ['ssh-keygen', '--key-format', 'rfc4716'],
                      ['tool', '--auth-mode', 'none'], ['tool', '--tokenize', 'document.txt'], ['tool', '--tokenizer', 'fast'],
                      ['grep', '-a', 'word', 'file'], ['pytest', '--pass-with-no-tests', 'tests']):
            with self.subTest(words=words):
                self.assertEqual(core.command_text(words), shlex.join(words))

    def test_free_text_sentence_is_left_alone(self):
        sentence = 'Check why the --token flag is missing'
        self.check(sys.executable, '-c', 'pass')
        run_ws('--workspace-root', self.root, 'check', '--task', 'T-1', '--next', sentence, '--',
               sys.executable, '-c', 'pass')
        self.assertEqual(core.task_read(self.root, 'T-1', ['Next action'])['sections']['Next action'], sentence)


if __name__ == '__main__':
    unittest.main()
