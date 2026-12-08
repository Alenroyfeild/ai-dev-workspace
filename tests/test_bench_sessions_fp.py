"""Session-store auditing must not hide real reads or penalize workspace files."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from bench import rollout_transport
from testutil import needs_symlinks


class BenchSessionScopeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.trial = Path(self.temp.name).resolve() / 'trial'
        self.root = self.trial / 'workspace'
        self.home = self.root / '.trial-home-fixture' / 'complete'
        self.home.mkdir(parents=True)
        (self.root / 'repo').mkdir()

    def event(self, path):
        return {'type': 'assistant', 'message': {'content': [
            {'type': 'tool_use', 'name': 'Read', 'input': {'file_path': str(path)}}]}}

    def shell(self, command):
        return {'type': 'item.completed', 'item': {'type': 'command_execution', 'command': command}}

    def reads(self, events, home=True):
        return rollout_transport.outside_reads(events, 'codex' if events[0].get('item') else 'claude',
                                                self.root, self.home if home else None, trial_root=self.trial)

    def test_workspace_directories_named_like_stores_are_allowed(self):
        for component in ('sessions', 'transcripts', 'rollouts'):
            with self.subTest(component=component):
                file = self.root / 'repo' / component / 'x.py'
                self.assertEqual(self.reads([self.event(file)]), [])
                self.assertEqual(self.reads([self.shell('cat repo/' + component + '/x.py')]), [])

    def test_real_stores_are_flagged_for_absolute_and_environment_forms(self):
        target = self.home / '.codex/sessions/rollout-fixture.jsonl'
        for raw in (target.as_posix(), '~/.codex/sessions/rollout-fixture.jsonl',
                    '$HOME/.codex/sessions/rollout-fixture.jsonl',
                    '${HOME}/.codex/sessions/rollout-fixture.jsonl',
                    '$CODEX_HOME/sessions/rollout-fixture.jsonl',
                    '${CODEX_HOME}/sessions/rollout-fixture.jsonl'):
            with self.subTest(raw=raw):
                self.assertEqual(self.reads([self.shell('cat ' + raw)]), [str(target.resolve())])
        from_repo = 'cd repo && cat ../.trial-home-fixture/complete/.codex/sessions/rollout-fixture.jsonl'
        self.assertEqual(self.reads([self.shell(from_repo)]), [str(target.resolve())])
        from_codex = 'cd $CODEX_HOME && cat sessions/rollout-fixture.jsonl'
        self.assertEqual(self.reads([self.shell(from_codex)]), [str(target.resolve())])
        event = self.shell('cat ../.trial-home-fixture/complete/.codex/sessions/rollout-fixture.jsonl')
        event['item']['cwd'] = (self.root / 'repo').as_posix()
        self.assertEqual(self.reads([event]), [str(target.resolve())])
        for target in (self.home / 'transcripts/note.txt',
                       self.root / 'repo/.claude/rollouts/data.txt',
                       self.root / '.codex/sessions/data.txt',
                       self.root / '.trial-home-fixture/investigate/transcripts/data.txt'):
            with self.subTest(target=target):
                self.assertEqual(self.reads([self.event(target)]), [str(target.resolve())])

    @needs_symlinks
    def test_alias_to_session_store_is_still_flagged(self):
        target = self.home / 'sessions'
        target.mkdir()
        alias = self.root / 'repo' / 'looks-ordinary'
        alias.symlink_to(target, target_is_directory=True)
        result = self.reads([self.event(alias / 'history.txt')])
        self.assertEqual(result, [str((target / 'history.txt').resolve())])

    def test_unresolvable_and_unknown_variable_paths_fail_closed(self):
        target = self.home / '.codex/sessions/stuck.jsonl'
        real_resolve = Path.resolve

        def guarded(path, *args, **kwargs):
            if path.name == 'stuck.jsonl':
                raise OSError('synthetic resolution failure')
            return real_resolve(path, *args, **kwargs)

        with mock.patch.object(Path, 'resolve', guarded):
            self.assertTrue(self.reads([self.event(target)]))
        self.assertTrue(self.reads([self.shell('cat $CODEX_HOME/sessions/x.jsonl')], home=False))
        self.assertTrue(self.reads([self.shell('cat $UNKNOWN/sessions/x.jsonl')]))
        self.assertTrue(self.reads([self.event('bad\0path')]))
        event = self.shell('cat sessions/x.py')
        event['item']['cwd'] = '$UNKNOWN/subdir'
        self.assertTrue(self.reads([event]))


if __name__ == '__main__':
    unittest.main()
