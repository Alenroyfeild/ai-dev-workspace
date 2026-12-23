"""A repair imports only what its preview showed; a source that changes while it asks stops it untouched."""
import json
import os
import unittest
from pathlib import Path
from unittest import mock

import test_start
from testutil import needs_symlinks
from ws import repo as repo_module

CHANGED = 'Memory files changed after the preview, so nothing was imported or changed; run the same `ws start` command again.'


class RepairImportConsentTests(unittest.TestCase):
    start = test_start.StartTests.start
    start_ok = test_start.StartTests.start_ok

    def setUp(self):
        test_start.StartTests.setUp(self)
        os.environ.pop('CLAUDE_CONFIG_DIR', None)  # restored by the environment patch

    def interrupted(self, clients='claude'):
        self.start_ok('--yes', '--no-import', '--assistants', clients)
        link = self.repo / '.ws-start.json'; state = json.loads(link.read_text(encoding='utf-8'))
        state.update(complete=False, import_memory=True); link.write_text(json.dumps(state), encoding='utf-8')
        self.root = Path(state['workspace'])

    def snapshot(self):
        """Every file of the repo, its .git/info and the workspace, except the sources a test edits."""
        found = {}
        for top in (self.repo, self.root):
            for p in top.rglob('*'):
                part = p.relative_to(top).parts
                if part[0] == '.git' and part[:2] != ('.git', 'info'): continue
                if p.name in ('AGENTS.md', 'CLAUDE.md', '.cursorrules', 'lock') or not p.is_file(): continue
                found[str(p)] = p.read_bytes()
        return found

    def imported(self):
        return ''.join(p.read_text(encoding='utf-8') for p in self.root.rglob('import-*.md'))

    def run_repair(self, answers, change=None, args=()):
        """Repair, answering each prompt in turn; `change` runs while the last prompt waits."""
        asked = []
        def answer(outcome):
            asked.append(outcome)
            if change and len(asked) == len(answers): change()
            return answers[len(asked) - 1]
        with mock.patch.object(repo_module, '_answer', answer):
            code, _, err = self.start('--assistants', 'claude', *args)
        self.assertEqual(len(asked), len(answers), err)
        return code, err

    def question(self, change=None, answer='y'):
        return self.run_repair(['y', answer], change)

    def folder(self, change=None, answer='y'):
        return self.run_repair([answer], change, ('--memory-dir', str(self.mem)))

    def sources(self):
        """The interrupted setup, with a second repo source and one --memory-dir note."""
        self.mem = self.home / 'mem'; self.mem.mkdir()
        (self.mem / 'a.md').write_text('NOTE-SHOWN\n', encoding='utf-8')
        (self.repo / 'CLAUDE.md').write_text('CLAUDE-SHOWN\n', encoding='utf-8')
        self.interrupted()

    def assert_refused(self, ask, change):
        before = self.snapshot()
        code, err = ask(change)
        self.assertNotEqual(code, 0, err)
        self.assertTrue(err.strip().splitlines()[-1].endswith('ws: ' + CHANGED), err)
        self.assertEqual(self.imported(), '')
        self.assertEqual(self.snapshot(), before)

    def assert_imports(self, ask, change=None, wanted=(), absent=()):
        code, err = ask(change)
        self.assertEqual(code, 0, err)
        text = self.imported()
        for mark in wanted: self.assertIn(mark, text)
        for mark in absent: self.assertNotIn(mark, text)
        self.assertTrue(json.loads((self.repo / '.ws-start.json').read_text(encoding='utf-8'))['complete'])

    def write(self, path, text):
        return lambda: path.write_text(text, encoding='utf-8')

    # ---- the repair's own question

    def test_question_replaced_source_is_refused(self):
        self.sources(); self.assert_refused(self.question, self.write(self.repo / 'AGENTS.md', 'UNSEEN\n'))

    def test_question_added_source_is_refused(self):
        self.sources(); self.assert_refused(self.question, self.write(self.repo / '.cursorrules', 'UNSEEN\n'))

    def test_question_removed_source_is_refused(self):
        self.sources(); self.assert_refused(self.question, (self.repo / 'CLAUDE.md').unlink)

    def test_question_unchanged_sources_are_imported(self):
        self.sources(); self.assert_imports(self.question, wanted=('User rules remain', 'CLAUDE-SHOWN'))

    def test_question_answered_no_imports_nothing(self):
        self.sources()
        self.assert_imports(lambda c: self.question(c, 'n'), self.write(self.repo / 'AGENTS.md', 'UNSEEN\n'),
                            absent=('User rules', 'CLAUDE-SHOWN', 'UNSEEN'))

    # ---- --memory-dir

    def test_memory_dir_replaced_source_is_refused(self):
        self.sources(); self.assert_refused(self.folder, self.write(self.mem / 'a.md', 'UNSEEN\n'))

    def test_memory_dir_added_source_is_refused(self):
        self.sources(); self.assert_refused(self.folder, self.write(self.mem / 'b.md', 'UNSEEN\n'))

    def test_memory_dir_removed_source_is_refused(self):
        self.sources(); self.assert_refused(self.folder, (self.mem / 'a.md').unlink)

    def test_memory_dir_unchanged_sources_are_imported(self):
        self.sources(); self.assert_imports(self.folder, wanted=('User rules remain', 'CLAUDE-SHOWN', 'NOTE-SHOWN'))

    def test_memory_dir_answered_no_changes_nothing(self):
        self.sources(); before = self.snapshot()
        code, err = self.folder(self.write(self.mem / 'a.md', 'UNSEEN\n'), 'n')
        self.assertEqual(code, 0, err)
        self.assertEqual(self.imported(), '')
        self.assertEqual(self.snapshot(), before)

    # ---- content, not name or time

    def test_same_size_and_time_with_other_content_is_refused(self):
        self.sources(); note = self.mem / 'a.md'; info = note.stat()
        def change():
            note.write_text('NOTE-OTHER\n'[:info.st_size], encoding='utf-8'); os.utime(note, ns=(info.st_atime_ns, info.st_mtime_ns))
            self.assertEqual(note.stat().st_size, info.st_size)
        self.assert_refused(self.folder, change)

    def test_a_new_time_alone_is_not_a_change(self):
        self.sources()
        self.assert_imports(self.folder, lambda: os.utime(self.mem / 'a.md', (1000, 1000)), wanted=('NOTE-SHOWN',))

    @needs_symlinks
    def test_source_replaced_by_a_symlink_to_the_same_text_is_refused(self):
        self.sources(); note = self.mem / 'a.md'; other = self.home / 'elsewhere.md'
        other.write_bytes(note.read_bytes())
        def change():
            note.unlink(); note.symlink_to(other)
        self.assert_refused(self.folder, change)

    def test_source_replaced_by_a_directory_is_refused(self):
        self.sources()
        def change():
            (self.repo / 'CLAUDE.md').unlink(); (self.repo / 'CLAUDE.md').mkdir()
        self.assert_refused(self.question, change)

    @unittest.skipIf(os.name == 'nt' or getattr(os, 'geteuid', lambda: 0)() == 0, 'needs file permissions that apply')
    def test_source_that_becomes_unreadable_is_refused(self):
        self.sources(); note = self.mem / 'a.md'
        before = self.snapshot()
        code, err = self.folder(lambda: note.chmod(0))
        note.chmod(0o600)
        self.assertNotEqual(code, 0, err)
        self.assertTrue(err.strip().splitlines()[-1].endswith('ws: ' + CHANGED), err)
        self.assertEqual(self.imported(), '')
        self.assertEqual(self.snapshot(), before)

    def test_a_change_after_the_check_imports_the_shown_text(self):
        self.sources(); real = repo_module.undo
        def undo_then_change(*args, **named):
            result = real(*args, **named)
            (self.mem / 'a.md').write_text('UNSEEN\n', encoding='utf-8')
            (self.mem / 'b.md').write_text('UNSEEN-NEW\n', encoding='utf-8')
            return result
        with mock.patch.object(repo_module, 'undo', undo_then_change):
            self.assert_imports(self.folder, wanted=('NOTE-SHOWN',), absent=('UNSEEN',))

    def test_the_rule_file_ws_wrote_is_neither_shown_nor_imported(self):
        self.interrupted('claude,cursor')
        code, err = self.run_repair(['y', 'y'])
        self.assertEqual(code, 0, err)
        self.assertNotIn('(unverified): .cursor/rules/ws-current-task.mdc', err)
        self.assertIn('User rules remain', self.imported())
        self.assertNotIn('ws-current-task', self.imported())


if __name__ == '__main__':
    unittest.main()
