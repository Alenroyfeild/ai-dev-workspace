import subprocess
from test_ws import Base
from ws import core


class SecretWarningReferenceTests(Base):
    def setUp(self):
        super().setUp()
        subprocess.run(['git', 'init', '-q', str(self.root)], check=True)
        self.note = self.root / 'vault/Runbooks/references.md'

    def warnings(self, text, staged=None):
        self.note.write_text(text, encoding='utf-8')
        subprocess.run(['git', '-C', str(self.root), 'add', '--', str(self.note)], check=True)
        if staged is not None:
            self.note.write_text(staged, encoding='utf-8')
        before = self.note.read_bytes()
        validation = core.validate(self.root)
        result = core._team_checks(self.root)
        self.assertIsNotNone(result)
        self.assertEqual(self.note.read_bytes(), before)
        return '\n'.join(
            [w for w in validation['warnings'] if 'looks like it contains a secret' in w]
            + [w for w in result['warnings'] if w.startswith('possible secret')])

    def test_references_and_angle_placeholders_do_not_warn(self):
        for value in (
            'GH_TOKEN=$(gh auth token --user fixture) gh api user',
            'GH_TOKEN=${FIXTURE_TOKEN}',
            'GH_TOKEN=$FIXTURE_TOKEN',
            'GH_TOKEN="$FIXTURE_TOKEN"',
            "export KEYCHAIN_PASSWORD='<placeholder>'",
            'API_TOKEN="<fixture value>"',
            'API_TOKEN=<fixture>',
        ):
            with self.subTest(value=value):
                self.assertEqual(self.warnings(value), '')
                # Exemptions apply only to warnings, never stored-text redaction.
                self.assertNotEqual(core.redact(value), value)

    def test_literal_credentials_still_warn_in_worktree_and_index(self):
        literal = 'gh' + 'p_' + 'A7b9' * 10
        for text in (
            'GH_TOKEN=' + literal,
            'API_TOKEN=fixtureLiteral123456789',
            'GH_TOKEN=$FIXTURE_TOKEN\nAPI_TOKEN=fixtureLiteral123456789',
            'GH_TOKEN=$(echo ' + literal + ')',
            'GH_TOKEN="$(echo ' + literal + ')"',
            'API_TOKEN=<' + literal + '>',
            'API_TOKEN=<hunter2hunter2hunter2>',
            'API_TOKEN="<abcdefghijkl>"',
            'API_TOKEN=<placeholder>fixtureLiteral123456789',
        ):
            with self.subTest(text=text):
                warnings = self.warnings(text)
                self.assertIn('possible secret', warnings)
                self.assertIn('looks like it contains a secret', warnings)
                self.assertIn('(staged)', warnings)
                self.assertNotIn(literal, warnings)
        warnings = self.warnings('API_TOKEN=fixtureLiteral123456789', staged='API_TOKEN=$FIXTURE_TOKEN')
        self.assertIn('(staged)', warnings)
        self.assertEqual(core.redact('API_TOKEN=fixtureLiteral123456789'), '[REDACTED]')

    def test_other_redaction_spans_still_warn_beside_references(self):
        for literal in (
            'postgres://fixture:fixture-password@localhost/db',
            '-----BEGIN PRIVATE KEY-----\nfixture\n-----END PRIVATE KEY-----',
            '-----BEGIN PRIVATE KEY-----\nfixture',
            'Bearer ' + 'A7b9' * 8,
            '{"password": "fixtureLiteral123456789"}',
        ):
            with self.subTest(literal=literal):
                text = 'GH_TOKEN=$FIXTURE_TOKEN\n' + literal
                warnings = self.warnings(text)
                self.assertIn('possible secret', warnings)
                self.assertIn('looks like it contains a secret', warnings)
                self.assertIn('(staged)', warnings)
                self.assertNotEqual(core.redact(text), text)
