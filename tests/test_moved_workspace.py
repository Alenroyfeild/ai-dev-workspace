"""The private workspace folder was moved: `ws start --workspace <new place>` connects the repository again."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from ws import cli, core, repo, start_line
from testutil import seeded_repo


class MovedWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name).resolve()
        self.home, self.repo = base / 'home', base / 'repo'
        self.old, self.new = base / 'memory', base / 'moved memory'
        self.home.mkdir(); self.repo.mkdir()
        patch = mock.patch.dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home), CODEX_HOME=str(self.home / '.codex'), WS_OFFLINE='1')
        patch.start(); self.addCleanup(patch.stop)
        seeded_repo(self.repo, 'feature/synthetic', {'AGENTS.md': 'User rules remain.\n'})
        cwd = Path.cwd(); os.chdir(self.repo); self.addCleanup(os.chdir, cwd)
        detection = mock.patch('ws.setup.detect', return_value=[]); detection.start(); self.addCleanup(detection.stop)
        code, out = self.run_ws('start', '--yes', '--no-import', '--workspace', str(self.old), '--assistants', 'claude,codex')
        self.assertEqual(code, 0, out)

    def run_ws(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out): code = cli.main(list(args))
        return code, out.getvalue()

    def reconnect(self, *extra):
        with mock.patch('builtins.input', lambda *_: 'y'): return self.run_ws('start', '--no-import', '--workspace', str(self.new), *extra)

    def record(self):
        return json.loads((self.repo / '.ws-start.json').read_text(encoding='utf-8'))

    def tasks(self, root):
        return {p.name: p.read_bytes() for p in (root / 'vault' / 'Tasks').iterdir()}

    def test_start_reconnects_a_moved_workspace(self):
        tasks = self.tasks(self.old)
        self.old.rename(self.new)
        code, out = self.reconnect()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.record()['workspace'], str(self.new))
        self.assertFalse(self.old.exists(), 'no second workspace')
        self.assertEqual(self.tasks(self.new), tasks)
        for name in ('.claude/rules/ai-dev-workspace.md', '.claude/settings.local.json', '.codex/hooks.json', '.codex/config.toml', '.mcp.json'):
            text = (self.repo / name).read_text(encoding='utf-8')
            self.assertIn(self.new.name, text, name)
            self.assertNotIn(str(self.old), text.replace('\\\\', '\\'), name)
        self.assertEqual(self.run_ws('brief')[0], 0)
        code, out = self.run_ws('start', '--undo')
        self.assertEqual(code, 0, out)
        self.assertFalse((self.repo / '.ws-start.json').exists())
        self.assertEqual(self.tasks(self.new), tasks)

    def test_yes_does_not_answer_for_a_person(self):
        # The new place may be a backup copy; connected by mistake, it would split the memory in two.
        self.old.rename(self.new)
        before = {p: p.read_bytes() for p in self.repo.rglob('*') if p.is_file() and '.git' not in p.parts}
        code, out = self.run_ws('start', '--yes', '--no-import', '--workspace', str(self.new))
        self.assertNotEqual(code, 0, out)
        command = repo.setup_command(['ws', 'start', '--workspace', str(self.new)])
        for text in (str(self.old), str(self.new), 'backup copy', '`' + command + '`'): self.assertIn(text, out)
        self.assertEqual({p: p.read_bytes() for p in self.repo.rglob('*') if p.is_file() and '.git' not in p.parts}, before)
        self.assertEqual(self.run_ws('start', '--dry-run', '--yes', '--workspace', str(self.new))[0], 0)  # a preview needs no answer
        self.assertEqual(self.reconnect()[0], 0)
        self.assertEqual(self.record()['workspace'], str(self.new))

    def test_the_question_warns_of_a_backup_copy(self):
        self.old.rename(self.new); seen = io.StringIO(); asked = []
        def answer(*_): asked.append(seen.getvalue()); return 'n'
        with contextlib.redirect_stdout(seen), contextlib.redirect_stderr(seen), mock.patch('builtins.input', answer):
            cli.main(['start', '--no-import', '--workspace', str(self.new)])
        self.assertIn('not a backup copy', asked[0])
        self.assertEqual(self.record()['workspace'], str(self.old))

    def test_a_missing_setup_file_is_said_and_the_printed_recovery_works(self):
        self.old.rename(self.new); (self.repo / '.mcp.json').unlink()
        out = self.reconnect()[1]
        self.assertIn(f'.ws-start.json now names {self.new}; the other files of the setup still name the old place', out)
        self.assertIn('ws start --undo', out)
        self.assertEqual(self.run_ws('start', '--undo', '--yes')[0], 0)
        code, out = self.run_ws('start', '--yes', '--no-import', '--workspace', str(self.new))
        self.assertEqual(code, 0, out)
        for path in self.repo.rglob('*'):
            if path.is_file() and '.git' not in path.parts: self.assertNotIn(str(self.old).encode() + b'"', path.read_bytes(), path.name)

    def test_a_stopped_reconnect_is_finished_by_the_next_start(self):
        # Without a mark of unfinished work the next start said "Already set up" while two files named the old place.
        self.old.rename(self.new); write = core.atomic_write
        def full_disk(target, *args, **kwargs):
            if Path(target).name == '.mcp.json': raise OSError(28, 'No space left on device')
            return write(target, *args, **kwargs)
        with mock.patch('ws.core.atomic_write', full_disk): self.assertNotEqual(self.reconnect()[0], 0)
        self.assertIn(self.old.name, (self.repo / '.mcp.json').read_text(encoding='utf-8'))
        code, out = self.run_ws('start', '--yes', '--no-import')
        self.assertEqual(code, 0, out)
        for name in ('.claude/settings.local.json', '.codex/hooks.json', '.codex/config.toml', '.mcp.json'):
            self.assertIn(self.new.name, (self.repo / name).read_text(encoding='utf-8'), name)
        self.assertEqual(self.record()['kit_version'], core.kit_meta()['version'])

    def test_dry_run_changes_nothing(self):
        self.old.rename(self.new)
        before = (self.repo / '.ws-start.json').read_bytes()
        code, out = self.run_ws('start', '--dry-run', '--workspace', str(self.new))
        self.assertEqual(code, 0, out)
        self.assertIn(str(self.new), out)
        self.assertEqual((self.repo / '.ws-start.json').read_bytes(), before)
        self.assertFalse(self.old.exists())

    def test_preview_shows_the_files_and_one_question_covers_them(self):
        self.old.rename(self.new)
        before = {p: p.read_bytes() for p in (self.repo / '.ws-start.json', self.repo / '.codex/hooks.json')}
        code, out = self.run_ws('start', '--diff', '--dry-run', '--workspace', str(self.new))
        self.assertEqual(code, 0, out)
        self.assertIn('+++ .codex/hooks.json', out)
        self.assertEqual({p: p.read_bytes() for p in before}, before)
        asked = []
        with mock.patch('builtins.input', lambda *_: asked.append(1) or 'n'):
            self.run_ws('start', '--no-import', '--workspace', str(self.new))
        self.assertEqual(len(asked), 1)
        self.assertEqual({p: p.read_bytes() for p in before}, before)
        with mock.patch('builtins.input', lambda *_: asked.append(1) or 'y'):
            code, out = self.run_ws('start', '--no-import', '--workspace', str(self.new))
        self.assertEqual((code, len(asked)), (0, 2), out)
        self.assertEqual(self.record()['workspace'], str(self.new))

    def test_keeps_stopping_unless_the_workspace_really_moved(self):
        before = (self.repo / '.ws-start.json').read_bytes()

        def refused(why):
            code, out = self.reconnect()
            self.assertNotEqual(code, 0, why)
            self.assertIn('linked to', out, why)
            self.assertEqual((self.repo / '.ws-start.json').read_bytes(), before, why)

        shutil.copytree(self.old, self.new)
        refused('the old place still exists')
        shutil.rmtree(self.old); self.old.write_text('something else\n', encoding='utf-8')
        refused('something else lies at the old place')
        self.old.unlink()
        manifest = self.new / 'workspace.json'
        config = json.loads(manifest.read_text(encoding='utf-8'))
        manifest.write_text(json.dumps(dict(config, repos=[])), encoding='utf-8')
        refused('the new place does not list this repository')

    def files(self):
        return {p: p.read_bytes() for p in self.repo.rglob('*') if p.is_file() and '.git' not in p.parts}

    def test_a_folder_swapped_while_asking_is_not_connected(self):
        # Between the text and the answer another folder can take that place; the yes was for the one that was shown.
        spare = self.new.with_name('spare')
        def copy():
            self.new.rename(spare); shutil.copytree(spare, self.new)
        def edit():
            manifest = self.new / 'workspace.json'; manifest.write_text(manifest.read_text(encoding='utf-8') + '\n', encoding='utf-8')
        def back(): shutil.copytree(self.new, self.old)
        def away(): self.new.rename(spare)
        self.old.rename(self.new)
        before = self.files()
        for change in (copy, edit, away, back):
            with self.subTest(change.__name__):
                if spare.exists():
                    if self.new.exists(): shutil.rmtree(self.new)
                    spare.rename(self.new)
                with mock.patch('builtins.input', lambda *_, change=change: change() or 'y'):
                    code, out = self.run_ws('start', '--no-import', '--workspace', str(self.new))
                self.assertNotEqual(code, 0, out)
                self.assertIn('changed while ws was asking. Nothing was changed', out)
                self.assertEqual(self.files(), before)
        shutil.rmtree(self.old)
        self.assertEqual(self.reconnect()[0], 0)

    def test_only_the_record_to_change_still_asks(self):
        self.old.rename(self.new)
        before = self.files(); asked = []
        with mock.patch('ws.repo.render', return_value={}), mock.patch('ws.repo.WITHOUT_PLUGIN', ()):
            for answer in ('n', 'y'):
                with mock.patch('builtins.input', lambda *_, answer=answer: asked.append(answer) or answer):
                    self.run_ws('start', '--no-import', '--workspace', str(self.new), '--assistants', 'codex')
                if answer == 'n': self.assertEqual(self.files(), before)
        self.assertEqual(asked, ['n', 'y'])
        self.assertEqual(self.record()['workspace'], str(self.new))

    def test_repository_and_private_folder_moved(self):
        self.old.rename(self.new)
        place = self.repo.with_name('repo elsewhere'); os.chdir(place.parent); self.repo.rename(place); os.chdir(place)
        first, self.repo = self.repo, place
        before = self.files()
        code, out = self.reconnect()
        self.assertNotEqual(code, 0, out)
        for text in ('This repository was moved too', f'move {start_line.shown(self.new)} back to {start_line.shown(self.old)}', '`ws start`'): self.assertIn(text, out)
        self.assertEqual(self.files(), before)
        self.new.rename(self.old)  # the way it names
        self.assertEqual(self.run_ws('start', '--yes', '--no-import')[0], 0)
        self.old.rename(self.new)
        code, out = self.reconnect()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.record()['workspace'], str(self.new))
        self.assertNotIn(str(first), json.loads((self.new / 'workspace.json').read_text(encoding='utf-8'))['repos'])
        self.assertEqual(self.run_ws('brief')[0], 0)

    def test_an_interrupted_setup_is_finished_first(self):
        record = self.repo / '.ws-start.json'
        record.write_text(json.dumps(dict(self.record(), complete=False)), encoding='utf-8')
        self.old.rename(self.new)
        before = self.files()
        code, out = self.reconnect()
        self.assertNotEqual(code, 0, out)
        self.assertIn('stopped halfway', out); self.assertIn(f'move {start_line.shown(self.new)} back to {start_line.shown(self.old)}', out)
        self.assertEqual(self.files(), before)

    @unittest.skipIf(os.name == 'nt', 'runs the printed line in /bin/sh')
    def test_the_printed_command_survives_a_shell(self):
        for name in ("it's $(touch PWNED) w*", '-rf `touch PWNED`', 'a\\b "c"'):
            with self.subTest(name):
                place = self.new.with_name(name)
                (self.old if self.old.exists() else self.last).rename(place); self.last = place
                code, out = self.run_ws('start', '--yes', '--no-import', '--workspace', str(place))
                self.assertNotEqual(code, 0, out)
                line = out[out.index('run `ws start') + 5:out.index('` in a terminal')]
                said = subprocess.run(['/bin/sh', '-c', 'ws() { for a in "$@"; do printf "%s\\n" "$a"; done; }\n' + line], cwd=self.repo, capture_output=True, text=True)
                self.assertEqual(said.stdout.splitlines(), ['start', '--workspace', str(place)])
                self.assertFalse((self.repo / 'PWNED').exists())

    def test_messages_name_the_command_for_a_moved_workspace(self):
        self.old.rename(self.new)
        for command in (('start',), ('status',), ('brief',), ('remember', 'A decision')):
            code, out = self.run_ws(*command)
            self.assertNotEqual(code, 0, out)
            self.assertIn('ws start --workspace', out, command)
            self.assertIn(start_line.shown(self.old), out, command)  # `~` when it lies below the home folder, as on Windows
        self.assertFalse(self.old.exists())


if __name__ == '__main__':
    unittest.main()
