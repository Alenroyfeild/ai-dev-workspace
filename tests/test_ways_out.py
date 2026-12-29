"""The way out that a message prints is followed here word for word: afterwards the thing that was refused works."""
import contextlib
import hashlib
import io
import json
import os
import re
import shlex
import subprocess
import unittest
from unittest import mock

import test_start
from test_ws import Base
from ws import cli, core


def ws(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): code = cli.main(list(args))
    return code, out.getvalue(), err.getvalue()


class ClaimOfSomebodyElseTests(Base):
    """Ben's session on another computer claimed the task and has stopped."""

    def setUp(self):
        super().setUp()
        self.token = core.claim(self.root, 'T-1', 'ben')['token']
        core._local_claim_path(self.root, 'T-1').unlink()

    def ws(self, *args): return ws('--workspace-root', str(self.root), *args)

    REFUSED = (('checkpoint', 'T-1', '--status', 'in_progress', '--next', 'Go'), ('remember', 'Money is integer cents', '--task', 'T-1'),
               ('task', 'criteria', 'T-1', 'add', 'Totals match'), ('claim', 'T-1', '--worker', 'anna'), ('release', 'T-1'))

    def test_every_refusal_names_the_owner_the_condition_and_the_commands(self):
        before = core.task_path(self.root, 'T-1').read_bytes()
        for args in self.REFUSED:
            with self.subTest(args=args):
                code, _, err = self.ws(*args)
                self.assertEqual(code, 2); self.assertIn('T-1 is claimed by ben', err)
                self.assertIn('Ask them to release it', err); self.assertIn('Only if that session has stopped', err)  # nobody is told to just take it
                self.assertLess(err.index('Only if that session has stopped'), err.index('--token'))
                self.assertIn('`ws task show T-1`', err); self.assertIn('`ws release T-1 --worker ben --token <claim_token>`', err); self.assertIn('`ws claim T-1`', err)
                self.assertNotIn(self.token, err); self.assertNotIn('--help', err)
        self.assertEqual(core.task_path(self.root, 'T-1').read_bytes(), before)

    def test_the_printed_commands_work(self):
        for args in self.REFUSED[:3]:
            with self.subTest(args=args):
                err = self.ws(*args)[2]; show, release, claim = (shlex.split(line)[1:] for line in re.findall(r'`(ws (?:task show|release T-1 --worker|claim) ?[^`]*)`', err))
                shown = self.ws(*show)[1]; token = re.search(r'claim_token: (\w+)', shown)[1]
                self.assertEqual(self.ws(*(token if word == '<claim_token>' else word for word in release))[0], 0)
                self.assertEqual(self.ws(*claim, '--worker', 'anna')[0], 0); self.assertEqual(self.ws(*args)[0], 0)
                self.ws('release', 'T-1'); core.claim(self.root, 'T-1', 'ben'); core._local_claim_path(self.root, 'T-1').unlink()

    def test_a_worker_name_with_a_blank_can_be_copied(self):
        path = core.task_path(self.root, 'T-1'); path.write_text(core.set_meta(path.read_text(encoding='utf-8'), {'claimed_by': 'ben at home'}), encoding='utf-8')
        err = self.ws('release', 'T-1')[2]; line = re.search(r'`ws (release T-1 --worker [^`]*)`', err)[1]
        self.assertIn('ben at home', line.replace('"', "'").split("'")); self.assertEqual(self.ws('release', 'T-1', '--worker', 'ben at home', '--token', self.token)[0], 0)

    def test_a_release_with_a_wrong_token_says_that_nothing_changed(self):
        code, _, err = self.ws('release', 'T-1', '--worker', 'ben', '--token', 'old')
        self.assertEqual(code, 2); self.assertIn('nothing changed', err); self.assertEqual(core.parse_meta(core.task_path(self.root, 'T-1').read_text(encoding='utf-8'))['claimed_by'], 'ben')

    def test_a_task_that_nobody_holds_says_how_to_take_it(self):
        self.ws('release', 'T-1', '--worker', 'ben', '--token', self.token); code, _, err = self.ws('release', 'T-1', '--worker', 'ben', '--token', self.token)
        self.assertEqual(code, 2); self.assertIn('T-1 is not claimed by anybody; nothing changed.', err); self.assertEqual(self.ws(*shlex.split(re.search(r'`ws ([^`]*)`', err)[1]))[0], 0)


class UnknownTaskTests(Base):
    def test_a_mistyped_id_is_not_only_told_to_create_a_second_task(self):
        for args in (('checkpoint', 'T-11', '--status', 'in_progress', '--next', 'x'), ('task', 'show', 'T-11'), ('claim', 'T-11'), ('remember', 'x', '--task', 'T-11')):
            with self.subTest(args=args):
                code, _, err = ws('--workspace-root', str(self.root), *args)
                self.assertEqual(code, 2); self.assertIn('Task T-11 was not found. Check the ID with `ws task list`. If it is a new task, create it with `ws task new T-11 "<title>"`.', err)


class SetupTests(unittest.TestCase):
    setUp = test_start.StartTests.setUp
    start = test_start.StartTests.start

    def saved(self):
        self.assertEqual(self.start('--yes', '--no-import', '--assistants', 'claude')[0], 0)
        self.root = self.home / '.ai-dev-workspace/repo'
        core.task_new(self.root, 'T-1', 'Totals', 'Totals match', repo=str(self.repo)); core.claim(self.root, 'T-1', 'anna'); core.checkpoint(self.root, 'T-1', 'in_progress', 'Write the test')

    def here(self, *args):
        before = os.getcwd(); os.chdir(self.repo)
        try: return ws(*args)
        finally: os.chdir(before)

    def test_a_damaged_setup_record_without_a_backup(self):
        self.saved(); record = self.repo / '.ws-start.json'; record.write_text('{"works', encoding='utf-8')
        code, _, err = self.here('brief')
        self.assertEqual(code, 2); self.assertIn('.ws-start.json is damaged. Next: restore it from a backup; your notes are not in this file', err)
        self.assertIn('Without a backup: move it away', err); self.assertIn('`ai-dev-workspace` entry', err); self.assertIn('`ws start`', err)
        code, _, again = self.start('--yes', '--no-import', '--assistants', 'claude')
        self.assertEqual((code, again.splitlines()[-1]), (2, err.splitlines()[-1].replace(os.sep, '/')))  # `ws start` names the same way, not `--help`; its test helper turns the slashes round
        record.rename(self.home / 'away.json')
        code, _, err = self.start('--yes', '--no-import', '--assistants', 'claude')  # the entry is still there: said, with what to do
        self.assertEqual(code, 2); self.assertIn('.mcp.json already has an `ai-dev-workspace` entry', err); self.assertIn('remove that entry, then run `ws start` again', err); self.assertNotIn('--help', err)
        servers = self.repo / '.mcp.json'; data = json.loads(servers.read_text(encoding='utf-8')); del data['mcpServers']['ai-dev-workspace']; servers.write_text(json.dumps(data), encoding='utf-8')
        code, _, err = self.start('--yes', '--no-import', '--assistants', 'claude'); self.assertEqual(code, 0, err)
        self.assertIn('Write the test', self.here('resume', 'T-1')[1])

    def test_a_settings_file_that_is_no_json(self):
        settings = self.repo / '.claude/settings.local.json'; settings.parent.mkdir(exist_ok=True); settings.write_text('{ "hooks": ', encoding='utf-8')
        code, _, err = self.start('--yes', '--no-import', '--assistants', 'claude')
        self.assertEqual(code, 2); self.assertIn('Fix or move that file, then run `ws start` again.', err)

    def test_a_missing_link_names_a_command_that_takes_an_id(self):
        self.saved(); (self.repo / '.ws-start.json').unlink()
        with mock.patch.dict(os.environ, {'WS_ROOT': str(self.root)}):
            said = self.here('brief')[1]; self.assertIn('name a task by its ID, for example `ws resume <ID>`', said)
            code, out, err = self.here('resume', 'T-1')
        self.assertEqual(code, 0, err); self.assertIn('Write the test', out)

    def doctor(self): return ws('--workspace-root', str(self.root), 'doctor', '--text')[1].splitlines()[0]

    def test_after_an_update_the_doctor_does_not_say_that_nothing_is_connected(self):
        """0.4.x wrote the place of the tool server in another form. After the update that entry still works, and one `ws start` renews it."""
        for assistants, name in (('claude', '.mcp.json'), ('codex', '.codex/config.toml')):
            with self.subTest(assistants=assistants):
                self.assertEqual(self.start('--yes', '--no-import', '--assistants', assistants)[0], 0); self.root = self.home / '.ai-dev-workspace/repo'
                self.assertTrue(self.doctor().startswith('OK'), self.doctor())
                file = self.repo / name; now = file.read_text(encoding='utf-8'); place = re.search(r'args"?\s*[:=]\s*\[\s*"((?:[^"\\]|\\.)+)"', now)[1]
                old = now.replace(place, '/old/lib/python3.9/site-packages/ws/mcp/server.py', 1); self.assertNotEqual(old, now); file.write_bytes(old.encode('utf-8'))
                record = self.repo / '.ws-start.json'; state = json.loads(record.read_text(encoding='utf-8')); state['files'][name]['sha'] = hashlib.sha256(file.read_bytes()).hexdigest(); state['kit_version'] = '0.4.2'; record.write_text(json.dumps(state), encoding='utf-8')  # as the older version left it
                said = self.doctor(); self.assertIn('Needs attention: the setup in ', said); self.assertIn(' is from another version of ws. Next: run `ws start` there once.', said); self.assertNotIn('no assistant connected', said); self.assertNotIn('ws connect', said)
                self.assertEqual(self.start('--yes', '--no-import')[0], 0)  # the printed way
                self.assertTrue(self.doctor().startswith('OK'), self.doctor()); self.assertEqual(self.start('--undo', '--yes')[0], 0)

    def test_the_doctor_names_a_project_of_another_version_also_when_its_assistants_are_connected(self):
        """`ws upgrade` ran and `ws start` did not, or stopped partway, or ran in one worktree of two."""
        self.saved(); self.assertTrue(self.doctor().startswith('OK'), self.doctor()); record = self.repo / '.ws-start.json'
        state = json.loads(record.read_text(encoding='utf-8')); state['kit_version'] = '0.4.2'; record.write_text(json.dumps(state), encoding='utf-8')
        said = self.doctor(); self.assertIn(f'Needs attention: the setup in {self.repo.resolve()} is from another version of ws. Next: run `ws start` there once.', said)
        self.assertEqual(self.start('--yes', '--no-import')[0], 0); self.assertTrue(self.doctor().startswith('OK'), self.doctor())  # the printed way

    def test_the_doctor_names_no_step_that_does_not_help(self):
        """A file with own lines, or one that was deleted, keeps the older version in the record; `ws start` renews the rest, and says nothing new the next time."""
        rule, record = self.repo / '.claude/rules/ai-dev-workspace.md', self.repo / '.ws-start.json'
        def older(version='0.4.2'): state = json.loads(record.read_text(encoding='utf-8')); state['kit_version'] = version; record.write_text(json.dumps(state), encoding='utf-8')
        self.saved()
        for name, change in (('own line', lambda: rule.write_text(rule.read_text(encoding='utf-8') + '- use tabs\n', encoding='utf-8')), ('deleted', rule.unlink)):
            with self.subTest(name):
                change(); older(); self.start('--yes', '--no-import'); self.assertNotIn('another version', self.doctor())
                settings = self.repo / '.claude/settings.json'; settings.write_text('{"disableAllHooks": true}', encoding='utf-8'); self.assertIn('disableAllHooks' if name == 'own line' else ' ws start --undo', self.doctor()); settings.unlink()  # a deleted file has a way of its own
                rule.unlink(missing_ok=True); self.start('--undo', '--yes'); self.assertEqual(self.start('--yes', '--no-import', '--assistants', 'claude')[0], 0)
        older('99.0.0'); self.assertNotIn('Next: run `ws start`', self.doctor())  # a newer ws did it: that `ws start` would refuse
        older(); subprocess.run(['git', 'checkout', '-q', '--detach'], cwd=self.repo, check=True); self.assertIn('another version of ws. Next: choose a branch there (`git switch <branch>`), then run `ws start` once.', self.doctor())  # on none it asks for one

    def test_the_doctor_still_names_an_old_setup_with_a_file_that_the_person_changed(self):
        self.saved(); rule, record, hooks = self.repo / '.claude/rules/ai-dev-workspace.md', self.repo / '.ws-start.json', self.repo / '.claude/settings.local.json'; rule.write_text(rule.read_text(encoding='utf-8') + '- use tabs\n', encoding='utf-8')
        now = hooks.read_text(encoding='utf-8')  # an older ws wrote no ending for a missing ws; on Windows, where there is none, it put the program in quotes
        old = re.sub(r' \|\| \{ r=\$\?; .*?; exit \$r; \}', '', now)
        if old == now: old = re.sub(r'("command": ")([^" ]+) ', r'\1\"\2\" ', now)
        self.assertNotEqual(old, now); hooks.write_text(old, encoding='utf-8')
        state = json.loads(record.read_text(encoding='utf-8')); state['kit_version'] = '0.4.2'; state['files']['.claude/settings.local.json']['sha'] = hashlib.sha256(hooks.read_bytes()).hexdigest(); record.write_text(json.dumps(state), encoding='utf-8')
        self.assertIn('is from another version of ws. Next: run `ws start` there once.', self.doctor()); self.start('--yes', '--no-import'); self.assertTrue(self.doctor().startswith('OK'), self.doctor())

    def test_an_entry_removed_or_changed_by_hand_is_not_called_old(self):
        self.saved(); file = self.repo / '.mcp.json'; now = file.read_text(encoding='utf-8')
        for text in ('{"mcpServers": {}}', now.replace('server.py', 'mine.py')):
            file.write_text(text, encoding='utf-8'); self.assertNotIn('another version', self.doctor())  # `ws start` leaves it alone

    def test_a_damaged_setup_record_is_not_called_old(self):
        self.saved(); (self.repo / '.mcp.json').write_text('{"mcpServers": {}}', encoding='utf-8'); record = self.repo / '.ws-start.json'
        state = json.loads(record.read_text(encoding='utf-8')); del state['kit_version']
        for text in ('{"files": ', json.dumps(state)):
            record.write_text(text, encoding='utf-8'); said = self.doctor(); self.assertIn('no assistant connected', said); self.assertNotIn('another version', said)


class SmallOnesTests(Base):
    def test_commands_stand_between_backticks(self):
        code, _, err = ws('--workspace-root', str(self.root), 'digest', str(self.root / 'nothing.log'))
        self.assertEqual(code, 2); self.assertIn('Next: check that it exists and that you may read it', err); self.assertNotIn('then run ws doctor', err)
        core.claim(self.root, 'T-1', 'anna'); code, _, err = ws('--workspace-root', str(self.root), 'task', 'next')
        self.assertEqual(code, 2); self.assertIn('`ws task list` shows claims and dependencies', err)


if __name__ == '__main__':
    unittest.main()
