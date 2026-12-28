"""A save asks Git each question once while other sessions wait for it."""
import contextlib
import os
import subprocess
from pathlib import Path
from unittest import mock

from test_ws import Base
from ws import core


class GitOnceUnderLockTests(Base):
    def setUp(self):
        super().setUp()
        self.repo = Path(self.tmp.name) / 'project'; self.repo.mkdir()
        for args in (['init', '-q'], ['-c', 'user.name=a', '-c', 'user.email=a@example.com', 'commit', '-q', '--allow-empty', '-m', 'a']):
            subprocess.run(['git', '-C', str(self.repo), *args], check=True, capture_output=True)
        core.task_new(self.root, 'T-2', 'One', repo=str(self.repo), branch=core.current_branch(self.repo))
        core.checkpoint(self.root, 'T-2', 'in_progress', 'Start')
        here = os.getcwd(); self.addCleanup(os.chdir, here); os.chdir(self.repo)  # the brief in the instruction files is the one of this branch

    def questions(self, save):
        """The Git questions that git_read passes on while the workspace is locked."""
        held, asked, run, lock = [False], [], subprocess.run, core.lock

        @contextlib.contextmanager
        def watched(root):
            with lock(root):
                held[0] = True
                try: yield
                finally: held[0] = False

        def seen(command, *args, **kwargs):
            if held[0] and command[:1] == ['git'] and 'ls-files' not in command and '--show-toplevel' not in command: asked.append(tuple(map(str, command)))
            return run(command, *args, **kwargs)

        with mock.patch.object(core, 'lock', watched), mock.patch.object(core.subprocess, 'run', seen): save()
        return asked

    def test_no_question_is_asked_twice(self):
        root, repo = self.root, self.repo
        for save in (lambda: core.remember(root, 'Decision: keep the blue button', 'T-2'),
                     lambda: core.checkpoint(root, 'T-2', 'in_progress', 'Write the test')):
            asked = self.questions(save)
            with self.subTest(asked=len(asked)): self.assertTrue(asked); self.assertEqual(sorted(asked), sorted(set(asked)))

    def test_the_next_command_sees_a_new_branch(self):
        root, repo = self.root, self.repo
        core.remember(root, 'Decision: keep the blue button', 'T-2')
        subprocess.run(['git', '-C', str(repo), 'checkout', '-q', '-b', 'other'], check=True, capture_output=True)
        self.assertEqual(core.current_branch(repo), 'other')
