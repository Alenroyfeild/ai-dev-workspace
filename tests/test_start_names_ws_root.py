"""Notes made without an assistant (`ws init` and WS_ROOT): a later `ws start` must not begin an empty folder beside them without a word."""
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from testutil import isolate_home, rmtree_owned
from ws import core

NOTE = 'Round at the invoice line'


class StartNamesWsRootTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix='ws-root-')).resolve(); self.addCleanup(rmtree_owned, self.base, self.base); isolate_home(self, self.base)
        self.place, self.notes = self.project('app'), self.base / 'my notes' / 'app'
        self.usual = Path.home().resolve() / '.ai-dev-workspace' / 'app'
        self.ws(self.place, 'init', str(self.notes), '--repo', str(self.place), root=None)
        self.ws(self.place, 'remember', NOTE)

    def project(self, name):
        path = self.base / 'code' / name; path.mkdir(parents=True)
        for args in (('init', '-q', '-b', 'main'), ('config', 'user.name', 'T'), ('config', 'user.email', 't@example.invalid'), ('commit', '-q', '--allow-empty', '-m', name)):
            subprocess.run(['git', '-C', str(path), *args], check=True, capture_output=True)
        return path

    def ws(self, folder, *args, code=0, root=True):
        env = {k: v for k, v in os.environ.items() if k != 'WS_ROOT'} | ({'WS_ROOT': str(self.notes)} if root else {})
        run = subprocess.run([sys.executable, str(core.KIT / 'bin/ws'), *args], cwd=folder, env=env, input='', capture_output=True, encoding='utf-8')
        self.assertEqual(run.returncode, code, f'{args}: {run.stdout}{run.stderr}')
        return run.stdout + run.stderr

    def stopped(self):
        for args in (('--yes',), ('--dry-run',)):
            said = self.ws(self.place, 'start', *args, '--assistants', 'claude', '--no-import', code=2)
        self.assertIn('WS_ROOT names', said); self.assertIn('nothing was set up', said)
        self.assertFalse(self.usual.exists()); self.assertFalse((self.place / '.ws-start.json').exists())
        return [shlex.split(line) for line in said.splitlines() if line.startswith('  ')]

    def test_the_first_way_goes_on_with_the_notes(self):
        same, _, _ = self.stopped()
        self.ws(self.place, *same[1:], '--yes')
        self.assertIn(NOTE, self.ws(self.place, 'brief', root=None))
        self.assertFalse(self.usual.exists())
        self.ws(self.place, 'start', '--yes', '--no-import')  # connected: a later run has nothing to ask

    def test_the_second_way_begins_new_ones(self):
        _, unset, new = self.stopped()
        self.assertEqual(unset, ['unset', 'WS_ROOT'])
        self.ws(self.place, *new[1:], '--yes', root=None)
        self.assertNotIn(NOTE, self.ws(self.place, 'brief', root=None))
        self.assertIn(NOTE, self.ws(self.notes, 'brief', root=None))

    def test_a_folder_with_notes_of_another_repository_stops_nothing(self):
        other = self.project('other')
        self.ws(other, 'start', '--yes', '--assistants', 'claude', '--no-import')
        self.assertTrue((Path.home().resolve() / '.ai-dev-workspace' / 'other').is_dir())

    def test_a_folder_that_is_gone_or_damaged_stops_nothing(self):
        (self.notes / 'workspace.json').write_text('{', encoding='utf-8')
        self.ws(self.place, 'start', '--dry-run', '--assistants', 'claude', '--no-import')
        (self.notes / 'workspace.json').unlink()
        self.ws(self.place, 'start', '--dry-run', '--assistants', 'claude', '--no-import')
