import os
import subprocess
from unittest import mock

from test_ws import Base
from ws import core


class OutputSafetyTests(Base):
    def test_redacts_credentials_without_changing_status_prose(self):
        secret = 'esc4p3d' + 'v4lue'
        fields = (
            rf'body: {{\"token\":\"{secret}\"}}',
            f'Authorization: Bearer {secret}',
            f'"apiKey":"{secret}"',
        )
        for value in fields:
            cleaned = core.redact(value)
            self.assertFalse(secret in cleaned, 'credential values must be redacted')
            self.assertIn('[REDACTED]', cleaned, 'redaction should leave a marker')
        for value in ('"message" : "token expired"', 'OTP sent to phone'):
            self.assertEqual(core.redact(value), value, 'status prose must stay unchanged')

    def test_backslash_in_bearer_value_and_double_escaped_json(self):
        for value in (r'Authorization: Bearer abc\def12345', r'{\\\"token\\\":\\\"abcdefghijkl1234\\\"}'):
            cleaned = core.redact(value)
            self.assertIn('[REDACTED]', cleaned, f'secret must be redacted: {value!r} -> {cleaned!r}')
            self.assertNotIn('def12345', cleaned)
            self.assertNotIn('abcdefghijkl1234', cleaned)
        for value in ('claim_token: abcdefghijkl1234', 'token_count: 1234567890123'):
            self.assertEqual(core.redact(value), value, 'look-alike names must stay unchanged')

    def test_redact_stays_fast_on_backslash_runs(self):
        import time
        for text in ('token' + '\\' * 100000, 'token' + '\\"' * 50000, 'authorization' + '\\"' * 30000):
            start = time.monotonic()
            core.redact(text)
            self.assertLess(time.monotonic() - start, 5, 'redact must not backtrack on long backslash runs')

    def check_display(self, output):
        self.assertFalse(self.password in output, 'a remote password must never appear in diagnostics')
        self.assertNotIn('\x1b', output, 'terminal escapes must not reach diagnostics')
        self.assertIn('example.invalid', output, 'keep the diagnostic host visible')

    @property
    def password(self):
        return 'fixture-' + 'password123'

    def stderr(self):
        return f'\x1b[31mfatal\x1b[0m: https://user:{self.password}@example.invalid/project'

    def test_doctor_sanitizes_stderr_before_retaining_the_tail(self):
        # Cropping first would cut the URL scheme while leaving part of the password.
        error = self.stderr() + ' ' + 'x' * 365
        run = subprocess.CompletedProcess([], 1, stdout='', stderr=error)
        timeout = subprocess.TimeoutExpired(['fixture'], 1, stderr=error.encode())
        for response in (run, timeout, OSError(self.stderr())):
            with self.subTest(response=type(response).__name__), \
                    mock.patch.object(core, '_mcp_config', return_value=(self.root / 'fixture.json', ['fixture'])), \
                    mock.patch.object(core.subprocess, 'run', side_effect=[response]):
                output = core.mcp_doctor(self.root, ('claude',))[0]['stderr']
                self.check_display(output)
                self.assertNotIn('word123', output, 'the tail must not keep a clipped password')
                self.assertIn('[REDACTED]', output, 'clean stderr before slicing away the URL scheme')
                self.assertLessEqual(len(output), 400, 'doctor should retain at most 400 displayed characters')

    def test_update_sanitizes_git_pull_failure(self):
        (self.root / '.git').mkdir()
        clean = subprocess.CompletedProcess([], 0, stdout='', stderr='')
        error = subprocess.CompletedProcess([], 1, stdout='', stderr=self.stderr())
        with mock.patch.dict(os.environ, {'WS_OFFLINE': '0'}), mock.patch.object(core, 'PACKAGED', False), \
                mock.patch.object(core, 'KIT', self.root), mock.patch.object(core.subprocess, 'run', side_effect=[clean, error]), \
                self.assertRaisesRegex(core.WsError, 'git pull failed') as raised:
            core.update_kit()
        self.check_display(str(raised.exception))

    def test_feedback_sanitizes_gh_issue_create_failure(self):
        core.feedback_add(self.root, 'A reproducible problem in the fixture', 'bug')
        error = subprocess.CompletedProcess([], 1, stdout='', stderr=self.stderr())
        with mock.patch.dict(os.environ, {'WS_OFFLINE': '0'}), \
                mock.patch.object(core.subprocess, 'run', return_value=error), \
                self.assertRaisesRegex(core.WsError, 'gh issue create failed') as raised:
            core.feedback_submit(self.root, 1, yes=True, use_gh='fixture')
        self.check_display(str(raised.exception))
