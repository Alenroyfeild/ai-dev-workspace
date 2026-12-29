"""A solved blocker stays in every brief until somebody clears it: the save that leaves `blocked` says so."""
from test_ws import Base
from testutil import run_ws
from ws import core

WAIT = 'Waiting for the API key from Dana'


class KeptBlockerTests(Base):
    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'synthetic')
        core.checkpoint(self.root, 'T-1', 'blocked', 'Ask for the key', notes={'Blockers': WAIT})

    def save(self, status='in_progress', step='Call the API', **notes):
        return core.checkpoint(self.root, 'T-1', status, step, notes=notes)

    def test_it_is_named_with_the_command_that_clears_it(self):
        reply = self.save()
        self.assertEqual(reply['kept_blocker'], WAIT)
        self.assertIn('ws checkpoint T-1 --status in_progress', reply['blocker_hint'])
        self.assertIn(WAIT, core.brief(self.root, 'T-1'))
        self.save(Blockers='None yet.')
        self.assertNotIn(WAIT, core.brief(self.root, 'T-1'))
        self.assertIn('Blockers: None yet.', core.brief(self.root, 'T-1'))

    def test_it_is_said_once(self):
        self.save()
        self.assertNotIn('kept_blocker', self.save())

    def test_nothing_is_said_when_it_was_changed_or_still_holds_or_the_task_is_done(self):
        for status, notes in (('in_progress', {'Blockers': 'None'}), ('in_progress', {'Blockers': 'Waiting for the review'}), ('blocked', {}), ('done', {})):
            with self.subTest(status=status, notes=notes):
                self.assertNotIn('kept_blocker', self.save(status, **notes))
                core.checkpoint(self.root, 'T-1', 'blocked', 'Ask for the key', notes={'Blockers': WAIT})

    def test_a_task_without_a_written_blocker_has_none_to_name(self):
        core.checkpoint(self.root, 'T-1', 'blocked', 'Ask', notes={'Blockers': 'None yet.'})
        self.assertNotIn('kept_blocker', self.save())

    def test_private_words_and_secrets_stay_out(self):
        path = core.task_path(self.root, 'T-1'); token = 'ghp_' + 'c' * 36
        path.write_text(path.read_text(encoding='utf-8').replace(WAIT, f'Key {token} <private>of client Oak</private> is refused'), encoding='utf-8')
        reply = self.save()
        self.assertIn('is refused', reply['kept_blocker']); self.assertNotIn('Oak', str(reply)); self.assertNotIn(token, str(reply))

    def test_a_check_that_ends_the_block_says_it_too(self):
        said = run_ws('--workspace-root', self.root, 'check', '--task', 'T-1', '--', 'git', '--version').stderr
        self.assertIn('still saved as a blocker: ' + WAIT, said)
