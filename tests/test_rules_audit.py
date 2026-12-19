import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ws import cli, rules_audit

CODEX_LINES = [
    'prefix_rule(pattern=["git", "push"], decision="allow")',
    'prefix_rule(pattern=["git", "clone"], decision="allow")',
    'prefix_rule(pattern=["npm", "test"], decision="allow")',
    'prefix_rule(pattern=["python3", "/home/u/landing/land.py"], decision="allow")',
    'prefix_rule(pattern=["gh", "pr", "create", "--base", "dev", "--fill"], decision="allow")',
    'prefix_rule(pattern=["git", "push"], decision="forbidden")',
    'prefix_rule(pattern=["git", ["push", "fetch"]], decision="allow")',
    'prefix_rule(pattern=["git", "clone"])',
    '# prefix_rule(pattern=["git", "push"], decision="allow")',
    'prefix_rule(pattern=["git"], decision="allow")',
]
CLAUDE_ALLOW = ['Read', 'Bash(npm test:*)', 'Bash(git push:*)', 'Bash', 'Bash(*)', 'Bash(git status)', 'Edit(src/**)', 'Bash(git:*)']


class RulesAuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()); self.addCleanup(__import__('shutil').rmtree, self.tmp, True)
        self.codex, self.claude = self.tmp / 'codex', self.tmp / 'claude'
        patch = mock.patch.dict(os.environ, CODEX_HOME=str(self.codex), CLAUDE_CONFIG_DIR=str(self.claude), HOME=str(self.tmp), USERPROFILE=str(self.tmp), WS_OFFLINE='1')
        patch.start(); self.addCleanup(patch.stop)

    def seed(self):
        (self.codex / 'rules').mkdir(parents=True); (self.claude).mkdir()
        (self.codex / 'rules/default.rules').write_text('\n'.join(CODEX_LINES) + '\n')
        (self.claude / 'settings.json').write_text(json.dumps({'permissions': {'allow': CLAUDE_ALLOW}}))

    def test_flags_push_clone_one_off_and_every_command_only(self):
        self.seed()
        found = {(i['client'], i['rule']) for i in rules_audit.broad_allows()}
        self.assertEqual(found, {
            ('codex', CODEX_LINES[0]), ('codex', CODEX_LINES[1]), ('codex', CODEX_LINES[3]), ('codex', CODEX_LINES[4]), ('codex', CODEX_LINES[7]), ('codex', CODEX_LINES[9]),
            ('claude', 'Bash(git push:*)'), ('claude', 'Bash'), ('claude', 'Bash(*)'), ('claude', 'Bash(git:*)')})

    def test_missing_or_unreadable_files_find_nothing(self):
        self.assertEqual(rules_audit.broad_allows(), [])
        self.claude.mkdir(); (self.claude / 'settings.json').write_text('{not json')
        self.assertEqual(rules_audit.broad_allows(), [])

    def test_deeply_nested_files_do_not_stop_doctor(self):
        (self.codex / 'rules').mkdir(parents=True); self.claude.mkdir()
        (self.codex / 'rules/default.rules').write_text('prefix_rule(pattern=' + '[' * 5000 + ']' * 5000 + ', decision="allow")\n')
        (self.claude / 'settings.json').write_text('{"a":' + '[' * 100000 + ']' * 100000 + '}')
        self.assertEqual(rules_audit.broad_allows(), [])
        self.doctor('--text')

    def test_files_saved_with_a_bom_are_read(self):  # PowerShell Out-File and some Windows editors write one
        (self.codex / 'rules').mkdir(parents=True); self.claude.mkdir()
        (self.codex / 'rules/default.rules').write_bytes(b'\xef\xbb\xbf' + CODEX_LINES[0].encode() + b'\n')
        (self.claude / 'settings.json').write_bytes(b'\xef\xbb\xbf' + json.dumps({'permissions': {'allow': ['Bash(git push:*)']}}).encode())
        self.assertEqual(sorted(i['client'] for i in rules_audit.broad_allows()), ['claude', 'codex'])

    def test_unreadable_codex_home_does_not_stop_doctor(self):
        if os.name == 'nt' or os.geteuid() == 0: self.skipTest('needs POSIX permissions as a normal user')
        (self.codex / 'rules').mkdir(parents=True); self.codex.chmod(0); self.addCleanup(self.codex.chmod, 0o755)
        self.assertEqual(rules_audit.broad_allows(), [])
        self.doctor('--text')

    def test_rules_are_shown_redacted_and_short(self):  # doctor output gets pasted into bug reports
        token = 'sk-ant-api03-' + 'a1B2' * 12
        (self.codex / 'rules').mkdir(parents=True); self.claude.mkdir()
        (self.codex / 'rules/default.rules').write_text(f'prefix_rule(pattern=["git", "push", "{token}"], decision="allow")\n')
        (self.claude / 'settings.json').write_text(json.dumps({'permissions': {'allow': ['Bash(git push ' + 'x' * 5000 + ':*)']}}))
        items = rules_audit.broad_allows()
        self.assertEqual(len(items), 2)
        self.assertFalse(any(token in i['rule'] for i in items))
        self.assertTrue(all(len(i['rule']) <= 210 for i in items))
        self.assertNotIn(token, self.doctor('--text'))

    def test_escape_inside_a_secret_does_not_split_it(self):
        head, tail = 'sk-ant-api03-' + 'a1B2' * 6, 'c3D4' * 6
        self.claude.mkdir()
        (self.claude / 'settings.json').write_text(json.dumps({'permissions': {'allow': [f'Bash(git push {head}\x1b[0m{tail}:*)']}}))
        rules = [i['rule'] for i in rules_audit.broad_allows()]
        self.assertEqual(len(rules), 1, rules)
        self.assertNotIn(tail, rules[0], f'the half of the token after the escape sequence leaked: {rules[0]}')

    def test_text_is_capped(self):
        items = [dict(client='codex', file='f', rule=f'r{n}', why='w') for n in range(rules_audit.LIMIT + 3)]
        lines = rules_audit.text(items)
        self.assertEqual(len(lines), rules_audit.LIMIT + 1)
        self.assertIn('3 more', lines[-1])

    def doctor(self, *args):
        output = io.StringIO()
        cwd = os.getcwd(); os.chdir(self.tmp)
        try:
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()): code = cli.main(['doctor', *args])
        finally: os.chdir(cwd)
        self.assertEqual(code, 0)
        return output.getvalue()

    def test_doctor_lists_them_without_changing_the_verdict(self):
        before = self.doctor('--text').splitlines()[0]
        self.seed()
        text = self.doctor('--text')
        self.assertEqual(text.splitlines()[0], before)
        self.assertIn('Codex allows prefix_rule(pattern=["git", "push"], decision="allow") in every project', text)
        self.assertIn('Claude allows Bash(git push:*) in every project', text)
        self.assertEqual(len(json.loads(self.doctor('--json'))['broad_allows']), 10)


if __name__ == '__main__':
    unittest.main()
