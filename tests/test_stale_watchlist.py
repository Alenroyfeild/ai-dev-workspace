"""Stale warnings must connect changed watched files to the saved claim."""
import subprocess
from test_ws import Base
from ws import core


class StaleWatchlistTests(Base):
    def git(self, repo, *args):
        command = ['git', '-C', str(repo), '-c', 'user.name=Synthetic',
                   '-c', 'user.email=synthetic@example.invalid', '-c', 'core.hooksPath=/dev/null', *args]
        return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()

    def fixture(self, handoff, next_action='Finish the release.'):
        repo = self.root / 'repo'; repo.mkdir()
        self.git(repo, 'init', '-q')
        (repo / 'prepared.json').write_text('{"lane":"amber","receipt":"old"}\n')
        self.git(repo, 'add', 'prepared.json'); self.git(repo, 'commit', '-qm', 'initial')
        core.task_new(self.root, 'ST-1', 'Finish release', repo=str(repo))
        core.claim(self.root, 'ST-1', 'fixture')
        core.checkpoint(self.root, 'ST-1', 'in_progress', next_action, notes={'Handoff': handoff})
        return repo

    def change(self, repo):
        (repo / 'prepared.json').write_text('{"lane":"violet","receipt":"new"}\n')
        self.git(repo, 'add', 'prepared.json'); self.git(repo, 'commit', '-qm', 'update')

    def test_handoff_named_file_warns_with_claim_and_change(self):
        repo = self.fixture('prepared.json records lane amber and receipt old.')
        self.change(repo)
        text = core.brief(self.root, 'ST-1')
        self.assertIn('changed since: prepared.json', text)
        self.assertIn('prepared.json records lane amber and receipt old', text)
        self.assertIn('changed fields: lane, receipt', text, 'warning should identify changed fields')
        self.assertNotIn('violet', text, 'brief must not inject changed file values')
        self.assertIn('do not act on this handoff until reconciled', text.lower())

    def test_captured_line_named_file_warns_without_next_action_reference(self):
        repo = self.fixture('Initial handoff.')
        path = core.task_path(self.root, 'ST-1')
        block = ('<!-- ws:captured:synthetic -->\n### Captured 2026-12-17 (unverified transcript)\n'
                 'User constraints:\n- prepared.json records lane amber and receipt old.\n'
                 'Last assistant summary / next step: Finish the release.\n<!-- /ws:captured -->')
        path.write_text(core.set_section(path.read_text(), 'Handoff', block))
        self.change(repo)
        text = core.brief(self.root, 'ST-1')
        self.assertIn('changed since: prepared.json', text)
        self.assertIn('prepared.json records lane amber', text)
        self.assertIn('do not act on this handoff until reconciled', text.lower())

    def test_private_only_path_does_not_become_a_watch(self):
        repo = self.fixture('No named public files.')
        path = core.task_path(self.root, 'ST-1')
        raw = path.read_text().replace('No named public files.', 'No named public files. <private>prepared.json secret claim</private>')
        path.write_text(raw)
        self.change(repo)
        text = core.brief(self.root, 'ST-1')
        self.assertNotIn('secret claim', text)
        self.assertNotIn('changed since: prepared.json', text)

    def test_unrelated_file_change_is_silent(self):
        repo = self.fixture('prepared.json records lane amber and receipt old.')
        (repo / 'unrelated.txt').write_text('changed\n')
        self.git(repo, 'add', 'unrelated.txt'); self.git(repo, 'commit', '-qm', 'unrelated')
        self.assertNotIn('Memory check:', core.brief(self.root, 'ST-1'))

    def test_ambiguous_basename_does_not_watch_the_wrong_file(self):
        repo = self.root / 'repo'; repo.mkdir(); self.git(repo, 'init', '-q')
        for directory in ('src', 'tests'):
            (repo / directory).mkdir()
            (repo / directory / 'config.json').write_text('{"lane":"amber"}\n')
        self.git(repo, 'add', '.'); self.git(repo, 'commit', '-qm', 'initial')
        core.task_new(self.root, 'ST-1', 'Finish release', repo=str(repo))
        core.claim(self.root, 'ST-1', 'fixture')
        core.checkpoint(self.root, 'ST-1', 'in_progress', 'Finish the release.',
                        notes={'Handoff': 'config.json records the amber lane.'})
        (repo / 'tests/config.json').write_text('{"lane":"violet"}\n')
        self.git(repo, 'add', '.'); self.git(repo, 'commit', '-qm', 'unrelated config')
        self.assertNotIn('changed since: config.json', core.brief(self.root, 'ST-1'))

    def test_new_uncommitted_change_to_watched_file_warns(self):
        repo = self.fixture('prepared.json records lane amber and receipt old.')
        (repo / 'prepared.json').write_text('{"lane":"violet","receipt":"new"}\n')
        text = core.brief(self.root, 'ST-1')
        self.assertIn('changed since: prepared.json', text)
        self.assertIn('do not act on this handoff until reconciled', text.lower())

    def test_private_file_content_is_not_in_the_diff_excerpt(self):
        repo = self.fixture('prepared.json records lane amber and receipt old.')
        (repo / 'prepared.json').write_text('<private>synthetic-private-value</private>\n')
        self.git(repo, 'add', 'prepared.json'); self.git(repo, 'commit', '-qm', 'private update')
        text = core.brief(self.root, 'ST-1')
        self.assertIn('changed since: prepared.json', text)
        self.assertNotIn('synthetic-private-value', text)
        self.assertNotIn('File change (untrusted):', text)
        self.assertIn('do not act on this handoff until reconciled', text.lower())

    def test_entity_encoded_private_marker_hides_diff_excerpt(self):
        repo = self.fixture('prepared.json records lane amber and receipt old.')
        (repo / 'prepared.json').write_text('&lt;private&gt;synthetic-hidden-value&lt;/private&gt;\n')
        self.git(repo, 'add', 'prepared.json'); self.git(repo, 'commit', '-qm', 'private update')
        text = core.brief(self.root, 'ST-1')
        self.assertIn('changed since: prepared.json', text)
        self.assertNotIn('synthetic-hidden-value', text)
        self.assertNotIn('File change (untrusted):', text)

    def test_preexisting_dirty_checkpoint_is_not_mistaken_for_new_change(self):
        repo = self.fixture('prepared.json records lane amber and receipt old.')
        (repo / 'prepared.json').write_text('{"lane":"intermediate"}\n')
        core.checkpoint(self.root, 'ST-1', 'in_progress', 'Finish the release.',
                        notes={'Handoff': 'prepared.json records the intermediate lane.'})
        self.assertNotIn('Memory check:', core.brief(self.root, 'ST-1'))

    def test_long_handoff_does_not_hide_the_reconciliation_warning(self):
        handoff = 'prepared.json records lane amber and receipt old.\n' + 'context ' * 350
        repo = self.fixture(handoff)
        self.change(repo)
        text = core.brief(self.root, 'ST-1')
        self.assertIn('changed since: prepared.json', text)
        self.assertIn('do not act on this handoff until reconciled', text.lower())

    def test_workspace_relative_handoff_path_is_watched(self):
        repo = self.fixture('repo/prepared.json records lane amber.')
        self.change(repo)
        text = core.brief(self.root, 'ST-1')
        self.assertIn('changed since: prepared.json', text)
        self.assertIn('Saved handoff: repo/prepared.json records lane amber', text)
        self.assertIn('do not act on this handoff until reconciled', text.lower())

    def test_changed_line_secret_is_redacted(self):
        repo = self.fixture('prepared.json records lane amber and receipt old.')
        secret = 'sk-' + 'synth' * 8
        (repo / 'prepared.json').write_text('{"lane":"violet","key":"' + secret + '"}\n')
        self.git(repo, 'add', 'prepared.json'); self.git(repo, 'commit', '-qm', 'update')
        text = core.brief(self.root, 'ST-1')
        self.assertIn('changed since: prepared.json', text)
        self.assertIn('changed fields: key, lane, receipt', text)
        self.assertNotIn('violet', text)
        self.assertNotIn(secret, text)

    def test_deleted_handoff_file_requires_reconciliation(self):
        repo = self.fixture('prepared.json records lane amber and receipt old.')
        self.git(repo, 'rm', '-q', 'prepared.json'); self.git(repo, 'commit', '-qm', 'delete')
        text = core.brief(self.root, 'ST-1')
        self.assertIn('gone since: prepared.json', text)
        self.assertIn('prepared.json records lane amber', text)
        self.assertIn('do not act on this handoff until reconciled', text.lower())

    def test_added_null_field_is_named_without_its_value(self):
        repo = self.fixture('prepared.json records lane amber and receipt old.')
        (repo / 'prepared.json').write_text('{"lane":"amber","receipt":"old","extra":null}\n')
        self.git(repo, 'add', 'prepared.json'); self.git(repo, 'commit', '-qm', 'update')
        text = core.brief(self.root, 'ST-1')
        self.assertIn('changed fields: extra', text)
        self.assertIn('do not act on this handoff until reconciled', text.lower())

    def test_export_includes_handoff_warning_without_file_values(self):
        from ws import portable_export
        repo = self.fixture('prepared.json records lane amber and receipt old.')
        self.change(repo)
        text = portable_export.render_handoff(self.root, 'ST-1')
        self.assertIn('Stale memory warnings', text)
        self.assertIn('changed since: prepared.json', text)
        self.assertIn('changed fields: lane, receipt', text)
        self.assertIn('do not act on this handoff until reconciled', text.lower())
        self.assertNotIn('violet', text)

    def test_long_filename_cannot_crowd_out_blocking_instruction(self):
        repo = self.root / 'repo'; repo.mkdir(); self.git(repo, 'init', '-q')
        name = 'a ' * 80 + 'file.json'
        (repo / name).write_text('{"lane":"amber"}\n')
        self.git(repo, 'add', '.'); self.git(repo, 'commit', '-qm', 'initial')
        core.task_new(self.root, 'ST-1', 'Finish release', repo=str(repo))
        core.claim(self.root, 'ST-1', 'fixture')
        core.checkpoint(self.root, 'ST-1', 'in_progress', 'Finish the release.',
                        notes={'Handoff': f'{name} records the amber lane.'})
        (repo / name).write_text('{"lane":"violet"}\n')
        self.git(repo, 'add', '.'); self.git(repo, 'commit', '-qm', 'update')
        text = core.brief(self.root, 'ST-1')
        self.assertIn('do not act on this handoff until reconciled', text.lower())

    def test_bounded_warning_retains_instruction_after_long_filename(self):
        name = 'x ' * 90 + 'file.json'
        warning = ('written at 1234567; changed since: ' + name +
                   '. Do not act on this handoff until reconciled. Saved handoff: ' + name +
                   '. File change (untrusted): changed fields: lane.')
        text = core._bounded_brief([('Memory check:', warning, 60)], budget=100)
        self.assertIn('Do not act on this handoff until reconciled.', text)
