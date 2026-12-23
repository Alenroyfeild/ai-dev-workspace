"""What a new user meets: refusals that give a command that works, Ctrl-C at a question, and honest status lines."""
import json
import os
import shlex
import shutil
import subprocess
import unittest
from unittest import mock

import test_start
from ws import core


@unittest.skipIf(os.name == 'nt', 'The printed commands are parsed here with POSIX quoting.')
class FirstUseTests(unittest.TestCase):
    setUp = test_start.StartTests.setUp
    start = test_start.StartTests.start
    start_ok = test_start.StartTests.start_ok

    def commit(self, name, text):
        target = self.repo / name
        target.parent.mkdir(exist_ok=True); target.write_text(text)
        subprocess.run(['git', 'add', '-f', name], check=True)

    def printed(self, err):
        """The arguments of the `ws start ...` line a refusal prints."""
        return shlex.split(err.strip().splitlines()[-1])[2:]

    def test_tracked_claude_file_names_claude_and_a_selection_that_works(self):
        for others in ((), ('.mcp.json',)):  # a tool file of the team beside it changes nothing: it is left out by itself
            with self.subTest(others):
                name = '.claude/settings.local.json'
                for file in (name, *others): self.commit(file, '{}\n')
                code, _, err = self.start('--yes', '--no-import')
                self.assertEqual(code, 2, err)
                self.assertIn(name + ' (written for Claude)', err)
                self.assertNotIn('--help', err)
                self.assertEqual(self.printed(err), ['--assistants', 'codex', '--no-import'])
                self.start_ok('--yes', *self.printed(err))
                for file in (name, *others): self.assertEqual((self.repo / file).read_text(), '{}\n')
                self.start_ok('--undo', '--yes')
                subprocess.run(['git', 'rm', '-qf', name, *others], check=True)

    def test_tracked_file_offers_no_selection_when_none_avoids_it(self):
        self.commit('.claude/settings.local.json', '{}\n')
        code, _, err = self.start('--yes', '--assistants', 'claude')
        self.assertEqual(code, 2, err)
        self.assertIn('untrack', err)
        self.assertNotIn('--assistants', err)

    def test_tracked_file_in_a_second_worktree_keeps_the_shared_memory(self):
        self.commit('.claude/settings.local.json', '{}\n')
        subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', 'commit', '-qm', 'mcp'], check=True)
        self.start_ok('--yes', '--assistants', 'codex')
        shared = core.find_root(self.repo)
        second = self.repo.parent / 'second'
        subprocess.run(['git', 'worktree', 'add', '-q', str(second), '-b', 'other'], check=True)
        os.chdir(second)
        code, _, err = self.start('--yes')
        self.assertEqual(code, 2, err)
        self.assertEqual(self.printed(err), ['--assistants', 'codex'])
        self.start_ok('--yes', *self.printed(err))
        self.assertEqual(core.find_root(second), shared)
        self.start_ok('--undo')
        os.chdir(self.repo)

    def test_taken_workspace_prints_a_ready_command_for_a_free_folder(self):
        taken = self.home / "it's a private memory"
        for folder in (taken, taken.with_name(taken.name + '-2')):
            folder.mkdir(); (folder / 'keep.txt').write_text('mine')
        code, _, err = self.start('--yes', '--assistants', 'claude', '--workspace', str(taken))
        self.assertEqual(code, 2, err)
        self.assertIn('belongs elsewhere', err)
        arguments = self.printed(err)
        self.assertEqual(arguments, ['--assistants', 'claude', '--workspace', str(taken.resolve()) + '-3'])
        self.start_ok('--yes', *arguments)
        self.assertEqual(sorted(p.name for p in taken.iterdir()), ['keep.txt'])

    def test_ctrl_c_at_setup_and_delete_questions_changes_nothing(self):
        import contextlib, io
        from ws import cli
        def snapshot():
            return sorted((str(p), p.is_file() and p.read_bytes()) for top in (self.repo, self.home) for p in top.rglob('*'))
        for args, ready in ((['start'], False), (['start', '--undo', '--delete-memory'], True)):
            with self.subTest(args):
                if ready: self.start_ok('--yes')
                before, err = snapshot(), io.StringIO()
                with mock.patch('builtins.input', side_effect=KeyboardInterrupt), contextlib.redirect_stderr(err), \
                        self.assertRaises(SystemExit) as stopped:
                    cli.main(args)
                self.assertEqual(stopped.exception.code, 130)
                self.assertEqual(err.getvalue().splitlines()[-1].split('. To set up')[0].rstrip('.'),
                                 'ws: Stopped; nothing was ' + ('changed' if ready else 'set up'))
                self.assertEqual(snapshot(), before)

    def declined(self, reply, *args):
        """Answer the setup question with `reply` (a string, or an exception to raise); (exit code, stderr lines)."""
        import contextlib, io
        from ws import cli
        err = io.StringIO()
        how = dict(side_effect=reply) if isinstance(reply, type) else dict(return_value=reply)
        with mock.patch('builtins.input', **how), contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            try: code = cli.main(['start', *args])
            except SystemExit as stopped: code = stopped.code
        self.assertFalse((self.repo / '.ws-start.json').exists())
        return code, err.getvalue().splitlines()

    def test_declined_setup_says_nothing_was_set_up_and_how_to_skip_the_import(self):
        workspace = self.home / "it's private"
        args = ['--assistants', 'claude', '--workspace', str(workspace)]
        for reply, expected in (('n', 0), (EOFError, 2), (KeyboardInterrupt, 130)):
            with self.subTest(reply):
                code, lines = self.declined(reply, *args)
                self.assertEqual(code, expected, lines)
                line, = [l for l in lines if 'othing was set up' in l]
                command = line.split('`')[1]
                self.assertEqual(shlex.split(command), ['ws', 'start', '--assistants', 'claude', '--workspace', str(workspace.resolve()), '--no-import'])
                code, lines = self.declined(reply, *args, '--no-import')
                line, = [l for l in lines if 'othing was set up' in l]
                self.assertNotIn('--no-import`', line)
        self.start_ok('--yes', *shlex.split(command)[2:])

    def age(self):
        record = self.repo / '.ws-start.json'
        state = json.loads(record.read_text())
        rules = self.repo / '.claude/rules/ai-dev-workspace.md'
        rules.write_bytes(b'old\n')
        state['kit_version'] = '0.0.1'
        state['files']['.claude/rules/ai-dev-workspace.md']['sha'] = __import__('hashlib').sha256(b'old\n').hexdigest()
        record.write_text(json.dumps(state))

    def test_dry_run_with_a_pending_refresh_does_not_say_already_set_up(self):
        self.start_ok('--yes'); self.age()
        code, out, err = self.start('--dry-run')
        self.assertEqual(code, 0, err)
        self.assertIn('Refresh repo setup', err)
        self.assertNotIn('Already set up', out)
        self.assertIn('Refresh pending', out)
        self.start_ok('--yes')
        self.assertIn('Already set up', self.start_ok('--dry-run')[1])

    def test_undo_says_when_private_memory_is_already_gone(self):
        self.start_ok('--yes')
        root = core.find_root(self.repo)
        shutil.rmtree(root)
        _, out, _ = self.start_ok('--undo')
        self.assertIn('already gone', out)
        self.assertNotIn('memory kept at', out)
        self.assertNotIn('Review the recorded workspace', out)


if __name__ == '__main__':
    unittest.main()
