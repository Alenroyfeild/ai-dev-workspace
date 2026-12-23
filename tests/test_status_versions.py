"""The local version report distinguishes records, completion and unavailable evidence."""
import contextlib
import io
import json
import shlex
from unittest import TestCase, mock

import test_start
from ws import cli, core


class StatusVersionsTests(TestCase):
    setUp = test_start.StartTests.setUp
    start = test_start.StartTests.start

    def call(self, args, root=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main((['--workspace-root', str(root)] if root else []) + ['status', *args])
        return code, out.getvalue(), err.getvalue()

    def versions(self, root=None):
        code, output, error = self.call(['--versions', '--json'], root)
        self.assertEqual(code, 0, error)
        return json.loads(output)

    def setup_repo(self):
        code, output, error = self.start('--yes', '--no-import')
        self.assertEqual(code, 0, output + error)
        return self.home / '.ai-dev-workspace' / self.repo.name

    @staticmethod
    def edit(path, **updates):
        data = json.loads(path.read_text(encoding='utf-8'))
        data.update(updates)
        path.write_text(json.dumps(data), encoding='utf-8')

    def test_clean_matching_records_do_not_claim_live_or_latest(self):
        self.setup_repo()
        report = self.versions()
        self.assertTrue(report['records_match'])
        self.assertEqual(report['cli']['version'], core.kit_meta()['version'])
        self.assertEqual(report['workspace']['state'], 'match')
        self.assertEqual(report['repos'][0]['state'], 'match')
        _, text, _ = self.call(['--versions', '--text'])
        self.assertIn('Local version records match', text)
        self.assertIn('Latest release and running assistants were not checked', text)
        self.assertTrue(text.strip().endswith(cli.RELOAD_NOTE))

    def test_older_workspace_has_one_action(self):
        root = self.setup_repo()
        self.edit(root / 'workspace.json', kit_version='0.0.1')
        report = self.versions()
        self.assertFalse(report['records_match'])
        self.assertEqual((report['workspace']['state'], report['workspace']['next']),
                         ('behind', 'ws upgrade --dry-run'))
        config = root / 'workspace.json'
        before = config.read_bytes()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(['--workspace-root', str(root), *shlex.split(report['workspace']['next'])[1:]]), 0)
        self.assertEqual(config.read_bytes(), before)

    def test_matching_template_with_metadata_and_numbered_sidecars_is_pending(self):
        root = self.setup_repo()
        self.edit(root / 'workspace.json', upgrade_pending=['recorded.md.ws-new'])
        (root / 'manual.md.ws-new.2').write_text('proposal contents not collected', encoding='utf-8')
        report = self.versions()
        self.assertFalse(report['records_match'])
        self.assertEqual(report['workspace']['state'], 'pending')
        self.assertEqual(report['workspace']['recorded_pending'], ['recorded.md.ws-new'])
        self.assertEqual(report['workspace']['sidecars'], ['manual.md.ws-new.2'])
        self.assertNotIn('proposal contents', json.dumps(report))

    def test_same_folder_names_have_independent_recorded_wiring(self):
        root = self.setup_repo()
        other = self.repo.parent / 'another' / self.repo.name
        other.mkdir(parents=True)
        self.edit(root / 'workspace.json', repos=[str(self.repo.resolve()), str(other.resolve())])
        record = json.loads((self.repo / '.ws-start.json').read_text(encoding='utf-8'))
        (other / '.claude/rules').mkdir(parents=True)
        (other / '.claude/rules/ai-dev-workspace.md').write_bytes((self.repo / '.claude/rules/ai-dev-workspace.md').read_bytes())
        record.update(kit_version='0.0.1', files={'.claude/rules/ai-dev-workspace.md': record['files']['.claude/rules/ai-dev-workspace.md']})
        (other / '.ws-start.json').write_text(json.dumps(record), encoding='utf-8')
        report = self.versions()
        states = {row['repo']: row['state'] for row in report['repos']}
        self.assertEqual(states, {str(self.repo.resolve()): 'match', str(other.resolve()): 'behind'})
        self.assertFalse(report['records_match'])
        # Exercise the ordinary stale-wiring repair on a real setup record.
        current = self.repo / '.ws-start.json'
        self.edit(current, kit_version='0.0.1')
        row = self.versions(root)['repos'][0]
        self.assertEqual(row['state'], 'behind')
        self.follow_start(row['next'])
        self.assertEqual(self.versions(root)['repos'][0]['state'], 'match')

    def test_incomplete_matching_wiring_and_missing_file_are_not_green(self):
        root = self.setup_repo()
        record = self.repo / '.ws-start.json'
        self.edit(record, complete=False)
        interrupted = self.versions(root)['repos'][0]
        self.assertEqual(interrupted['state'], 'interrupted')
        self.assertEqual(interrupted['next'], 'ws start --no-import')
        self.follow_start(interrupted['next'])
        self.assertEqual(self.versions(root)['repos'][0]['state'], 'match')
        local_file = self.repo / '.claude/rules/ai-dev-workspace.md'
        local_file.unlink()
        missing = self.versions(root)['repos'][0]
        self.assertEqual(missing['state'], 'needs_review')
        self.follow_start(missing['next'])
        self.follow_start(missing['then'])
        self.assertTrue(local_file.is_file())
        self.assertEqual(self.versions(root)['repos'][0]['state'], 'match')

    def follow_start(self, command):
        args = shlex.split(command)[2:]
        with mock.patch('builtins.input', return_value='y'):
            code, output, error = self.start(*args)
        self.assertEqual(code, 0, output + error)

    def test_no_workspace_no_linked_repos_and_unstarted_are_distinct(self):
        self.assertEqual(self.versions()['workspace']['state'], 'not_found')
        root = self.home / 'standalone'
        core.init(root, 'fixture', clients=[])
        self.assertEqual(self.versions(root)['repos'], [])
        self.edit(root / 'workspace.json', repos=[str(self.repo.resolve())])
        absent = self.versions(root)['repos'][0]
        self.assertEqual(absent['state'], 'not_started')
        self.follow_start(absent['next'])
        self.assertEqual(self.versions(root)['repos'][0]['state'], 'match')
        self.assertFalse((self.home / '.ai-dev-workspace' / self.repo.name).exists())

    def test_unknown_and_unsupported_records_keep_other_observations(self):
        root = self.setup_repo()
        config = root / 'workspace.json'
        self.edit(config, schema_version=99)
        self.assertEqual(self.versions(root)['workspace']['state'], 'unsupported')
        self.edit(config, schema_version=2)
        record = self.repo / '.ws-start.json'
        original = record.read_bytes()
        record.write_text('{incomplete', encoding='utf-8')
        broken = self.versions(root)
        self.assertEqual(broken['workspace']['state'], 'match')
        self.assertEqual(broken['repos'][0]['state'], 'unreadable')
        record.write_bytes(original)
        self.edit(record, kit_version=None)
        self.assertEqual(self.versions(root)['repos'][0]['state'], 'unknown')
        sentinel = self.home / 'unrelated-record'
        sentinel.write_bytes(original)
        record.unlink()
        try:
            record.symlink_to(sentinel)
        except (OSError, NotImplementedError):
            pass
        else:
            self.assertEqual(self.versions(root)['repos'][0]['state'], 'unreadable')
            self.assertEqual(sentinel.read_bytes(), original)
        if record.is_symlink():
            record.unlink()
        record.write_bytes(original)
        config.write_text('{incomplete', encoding='utf-8')
        unreadable = self.versions(root)['workspace']
        self.assertEqual(unreadable['state'], 'unreadable')
        self.assertIn('workspace.json', unreadable['reason'])
        self.assertIn('backup', unreadable['reason'])
        implicit = self.versions()['workspace']
        self.assertEqual(implicit['state'], 'unreadable')
        self.assertIn('workspace.json is damaged. Next: restore it from a backup', implicit['reason'])
        self.assertNotIn('.ws-start.json', implicit['reason'])  # that file is intact

    def test_observation_is_repeatable_offline_and_plain_status_is_unchanged(self):
        root = self.setup_repo()
        before = {p: p.read_bytes() for p in root.rglob('*') if p.is_file()}
        with mock.patch('ws.core.check_update', side_effect=AssertionError('must be offline')), \
             mock.patch('ws.core.atomic_write', side_effect=AssertionError('must be read-only')):
            self.assertEqual(self.versions(root), self.versions(root))
        self.assertEqual(before, {p: p.read_bytes() for p in root.rglob('*') if p.is_file()})
        code, plain, error = self.call(['--json'], root)
        self.assertEqual(code, 0, error)
        self.assertNotIn('records_match', json.loads(plain))
        with mock.patch('ws.cli.human', return_value=True):
            self.assertIn('records_match', self.versions(root))


if __name__ == '__main__':
    import unittest
    unittest.main()
