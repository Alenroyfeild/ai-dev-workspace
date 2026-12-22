"""Upgrades and hooks when the old instruction files or the Claude rules file are not ws's to change."""
import contextlib
import io
import json
import os
import subprocess
import types
import unittest
from pathlib import Path
from unittest import mock

import test_project_rules_kept as base
from ws import cli, core

RULE, OLD = base.RULE, base.OLD
RULES_TEXT = 'Private task memory: '


class EdgeTests(unittest.TestCase):
    setUp = base.ProjectRulesKeptTests.setUp
    ws = base.ProjectRulesKeptTests.ws
    record = base.ProjectRulesKeptTests.record
    old_setup = base.ProjectRulesKeptTests.old_setup

    def git(self, *args, cwd=None):
        subprocess.run(['git', '-c', 'user.name=a', '-c', 'user.email=a@b.invalid', *args], cwd=cwd or self.repo, check=True, capture_output=True)

    def workspace(self):
        return self.record()['workspace']

    def claude_context(self, cwd=None, root=None):
        payload = json.dumps({'hook_event_name': 'SessionStart', 'session_id': 's', 'cwd': str(cwd or self.repo), 'source': 'startup'})
        out = self.ws('--workspace-root', root or self.workspace(), 'brief', '--hook', stdin=payload)
        try: return json.loads(out)['hookSpecificOutput']['additionalContext']
        except ValueError: return out

    def backups(self):
        return sorted(p for p in (Path(self.workspace()) / '.ws/backups').rglob('*') if p.is_file() and p.name in OLD)

    def test_a_deleted_old_file_stays_deleted_and_its_earlier_text_is_backed_up(self):
        own = {'CLAUDE.local.md': b'My Claude notes.\r\n', 'AGENTS.override.md': b'My Codex notes.\n'}
        self.old_setup(own)
        for name in OLD: (self.repo / name).unlink()
        preview = self.ws('start', '--dry-run')
        self.assertNotIn('restored', preview)
        self.assertEqual(self.backups(), [])
        output = self.ws('start', '--yes')
        self.assertNotIn('restored', output)
        saved = {p.name: p for p in self.backups()}
        for name, text in own.items():
            self.assertFalse((self.repo / name).exists())
            self.assertEqual(saved[name].read_bytes(), text)
            self.assertIn(f'{name}: you deleted it, so it stays deleted. Your text from before `ws start` is saved in {saved[name]}', output)

    def test_a_deleted_old_file_without_earlier_text_is_silent(self):
        self.old_setup()
        for name in OLD: (self.repo / name).unlink()
        output = self.ws('start', '--yes')
        self.assertNotIn('CLAUDE.local.md', output)
        self.assertNotIn('AGENTS.override.md', output)
        self.assertEqual(self.backups(), [])

    def blocked_rule(self, how):
        folder = self.repo / '.claude/rules'
        folder.parent.mkdir(exist_ok=True)
        if how == 'tracked':
            folder.mkdir(exist_ok=True); (self.repo / RULE).write_text('TEAM FILE\n', encoding='utf-8')
            self.git('add', '-f', RULE); self.git('commit', '-qm', 'team rule')
            return self.repo / RULE
        if how == 'read-only':
            folder.mkdir(exist_ok=True); folder.chmod(0o555); self.addCleanup(lambda: folder.is_dir() and folder.chmod(0o755))
            return folder
        shared = (self.repo / 'team-rules') if how == 'inside' else self.home.parent / f'shared-{how}'
        shared.mkdir(exist_ok=True); (shared / 'ai-dev-workspace.md').write_text('TEAM FILE\n', encoding='utf-8')
        if folder.is_dir(): folder.rmdir()
        try: folder.symlink_to(shared, target_is_directory=True)
        except OSError: self.skipTest('symlink creation unavailable')
        return shared / 'ai-dev-workspace.md'

    def check_blocked(self, how, upgrade):
        if how == 'read-only' and (core.WINDOWS or os.geteuid() == 0): self.skipTest('needs POSIX permissions')
        if upgrade: self.old_setup()
        target = self.blocked_rule(how)
        output = self.ws('start', '--yes', *([] if upgrade else ['--no-import']))
        reason = {'tracked': 'it is tracked in Git', 'read-only': 'it cannot be written'}.get(how, 'it is a symlink, or sits under one')
        self.assertEqual(output.count(f'Skipped {RULE} ({reason}); Claude gets the task-memory rules from the session-start hook instead.'), 1, output)
        if how != 'read-only': self.assertEqual(target.read_text(encoding='utf-8'), 'TEAM FILE\n')
        for name in OLD: self.assertFalse((self.repo / name).exists(), name)
        self.assertTrue((self.repo / '.claude/settings.local.json').is_file())
        self.assertTrue((self.repo / '.codex/hooks.json').is_file())
        self.assertEqual(self.claude_context().count(RULES_TEXT), 1)
        self.ws('start', '--undo')

    def test_a_rules_file_ws_may_not_write_is_skipped(self):
        for how in ('outside', 'inside', 'tracked', 'read-only'):
            for upgrade in (False, True):
                with self.subTest(how=how, upgrade=upgrade):
                    self.check_blocked(how, upgrade)
                self.doCleanups(); self.setUp()

    def test_a_rules_folder_linked_after_setup_does_not_stop_the_next_start(self):
        self.ws('start', '--yes', '--no-import')
        (self.repo / RULE).unlink()
        target = self.blocked_rule('outside')
        output = self.ws('start', '--yes')
        self.assertIn('Skipped ' + RULE, output)
        self.ws('start', '--undo')
        self.assertFalse((self.repo / '.ws-start.json').exists())
        self.assertEqual(target.read_text(encoding='utf-8'), 'TEAM FILE\n')

    def test_claude_hook_adds_the_rules_only_when_no_file_carries_them(self):
        self.git('commit', '--allow-empty', '-qm', 'seed')
        self.ws('start', '--yes', '--no-import')
        root = self.workspace()
        self.assertNotIn(RULES_TEXT, self.claude_context())
        tree = self.home.parent / 'linked tree'
        self.git('worktree', 'add', '-q', str(tree), '-b', 'other')
        self.assertEqual(self.claude_context(cwd=tree).count(RULES_TEXT), 1)
        nested = self.repo / '.claude/worktrees/w'  # Claude loads the main checkout's rules from above it
        self.git('worktree', 'add', '-q', str(nested), '-b', 'third')
        self.assertNotIn(RULES_TEXT, self.claude_context(cwd=nested))
        self.assertNotIn(RULES_TEXT, self.claude_context(cwd=root, root=root))  # not a wired repo
        (self.repo / RULE).rename(self.repo / 'CLAUDE.local.md')  # an older setup, not refreshed yet
        self.assertNotIn(RULES_TEXT, self.claude_context())
        (self.repo / 'CLAUDE.local.md').unlink()
        self.assertEqual(self.claude_context().count(RULES_TEXT), 1)

    def test_a_shared_rules_file_naming_another_workspace_is_reported_and_overruled(self):
        self.ws('start', '--yes', '--no-import')
        other = self.workspace()
        shared = self.home.parent / 'shared-rules'
        (self.repo / '.claude/rules').rename(shared)
        try: (self.repo / '.claude/rules').symlink_to(shared, target_is_directory=True)
        except OSError: self.skipTest('symlink creation unavailable')
        second = self.repo.parent / 'second repo'
        (second / '.claude').mkdir(parents=True)
        self.git('init', '-q', cwd=second)
        (second / '.claude/rules').symlink_to(shared, target_is_directory=True)
        os.chdir(second); self.addCleanup(os.chdir, self.home.parent)
        line = (f'Left {RULE} as it is (it is a symlink, or sits under one), but it names another workspace ({other}) and Claude '
                "still reads it here beside this repo's own rules from the session-start hook; remove or unshare that file.")
        for run in ('first', 'again'):
            with self.subTest(run=run):
                output = self.ws('start', '--yes', '--no-import')
                self.assertEqual(output.count(line), 1, output)
        mine = json.loads((second / '.ws-start.json').read_text(encoding='utf-8'))['workspace']
        self.assertNotEqual(mine, other)
        context = self.claude_context(cwd=second, root=mine)
        self.assertEqual(context.count(RULES_TEXT), 1)
        self.assertIn(RULES_TEXT + mine + '\n', context)
        self.assertEqual((shared / 'ai-dev-workspace.md').read_text(encoding='utf-8').splitlines()[0], RULES_TEXT + other)

    OWN = types.MappingProxyType({'CLAUDE.local.md': b'My Claude notes.\r\n', 'AGENTS.override.md': b'My Codex notes.\n',
           '.claude/settings.local.json': b'{"env": {"MINE": "1"}}\n', '.codex/hooks.json': b'{"hooks": {}, "mine": true}\n',
           '.mcp.json': b'{"mcpServers": {"mine": {"command": "x"}}}\n'})

    def delete_recorded(self):
        for name in self.OWN:
            if name.startswith('.'): (self.repo / name).parent.mkdir(exist_ok=True)
        self.old_setup(self.OWN)
        names = list(self.record()['files'])
        for name in names: (self.repo / name).unlink(missing_ok=True)
        return names

    def saved(self, folder):
        return {p.relative_to(folder).as_posix().split('/', 1)[1]: p.read_bytes() for p in folder.rglob('*') if p.is_file()}

    def test_undo_finishes_after_the_user_deleted_files_ws_wrote(self):
        self.assertIn('.codex/config.toml', self.delete_recorded())
        root = Path(self.workspace())
        output = self.ws('start', '--undo')
        self.assertNotIn('Kept edited', output)
        self.assertFalse((self.repo / '.ws-start.json').exists())
        saved = self.saved(root / '.ws/backups')
        for name, text in self.OWN.items():
            self.assertFalse((self.repo / name).exists(), name)
            self.assertEqual(saved[name], text)
            self.assertIn(f'{name}: you deleted it, so it stays deleted. Your text from before `ws start` is saved in {root / ".ws/backups"}', output)

    def test_an_interrupted_setup_with_a_deleted_file_can_be_redone(self):
        self.old_setup({'CLAUDE.local.md': b'My Claude notes.\n'})
        state = self.record(); state['complete'] = False
        (self.repo / '.ws-start.json').write_text(json.dumps(state), encoding='utf-8')
        (self.repo / 'CLAUDE.local.md').unlink()
        self.ws('start', '--yes', '--no-import')
        self.assertFalse((self.repo / 'CLAUDE.local.md').exists())

    def test_undo_with_delete_memory_keeps_the_earlier_text_outside_the_workspace(self):
        self.delete_recorded()
        root = Path(self.workspace())
        kept = root.parent / (root.name + '-kept-files')
        output = self.ws('start', '--undo', '--delete-memory', '--yes')
        self.assertFalse(root.exists(), output)
        saved = self.saved(kept)
        for name, text in self.OWN.items(): self.assertEqual(saved[name], text)
        self.assertIn(str(kept), output)

    def test_a_failed_record_write_during_upgrade_can_be_retried_and_undone(self):
        real = core.atomic_write
        for failing in range(1, 12):
            self.old_setup()
            seen = []
            def write(target, data, seen=seen, failing=failing):
                if Path(target).name == '.ws-start.json':
                    seen.append(target)
                    if len(seen) == failing: raise OSError('fixture full disk')
                return real(target, data)
            with mock.patch.object(core, 'atomic_write', write):
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    try: cli.main(['start', '--yes'])
                    except OSError: pass
            if len(seen) < failing: break
            with self.subTest(failing=failing):
                self.ws('start', '--yes')
                self.ws('start', '--undo')
                self.assertFalse((self.repo / '.ws-start.json').exists())
            self.doCleanups(); self.setUp()
        self.assertGreater(failing, 3)

    def test_only_an_import_line_hides_the_agents_note(self):
        for text, warned in (('Never add @AGENTS.md here.\n', True), ('See AGENTS.md\n', True), ('- @./AGENTS.md\r\n', False)):
            with self.subTest(text=text):
                (self.repo / 'CLAUDE.md').write_bytes(text.encode())
                self.old_setup()
                self.assertEqual('add the line @AGENTS.md' in self.ws('start', '--yes'), warned)
                self.ws('start', '--undo')

    def test_a_linked_or_tracked_old_file_does_not_stop_the_hook_refresh(self):
        for how in ('it is a symlink, or sits under one', 'it is tracked in Git'):
            with self.subTest(how=how):
                self.old_setup()
                target = self.repo / 'CLAUDE.local.md'
                if 'symlink' in how:
                    shared = self.home.parent / 'shared.md'; target.replace(shared)
                    try: target.symlink_to(shared)
                    except OSError: self.skipTest('symlink creation unavailable')
                else:
                    self.git('add', '-f', 'CLAUDE.local.md'); self.git('commit', '-qm', 'tracked')
                kept = target.read_bytes()
                output = self.ws('start', '--yes')
                self.assertIn(f'Left CLAUDE.local.md as it is ({how}); it stops Claude from reading AGENTS.md, so move your own lines elsewhere and remove it.', output)
                self.assertEqual(target.read_bytes(), kept)
                self.assertFalse((self.repo / 'AGENTS.override.md').exists())
                self.assertTrue((self.repo / RULE).is_file())
                self.assertNotIn(RULES_TEXT, self.claude_context())  # the old file still carries them
            self.doCleanups(); self.setUp()


if __name__ == '__main__':
    unittest.main()
