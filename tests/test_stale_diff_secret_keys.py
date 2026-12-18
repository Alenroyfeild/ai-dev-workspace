"""Stale-warning previews must not echo secret-shaped JSON key names."""
import subprocess
from test_ws import Base
from ws import core


class StaleDiffSecretKeyTests(Base):
    def git(self, repo, *args):
        command = ['git', '-C', str(repo), '-c', 'user.name=Synthetic',
                   '-c', 'user.email=synthetic@example.invalid', '-c', 'core.hooksPath=/dev/null', *args]
        subprocess.run(command, check=True, capture_output=True, text=True)

    def brief_after_adding_key(self, key):
        repo = self.root / 'repo'; repo.mkdir()
        self.git(repo, 'init', '-q')
        (repo / 'prepared.json').write_text('{"lane":"amber"}\n')
        self.git(repo, 'add', 'prepared.json'); self.git(repo, 'commit', '-qm', 'initial')
        core.task_new(self.root, 'ST-1', 'Finish release', repo=str(repo))
        core.claim(self.root, 'ST-1', 'fixture')
        core.checkpoint(self.root, 'ST-1', 'in_progress', 'Finish the release.',
                        notes={'Handoff': 'prepared.json records lane amber.'})
        (repo / 'prepared.json').write_text('{"lane":"amber","' + key + '":"v"}\n')
        self.git(repo, 'add', 'prepared.json'); self.git(repo, 'commit', '-qm', 'update')
        return core.brief(self.root, 'ST-1')

    def test_secret_shaped_key_name_is_not_shown(self):
        key = 'sk_ant_api03_' + 'abcdefghij' * 2 + 'abcd'  # 37 chars, inside the 40-char limit
        text = self.brief_after_adding_key(key)
        self.assertIn('changed fields:', text)
        self.assertNotIn(key, text)
        self.assertNotIn('sk_ant_api03', text)

    def test_hyphenated_secret_shaped_key_name_is_not_shown(self):
        key = 'sk-ant-' + 'abcdefghij' * 2
        text = self.brief_after_adding_key(key)
        self.assertNotIn(key, text)

    def test_normal_key_name_is_still_shown(self):
        text = self.brief_after_adding_key('mcpServers')
        self.assertIn('changed fields: mcpServers', text)
