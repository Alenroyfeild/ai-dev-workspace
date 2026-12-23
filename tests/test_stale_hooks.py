import io
import json
import os
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock
from test_ws import Base
from ws import cli, core, repo as repo_setup


class StaleHookTests(Base):
    def started(self):
        repo = self.root.parent / 'app'; repo.mkdir()
        subprocess.run(['git', '-C', str(repo), 'init', '-q'], check=True)
        cwd = os.getcwd(); os.chdir(repo)
        try:  # back out before cleanup: Windows cannot delete the current directory
            with mock.patch('ws.setup.detect', return_value=[]), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                repo_setup.start(yes=True)
        finally: os.chdir(cwd)
        return repo, core.find_root(repo)

    def swap(self, file, old, new):  # hook files are JSON, so Windows backslashes are stored doubled
        esc = lambda v: json.dumps(str(v))[1:-1]
        file.write_text(file.read_text().replace(esc(old), esc(new)))

    def move_kit(self, repo, name='.claude/settings.local.json'):
        file = repo / name
        self.swap(file, core.KIT, repo.parent / 'gone-kit')
        return file

    def test_windows_built_commands_are_parsed_and_dead_paths_found(self):
        repo, root = self.started()
        with mock.patch.object(core, 'WINDOWS', True):
            live = core.command_line([sys.executable, str(core.KIT / 'bin/ws'), '--workspace-root', str(root)]) + ' brief --hook'
            dead = core.command_line([sys.executable, str(repo.parent / 'gone kit' / 'bin' / 'ws'), '--workspace-root', str(root)]) + ' brief --hook'
            self.assertEqual(repo_setup._missing_in_hook(live, root), '')
            self.assertEqual(repo_setup._missing_in_hook(dead, root), str(repo.parent / 'gone kit' / 'bin' / 'ws'))

    def test_healthy_setup_reports_nothing(self):
        repo, root = self.started()
        self.assertEqual(repo_setup.stale_hooks(root), [])
        self.assertNotIn('Hooks point', cli.text_doctor(core.doctor(root)))

    def test_deleted_kit_is_reported_in_doctor(self):
        repo, root = self.started(); self.move_kit(repo)
        gone = str(repo.parent / 'gone-kit' / 'bin' / 'ws')
        found = repo_setup.stale_hooks(root)  # repo may differ by 8.3 short names or case on Windows
        self.assertEqual([(Path(i['repo']).resolve(), i['file'], i['missing']) for i in found], [(repo.resolve(), '.claude/settings.local.json', gone)])
        text = cli.text_doctor(core.doctor(root))
        self.assertIn('Hooks point to a missing kit or workspace', text); self.assertIn(gone, text); self.assertIn('run ws start again in that repo', text)

    def test_missing_interpreter_and_other_workspace_are_reported(self):
        repo, root = self.started()
        file, kit, gone = repo / '.codex/hooks.json', core.KIT / 'bin/ws', repo.parent / 'no-python'  # a line with the interpreter in front, as earlier versions wrote it
        self.swap(file, *((core.python_command(), gone) if core.WINDOWS else (kit, core.command_line([str(gone), str(kit)]))))
        self.swap(repo / '.claude/settings.local.json', root, repo.parent / 'other-ws')
        found = {i['file']: i['missing'] for i in repo_setup.stale_hooks(root)}
        self.assertEqual(found['.codex/hooks.json'], str(repo.parent / 'no-python'))
        self.assertEqual(found['.claude/settings.local.json'], str(repo.parent / 'other-ws'))

    def test_missing_custom_launcher_is_diagnosed_but_not_owned(self):
        repo, root = self.started()
        missing = repo.parent / 'missing-custom-runtime'
        command = core.command_line([str(missing), str(core.KIT / 'bin/ws'),
                                     '--workspace-root', str(root), 'brief', '--hook'])
        self.assertEqual(repo_setup._missing_in_hook(command, root), str(missing))
        self.assertFalse(repo_setup._is_ws_hook({'command': command}))
        self.assertEqual(repo_setup._missing_in_hook(
            'echo /gone/bin/ws --workspace-root /gone brief', root), '')

    def test_trailing_workspace_root_is_diagnosed_as_malformed_but_not_owned(self):
        repo, root = self.started()
        command = core.command_line([core.python_command(), str(core.KIT / 'bin/ws'),
                                     'brief', '--hook', '--workspace-root'])
        self.assertEqual(repo_setup._missing_in_hook(command, root), '--workspace-root')
        self.assertFalse(repo_setup._is_ws_hook({'command': command}))

    def test_malformed_trailing_workspace_root_requires_hand_editing(self):
        repo, root = self.started()
        file = repo / '.claude/settings.local.json'
        data = json.loads(file.read_text())
        bad_cmd = core.command_line([core.python_command(), str(core.KIT / 'bin/ws'),
                                     'brief', '--hook', '--workspace-root'])
        data['hooks']['PostToolUse'] = [{'hooks': [{'type': 'command', 'command': bad_cmd}]}]
        file.write_text(json.dumps(data))

        text_before = cli.text_doctor(core.doctor(root))
        self.assertIn('Hook command is malformed', text_before)
        self.assertIn('edit it by hand', text_before)
        self.assertNotIn('run ws start again', text_before)

        cwd = os.getcwd(); os.chdir(repo)
        try:
            with mock.patch('ws.setup.detect', return_value=[]), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                repo_setup.start(yes=True)
        finally: os.chdir(cwd)

        data_after = json.loads(file.read_text())
        self.assertEqual(data_after['hooks']['PostToolUse'][0]['hooks'][0]['command'], bad_cmd)

        text_after = cli.text_doctor(core.doctor(root))
        self.assertIn('Hook command is malformed', text_after)
        self.assertIn('edit it by hand', text_after)
        self.assertNotIn('run ws start again', text_after)

    def test_users_own_hooks_are_ignored(self):
        repo, root = self.started()
        file = repo / '.claude/settings.local.json'; data = json.loads(file.read_text())
        data['hooks']['PostToolUse'] = [{'hooks': [{'type': 'command', 'command': '/nowhere/lint --fix'}]}]
        file.write_text(json.dumps(data))
        self.assertEqual(repo_setup.stale_hooks(root), [])

    def test_broken_json_does_not_crash_doctor(self):
        repo, root = self.started(); self.move_kit(repo)
        (repo / '.codex/hooks.json').write_text('{not json')
        report = core.doctor(root)
        self.assertEqual([i['file'] for i in report['stale_hooks']], ['.claude/settings.local.json'])

    def test_plain_rerun_refreshes_hooks_from_a_moved_kit(self):
        import hashlib
        repo, root = self.started(); file = self.move_kit(repo)
        link = repo / '.ws-start.json'; state = json.loads(link.read_text())  # as if the old kit wrote these bytes
        state['files']['.claude/settings.local.json']['sha'] = hashlib.sha256(file.read_bytes()).hexdigest(); link.write_text(json.dumps(state))
        cwd = os.getcwd(); os.chdir(repo)
        try:
            with mock.patch('ws.setup.detect', return_value=[]), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                repo_setup.start(yes=True)
        finally: os.chdir(cwd)
        self.assertEqual(repo_setup.stale_hooks(root), [])
        self.assertIn(json.dumps(str(core.KIT))[1:-1], file.read_text())

    def test_plain_rerun_refreshes_hooks_that_run_another_installed_kit(self):
        # Same version installed elsewhere (pipx, then uv tool): the old copy still exists, so nothing is "missing".
        import hashlib
        repo, root = self.started(); file = repo / '.claude/settings.local.json'
        other = repo.parent / 'other-kit'; (other / 'bin').mkdir(parents=True); (other / 'bin/ws').write_text('# old copy\n')
        self.swap(file, core.KIT, other)
        link = repo / '.ws-start.json'; state = json.loads(link.read_text())
        state['files']['.claude/settings.local.json']['sha'] = hashlib.sha256(file.read_bytes()).hexdigest(); link.write_text(json.dumps(state))
        self.assertEqual(repo_setup.stale_hooks(root), [])  # doctor's missing-path check stays quiet
        cwd = os.getcwd(); os.chdir(repo)
        try:
            with mock.patch('ws.setup.detect', return_value=[]), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                repo_setup.start(yes=True)
        finally: os.chdir(cwd)
        self.assertIn(json.dumps(str(core.KIT))[1:-1], file.read_text())
        self.assertNotIn(json.dumps(str(other))[1:-1], file.read_text())

    def test_corrupt_start_record_does_not_crash_doctor(self):
        repo, root = self.started()
        (repo / '.ws-start.json').write_text('{not json')
        report = core.doctor(root)
        self.assertEqual((report['stale_hooks'], report['codex_manual_pending']), ([], []))

    def test_a_users_lint_hook_with_similar_flags_is_ignored(self):
        repo, root = self.started()
        file = repo / '.claude/settings.local.json'; data = json.loads(file.read_text())
        data['hooks']['PostToolUse'] = [{'hooks': [{'type': 'command', 'command': '/opt/lint/bin/ws-lint --workspace-root /nowhere --fix'}]},
                                        {'hooks': [{'type': 'command', 'command': 'node /gone/bin/ws.js --workspace-root /nowhere check'}]}]
        file.write_text(json.dumps(data))
        self.assertEqual(repo_setup.stale_hooks(root), [])

    def test_refresh_keeps_user_wrapper_that_runs_nudge_and_adds_no_second_reminder(self):
        repo, root = self.started()
        wrap = repo / 'wrap.sh'; wrap.write_text('#!/bin/sh\nexec python3 /kit/bin/ws --workspace-root /w nudge --hook\n')
        file = repo / '.claude/settings.local.json'; data = json.loads(file.read_text())
        for event in ('Stop', 'PreCompact'): data['hooks'][event] = [{'hooks': [{'type': 'command', 'command': 'sh ' + str(wrap)}]}]
        file.write_text(json.dumps(data, indent=2) + '\n')
        state = json.loads((repo / '.ws-start.json').read_text()); state['kit_version'] = '0.0.1'
        (repo / '.ws-start.json').write_text(json.dumps(state, indent=2) + '\n')
        cwd = os.getcwd(); os.chdir(repo)
        try:
            with mock.patch('ws.setup.detect', return_value=[]), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                repo_setup.start(yes=True)
        finally: os.chdir(cwd)
        after = json.loads(file.read_text())['hooks']
        for event in ('Stop', 'PreCompact'):
            commands = [h['command'] for g in after[event] for h in g['hooks']]
            self.assertEqual(commands, ['sh ' + str(wrap)], event)  # the wrapper alone; no plain `ws nudge --hook` beside it
        self.assertTrue(any('brief --hook' in h['command'] for g in after['SessionStart'] for h in g['hooks']))  # unwrapped events still get ours

    def test_refresh_still_adds_nudge_for_unrelated_user_hook(self):
        repo, root = self.started()
        file = repo / '.claude/settings.local.json'; data = json.loads(file.read_text())
        data['hooks']['Stop'] = [{'hooks': [{'type': 'command', 'command': 'echo done'}]}]
        file.write_text(json.dumps(data, indent=2) + '\n')
        state = json.loads((repo / '.ws-start.json').read_text()); state['kit_version'] = '0.0.1'
        (repo / '.ws-start.json').write_text(json.dumps(state, indent=2) + '\n')
        cwd = os.getcwd(); os.chdir(repo)
        try:
            with mock.patch('ws.setup.detect', return_value=[]), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                repo_setup.start(yes=True)
        finally: os.chdir(cwd)
        commands = [h['command'] for g in json.loads(file.read_text())['hooks']['Stop'] for h in g['hooks']]
        self.assertEqual(len(commands), 2); self.assertIn('echo done', commands); self.assertTrue(any('nudge --hook' in c for c in commands))

    def refreshed_hooks(self, repo, event, command, script=None):
        file = repo / '.claude/settings.local.json'; data = json.loads(file.read_text())
        data['hooks'][event] = [{'hooks': [{'type': 'command', 'command': command}]}]
        file.write_text(json.dumps(data, indent=2) + '\n')
        state = json.loads((repo / '.ws-start.json').read_text()); state['kit_version'] = '0.0.1'
        (repo / '.ws-start.json').write_text(json.dumps(state, indent=2) + '\n')
        cwd = os.getcwd(); os.chdir(repo)
        try:
            with mock.patch('ws.setup.detect', return_value=[]), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                repo_setup.start(yes=True)
        finally: os.chdir(cwd)
        return [h['command'] for g in json.loads(file.read_text())['hooks'][event] for h in g['hooks']]

    def test_comment_or_echo_never_stands_in_for_the_guard_or_nudge(self):
        from ws import upgrade
        for command in ('true # ws guard --hook', 'echo "ws guard --hook"'):
            self.assertFalse(upgrade._wraps_hook(command, 'python3 /k/bin/ws --workspace-root /w guard --hook --client antigravity', '/'))
        self.assertFalse(upgrade._wraps_hook(None, 'x ws nudge --hook')); self.assertFalse(upgrade._wraps_hook(['a'], 'x ws nudge --hook'))
        repo, root = self.started()
        commands = self.refreshed_hooks(repo, 'Stop', 'true')
        self.assertTrue(any('nudge --hook' in c for c in commands))

    def test_wrapper_script_outside_the_repo_is_not_honoured(self):
        repo, root = self.started()
        outside = repo.parent / 'outside.sh'; outside.write_text('exec python3 /kit/bin/ws nudge --hook\n')
        commands = self.refreshed_hooks(repo, 'Stop', 'sh ' + str(outside))
        self.assertEqual(len(commands), 2); self.assertTrue(any('nudge --hook' in c and 'outside.sh' not in c for c in commands))

    def test_commented_out_nudge_in_script_is_not_a_wrapper_and_relative_script_resolves_in_repo(self):
        repo, root = self.started()
        (repo / 'off.sh').write_text('#!/bin/sh\n  # ws nudge --hook\n')
        commands = self.refreshed_hooks(repo, 'Stop', 'sh off.sh')
        self.assertEqual(len(commands), 2)
        (repo / 'on.sh').write_text('exec python3 /k/bin/ws nudge --hook\n')
        other = os.getcwd(); os.chdir(repo.parent)  # cwd is not the repo: the relative path must still resolve against it
        try: commands = self.refreshed_hooks(repo, 'Stop', 'sh on.sh')
        finally: os.chdir(other)
        self.assertEqual(commands, ['sh on.sh'])
