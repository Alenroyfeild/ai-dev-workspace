"""Presentation of ordinary, explicitly saved decisions in a terminal."""
import contextlib
import io
from unittest import mock

from test_ws import Base
from ws import cli, core, resume


class Terminal(io.StringIO):
    def isatty(self):
        return True


class ResumeTerminalLayoutTests(Base):
    def render(self, stream, json_mode=''):
        errors = io.StringIO()
        with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(errors), \
                mock.patch.dict('os.environ', {'WS_JSON': json_mode}), \
                mock.patch.object(resume, 'local_notices', return_value=[]):
            code = cli.main(['--workspace-root', str(self.root), 'resume', 'T-1'])
        self.assertEqual(code, 0, errors.getvalue())
        return stream.getvalue()

    def test_short_and_long_ordinary_handoffs(self):
        core.claim(self.root, 'T-1', 'synthetic')
        words = [f'Room booking choice {i:02d} uses integer minutes; keep the original slot.' for i in range(1, 18)]
        for i, decision in enumerate(words, 1):
            core.remember(self.root, decision, 'T-1')
            if i not in (2, 5, 17):
                continue
            with self.subTest(count=i):
                standard = self.render(io.StringIO())
                human = self.render(Terminal())
                self.assertEqual(self.render(Terminal(), '1'), standard)
                if i == 2:
                    self.assertEqual(human, standard)
                else:
                    handoff = standard.split('Handoff: ', 1)[1].splitlines()[0]
                    self.assertEqual(human.replace(';\n  Decision: ', '; Decision: '), standard)
                    self.assertEqual(sum('Decision: ' in line for line in human.splitlines()), i)
                    self.assertEqual(handoff.count('Decision: '), i)
                for saved in words[:i]:
                    self.assertIn(saved, human)
