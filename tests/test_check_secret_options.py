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

    def test_a_blank_from_a_web_page_among_ordinary_ones_shows_no_secret(self):
        flags = '--pass', '-pass', '--passin', '--passout', '--pwd', '--token'
        for blank in '\v\f\x1c\x85\xa0\u2003\u2028\u3000':
            scripts = [f'tool -s {flag}{blank}{SECRET}' for flag in flags] + [f'tool{blank}{flag} {SECRET}' for flag in flags] + [
                f'true;tool{blank}{flag}{blank}{SECRET}' for flag in flags] + [
                f'curl -s --user{blank}name:{SECRET}', f'curl{blank}-u name:{SECRET}', f'redis-cli{blank}-a {SECRET}', f'mysql{blank}-p{SECRET} db',
                f'tool -s --token={SECRET}{blank}{SECRET}', f'tool -s --pass {SECRET}{blank}{SECRET}']
            direct = [['tool', f'{flag}{blank}{SECRET}'] for flag in flags] + [['tool', f'{flag}{blank}', SECRET] for flag in flags] + [
                ['curl', f'--user{blank}name:{SECRET}'], ['redis-cli', f'-a{blank}{SECRET}'], ['redis-cli', f'-a{blank}', SECRET]]
            for argv in [['sh', '-c', script] for script in scripts] + direct:
                with self.subTest(argv=ascii(argv).replace(SECRET, '...')): self.assertNotIn(SECRET, core.command_text(argv))
            for script in (f'./run{blank}all "a b"', f'git commit{blank}-m "fix --passing"'):
                self.assertEqual(core.hide_argv(['sh', '-c', script]), ['sh', '-c', script])
        self.assertEqual(core.hide_argv(['tool', '--max-tokens 500', '--pass-file x']), ['tool', '--max-tokens 500', '--pass-file x'])
        for script in (f'curl "-u" name:{SECRET} "open', f'tool \\--pass {SECRET} "open', f'x=`tool;"--pass" {SECRET} "open'):
            with self.subTest(script=script.replace(SECRET, '...')): self.assertNotIn(SECRET, core.command_text(['sh', '-c', script]))

    def test_an_odd_blank_elsewhere_or_an_open_quote_hides_no_less(self):
        for option in ('-u', '-4u', '-6u', '-0u', '-#u', '-4sSu', '--user', '"-4u"', '--us"er"'):
            for blank in '\v\xa0\u3000':
                for script in (f'curl {option} me:{SECRET} https://x -H "X-T: a{blank}b"', f"curl {option} me:{SECRET} https://x # don't"):
                    with self.subTest(script=ascii(script).replace(SECRET, '...')): self.assertNotIn(SECRET, core.command_text(['sh', '-c', script]))
        for script in (f'tool --pa"ss" {SECRET} "a\xa0b"', f"tool --pa\\ss {SECRET} 'open"):
            with self.subTest(script=ascii(script).replace(SECRET, '...')): self.assertNotIn(SECRET, core.command_text(['sh', '-c', script]))
        for argv in (['tool', '--token a=b', 'curl', '-u', f'me:{SECRET}'], ['tool', '--pass\xa0', 'curl', '-u', f'me:{SECRET}'],
                     ['curl', '-u\xa0', f'me:{SECRET}'], ['mysql', '-p\xa0', SECRET], ['curl', f'--user token {SECRET}']):
            with self.subTest(argv=ascii(argv).replace(SECRET, '...')): self.assertNotIn(SECRET, core.command_text(argv))

    def test_the_whole_value_of_a_variable_is_hidden(self):
        # The rules for text end at the first blank. In a command line the end of the value is known, so no word of it may stay.
        value = f'alpha2 {SECRET} words'
        for name in ('DB_PASSWORD', 'API_KEY', 'PASSPHRASE', 'client_secret', 'GITHUB_TOKEN'):
            for argv in (['env', f'{name}={value}', 'tool'], ['docker', 'run', '-e', f'{name}={value}', 'image'], ['docker', 'run', f'--env={name}={value}', 'image'],
                         ['sh', '-c', f'{name}="{value}" tool --token word'], ['sh', '-c', f'{name}="{value}" tool "--token two words"'],
                         ['sh', '-c', f"tool '--pass word' -q; export {name}='{value}'"], ['sh', '-c', f'git commit -m "-key change: x" -q; {name}="{value}" tool'],
                         ['pwsh', '-command', f'$env:{name}="{value}"; tool --token word']):
                with self.subTest(argv=ascii(argv).replace(SECRET, '...')): self.assertNotIn(SECRET, core.command_text(argv))
        for word in (f'passwd=alpha22:{SECRET}', f'PASSWORD=alpha22){SECRET}', f'client_secret=alpha22,{SECRET}'):  # a sign at which the rules for text end
            for argv in (['env', word, 'tool'], ['tool', f'--env={word}'], ['sh', '-c', f'"{word}" tool --token word']):
                with self.subTest(argv=ascii(argv).replace(SECRET, '...')): self.assertNotIn(SECRET, core.command_text(argv))
        self.assertEqual(core.command_text(['env', 'DATABASE_URL=postgres://me:alpha22@host/shop', 'tool']), 'env DATABASE_URL=postgres://[REDACTED]@host/shop tool')
        for argv in (['env', 'MODE=two words', 'tool'], ['env', 'KEY_FILE=my key.pem', 'tool'], ['sh', '-c', 'MODE="two words" tool'], ['tool', '--title=MODE=two words'], ['env', 'AUTH=on', 'tool']):
            with self.subTest(argv=argv): self.assertEqual(core.hide_argv(argv), argv)

    def test_what_the_rules_for_text_hide_in_a_script_stays_hidden_beside_a_secret_option(self):
        # With one word hidden the script is written again from its words, and a rule that looks over several of them no longer finds them side by side.
        for more in (' --token word', ' "--pass two words"', ' -q "--key x"', '; API_KEY="two words" tool'):
            script = f'API_KEY=word;MODE={SECRET} tool'
            with self.subTest(more=more):
                self.assertNotIn(SECRET, core.command_text(['sh', '-c', script])); self.assertNotIn(SECRET, core.command_text(['sh', '-c', script + more]))
        self.assertNotIn(SECRET, core.command_text(['sh', '-c', f'mysql -c API_KEY="alpha2 {SECRET}" --token word']))
        self.assertNotIn(' alpha22x', core.command_text(['sh', '-c', 'echo token = alpha22x; ls falpha22xd.log --pass y']))
        self.assertEqual(core.hide_argv(['sh', '-c', 'curl https://me:alpha22@host/shop "a b" c"d" --token word'])[2], "curl https://[REDACTED]@host/shop 'a b' cd --token [REDACTED]")

    def test_a_private_mark_beside_a_secret_keeps_hiding_what_it_marks(self):
        # A mark can reach over several words, or have no end. What is hidden as a secret must not take the mark away and leave the marked words.
        for argv in (['x', '--pass <private>', SECRET], ['x', '--token <private>', 'v', SECRET], ['sh', '-c', 'x\xa0 --token v <private>', SECRET], ['env', 'API_KEY=<private>v', SECRET],
                     ['x', '--env=API_KEY=<private>v', SECRET], ['sh', '-c', f'A_KEY=v<private> {SECRET}'], ['sh', '-c', f'A_KEY=v<private> {SECRET} B_KEY=v</private>'],
                     ['sh', '-c', f"bash -c 'tool --token v <private>{SECRET}</private> x' y"], ['sh', '-c', f'''bash -c "a <pri''vate>{SECRET}</private> --token v" <private>w</private> --pass x'''],
                     ['x', '--token=<private>v', SECRET], ['x', '--pass <private>', SECRET, 'v</private>', 'known']):
            with self.subTest(argv=ascii(argv).replace(SECRET, '...')): self.assertNotIn(SECRET, core.command_text(argv))
        self.assertEqual(core.command_text(['x', '<private>a', 'b', 'c</private>', 'known']), "x ' ' known")
        self.assertEqual(core.command_text(['x', '--token', '<private>a', 'b', 'c</private>-d', 'known']), '[REDACTED]')
        # The word that a secret is known by may stand in the private part itself.
        for argv in (['sh', '-c', f'<private>mysql</private> -p{SECRET}'], ['sh', '-c', f'<private>curl</private> -u me:{SECRET}'], ['<private>a', 'mysql', 'b</private>', f'-p{SECRET}'],
                     ['<private>a', 'curl', 'b</private>', '-u', f'me:{SECRET}'], ['x', '<private>a', '--token</private>', SECRET], ['env', 'A_KEY=-----BEGIN', 'PRIVATE', 'KEY-----', SECRET, '-----END', 'PRIVATE', 'KEY-----'],
                     ['env', 'A_TOKEN=Bearer', 'abcdefgh12345678' + SECRET], ['x', '--pass q Bearer', 'abcdefgh12345678' + SECRET],
                     ['<private>a', '-----BEGIN RSA PRIVATE KEY-----</private>', SECRET, '-----END RSA PRIVATE KEY-----'], ['sh', '-c', f'API_KEY="x<"private {SECRET} --token v']):
            with self.subTest(argv=argv): self.assertNotIn(SECRET, core.command_text(argv))
        for argv in (['env', 'DB_PASSWORD=x #private', 'tool'], ['sh', '-c', 'tool --token "x #private"'], ['tool', '--pass', '#private'], ['sh', '-c', "tool --token x # don't #private"]):
            with self.subTest(argv=argv): self.assertTrue(core.marked_private(core.command_text(argv)))  # the whole line stays out of what others read

    def test_an_ordinary_variable_is_saved_as_it_is(self):
        for argv in (['make', 'KEYS=a b', 'test'], ['git', 'commit', '-m', 'auth=on by default'], ['env', 'KEYBOARD=us layout', 'MAX_TOKENS=1 2', 'TOKENIZERS=a b', 'AUTHOR=Ada L', 'tool'], ['sh', '-c', 'KEYS="a b" make test']):
            with self.subTest(argv=argv): self.assertEqual(core.hide_argv(argv), argv)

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

    def test_the_rest_of_a_command_with_a_hidden_value_stays_readable(self):
        """Two checks that differ only in their program must not be saved as the same text."""
        for args, said in ((['tool', '--token=zq8Kd03mvR71xpLw'], "tool '--token=[REDACTED]'"), (['tool', '--api-key=zq8Kd03mvR71xpLw', '--verbose'], "tool '--api-key=[REDACTED]' --verbose"),
                           (['tool', '--client-secret=zq8Kd03mvR71xpLw', 'run'], "tool '--client-secret=[REDACTED]' run"), (['sh', '-c', 'tool --token=zq8Kd03mvR71xpLw && pytest -q'], "sh -c 'tool --token=[REDACTED] && pytest -q'")):
            with self.subTest(args=args): self.assertEqual(core.command_text(args), said)

    def test_a_long_command_that_is_cut_keeps_its_private_mark(self):
        from ws import check
        for args in (['env', 'DB_PASSWORD=x #private', './t.sh', 'Nobodyname', 'y' * 170], ['x', '--token v #private', 'Nobodyname', 'y' * 170], ['./t.sh', 'Nobodyname', 'y' * 170, '#private'],
                     ['./t.sh', 'Nobodyname', 'y' * 122, '#private', 'z' * 40]):
            with self.subTest(args=args):
                kept = check.kept_command(core.command_text(args)); self.assertLessEqual(len(kept), core.CHECK_COMMAND_CHARS)
                self.assertNotIn('Nobodyname', core.for_readers(f'- Check passed (exit 0): {kept} at 0123abc on 2026-12-31T10:00:00Z'))
        plain = check.kept_command('./t.sh ' + 'y' * 170); self.assertEqual(len(plain), core.CHECK_COMMAND_CHARS); self.assertNotIn('private', plain)


if __name__ == '__main__':
    unittest.main()
