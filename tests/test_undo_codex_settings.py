"""Undo and the Codex settings file: only the table ws wrote goes, the user's own lines stay, and a changed table is kept and named."""
import json
import unittest

from test_doctor_instruction_files import Case
from test_undo_tracked import git

CONFIG = '.codex/config.toml'
MINE = b'model = "mine"\n'
TABLE = b'\n[mcp_servers.other]\ncommand = "x"\n'


class UndoCodexSettingsTests(Case):
    def undo(self, repo):
        run = self.ws(repo, 'start', '--undo')
        self.assertFalse((repo / '.ws-start.json').exists(), run.stderr)
        return run

    def edited(self, change, name='repo'):
        repo = self.start(name, clients='codex')
        file = repo / CONFIG; block = file.read_bytes(); file.write_bytes(change(block))
        return repo, file, block

    def test_lines_around_our_table_stay_byte_for_byte(self):
        for n, (what, change, rest) in enumerate((
                ('before', lambda b: MINE + b, MINE), ('after', lambda b: b + TABLE, TABLE), ('both', lambda b: MINE + b'\n' + b + TABLE, MINE + b'\n' + TABLE),
                ('Windows line ends', lambda b: (MINE + b + TABLE).replace(b'\n', b'\r\n'), (MINE + TABLE).replace(b'\n', b'\r\n')))):
            with self.subTest(what):
                repo, file, _ = self.edited(change, f'repo{n}')
                run = self.undo(repo)
                self.assertNotIn('Kept edited', run.stdout + run.stderr)
                self.assertEqual(file.read_bytes(), rest)

    def test_only_blank_lines_added_leaves_no_file(self):
        repo, file, _ = self.edited(lambda b: b'\n' + b + b'\n\n')
        self.undo(repo)
        self.assertFalse(file.exists())

    def test_a_change_inside_our_table_is_kept_and_named(self):
        for n, (what, change) in enumerate((('value', lambda b: b.replace(b'enabled = true', b'enabled = false')), ('key', lambda b: b + b'startup_timeout_sec = 30\n'),
                                            ('comment', lambda b: b + b'# mine\n'), ('second entry', lambda b: b + b'\n[mcp_servers.ai-dev-workspace.env]\nA = "b"\n'))):
            with self.subTest(what):
                repo, file, block = self.edited(lambda b, change=change: MINE + change(b), f'repo{n}')
                run = self.ws(repo, 'start', '--undo', code=2)
                self.assertIn('Kept edited local files: ' + CONFIG, run.stderr)
                self.assertEqual(file.read_bytes(), MINE + change(block))

    def test_a_file_git_tracks_loses_only_our_table(self):
        repo, file, _ = self.edited(lambda b: MINE + b)
        git(repo, 'add', '-f', CONFIG)
        run = self.undo(repo)
        self.assertEqual(file.read_bytes(), MINE)
        self.assertIn(f'Kept {CONFIG} because Git tracks it, and took only the ws part out of it.', run.stderr)

    def test_redoing_an_interrupted_setup_still_stops_at_the_edited_file(self):
        """The fresh setup never writes into a file the user has, so taking our table out here would leave Codex unconnected."""
        repo, file, block = self.edited(lambda b: MINE + b)
        record = repo / '.ws-start.json'; state = json.loads(record.read_text(encoding='utf-8'))
        record.write_text(json.dumps({**state, 'complete': False}), encoding='utf-8')
        run = self.ws(repo, 'start', '--yes', '--no-import', code=2)
        self.assertIn('Kept edited local files: ' + CONFIG, run.stderr)
        self.assertEqual(file.read_bytes(), MINE + block)


if __name__ == '__main__':
    unittest.main()
