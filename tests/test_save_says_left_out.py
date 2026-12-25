"""After a save: one sentence when the start text that now results does not hold everything whole; nothing when it does."""
import json
import re
import subprocess
import sys
from unittest import mock

from test_ws import Base, KIT, run_ws
from ws import core, resume

SAID = "Saved in full. Some details don't fit in the current brief. Run `{}` to review them."


def words(count, name): return ' '.join([name.capitalize()] + [f'{name}{i}' for i in range(1, count)]) + '.'


class SaveSaysLeftOutTests(Base):
    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'synthetic')

    def ws(self, *args):
        run = run_ws('--workspace-root', self.root, *args)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout.count('Saved in full'), 0, run.stdout)  # what programs read stays as it was
        return run

    def note(self, text): return ('checkpoint', 'T-1', '--status', 'in_progress', '--next', words(30, 'go'), '--note', text)

    def test_nothing_is_said_while_the_brief_holds_it_whole(self):
        for args in (('remember', words(20, 'c')), self.note('Do not redo=' + words(60, 't')), self.note('Do not redo=- One way: too slow\n- Another way:\n  it loses rows'),
                     self.note('Handoff=The import runs.\n- Decision: rows stay in order\n- **Read** `a.py` first'), self.note('Blockers=None'), self.note('Failures=None yet.'),
                     ('check', '--task', 'T-1', '--next', words(20, 'n'), '--', 'git', '--version'), ('remember', 'Keep `a.py` <private>the bank password</private> small')):
            with self.subTest(args): self.assertNotIn('Saved in full', self.ws(*args).stderr)

    def test_every_kind_of_save_says_it_once_and_the_named_command_has_it(self):
        for kind, args in (('rejected', self.note('Do not redo=' + words(300, 'rejected'))), ('blocker', self.note('Blockers=' + words(300, 'blocker'))),
                           ('handoff', self.note('Handoff=' + words(300, 'handoff'))), ('decision', ('remember', words(300, 'decision'))),
                           ('step', ('checkpoint', 'T-1', '--status', 'in_progress', '--next', words(300, 'step'))),
                           ('later', ('check', '--task', 'T-1', '--next', words(300, 'later'), '--', 'git', '--version'))):
            with self.subTest(kind):
                said = re.findall(re.escape(SAID).replace(re.escape('{}'), '(.*?)'), self.ws(*args).stderr); self.assertEqual(len(said), 1)
                self.assertIn(said[0], ('ws resume', 'ws task show T-1')); self.assertIn(words(300, kind), self.ws(*said[0].split()[1:]).stdout)

    def test_a_later_save_that_fits_says_nothing_about_the_earlier_one(self):
        self.assertIn('Saved in full', self.ws(*self.note('Do not redo=' + words(300, 't'))).stderr)
        for args in (('remember', words(20, 'c')), ('checkpoint', 'T-1', '--status', 'in_progress', '--next', 'Go on.'), self.note('Do not redo=Short one: fails too'),
                     ('check', '--task', 'T-1', '--', 'git', '--version')):
            with self.subTest(args[0]): self.assertNotIn('Saved in full', self.ws(*args).stderr)

    def test_resume_is_named_only_when_it_shows_all_of_it(self):
        with mock.patch.object(core, 'BRIEF_TOTAL_WORDS', 130):
            note = words(110, 't'); core.checkpoint(self.root, 'T-1', 'in_progress', 'Go on.', notes={'Do not redo': note})
            self.assertEqual(resume.left_out(self.root, 'T-1', ['Go on.', note]), SAID.format('ws resume'))
            self.assertIn(note, resume.build(self.root, 'T-1')); self.assertEqual(resume.left_out(self.root, 'T-1', ['Go on.']), '')
            more = words(300, 'u'); core.checkpoint(self.root, 'T-1', 'in_progress', 'Go on.', notes={'Do not redo': more})
            self.assertEqual(resume.left_out(self.root, 'T-1', [more]), SAID.format('ws task show T-1')); self.assertNotIn(more, resume.build(self.root, 'T-1'))

    def test_a_save_never_fails_for_it_and_files_are_not_compared_for_it(self):
        note = words(300, 't')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Go on.', notes={'Do not redo': note, 'Evidence': '- Check passed (exit 0): true at 0000000 on 2026-12-15T10:00:00Z'})
        with mock.patch.object(core, '_check_freshness', side_effect=AssertionError('compared')):
            self.assertEqual(resume.left_out(self.root, 'T-1', [note]), SAID.format('ws task show T-1'))
        for broken in (core.WsError('x'), OSError('x'), ValueError('x')):
            with mock.patch.object(core, '_brief_once', side_effect=broken): self.assertEqual(resume.left_out(self.root, 'T-1', [note]), '')

    def test_hooks_stay_silent(self):
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Go on.', notes={'Do not redo': words(240, 't')})
        for command, event in (('brief', 'SessionStart'), ('nudge', 'Stop'), ('nudge', 'PreCompact')):
            run = subprocess.run([sys.executable, str(KIT / 'bin/ws'), '--workspace-root', str(self.root), command, '--hook', '--client', 'claude'],
                                 input=json.dumps({'hook_event_name': event}), capture_output=True, encoding='utf-8')
            self.assertNotIn('Saved in full', run.stdout + run.stderr)
