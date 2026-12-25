"""The sentence that ws itself puts under Next action on a new branch is nobody's plan: no page may show it as the next step."""
import json
import subprocess
from pathlib import Path

from test_ws import Base, run_ws
from ws import core


class AutomaticNextStepTests(Base):
    def setUp(self):
        super().setUp()
        self.repo = Path(self.tmp.name) / 'shop'; self.repo.mkdir()
        for args in (('init', '-q', '-b', 'main'), ('config', 'user.name', 'T'), ('config', 'user.email', 't@example.invalid'), ('commit', '-q', '--allow-empty', '-m', 'one'), ('switch', '-q', '-c', 'fresh')):
            subprocess.run(('git', *args), cwd=self.repo, check=True, capture_output=True)
        path = Path(self.root) / 'workspace.json'; path.write_text(json.dumps({**json.loads(path.read_text(encoding='utf-8')), 'repos': [str(self.repo.resolve())]}), encoding='utf-8')
        self.task = core.session_task(self.root, str(self.repo.resolve()))  # what the hook at session start does on a new branch
        self.assertTrue(self.task)

    def pages(self):
        said = {name: run_ws('--workspace-root', self.root, *args, cwd=self.repo) for name, args in {
            'recap': ('recap',), 'task list': ('task', 'list'), 'start here': ('task', 'show', self.task, '--start-here'), 'needs-you': ('needs-you', '--text'),
            'status': ('status',), 'brief': ('brief',), 'resume': ('resume', self.task), 'pr-notes': ('pr-notes', self.task)}.items()}
        for name, run in said.items(): self.assertEqual(run.returncode, 0, f'{name}: {run.stderr}')
        return {name: run.stdout for name, run in said.items()}

    def test_no_page_shows_it_as_the_next_step(self):
        self.assertIn(core.BRANCH_NEXT, core.section(core.task_read(self.root, self.task)['text'], 'Next action'))  # it is in the record
        for name, text in self.pages().items():
            with self.subTest(name): self.assertNotIn(core.BRANCH_NEXT, text)

    def test_a_step_that_somebody_saved_is_shown(self):
        core.checkpoint(self.root, self.task, 'in_progress', 'Write the refund test.')
        pages = self.pages()
        for name in ('recap', 'task list', 'start here', 'brief', 'resume'):
            with self.subTest(name): self.assertIn('Write the refund test.', pages[name])


if __name__ == '__main__':
    import unittest
    unittest.main()
