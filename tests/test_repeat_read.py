import json
import os
from unittest import mock

from test_ws import Base
from ws import core, digest_hint


class RepeatReadTests(Base):
    def setUp(self):
        super().setUp()
        cfg = core.config(self.root); cfg['packs'] = ['digest']
        (self.root / 'workspace.json').write_text(json.dumps(cfg))
        self.target = self.root / 'notes.txt'; self.target.write_text('hello\n')

    def read(self, path=None, session='s1', response='ok', **inp):
        payload = dict(hook_event_name='PostToolUse', tool_name='Read', session_id=session, tool_response=response,
                       tool_input=dict(file_path=str(path or self.target), **inp))
        return digest_hint.hook(self.root, payload)

    def text(self, result):
        return result['hookSpecificOutput']['additionalContext']

    def test_fires_on_unchanged_repeat_and_silent_on_first(self):
        self.assertEqual(self.read(), {})
        message = self.text(self.read())
        self.assertIn('already read', message); self.assertIn(str(self.target.resolve()), message)
        self.assertIn('if it is still in your context, reuse it', message)

    def test_silent_after_change_in_size_or_mtime(self):
        self.read()
        self.target.write_text('hello world\n')
        self.assertEqual(self.read(), {})
        self.assertIn('already read', self.text(self.read()))
        stat = self.target.stat(); os.utime(self.target, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10**9))
        self.assertEqual(self.read(), {})

    def test_different_offset_limit_or_session_is_silent(self):
        self.read(offset=1, limit=5)
        self.assertEqual(self.read(offset=2, limit=5), {})
        self.assertEqual(self.read(offset=1, limit=6), {})
        self.assertEqual(self.read(offset=1, limit=5, session='s2'), {})
        self.assertIn('already read', self.text(self.read(offset=1, limit=5)))

    def test_pack_off_missing_file_and_other_tools_are_silent(self):
        missing = self.root / 'gone.txt'
        self.assertEqual(self.read(missing), {}); self.assertEqual(self.read(missing), {})
        self.assertEqual(digest_hint.hook(self.root, dict(hook_event_name='PostToolUse', tool_name='Grep', session_id='s1',
                                                          tool_response='x', tool_input=dict(file_path=str(self.target)))), {})
        self.assertEqual(digest_hint.hook(self.root, dict(hook_event_name='PostToolUse', tool_name='Read', tool_response='x',
                                                          tool_input=dict(file_path=str(self.target)))), {})  # no session id
        self.read()
        cfg = core.config(self.root); cfg['packs'] = []
        (self.root / 'workspace.json').write_text(json.dumps(cfg))
        self.assertEqual(self.read(), {})

    def test_state_is_capped_and_holds_no_paths(self):
        for number in range(digest_hint.READ_CAP + 20):
            other = self.root / f'f{number}.txt'; other.write_text('x')
            self.read(other)
        files = list((self.root / '.ws' / 'discipline').glob('*.json'))
        self.assertEqual(len(files), 1)
        reads = json.loads(files[0].read_text())['reads']
        self.assertEqual(len(reads), digest_hint.READ_CAP)
        self.assertNotIn(str(self.root), files[0].read_text())
        self.assertEqual(self.read(self.root / 'f0.txt'), {})  # dropped as the oldest, so it counts as a first read

    def test_corrupt_state_fails_silent_and_recovers(self):
        self.read()
        (path,) = (self.root / '.ws' / 'discipline').glob('*.json')
        path.write_text('not json')
        self.assertEqual(self.read(), {})
        self.assertIn('already read', self.text(self.read()))

    def test_combined_with_size_advice(self):
        self.read()
        message = self.text(self.read(response='x' * 40001))
        self.assertIn('already read', message); self.assertIn('Tool output is 40001 bytes', message)
        self.assertEqual(message.count('ws digest <file>'), 2)

    def test_old_session_files_are_pruned_when_a_new_one_starts(self):
        directory = self.root / '.ws' / 'discipline'; directory.mkdir(parents=True)
        stale = directory / 'old.json'; stale.write_text('{}')
        os.utime(stale, (1, 1))
        recent = directory / 'recent.json'; recent.write_text('{}')
        self.read()
        self.assertFalse(stale.exists()); self.assertTrue(recent.exists())

    def test_plain_repeat_skips_the_state_write(self):
        self.read()
        (path,) = (self.root / '.ws' / 'discipline').glob('*.json')
        with mock.patch.object(core, 'atomic_write', side_effect=AssertionError('write on repeat')):
            self.assertIn('already read', self.text(self.read()))
            self.assertIn('already read', self.text(self.read()))
        self.assertIn('reads', json.loads(path.read_text()))


if __name__ == '__main__':
    import unittest; unittest.main()
