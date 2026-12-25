import json
import os
import sys

from test_ws import Base
from testutil import run_ws, seeded_repo
from ws import core

HINT = 'Next step unchanged. To change it: ws checkpoint N-1 --status in_progress --next "<exact next step>".'


class CheckStepWordsTests(Base):
    def setUp(self):
        super().setUp()
        self.repo = self.root / 'repo'; seeded_repo(self.repo, 'main', {'code.py': 'x = 1\n'})
        config = core.config(self.root); config['repos'] = [str(self.repo.resolve())]
        (self.root / 'workspace.json').write_text(json.dumps(config), encoding='utf-8')
        core.task_new(self.root, 'N-1', 'Totals', repo='repo', branch='main')
        core.claim(self.root, 'N-1', 'synthetic')
        os.chdir(self.repo)

    def check(self, code='pass', *options):
        return run_ws('--workspace-root', self.root, 'check', '--task', 'N-1', *options, '--', sys.executable, '-c', code)

    def record(self):
        saved = core.task_read(self.root, 'N-1', ['Next action', 'Evidence'])
        return saved['meta'], saved['sections']
    def test_saved_next_pass_names_the_unchanged_step_and_correct_task(self):
        core.checkpoint(self.root,'N-1','in_progress','Review totals.')
        before, sections = self.record()
        run = self.check('pass')
        self.assertEqual(run.returncode,0,run.stderr)
        self.assertEqual(run.stderr.count(HINT),1,run.stderr)
        after, parts = self.record()
        self.assertEqual(parts['Next action'],sections['Next action'])
        self.assertTrue(before.get('next_at')); self.assertEqual(after.get('next_at'),before.get('next_at'))
        self.assertLessEqual(len(HINT.split()),20)

    def test_explicit_next_and_missing_next_are_silent(self):
        run = self.check('pass')
        self.assertEqual(run.returncode,0,run.stderr)
        self.assertNotIn('Next step unchanged.',run.stderr)
        run = self.check('pass','--next','Write totals test.')
        self.assertEqual(run.returncode,0,run.stderr)
        self.assertNotIn('Next step unchanged.',run.stderr)

    def test_failure_and_new_explicit_step_are_silent(self):
        core.checkpoint(self.root,'N-1','in_progress','Write totals test.')
        run = self.check('raise SystemExit(1)')
        self.assertEqual(run.returncode,1,run.stderr)
        self.assertNotIn('Next step unchanged.',run.stderr)
        run = self.check('pass','--next','Different test.')
        self.assertEqual(run.returncode,0,run.stderr)
        self.assertNotIn('Next step unchanged.',run.stderr)
