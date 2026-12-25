import hashlib
import contextlib
import base64
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from ws import cli, core, repo as repo_module
from testutil import seeded_repo


class StartTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / 'home'; self.home.mkdir()
        self.repo = Path(self.tmp.name) / 'repo'; self.repo.mkdir()
        patch = mock.patch.dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home), CODEX_HOME=str(self.home / '.codex'), WS_OFFLINE='1')
        patch.start(); self.addCleanup(patch.stop)
        seeded_repo(self.repo, 'feature/synthetic', {'AGENTS.md': 'User rules remain.\n'})
        self.old = Path.cwd(); os.chdir(self.repo); self.addCleanup(os.chdir, self.old)
        detection = mock.patch('ws.setup.detect', return_value=[]); detection.start(); self.addCleanup(detection.stop)

    def start(self, *args):
        output = io.StringIO(); preview = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(preview): result = cli.main(['start', *args])
        return result, output.getvalue(), preview.getvalue().replace(os.sep, '/')

    def start_ok(self, *args):
        """Run ws start and fail with its stdout and stderr, so a flaky exit code names its cause in CI."""
        code, out, err = self.start(*args)
        self.assertEqual(code, 0, f'ws start {" ".join(args)} exited {code}\nstdout: {out}\nstderr: {err}')
        return code, out, err

    def test_start_selects_assistants_and_undo_after_narrower_run(self):
        code, _, preview = self.start('--yes', '--assistants', 'claude')
        self.assertEqual(code, 0, preview)
        self.assertTrue((self.repo / '.claude/settings.local.json').exists())
        self.assertFalse((self.repo / '.codex/hooks.json').exists())
        self.assertNotIn('.codex/hooks.json', preview)
        self.start_ok('--undo', '--yes')
        self.start_ok('--yes', '--assistants', 'claude,codex')
        self.start_ok('--yes', '--assistants', 'claude')
        self.start_ok('--undo', '--yes')
        self.assertFalse((self.repo / '.codex/hooks.json').exists())
        self.assertFalse((self.repo / '.claude/settings.local.json').exists())

    def test_guards_removal_is_applied_when_start_names_the_assistants(self):
        files = {'claude': '.claude/settings.local.json', 'codex': '.codex/hooks.json', 'antigravity': '.agents/hooks.json'}
        for client, name in files.items():
            with self.subTest(client):
                self.start_ok('--undo') if (self.repo / '.ws-start.json').exists() else None
                self.start_ok('--yes', '--assistants', client)
                root = core.find_root(self.repo)
                core.pack_add(root, 'guards')
                self.start_ok('--yes', '--assistants', client)
                target = self.repo / name; data = json.loads(target.read_text())
                self.assertIn('guard', target.read_text())
                data['hooks'].setdefault('PreToolUse', []).append({'hooks': [{'type': 'command', 'command': 'user-hook'}]})
                target.write_text(json.dumps(data, indent=2))
                from ws import packs
                packs.remove(root, 'guards')
                self.start_ok('--yes', '--assistants', client)
                self.assertNotIn('guard', target.read_text()); self.assertIn('user-hook', target.read_text())
                settled = target.read_bytes()
                _, _, err = self.start_ok('--yes', '--assistants', client)
                self.assertNotIn('Refresh repo setup', err); self.assertEqual(target.read_bytes(), settled)  # up to date the second time

    def test_default_start_keeps_claude_and_codex_wiring(self):
        code, _, preview = self.start('--yes')
        self.assertEqual(code, 0, preview)
        self.assertTrue((self.repo / '.claude/settings.local.json').exists())
        self.assertTrue((self.repo / '.codex/hooks.json').exists())

    def test_narrow_refresh_preserves_earlier_wiring_and_undo(self):
        self.start_ok('--yes')
        link = self.repo / '.ws-start.json'
        state = json.loads(link.read_text())
        before = {name: (self.repo / name).read_bytes() for name in state['files']}
        state['kit_version'] = '0.0.1'
        link.write_text(json.dumps(state))
        code, _, preview = self.start('--yes', '--assistants', 'claude')
        self.assertEqual(code, 0, preview)
        after = json.loads(link.read_text())
        self.assertEqual(set(before), set(after['files']))
        for name in before:
            if name.startswith('.codex/'):
                self.assertEqual((self.repo / name).read_bytes(), before[name])
                self.assertNotIn(str(self.repo / name), preview)
        self.start_ok('--undo', '--yes')
        for name in before:
            self.assertFalse((self.repo / name).exists(), name)

    def test_default_preview_matches_explicit_detected_clients(self):
        default = self.start('--dry-run')
        explicit = self.start('--dry-run', '--assistants', 'claude,codex')
        chosen = repo_module.setup_command(['ws', 'start', '--assistants', 'claude,codex'])[len(repo_module.setup_command(['ws', 'start'])):]
        def plan(result): return result[0], result[1], [line.replace(chosen, '') for line in result[2].splitlines() if not line.startswith('Assistant files: ')]
        self.assertEqual(plan(default), plan(explicit))  # all but how the assistants were chosen: its own line, and the option in the printed commands
        self.assertIn(repo_module.setup_command(['ws', 'start', '--dry-run', '--diff', '--assistants', 'claude,codex']), explicit[2])
        self.start_ok('--yes')
        state = json.loads((self.repo / '.ws-start.json').read_text())
        files = {name: (self.repo / name).read_bytes() for name in state['files']}
        self.start_ok('--undo', '--yes')
        self.start_ok('--yes', '--assistants', 'claude,codex')
        self.assertEqual({name: (self.repo / name).read_bytes() for name in files}, files)

    def test_unknown_start_assistant_has_valid_names(self):
        code, _, err = self.start('--yes', '--assistants', 'imaginary')
        self.assertEqual(code, 2)
        self.assertIn('imaginary', err)
        self.assertIn('claude', err)
        self.assertIn('codex', err)
        self.assertEqual(len(err.strip().splitlines()), 1)

    def test_widen_explicitly_after_narrow_start_and_undo(self):
        self.start_ok('--yes', '--assistants', 'claude')
        code, output, _ = self.start('--yes')
        self.assertEqual(code, 0)
        self.assertIn('ws start --assistants claude,codex', output)
        self.assertFalse((self.repo / '.codex/hooks.json').exists())
        code, _, preview = self.start('--yes', '--assistants', 'claude,codex')
        self.assertEqual(code, 0, preview)
        self.assertTrue((self.repo / '.codex/hooks.json').is_file())
        self.assertTrue((self.repo / '.codex/config.toml').is_file())
        state = json.loads((self.repo / '.ws-start.json').read_text())
        self.assertIn('codex', state['assistants'])
        self.assertIn('.codex/hooks.json', state['files'])
        self.assertIn('.codex/config.toml', state['files'])
        self.start_ok('--undo', '--yes')
        for name in state['files']:
            self.assertFalse((self.repo / name).exists(), name)

    def test_widen_preview_and_decline_do_not_change_existing_wiring(self):
        self.start_ok('--yes', '--assistants', 'claude')
        link = self.repo / '.ws-start.json'
        before = link.read_bytes()
        code, _, preview = self.start('--dry-run', '--assistants', 'claude,codex')
        self.assertEqual(code, 0, preview)
        self.assertIn('.codex/hooks.json', preview)
        self.assertIn('.codex/config.toml', preview)
        self.assertEqual(link.read_bytes(), before)
        self.assertFalse((self.repo / '.codex/hooks.json').exists())
        with mock.patch('builtins.input', return_value='n'):
            self.start('--assistants', 'claude,codex')
        self.assertEqual(link.read_bytes(), before)
        self.assertFalse((self.repo / '.codex/hooks.json').exists())
        self.start_ok('--undo', '--yes')

    def test_empty_assistants_explains_valid_names(self):
        code, _, err = self.start('--yes', '--assistants', '')
        self.assertEqual(code, 2)
        self.assertIn('no assistants given', err.lower())
        self.assertIn('claude', err)
        self.assertIn('codex', err)
        self.assertEqual(len(err.strip().splitlines()), 1)

    def test_start_refusals_are_not_mislabeled_as_file_errors(self):
        code, _, err = self.start('--undo')
        self.assertEqual(code, 2)
        self.assertIn('No repo setup to undo; run ws start first.', err)
        self.assertNotIn('review local files', err)
        with mock.patch('builtins.input', side_effect=EOFError):
            code, _, err = self.start()
        self.assertEqual(code, 2)
        self.assertIn('[y/N] \nws: No confirmation; use ws start --yes or --dry-run.', err)  # error starts on its own line
        self.assertNotIn('review local files', err)

    def test_refresh_preserves_user_hook_that_only_prints_a_ws_command(self):
        target = self.repo / '.claude/settings.local.json'; target.parent.mkdir()
        command = 'echo /synthetic/bin/ws --workspace-root /synthetic brief'
        target.write_text(json.dumps({'hooks': {'SessionStart': [{'hooks': [
            {'type': 'command', 'command': command}]}]}}))
        self.start_ok('--yes')
        self.assertIn(command, target.read_text())
        self.start_ok('--yes')
        self.assertIn(command, target.read_text())
        self.start_ok('--undo', '--yes')
        self.assertIn(command, target.read_text())

    def test_jsonc_settings_error_names_the_file(self):
        (self.repo / '.claude').mkdir(); (self.repo / '.claude/settings.local.json').write_text('{\n// note\n}\n')
        code, _, err = self.start('--yes')
        self.assertEqual(code, 2); self.assertIn('.claude/settings.local.json is not valid JSON', err); self.assertIn('comments are not supported', err)

    def test_no_workspace_error_points_a_repo_user_at_ws_start(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), mock.patch.dict(os.environ, {'WS_ROOT': ''}):
            self.assertEqual(cli.main(['status']), 2)
        self.assertIn('for a new one, run `ws start`', err.getvalue())

    def test_preview_explains_why_assistant_files_are_selected(self):
        code, _, preview = self.start('--dry-run')
        self.assertEqual(code, 0)
        self.assertIn('Claude and Codex', preview)
        self.assertIn('detected assistants', preview)
        self.assertIn(repo_module.setup_command(['ws', 'start', '--assistants']), preview)

    def test_the_preview_names_the_assistants_and_how_to_take_only_one(self):
        """Nobody learns only after the setup that files for an assistant were written that is not on this computer."""
        found = [dict(assistant='claude', cli_available=False, apps=[]), dict(assistant='codex', cli_available=True, apps=[]),
                 dict(assistant='cursor', cli_available=False, apps=['Cursor']), dict(assistant='gemini', cli_available=False, apps=[])]
        def line(text): return next(row for row in text.splitlines() if row.startswith('Assistant files: '))
        with mock.patch('ws.setup.detect', return_value=found):
            preview = self.start_ok('--dry-run', '--no-import')[2]
            self.assertIn('Assistant files: for claude, codex, cursor (Claude and Codex always, plus detected assistants). Not found on this computer: claude. For one only: ', line(preview))
            again = line(preview).split('For one only: ')[1]  # the printed command keeps the other choices of this run
            self.assertEqual(again, repo_module.setup_command(['ws', 'start', '--assistants', 'codex', '--no-import']))
            seen = []
            def answer(): seen.append(sys.stderr.getvalue()); return 'y'
            with mock.patch('builtins.input', side_effect=answer) as ask: self.start_ok('--assistants', 'claude')
        ask.assert_called_once()
        self.assertEqual(line(seen[0]), 'Assistant files: only for claude, as chosen with --assistants. Not found on this computer: claude.')
        self.assertIn('read the local session transcript', seen[0].split('Apply this setup')[0])  # before the question, not after it
        self.assertTrue((self.repo / '.claude/settings.local.json').is_file()); self.assertFalse((self.repo / '.codex/hooks.json').exists())

    def test_a_dry_run_shows_the_plan_and_the_changed_lines_only_with_diff(self):
        """Three of three new people met 12 KB of changed lines where the README promises "only shows the plan"."""
        code, _, plan = self.start('--dry-run', '--no-import')
        self.assertEqual(code, 0, plan)
        self.assertIn('.claude/settings.local.json: +', plan)  # one summary line for each file
        self.assertIn(repo_module.setup_command(['ws', 'start', '--dry-run', '--diff', '--no-import']), plan)  # how to see the lines without setting anything up
        self.assertNotRegex(plan, r'(?m)^(@@ |\+\+\+ |\+\s*")')
        code, _, full = self.start('--dry-run', '--diff', '--no-import')
        self.assertEqual(code, 0, full)
        self.assertRegex(full, r'(?m)^\+\s*"')
        self.assertFalse((self.repo / '.ws-start.json').exists())

    def test_the_plan_names_each_file_once_and_only_diff_lists_the_private_files(self):
        """The list of about 30 long paths was the worst point of a new person: the repo files twice, then every private file."""
        listed = self.start('--dry-run', '--diff')[2]
        self.assertIn('vault/Templates/Task.md', listed)  # forward slashes on Windows too
        plan = self.start('--dry-run')[2]
        code, _, preview = self.start('--yes')
        self.assertEqual(code, 0)
        for text in (plan, preview):
            self.assertNotIn('Task.md', text)
            self.assertRegex(text, r'plus \d+ private workspace files \(' + re.escape(repo_module.setup_command(['ws', 'start', '--dry-run', '--diff'])) + r' lists them\)')
            self.assertIn(f'Preview: files in {self.repo.resolve().as_posix()} ', text)  # a wrong folder must be seen before the answer
            for name in ('.ws-start.json', '.mcp.json', '.claude/settings.local.json'):
                self.assertEqual(sum(name in row for row in text.splitlines()), 1, name)
        self.assertIn('.claude/rules/ai-dev-workspace.md', preview)

    def test_the_full_list_names_every_file_that_setup_writes(self):
        files = lambda *tops: {p: p.read_bytes() for top in tops if top.exists() for p in top.rglob('*') if p.is_file()}
        memory = self.home / '.ai-dev-workspace/repo'
        for workspace in ('new', 'existing'):
            with self.subTest(workspace=workspace):
                if workspace == 'existing':  # a second worktree joins the workspace of the first one
                    second = Path(self.tmp.name) / 'second'
                    subprocess.run(['git', 'worktree', 'add', '-q', '-b', 'feature/second', str(second)], cwd=self.repo, check=True)
                    self.repo = second; os.chdir(second)
                options = ('--no-import', '--workspace', str(memory))
                before = files(self.repo, memory)
                listed = self.start_ok('--dry-run', '--diff', *options)[2]
                self.assertEqual(files(self.repo, memory), before)
                self.start_ok('--yes', *options)
                after = files(self.repo, memory)
                written = [p for p in after if before.get(p) != after[p]]
                self.assertIn(memory / core.LINKED, written)
                names = [p.relative_to(memory if p.is_relative_to(memory) else self.repo).as_posix() for p in written]
                self.assertEqual([n for n in names if f'/{n}' not in listed], [])

    def age_setup(self, name, old):
        """Pretend an older kit wrote `old` into name: file bytes and recorded sha agree, kit_version is old."""
        link = self.repo / '.ws-start.json'
        state = json.loads(link.read_text())
        (self.repo / name).write_bytes(old)
        state['files'][name]['sha'] = hashlib.sha256(old).hexdigest(); state['kit_version'] = '0.0.1'
        link.write_text(json.dumps(state))

    def test_rerun_on_newer_kit_refreshes_unchanged_wiring_and_undo_still_restores(self):
        (self.repo / '.claude/rules').mkdir(parents=True)
        (self.repo / '.claude/rules/ai-dev-workspace.md').write_bytes(b'Private Claude notes.\n')
        self.start_ok('--yes')
        fresh = (self.repo / '.claude/rules/ai-dev-workspace.md').read_bytes()
        self.age_setup('.claude/rules/ai-dev-workspace.md', b'Private Claude notes.\n\nold instruction\n')
        code, _, err = self.start('--dry-run')
        self.assertEqual(code, 0); self.assertIn('Refresh repo setup', err)
        self.assertIn(b'old instruction', (self.repo / '.claude/rules/ai-dev-workspace.md').read_bytes())  # dry run writes nothing
        self.assertEqual(json.loads((self.repo / '.ws-start.json').read_text())['kit_version'], '0.0.1')
        self.start_ok('--yes')
        self.assertEqual((self.repo / '.claude/rules/ai-dev-workspace.md').read_bytes(), fresh)
        self.assertNotEqual(json.loads((self.repo / '.ws-start.json').read_text())['kit_version'], '0.0.1')
        self.start_ok('--undo')
        self.assertEqual((self.repo / '.claude/rules/ai-dev-workspace.md').read_bytes(), b'Private Claude notes.\n')

    def test_guards_pack_on_and_off_refreshes_the_pre_tool_use_hook(self):
        self.start_ok('--yes')
        root = core.find_root(self.repo)
        hooks = lambda name: json.loads((self.repo / name).read_text())['hooks']
        self.assertNotIn('PreToolUse', hooks('.claude/settings.local.json'))
        core.pack_add(root, 'guards')
        self.start_ok('--yes')
        commands = lambda name: [h['command'] for entry in hooks(name)['PreToolUse'] for h in entry['hooks']]
        for name, client in (('.claude/settings.local.json', 'claude'), ('.codex/hooks.json', 'codex')):  # Windows quotes args
            self.assertTrue(any(core.MISSING_WS_GUARD.sub('', c).endswith(core.command_line(['guard', '--hook', '--client', client])) for c in commands(name)), commands(name))
        self.assertEqual(json.loads((self.repo / '.ws-start.json').read_text())['hook_packs'], ['guards'])
        from ws import packs
        packs.remove(root, 'guards')
        self.start_ok('--yes')
        self.assertNotIn('PreToolUse', hooks('.claude/settings.local.json'))
        self.start_ok('--undo')

    def test_gemini_before_tool_guard_follows_the_pack_and_undo_keeps_user_hooks(self):
        self.start_ok('--yes', '--assistants', 'gemini')
        root = core.find_root(self.repo); path = self.repo / '.gemini/settings.json'
        self.assertNotIn('BeforeTool', json.loads(path.read_text())['hooks'])
        core.pack_add(root, 'guards'); self.start_ok('--yes', '--assistants', 'gemini')
        handler = json.loads(path.read_text())['hooks']['BeforeTool'][0]['hooks'][0]
        self.assertTrue(handler['command'].endswith(core.command_line(['guard', '--hook', '--client', 'gemini'])), handler); self.assertEqual(handler['timeout'], 10000)
        data = json.loads(path.read_text()); data['hooks']['BeforeTool'].append({'hooks': [{'type': 'command', 'command': 'echo mine'}]}); path.write_text(json.dumps(data))
        self.start_ok('--undo', '--yes')
        self.assertEqual(json.loads(path.read_text())['hooks'], {'BeforeTool': [{'hooks': [{'type': 'command', 'command': 'echo mine'}]}]})

    def test_first_start_suggests_a_starter_pack_for_the_repo_type(self):
        (self.repo / 'package.json').write_text('{}\n')
        code, out, _ = self.start('--yes')
        self.assertEqual(code, 0)
        self.assertIn('Looks like a web app: ws pack add web adds a few starter rules (optional).', out)
        self.assertNotIn('Looks like', self.start('--yes')[1])  # rerun: no repeat

    def test_refresh_refuses_a_setup_file_committed_to_git(self):
        self.start_ok('--yes')
        name = '.claude/settings.local.json'  # a tracked instruction file is skipped instead; hooks are still refused
        old = (self.repo / name).read_bytes().replace(b'"timeout": 10', b'"timeout": 9')
        self.age_setup(name, old)
        subprocess.run(['git', '-C', str(self.repo), 'add', '-f', name], check=True)
        code, _, err = self.start('--yes')
        self.assertNotEqual(code, 0); self.assertIn('tracked local files', err)
        self.assertEqual((self.repo / name).read_bytes(), old)

    def test_user_edited_wiring_is_kept_and_the_rest_still_refreshes(self):
        self.start_ok('--yes', '--assistants', 'claude,gemini')
        fresh = (self.repo / '.claude/rules/ai-dev-workspace.md').read_bytes()
        self.age_setup('.claude/rules/ai-dev-workspace.md', b'old claude instruction\n')
        self.age_setup('GEMINI.md', b'old instruction\n')
        (self.repo / 'GEMINI.md').write_bytes(b'old instruction\nmy own edit\n')
        code, _, err = self.start('--yes')
        self.assertNotEqual(code, 0); self.assertIn('local files changed', err)  # existing partial-setup exit
        self.assertIn('Kept your edits, not refreshed', err)
        self.assertEqual((self.repo / 'GEMINI.md').read_bytes(), b'old instruction\nmy own edit\n')
        self.assertEqual((self.repo / '.claude/rules/ai-dev-workspace.md').read_bytes(), fresh)
        # Sol-1's reproduction: once the user restores the skipped file, a rerun refreshes it too.
        (self.repo / 'GEMINI.md').write_bytes(b'old instruction\n')
        self.start_ok('--yes')
        self.assertIn(b'remember', (self.repo / 'GEMINI.md').read_bytes())

    def test_claude_permissions_edit_does_not_freeze_hooks_and_undo_start_rewires(self):
        """Audit blocker: Claude Code writes `permissions` into settings.local.json; ws must merge, not give up."""
        self.start_ok('--yes')
        settings = self.repo / '.claude/settings.local.json'
        data = json.loads(settings.read_text()); data['permissions'] = {'allow': ['Bash(ls)']}
        data['hooks'].setdefault('SessionStart', []).append({'hooks': [{'type': 'command', 'command': 'echo mine'}]})
        settings.write_text(json.dumps(data))
        core.pack_add(core.find_root(self.repo), 'guards')
        code, _, err = self.start('--yes')
        self.assertEqual(code, 0, err); self.assertNotIn('Kept your edits', err)
        data = json.loads(settings.read_text())
        self.assertIn('PreToolUse', data['hooks']); self.assertEqual(data['permissions'], {'allow': ['Bash(ls)']})
        commands = [h['command'] for e in data['hooks']['SessionStart'] for h in e['hooks']]
        self.assertEqual(commands.count('echo mine'), 1); self.assertEqual(len(commands), 2)  # one ws hook, not duplicated
        state = json.loads((self.repo / '.ws-start.json').read_text())
        self.assertEqual(state['files']['.claude/settings.local.json']['sha'], hashlib.sha256(settings.read_bytes()).hexdigest())
        self.assertEqual(self.start('--yes')[1].count('Already'), 1)  # settled: nothing left pending
        self.start_ok('--undo')
        data = json.loads(settings.read_text())
        self.assertEqual(data, {'permissions': {'allow': ['Bash(ls)']}, 'hooks': {'SessionStart': [{'hooks': [{'type': 'command', 'command': 'echo mine'}]}]}})
        for name in ('.claude/rules/ai-dev-workspace.md', '.codex/hooks.json', '.mcp.json', '.codex/config.toml', '.ws-start.json'):
            self.assertFalse((self.repo / name).exists(), name)
        exclude = (self.repo / '.git/info/exclude').read_text()
        self.assertNotIn('ws:start', exclude)
        code, _, err = self.start('--yes')
        self.assertEqual(code, 0, err)
        for name in ('.claude/rules/ai-dev-workspace.md', '.codex/hooks.json', '.mcp.json', '.codex/config.toml'):
            self.assertTrue((self.repo / name).is_file(), name)
        self.assertIn('PreToolUse', json.loads(settings.read_text())['hooks'])
        self.assertEqual((self.repo / '.git/info/exclude').read_text().count('# ws:start:'), 1)

    def test_json_edit_during_refresh_confirmation_is_kept(self):
        """Reviewer repro: a permission added while the preview is open must survive the approved write."""
        self.start_ok('--yes')
        settings = self.repo / '.claude/settings.local.json'
        core.pack_add(core.find_root(self.repo), 'guards')
        def edit_then_yes():
            data = json.loads(settings.read_text()); data['permissions'] = {'allow': ['Bash(ls)']}; settings.write_text(json.dumps(data)); return 'y'
        with mock.patch('builtins.input', side_effect=edit_then_yes):
            code, _, err = self.start()
        self.assertEqual(code, 0, err)
        data = json.loads(settings.read_text())
        self.assertEqual(data['permissions'], {'allow': ['Bash(ls)']}); self.assertIn('PreToolUse', data['hooks'])
        state = json.loads((self.repo / '.ws-start.json').read_text())
        self.assertEqual(state['files']['.claude/settings.local.json']['sha'], hashlib.sha256(settings.read_bytes()).hexdigest())

    def test_json_edit_during_confirmation_is_kept_for_a_file_ws_newly_creates(self):
        """Plugin mode wires no settings file; a pack makes ws add hooks to the user's existing one, edited meanwhile."""
        settings = self.repo / '.claude/settings.local.json'
        settings.parent.mkdir(); settings.write_text(json.dumps({'enabledPlugins': {repo_module.PLUGIN: True}}))
        self.start_ok('--yes')
        self.assertNotIn('hooks', json.loads(settings.read_text()))
        core.pack_add(core.find_root(self.repo), 'guards')
        def edit_then_yes():
            data = json.loads(settings.read_text()); data['permissions'] = {'allow': ['Bash(ls)']}; settings.write_text(json.dumps(data)); return 'y'
        with mock.patch('builtins.input', side_effect=edit_then_yes):
            code, _, err = self.start()
        self.assertEqual(code, 0, err)
        data = json.loads(settings.read_text())
        self.assertEqual(data['permissions'], {'allow': ['Bash(ls)']}); self.assertIn('PreToolUse', data['hooks']); self.assertIn('enabledPlugins', data)

    def test_json_replaced_by_invalid_json_during_refresh_confirmation_is_refused(self):
        self.start_ok('--yes')
        settings = self.repo / '.claude/settings.local.json'
        core.pack_add(core.find_root(self.repo), 'guards')
        def break_then_yes(): settings.write_text('{not json'); return 'y'
        with mock.patch('builtins.input', side_effect=break_then_yes):
            code, _, err = self.start()
        self.assertEqual(code, 2); self.assertIn('changed during confirmation; rerun ws start: .claude/settings.local.json', err)
        self.assertEqual(settings.read_text(), '{not json')

    def test_json_edit_landing_just_before_undo_write_is_kept(self):
        self.start_ok('--yes')
        settings = self.repo / '.claude/settings.local.json'
        real, edited = repo_module.stripped, []
        def stripped_after_edit(name, raw, *rest):
            result = real(name, raw, *rest)
            if name == '.claude/settings.local.json' and not edited:  # the first read: the user edits right after it
                edited.append(1); data = json.loads(raw); data['permissions'] = {'allow': ['Bash(ls)']}; settings.write_text(json.dumps(data))
            return result
        with mock.patch.object(repo_module, 'stripped', stripped_after_edit):
            self.start_ok('--undo')
        self.assertEqual(json.loads(settings.read_text()), {'permissions': {'allow': ['Bash(ls)']}})

    def test_users_empty_hook_event_and_version_key_survive_refresh_and_undo(self):
        """Reviewer finding: only what ws's removal emptied may be deleted, and `version` is the user's unless ws added it."""
        settings = self.repo / '.claude/settings.local.json'
        self.start_ok('--yes')
        data = json.loads(settings.read_text()); data['version'] = 77; data['hooks']['UserReserved'] = []; settings.write_text(json.dumps(data))
        self.assertIn('UserReserved', repo_module.stripped('.claude/settings.local.json', settings.read_bytes())['hooks'])
        core.pack_add(core.find_root(self.repo), 'guards')
        self.start_ok('--yes')
        data = json.loads(settings.read_text())
        self.assertEqual((data['version'], data['hooks']['UserReserved']), (77, [])); self.assertIn('PreToolUse', data['hooks'])
        self.start_ok('--undo')
        self.assertEqual(json.loads(settings.read_text()), {'version': 77, 'hooks': {'UserReserved': []}})

    def test_undo_restores_a_users_json_file_with_empty_events_and_version_byte_for_byte(self):
        settings = self.repo / '.claude/settings.local.json'
        settings.parent.mkdir(); original = b'{"version": 3, "hooks": {"Stop": []}, "permissions": {"allow": []}}\n'; settings.write_bytes(original)
        self.start_ok('--yes')
        self.start_ok('--undo')
        self.assertEqual(settings.read_bytes(), original)

    def test_undo_removes_the_version_key_cursor_hooks_got_from_ws_but_not_a_users(self):
        detect = [{'assistant': 'cursor', 'cli_available': True, 'apps': []}]
        hooks = self.repo / '.cursor/hooks.json'
        with mock.patch('ws.setup.detect', return_value=detect):
            self.start_ok('--yes')
            self.assertEqual(json.loads(hooks.read_text())['version'], 1)
            self.start_ok('--undo')
            self.assertFalse(hooks.exists())
            self.start_ok('--yes')
            data = json.loads(hooks.read_text()); data['version'] = 77; hooks.write_text(json.dumps(data))
            self.start_ok('--undo')
        self.assertEqual(json.loads(hooks.read_text()), {'version': 77})

    def test_undo_keeps_cursor_hooks_version_when_the_user_added_their_own_hook(self):
        detect = [{'assistant': 'cursor', 'cli_available': True, 'apps': []}]
        hooks = self.repo / '.cursor/hooks.json'
        with mock.patch('ws.setup.detect', return_value=detect):
            self.start_ok('--yes')
            data = json.loads(hooks.read_text()); data['hooks']['afterFileEdit'] = [{'command': 'echo mine'}]; hooks.write_text(json.dumps(data))
            self.start_ok('--undo')
        self.assertEqual(json.loads(hooks.read_text()), {'version': 1, 'hooks': {'afterFileEdit': [{'command': 'echo mine'}]}})  # Cursor needs the version

    def test_undo_restores_a_zero_byte_json_file_as_zero_bytes(self):
        for name in ('.claude/settings.local.json', '.mcp.json'):
            (self.repo / name).parent.mkdir(exist_ok=True); (self.repo / name).write_bytes(b'')
        self.start_ok('--yes')
        self.start_ok('--undo')
        for name in ('.claude/settings.local.json', '.mcp.json'): self.assertEqual((self.repo / name).read_bytes(), b'', name)

    def test_undo_continues_after_the_user_deleted_a_json_file_ws_merged_into(self):
        mine = self.repo / '.mcp.json'; mine.write_text('{"mcpServers": {"other": {"command": "x"}}}')
        self.start_ok('--yes')
        mine.unlink(); (self.repo / '.claude/settings.local.json').unlink()
        code, _, err = self.start('--undo')
        self.assertEqual(code, 0, err); self.assertNotIn('Kept edited', err)
        self.assertFalse((self.repo / '.ws-start.json').exists())
        self.assertFalse(mine.exists())
        self.assertNotIn('ws:start', (self.repo / '.git/info/exclude').read_text())

    def test_refresh_and_undo_keep_other_mcp_servers_and_delete_ws_only_files(self):
        self.start_ok('--yes')
        mcp = self.repo / '.mcp.json'
        data = json.loads(mcp.read_text()); data['mcpServers']['other'] = {'command': 'x'}; mcp.write_text(json.dumps(data))
        self.age_setup('.claude/rules/ai-dev-workspace.md', b'old instruction\n')
        self.start_ok('--yes')
        servers = json.loads(mcp.read_text())['mcpServers']
        self.assertEqual(sorted(servers), ['ai-dev-workspace', 'other'])
        self.start_ok('--undo')
        self.assertEqual(json.loads(mcp.read_text()), {'mcpServers': {'other': {'command': 'x'}}})

    def test_undo_deletes_edited_ws_created_json_when_only_ws_entries_remain(self):
        self.start_ok('--yes')
        hooks = self.repo / '.codex/hooks.json'
        data = json.loads(hooks.read_text()); data['note'] = 'x'; hooks.write_text(json.dumps(data))
        data.pop('note'); hooks.write_text(json.dumps(data, indent=4))  # reformatted, same content: sha differs
        self.start_ok('--undo')
        self.assertFalse(hooks.exists())

    def test_rerun_with_an_older_kit_never_downgrades_newer_setup(self):
        self.start_ok('--yes')
        self.age_setup('.claude/rules/ai-dev-workspace.md', b'newer instruction\n')
        link = self.repo / '.ws-start.json'; state = json.loads(link.read_text())
        state['kit_version'] = '99.0.0'; link.write_text(json.dumps(state))
        code, _, err = self.start('--yes')
        self.assertEqual(code, 0); self.assertIn('newer ai-dev-workspace version', err)
        self.assertEqual((self.repo / '.claude/rules/ai-dev-workspace.md').read_bytes(), b'newer instruction\n')

    def test_newer_setup_without_codex_config_is_left_unchanged(self):
        # Luna's reproduction: a newer record missing the Codex config must not get one created by an older kit.
        self.start_ok('--yes')
        link = self.repo / '.ws-start.json'; state = json.loads(link.read_text())
        state['files'].pop('.codex/config.toml', None); (self.repo / '.codex/config.toml').unlink()
        state['kit_version'] = '99.0.0'; link.write_text(json.dumps(state)); before = link.read_bytes()
        code, _, err = self.start('--yes')
        self.assertEqual(code, 0); self.assertIn('newer ai-dev-workspace version', err)
        self.assertFalse((self.repo / '.codex/config.toml').exists())
        self.assertEqual(link.read_bytes(), before)

    def test_claude_linked_worktrees_stay_out_of_git_status_and_undo_restores_exclude(self):
        before = (self.repo / '.git/info/exclude').read_bytes()
        self.assertEqual(self.start('--yes')[0], 0)
        subprocess.run(['git', '-C', str(self.repo), 'worktree', 'add', '-q', str(self.repo / '.claude/worktrees/x'), '-b', 'x'], check=True)
        self.assertEqual(subprocess.check_output(['git', 'status', '--porcelain'], cwd=self.repo), b'')
        self.assertEqual(self.start('--undo')[0], 0)
        self.assertEqual((self.repo / '.git/info/exclude').read_bytes(), before)

    def test_preview_confirmation_external_memory_repeat_and_undo(self):
        before = (self.repo / '.git/info/exclude').read_bytes()
        code, _, preview = self.start('--dry-run')
        self.assertEqual(code, 0); self.assertIn('.claude/rules/ai-dev-workspace.md', preview); self.assertIn('.claude/settings.local.json', preview)
        self.assertIn((self.home / '.ai-dev-workspace/repo').resolve().as_posix(), preview)
        with mock.patch('builtins.input', return_value='n') as ask: self.start_ok()
        ask.assert_called_once(); self.assertFalse((self.home / '.ai-dev-workspace').exists())
        with mock.patch('builtins.input', return_value='y') as ask: code, output, preview = self.start()
        ask.assert_called_once(); self.assertEqual(code, 0); self.assertEqual(len(output.splitlines()), 3)
        workspace = core.find_root(); self.assertEqual(workspace, (self.home / '.ai-dev-workspace/repo').resolve())
        self.assertFalse((self.repo / 'workspace.json').exists()); self.assertFalse((self.repo / '.gitignore').exists())
        self.assertEqual((self.repo / 'AGENTS.md').read_text(), 'User rules remain.\n')
        task = core.task_list(workspace)[0]; self.assertEqual(task['title'], 'feature/synthetic'); self.assertTrue(task['claimed_by'])
        for relative in ('.claude/rules/ai-dev-workspace.md', '.claude/settings.local.json', '.codex/hooks.json', '.mcp.json'):
            self.assertTrue((self.repo / relative).is_file()); self.assertIn(relative, preview)
        self.assertFalse((self.home / '.claude').exists()); self.assertFalse((self.home / '.codex').exists())
        self.assertEqual(subprocess.check_output(['git', 'status', '--porcelain'], cwd=self.repo), b'')
        snapshot = {p: p.read_bytes() for p in self.repo.rglob('*') if p.is_file()}
        self.start_ok('--yes'); self.assertEqual(snapshot, {p:p.read_bytes() for p in self.repo.rglob('*') if p.is_file()})
        core.checkpoint(workspace, task['id'], 'in_progress', 'Continue the saved next action')
        subprocess.run(['git', 'checkout', '-q', '--detach'], check=True)
        code, output, _ = self.start('--undo')
        self.assertEqual(code, 0); self.assertIn('Removed the ws setup. Your saved notes stay in ', output)
        self.assertEqual((self.repo / '.git/info/exclude').read_bytes(), before)
        self.assertEqual(subprocess.check_output(['git', 'status', '--porcelain'], cwd=self.repo), b'')
        self.assertTrue((workspace / 'workspace.json').exists())
        subprocess.run(['git', 'checkout', '-q', 'feature/synthetic'], check=True)
        self.start_ok('--yes')
        self.assertIn('Continue the saved next action', core.task_read(workspace, task['id'])['text'])

    def test_prompt_mentions_memory_imports_only_when_previewed(self):
        with mock.patch('builtins.input', return_value='n'): _, _, err = self.start('--no-import')
        self.assertIn('Apply this setup? [y/N]', err); self.assertNotIn('imports', err)
        with mock.patch('builtins.input', return_value='n'): _, _, err = self.start()
        self.assertIn('Apply this setup and previewed private memory imports? [y/N]', err)

    def test_preview_flags_existing_untracked_files_hidden_from_git_status(self):
        (self.repo / '.mcp.json').write_text('{"mcpServers": {}}\n')
        _, _, err = self.start('--dry-run')
        self.assertIn('Hidden from git status until ws start --undo (already yours): .mcp.json', err)
        (self.repo / '.mcp.json').unlink()
        _, _, err = self.start('--dry-run')
        self.assertNotIn('Hidden from git status', err)

    def test_correction_instruction_is_written_and_undo_restores_user_text(self):
        instruction = ('When the user states a decision or corrects an earlier one, call the MCP `remember` tool '
                       'with it; for a correction, say what it replaces.')
        originals = {'.claude/rules/ai-dev-workspace.md': b'Private Claude notes.\n'}
        (self.repo / '.claude/rules').mkdir(parents=True)
        for name, content in originals.items():
            (self.repo / name).write_bytes(content)
        self.start_ok('--yes')
        for name, content in originals.items():
            self.assertTrue((self.repo / name).read_bytes().startswith(content))
            self.assertIn(instruction, (self.repo / name).read_text())
        self.start_ok('--undo')
        for name, content in originals.items():
            self.assertEqual((self.repo / name).read_bytes(), content)

    def test_existing_local_settings_restored_and_user_edits_kept(self):
        local = self.repo / '.claude/settings.local.json'; local.parent.mkdir()
        local.write_text('{"permissions":{"allow":["Read"]},"hooks":{}}')
        before = local.read_bytes(); self.start_ok('--yes')
        link = self.repo / '.ws-start.json'; state = json.loads(link.read_text())
        saved = local.read_bytes(); exclude = state['exclude']; state['exclude'] = str(self.home / 'elsewhere')
        link.write_text(json.dumps(state)); self.assertEqual(self.start('--undo')[0], 2); self.assertEqual(local.read_bytes(), saved)
        state['exclude'] = exclude
        state['exclude'] = str(Path(state['exclude']).parent / '..' / 'info/exclude'); link.write_text(json.dumps(state))
        git_exclude = self.repo / '.git/info/exclude'; original = git_exclude.read_bytes()
        git_exclude.write_bytes(original.replace(b'# /ws:start', b'# user-edited'))
        self.assertEqual(self.start('--undo')[0], 2); self.assertEqual(local.read_bytes(), saved); self.assertTrue(link.exists())
        git_exclude.write_bytes(original)
        (self.repo / '.git/info/exclude').write_bytes((self.repo / '.git/info/exclude').read_bytes() + b'\nuser-pattern\n')
        self.start_ok('--undo'); self.assertEqual(local.read_bytes(), before)
        self.assertIn(b'user-pattern', (self.repo / '.git/info/exclude').read_bytes())
        self.start_ok('--yes'); local.unlink()
        self.start_ok('--undo'); self.assertFalse(local.exists())  # deleted by the user: nothing of ws's is left to take out

    def test_readable_branch_id_has_no_saved_placeholder_next(self):
        self.start_ok('--yes')
        root = core.find_root(); task = core.task_list(root)[0]
        self.assertEqual(task['id'], 'feature-synthetic')
        record = core.task_read(root, task['id'], ['Next action'])
        self.assertEqual(record['sections']['Next action'], '')
        self.assertEqual(int(record['meta'].get('checkpoint_count', 0)), 0)
        self.assertIn('Next action: Not saved yet', core.brief(root))
        core.remember(root, 'keep amber')
        self.assertIn('keep amber', core.brief(root))

    def test_readable_id_collision_keeps_existing_record(self):
        root = self.home / '.ai-dev-workspace/repo'
        core.init(root, 'synthetic', repos=[str(self.repo.resolve())], clients=[])
        core.task_new(root, 'feature-synthetic', 'User record', branch='feature/other', repo=str(self.repo.resolve()))
        before = core.task_path(root, 'feature-synthetic').read_bytes()
        self.start_ok('--yes')
        tasks = core.task_list(root); self.assertEqual(len(tasks), 2)
        current = next(t for t in tasks if t['branch'] == 'feature/synthetic')
        self.assertRegex(current['id'], r'^feature-synthetic-[0-9a-f]{8}$')
        self.assertEqual(before, core.task_path(root, 'feature-synthetic').read_bytes())

    def test_brief_without_branch_task_teaches_branch_or_explicit_task(self):
        self.start_ok('--yes')
        root = core.find_root()
        subprocess.run(['git', '-C', str(self.repo), 'switch', '-q', '-c', 'unstarted'], check=True)
        # git_timeout() is 2 s for hook-path probes; a loaded CI runner's cold /usr/bin/git can exceed it, and the hint
        # then degrades to the generic line by design. This test checks the hint text, so give git time.
        with mock.patch.object(core, 'git_timeout', return_value=60):
            brief = core.brief(root)
        self.assertIn('No in-progress task', brief)
        self.assertIn('Branch unstarted has no task yet: the first ws remember or ws checkpoint creates and claims it.', brief)
        self.assertNotIn('ws task new', brief)

    def test_start_and_session_hook_share_one_task_per_repo_and_branch(self):
        from ws import repo as repo_mod
        git = lambda repo, *a: subprocess.run(['git', '-C', str(repo), *a], check=True, capture_output=True)
        git(self.repo, 'switch', '-q', '-C', 'main')
        self.start_ok('--yes'); root = core.find_root(); repo = self.repo.resolve()
        self.assertEqual(core.task_list(root)[0]['id'], 'main')
        self.assertEqual(core.session_task(root, str(repo)), 'main')  # hook reuses the task start made
        self.assertEqual(len(core.task_list(root)), 1)
        # Branch with characters ID_RE rejects: the hook creates the record, start/brief resolve to it.
        git(self.repo, 'switch', '-q', '-c', 'feature/login')
        self.assertIn('Branch feature/login has no task yet: the first ws remember or ws checkpoint creates and claims it.', core.brief(root))
        hooked = core.session_task(root, str(repo))
        self.assertEqual(repo_mod.branch_task(root, repo, 'feature/login'), hooked)
        self.start_ok('--yes'); self.assertEqual(len(core.task_list(root)), 2)
        git(self.repo, 'switch', '-q', '-c', 'other'); core.task_new(root, 'T-9', 'Other', branch='other', repo=str(repo))
        self.assertIn('Branch other has task T-9: the next ws remember or ws checkpoint claims it, or run ws claim T-9.', core.brief(root))
        # Reverse order in a fresh workspace: hook first, then start's resolver.
        other = Path(self.tmp.name) / 'other'; other.mkdir(); ws2 = Path(self.tmp.name) / 'ws2'
        subprocess.run(['git', 'init', '-q', '-b', 'main'], cwd=other, check=True)
        git(other, '-c', 'user.name=F', '-c', 'user.email=f@example.invalid', 'commit', '-q', '--allow-empty', '-m', 'x')
        third = Path(self.tmp.name) / 'third'; third.mkdir(); subprocess.run(['git', 'init', '-q', '-b', 'main'], cwd=third, check=True)
        core.init(ws2, 'synthetic', repos=[str(other.resolve()), str(third.resolve())], clients=[])
        first = core.session_task(ws2, str(other.resolve()))
        self.assertEqual(repo_mod.branch_task(ws2, other.resolve(), 'main'), first)
        # Same branch name in a second repo of one workspace is a different task.
        self.assertNotEqual(repo_mod.branch_task(ws2, third.resolve(), 'main'), first)

    def test_old_hashed_branch_task_keeps_its_id_and_saved_next(self):
        root = self.home / '.ai-dev-workspace/repo'
        core.init(root, 'synthetic', repos=[str(self.repo.resolve())], clients=[])
        core.task_new(root, 'BR-legacy', 'Legacy branch', branch='feature/synthetic', repo=str(self.repo.resolve()))
        core.claim(root, 'BR-legacy', 'local')
        core.checkpoint(root, 'BR-legacy', 'in_progress', 'Preserve this saved step')
        self.start_ok('--yes')
        self.assertEqual([t['id'] for t in core.task_list(root)], ['BR-legacy'])
        self.assertIn('Preserve this saved step', core.brief(root))

    def test_repeat_status_uses_this_repo_and_portable_names_are_bounded(self):
        from ws import repo
        self.start_ok('--yes')
        root = core.find_root(); task = core.task_list(root)[0]['id']
        core.task_new(root, 'AAA', 'Other repo task', branch='feature/synthetic', repo=str(self.home / 'other-repo'))
        self.assertIn('Next: task ' + task, self.start('--yes')[1])
        self.assertEqual(repo.branch_task(root, self.repo.resolve(), 'CON'), 'branch-CON')
        self.assertEqual(repo.branch_task(root, self.repo.resolve(), '测试'), 'branch')
        self.assertLessEqual(len(repo.branch_task(root, self.repo.resolve(), 'feature/' + 'a' * 100)), 80)
        self.assertFalse(repo.branch_task(root, self.repo.resolve(), 'a' * 79 + '.tail').endswith('.'))

    def test_start_ends_with_a_recovery_line_naming_the_task(self):
        first = self.start('--yes')[1]; again = self.start('--yes')[1]
        task = core.task_list(core.find_root())[0]['id']
        recover = f'; if a new session does not mention task {task}, run ws brief here and paste only the lines the assistant needs.'
        codex = 'trust the folder, type /hooks once, look at the entries and approve only the ones that start ws, then open a new session'  # two new people opened Codex and nothing had loaded
        line = f'Open this repo in Claude as usual and trust local hooks/MCP when asked. In Codex, {codex}{recover}'
        self.assertEqual(task, 'feature-synthetic')
        for output in (first, again):
            self.assertIn(line, output.splitlines()[-2])
            self.assertTrue(output.splitlines()[-1].startswith(f'Next: task {task} '))
        self.assertIn('Already set up', again)
        for client, expected in (('codex', f'Open this repo in Codex, {codex}{recover}'),
                                 ('claude', f'Open this repo in Claude as usual and trust local hooks/MCP when asked{recover}')):
            self.start_ok('--undo'); self.assertEqual(self.start('--yes', '--assistants', client)[1].splitlines()[-2], expected)

    def test_partial_setup_names_the_failed_assistant_before_the_next_steps(self):
        self.start_ok('--yes')
        (self.repo / '.codex/hooks.json').write_text('{broken')
        code, out, _ = self.start('--yes')
        opening, following = out.splitlines()[-2:]
        self.assertEqual(code, 2, out)
        self.assertTrue(opening.startswith('Not set up: Codex (.codex/hooks.json); see the messages above. Open this repo in Claude as usual'), opening)
        self.assertNotIn('Codex as usual', out); self.assertNotIn('or Codex', opening)
        self.assertTrue(following.startswith('Next: fix Codex (.codex/hooks.json), then run ws start --yes; task feature-synthetic '), following)

    def test_setup_where_only_an_extra_assistant_works_does_not_say_as_usual(self):
        self.start_ok('--yes', '--assistants', 'claude,codex,cursor')
        for name in ('.claude/settings.local.json', '.codex/hooks.json'): (self.repo / name).write_text('{broken')
        code, out, _ = self.start('--yes')
        self.assertEqual(code, 2, out)
        self.assertNotIn('Open this repo', out)
        self.assertIn('Until then, run ws brief here', out)

    def test_setup_with_no_working_assistant_does_not_offer_to_open_one(self):
        self.start_ok('--yes', '--assistants', 'codex')
        (self.repo / '.codex/hooks.json').write_text('{broken')
        code, out, _ = self.start('--yes')
        self.assertEqual(code, 2, out)
        self.assertNotIn('Open this repo', out)
        self.assertIn('Not set up: Codex (.codex/hooks.json); see the messages above. Until then, run ws brief here', out)

    def test_concurrent_checkpoint_is_not_cleared_during_setup(self):
        original = core.claim
        template = core.section((core.KIT / 'template/vault/Templates/Task.md').read_text(), 'Next action')
        def claim_then_checkpoint(root, task, worker):
            result = original(root, task, worker)
            core.checkpoint(root, task, 'ready', template)
            return result
        with mock.patch.object(core, 'claim', side_effect=claim_then_checkpoint):
            self.start_ok('--yes')
        record = core.task_read(core.find_root(), 'feature-synthetic', ['Next action'])
        self.assertEqual(record['sections']['Next action'], template)
        self.assertEqual(record['meta']['checkpoint_count'], '1')

    def test_detached_tracked_targets_and_workspace_collision_fail_before_writes(self):
        with mock.patch('ws.repo.subprocess.run', side_effect=subprocess.TimeoutExpired('git', 10)):
            self.assertEqual(self.start('--yes')[0], 2)
        self.assertFalse((self.repo / '.ws-start.json').exists())
        subprocess.run(['git', 'checkout', '-q', '--detach'], check=True)
        self.assertEqual(self.start('--yes')[0], 2); self.assertFalse((self.repo / '.ws-start.json').exists())
        subprocess.run(['git', 'checkout', '-q', 'feature/synthetic'], check=True)
        (self.repo / '.claude').mkdir(); (self.repo / '.claude/settings.local.json').write_text('{}'); subprocess.run(['git', 'add', '-f', '.claude/settings.local.json'], check=True)
        self.assertEqual(self.start('--yes')[0], 2); self.assertFalse((self.repo / '.ws-start.json').exists())
        self.assertFalse((self.home / '.ai-dev-workspace').exists())
        workspace = self.home / '.ai-dev-workspace/repo'; core.init(workspace, 'other', clients=[])
        original = (workspace / 'workspace.json').read_bytes()
        self.assertEqual(self.start('--yes')[0], 2); self.assertEqual((workspace / 'workspace.json').read_bytes(), original)

    def test_collision_names_a_safe_retry_and_preserves_existing_workspace(self):
        old = self.home / '.ai-dev-workspace/repo'
        old.mkdir(parents=True)
        sentinel = old / 'keep.txt'
        sentinel.write_bytes(b'Existing data!')
        code, _, err = self.start('--yes', '--assistants', 'claude')
        self.assertEqual(code, 2)
        retry = ['ws', 'start', '--assistants', 'claude', '--workspace', str(old.with_name('repo-2').resolve())]
        self.assertIn(repo_module.setup_command(retry).replace(os.sep, '/'), err)
        self.assertIn('repo-2', err)
        self.assertFalse((self.repo / '.ws-start.json').exists())
        self.assertEqual(sorted(p.name for p in old.iterdir()), ['keep.txt'])

        unusual = self.home / "owner's private memory"
        unusual.mkdir()
        preserved = unusual / 'keep.txt'
        preserved.write_bytes(b'Existing data!')
        retry = ['ws', 'start', '--assistants', 'claude', '--workspace', str(unusual.with_name(unusual.name + '-2').resolve())]
        for windows in (False, True):
            with self.subTest(windows=windows), mock.patch.object(core, 'WINDOWS', windows):
                code, _, err = self.start('--yes', '--assistants', 'claude', '--workspace', str(unusual))
                self.assertEqual(code, 2)
                expected = repo_module.setup_command(retry).replace(os.sep, '/')
                self.assertIn(expected, err)
                self.assertFalse((self.repo / '.ws-start.json').exists())
                self.assertEqual(preserved.read_bytes(), b'Existing data!')
                self.assertFalse(unusual.with_name(unusual.name + '-2').exists())

        alternative = self.home / 'new private memory'
        self.start_ok('--yes', '--assistants', 'claude', '--workspace', str(alternative))
        self.assertEqual(core.find_root(self.repo), alternative.resolve())
        self.assertEqual(sentinel.read_bytes(), b'Existing data!')
        self.assertEqual(sorted(p.name for p in old.iterdir()), ['keep.txt'])

    def test_powershell_command_doubles_every_quotation_mark_that_powershell_reads(self):
        with mock.patch.object(core, 'WINDOWS', True):
            for mark in "'\u2018\u2019\u201a\u201b":
                with self.subTest(mark=ascii(mark)):
                    self.assertEqual(repo_module.setup_command(['ws', 'start', '--workspace', f'x{mark}; calc; {mark}']),
                                     f"ws start --workspace 'x{mark * 2}; calc; {mark * 2}'")

    @unittest.skipUnless(shutil.which('powershell') or shutil.which('pwsh'), 'needs PowerShell')
    def test_powershell_itself_names_the_same_quotation_marks_and_reads_the_name_back(self):
        name = "x'\u2018\u2019\u201a\u201b; calc; '\u2019"
        with mock.patch.object(core, 'WINDOWS', True): quoted = repo_module.setup_command(['ws', 'start', '--workspace', name]).split(' --workspace ', 1)[1]
        script = ("$g = [Management.Automation.Language.CodeGeneration]; $found = foreach ($i in 1..65535) "
                  "{ if ($g::EscapeSingleQuotedStringContent([string][char]$i).Length -gt 1) { $i } }; "
                  f"'marks=' + ($found -join ','); $name = {quoted}; 'name=' + (([char[]]$name | ForEach-Object {{ [int]$_ }}) -join ',')")
        shell = shutil.which('powershell') or shutil.which('pwsh')
        run = subprocess.run([shell, '-NoLogo', '-NoProfile', '-NonInteractive', '-EncodedCommand', base64.b64encode(script.encode('utf-16-le')).decode()],
                             capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn('marks=39,8216,8217,8218,8219', run.stdout.split())
        self.assertIn('name=' + ','.join(str(ord(c)) for c in name), run.stdout.split())

    def test_workspace_override_and_undo_preserves_modified_local_file(self):
        workspace = self.home / 'private memory'
        self.assertEqual(self.start('--yes', '--workspace', str(workspace))[0], 0)
        local = self.repo / '.claude/rules/ai-dev-workspace.md'; local.write_text('User changed this file\n')
        self.assertEqual(self.start('--undo')[0], 2); self.assertEqual(local.read_text(), 'User changed this file\n')
        self.assertEqual(subprocess.check_output(['git', 'status', '--porcelain']), b'')

    def test_start_after_undo_that_kept_a_file_never_reports_already_set_up(self):
        self.start_ok('--yes')
        (self.repo / '.claude/rules/ai-dev-workspace.md').write_text('User changed this file\n')
        self.assertEqual(self.start('--undo')[0], 2)
        code, out, err = self.start('--yes')
        self.assertNotEqual(code, 0); self.assertIn('incomplete', err)
        (self.repo / '.claude/rules/ai-dev-workspace.md').unlink()
        self.start_ok('--undo')
        self.start_ok('--yes')
        self.assertEqual((self.repo / '.git/info/exclude').read_text().count('# ws:start:'), 1)

    def test_interrupted_setup_reports_partial_and_can_be_undone(self):
        with mock.patch('ws.repo.record_file', side_effect=OSError('fixture interrupted write')):
            self.assertEqual(self.start('--yes')[0], 2)
        code, output, _ = self.start('--yes')  # a rerun redoes the interrupted setup instead of stopping at Partial
        self.assertEqual(code, 0); self.assertIn('Set up:', output)
        self.assertTrue((self.repo / '.claude/settings.local.json').is_file())
        self.start_ok('--undo')
        self.assertEqual(subprocess.check_output(['git', 'status', '--porcelain']), b'')
        self.start_ok('--yes')

    def test_existing_codex_config_is_manual_and_never_read_or_written(self):
        config = self.repo / '.codex/config.toml'; config.parent.mkdir()
        original = b'not TOML: \xff'; config.write_bytes(original)
        code, output, preview = self.start('--yes')
        self.assertEqual(code, 0); self.assertIn('manual step pending', output)
        self.assertIn(config.resolve().as_posix(), preview); self.assertIn('[mcp_servers.ai-dev-workspace]', preview)
        self.assertEqual(config.read_bytes(), original)
        state = json.loads((self.repo / '.ws-start.json').read_text())
        self.assertEqual(state['codex_status'], 'manual step pending')
        self.assertNotIn('.codex/config.toml', state['files'])
        self.assertIn('manual step pending', cli.text_doctor(core.doctor(core.find_root())))
        self.assertIn('manual step pending', self.start('--yes')[1])
        self.start_ok('--undo'); self.assertEqual(config.read_bytes(), original)

    def test_old_setup_manual_status_requires_confirmation(self):
        config, _ = self.old_start(); config.write_bytes(b'not TOML')
        record = self.repo / '.ws-start.json'; before = record.read_bytes()
        with mock.patch('builtins.input', return_value='n') as ask: self.start()
        ask.assert_called_once(); self.assertEqual(record.read_bytes(), before)
        self.start('--dry-run'); self.assertEqual(record.read_bytes(), before)

    def test_existing_config_deleted_during_confirmation_stops_setup(self):
        config = self.repo / '.codex/config.toml'; config.parent.mkdir(); config.write_text('user config')
        def deleted(): config.unlink(); return 'y'
        with mock.patch('builtins.input', side_effect=deleted): self.assertEqual(self.start()[0], 2)
        self.assertFalse((self.repo / '.ws-start.json').exists())

    def test_new_codex_config_is_owned_and_undo_removes_it(self):
        self.start_ok('--yes')
        config = self.repo / '.codex/config.toml'; workspace = core.find_root()
        self.assertEqual(config.read_text(), core.codex_mcp_config(workspace))
        self.assertTrue(core.client_connected(workspace, 'codex'))
        self.assertFalse(config.with_name('config.toml.ws-backup').exists())
        self.start_ok('--undo'); self.assertFalse(config.exists())
        self.assertEqual(subprocess.check_output(['git', 'status', '--porcelain']), b'')

    def custom_codex(self, edit=lambda block: block, eol='\n'):
        """beta.6-style setup whose .codex/config.toml the user extended; `edit` may damage the ws block."""
        self.start_ok('--yes')
        config = self.repo / '.codex/config.toml'; block = core.codex_mcp_config(core.find_root())
        text = '# mine\n[mcp_servers.other]\ncommand = "other"\n\n' + edit(block) + '\n[profiles.fast]\nmodel = "x"\n'
        config.write_bytes(text.replace('\n', eol).encode('utf-8'))  # explicit bytes: same on every OS
        link = self.repo / '.ws-start.json'; state = json.loads(link.read_text()); state['kit_version'] = '0.1.0-beta.6'
        link.write_text(json.dumps(state)); return config, link, config.read_bytes()

    def test_customized_codex_config_with_current_ws_block_is_not_partial(self):
        config, link, before = self.custom_codex()
        code, _, err = self.start('--yes')
        self.assertEqual(code, 0, err)
        self.assertIn('.codex/config.toml: kept your customization; its ai-dev-workspace entry is current; nothing to do.', err)
        self.assertNotIn('Setup is incomplete', err)
        self.assertEqual(config.read_bytes(), before)
        self.assertEqual(json.loads(link.read_text())['kit_version'], core.kit_meta()['version'])
        self.start_ok('--yes')

    def assert_codex_pending(self, edit, eol='\n'):
        config, link, before = self.custom_codex(edit, eol)
        code, _, err = self.start('--yes')
        self.assertEqual(code, 2, err)
        self.assertEqual(config.read_bytes(), before)
        self.assertEqual(json.loads(link.read_text())['kit_version'], '0.1.0-beta.6')
        self.assertIn('.codex/config.toml: kept your edits', err); self.assertIn('ai-dev-workspace entry differs', err); self.assertIn('ws connect codex', err)
        self.assertNotIn('--undo', err); self.assertNotIn('Setup is incomplete', err)

    def test_customized_codex_config_with_crlf_line_endings_and_current_block_is_not_partial(self):
        config, link, before = self.custom_codex(eol='\r\n')
        self.assertIn(b'\r\n', before)
        code, _, err = self.start('--yes')
        self.assertEqual(code, 0, err)
        self.assertIn('kept your customization', err)
        self.assertEqual(config.read_bytes(), before)
        self.assertEqual(json.loads(link.read_text())['kit_version'], core.kit_meta()['version'])

    def test_customized_codex_config_with_crlf_and_edited_ws_block_stays_pending(self):
        self.assert_codex_pending(lambda b: b.replace('enabled = true', 'enabled = false'), '\r\n')

    def test_customized_codex_config_with_edited_ws_block_stays_pending(self):
        self.assert_codex_pending(lambda b: b.replace('enabled = true', 'enabled = false'))

    def test_customized_codex_config_with_extended_ws_block_stays_pending(self):
        self.assert_codex_pending(lambda b: b + 'startup_timeout_sec = 5\n')

    def test_customized_codex_config_without_ws_block_stays_pending(self):
        self.assert_codex_pending(lambda b: '')

    def test_customized_codex_config_with_duplicated_ws_block_stays_pending(self):
        self.assert_codex_pending(lambda b: b + '\n' + b)

    def test_missing_recorded_file_still_reports_incomplete_setup(self):
        self.start_ok('--yes')
        (self.repo / '.claude/rules/ai-dev-workspace.md').unlink()
        code, _, err = self.start('--yes')
        self.assertEqual(code, 2); self.assertIn('Setup is incomplete or local files changed; review them before using this recovery:', err)
        self.assertIn('ws start --undo', err); self.assertIn('ws start --workspace', err)

    def test_codex_write_installs_global_config_even_when_project_is_connected(self):
        self.start_ok('--yes')
        project = self.repo / '.codex/config.toml'
        self.assertTrue(project.is_file())
        with mock.patch.object(Path, 'home', return_value=self.home):
            result = core.connect(core.find_root(), 'codex', write=True)
            self.assertTrue(result['connected'])
            self.assertTrue((self.home / '.codex/config.toml').is_file())

    def test_codex_connection_parses_bracket_in_quoted_args(self):
        self.start_ok('--yes')
        workspace = core.find_root()
        server = dict(command='python3', args=['/tmp/a]b/server.py'])
        with mock.patch('ws.core.mcp_command', return_value=server):
            config = self.repo / '.codex/config.toml'
            config.write_text(core.codex_mcp_config(workspace))
            config.write_text(config.read_text().replace('args = ["/tmp/a]b/server.py"]', 'args = [\n  # fixture comment\n  "/tmp/a]b/server.py", # trailing comment\n]'))
            with mock.patch.object(Path, 'cwd', return_value=self.repo):
                self.assertTrue(core.client_connected(workspace, 'codex'))

    def test_codex_connection_accepts_indented_values_and_honors_indented_disable(self):
        self.start_ok('--yes')
        workspace = core.find_root(); config = self.repo / '.codex/config.toml'
        block = core.codex_mcp_config(workspace).replace('\nenabled', '\n  enabled').replace('\ncommand', '\n  command').replace('\nargs', '\n  args')
        config.write_text(block)
        with mock.patch.object(Path, 'cwd', return_value=self.repo):
            self.assertTrue(core.client_connected(workspace, 'codex'))
            config.write_text(block.replace('  enabled = true', '  enabled = false'))
            self.assertFalse(core.client_connected(workspace, 'codex'))

    def test_codex_connection_reads_quoted_field_names(self):
        self.start_ok('--yes')
        workspace = core.find_root(); config = self.repo / '.codex/config.toml'
        block = core.codex_mcp_config(workspace).replace('enabled = true', '"enabled" = true').replace('command =', '"command" =').replace('args =', '"args" =')
        config.write_text(block)
        with mock.patch.object(Path, 'cwd', return_value=self.repo):
            self.assertTrue(core.client_connected(workspace, 'codex'))
            config.write_text(block.replace('"enabled" = true', '"enabled" = false'))
            self.assertFalse(core.client_connected(workspace, 'codex'))

    def test_codex_connection_accepts_trailing_table_comment(self):
        self.start_ok('--yes')
        workspace = core.find_root(); config = self.repo / '.codex/config.toml'
        config.write_text(core.codex_mcp_config(workspace).replace(']\nenabled', '] # server table\nenabled'))
        with mock.patch.object(Path, 'cwd', return_value=self.repo):
            self.assertTrue(core.client_connected(workspace, 'codex'))

    def test_codex_connection_handles_indented_table_and_bounds_its_section(self):
        self.start_ok('--yes')
        workspace = core.find_root(); config = self.repo / '.codex/config.toml'
        block = core.codex_mcp_config(workspace).replace('[mcp_servers', '  [mcp_servers').replace('\nenabled', '\n  enabled').replace('\ncommand', '\n  command').replace('\nargs', '\n  args')
        config.write_text(block)
        with mock.patch.object(Path, 'cwd', return_value=self.repo):
            self.assertTrue(core.client_connected(workspace, 'codex'))
            server = core.mcp_command(workspace)
            config.write_text('  [mcp_servers.ai-dev-workspace]\n  enabled = true\n  [mcp_servers.other]\n  command = ' + json.dumps(server['command']) + '\n  args = ' + json.dumps(server['args']) + '\n')
            self.assertFalse(core.client_connected(workspace, 'codex'))

    def test_codex_config_keeps_non_bmp_path_as_valid_unicode(self):
        self.start_ok('--yes')
        workspace = core.find_root()
        server = dict(command='/tmp/🦄/python', args=['/tmp/🦄/server.py'])
        with mock.patch('ws.core.mcp_command', return_value=server):
            config = self.repo / '.codex/config.toml'
            config.write_text(core.codex_mcp_config(workspace))
            self.assertIn('🦄', config.read_text())
            with mock.patch.object(Path, 'cwd', return_value=self.repo):
                self.assertTrue(core.client_connected(workspace, 'codex'))

    def test_global_codex_write_refuses_disabled_quoted_workspace_table(self):
        self.start_ok('--yes')
        config = self.home / '.codex/config.toml'; config.parent.mkdir()
        config.write_text('["mcp_servers" . "ai-dev-workspace"]\nenabled = false\ncommand = "old"\nargs = []\n')
        before = config.read_bytes()
        with mock.patch.object(Path, 'cwd', return_value=self.repo):
            with self.assertRaisesRegex(core.WsError, 'already has a different workspace entry'):
                core._connect_config(core.find_root(), 'codex', write=True)
        self.assertEqual(config.read_bytes(), before)

    def test_global_codex_write_refuses_workspace_entry_in_parent_table(self):
        self.start_ok('--yes')
        config = self.home / '.codex/config.toml'; config.parent.mkdir()
        config.write_text('[mcp_servers]\nai-dev-workspace = { enabled = false, command = "old", args = [] }\n')
        before = config.read_bytes()
        with mock.patch.object(Path, 'cwd', return_value=self.repo):
            with self.assertRaisesRegex(core.WsError, 'already has a different workspace entry'):
                core._connect_config(core.find_root(), 'codex', write=True)
        self.assertEqual(config.read_bytes(), before)

    def test_project_codex_parent_entry_blocks_global_connected_fallback(self):
        self.start_ok('--yes')
        workspace = core.find_root(); project = self.repo / '.codex/config.toml'; project.parent.mkdir(exist_ok=True)
        project.write_text('[mcp_servers]\nai-dev-workspace = { enabled = false, command = "other", args = [] }\n')
        global_config = self.home / '.codex/config.toml'; global_config.parent.mkdir()
        global_config.write_text(core.codex_mcp_config(workspace))
        with mock.patch.object(Path, 'cwd', return_value=self.repo):
            self.assertFalse(core.client_connected(workspace, 'codex'))

    def test_global_codex_write_refuses_quoted_root_server_table(self):
        self.start_ok('--yes')
        config = self.home / '.codex/config.toml'; config.parent.mkdir()
        config.write_text('"mcp_servers" = { "ai-dev-workspace" = { enabled = false } }\n')
        before = config.read_bytes()
        with mock.patch.object(Path, 'cwd', return_value=self.repo):
            with self.assertRaisesRegex(core.WsError, 'already has a different workspace entry'):
                core._connect_config(core.find_root(), 'codex', write=True)
        self.assertEqual(config.read_bytes(), before)

    def test_global_codex_write_refuses_unicode_escaped_workspace_key(self):
        self.start_ok('--yes')
        config = self.home / '.codex/config.toml'; config.parent.mkdir()
        config.write_text('[mcp_servers."ai-dev-\\u0077orkspace"]\nenabled = false\ncommand = "old"\nargs = []\n')
        before = config.read_bytes()
        with mock.patch.object(Path, 'cwd', return_value=self.repo):
            with self.assertRaisesRegex(core.WsError, 'already has a different workspace entry'):
                core._connect_config(core.find_root(), 'codex', write=True)
        self.assertEqual(config.read_bytes(), before)

    def test_global_codex_write_finds_workspace_key_after_nested_array_value(self):
        self.start_ok('--yes')
        workspace = core.find_root(); config = self.home / '.codex/config.toml'; config.parent.mkdir()
        original = 'values = [\n  [1, 2],\n]\nmcp_servers.ai-dev-workspace.command = "other"\n'; config.write_text(original)
        with mock.patch.object(Path, 'cwd', return_value=self.repo):
            with self.assertRaisesRegex(core.WsError, 'already has a different workspace entry'):
                core._connect_config(workspace, 'codex', write=True)
        self.assertEqual(config.read_text(), original)

    def test_codex_connection_ignores_fake_table_in_multiline_string(self):
        workspace = self.home / 'ws'; core.init(workspace, 'fixture', repos=[str(self.repo)], clients=[])
        project = self.repo / '.codex/config.toml'; project.parent.mkdir(exist_ok=True)
        project.write_text('note = """\n[mcp_servers.ai-dev-workspace]\ncommand = "other"\nargs = []\n"""\n')
        global_config = self.home / '.codex/config.toml'; global_config.parent.mkdir()
        global_config.write_text(core.codex_mcp_config(workspace))
        with mock.patch.object(Path, 'cwd', return_value=self.repo): self.assertTrue(core.client_connected(workspace, 'codex'))

    def test_codex_connection_preserves_hash_in_literal_command_path(self):
        workspace = self.home / 'ws'; core.init(workspace, 'fixture', repos=[str(self.repo)], clients=[])
        server = {'command': 'tool#path', 'args': ['tool#path']}
        config = self.repo / '.codex/config.toml'; config.parent.mkdir(exist_ok=True)
        config.write_text("[mcp_servers.ai-dev-workspace]\ncommand = 'tool#path'\nargs = ['tool#path']\n")
        with mock.patch('ws.core.mcp_command', return_value=server), mock.patch.object(Path, 'cwd', return_value=self.repo):
            self.assertTrue(core.client_connected(workspace, 'codex'))

    def test_codex_client_connected_preserves_backslashes_in_toml_literal_strings(self):
        workspace = self.home / 'ws'; core.init(workspace, 'fixture', repos=[str(self.repo)], clients=[])
        server = {'command': r'C:\tmp\tool', 'args': [r'C:\tmp\tool']}
        config = self.repo / '.codex/config.toml'; config.parent.mkdir(exist_ok=True)
        config.write_text("[mcp_servers.ai-dev-workspace]\nenabled = true\ncommand = 'C:\\tmp\\tool'\nargs = ['C:\\tmp\\tool']\n")
        with mock.patch('ws.core.mcp_command', return_value=server), mock.patch.object(Path, 'cwd', return_value=self.repo):
            self.assertTrue(core.client_connected(workspace, 'codex'))

    def test_codex_client_connected_parses_literal_string_ending_in_backslash(self):
        workspace = self.home / 'ws'; core.init(workspace, 'fixture', repos=[str(self.repo)], clients=[])
        server = {'command': 'tool\\', 'args': ['tool\\']}
        config = self.repo / '.codex/config.toml'; config.parent.mkdir(exist_ok=True)
        config.write_text("[mcp_servers.ai-dev-workspace]\ncommand = 'tool\\'\nargs = ['tool\\']\n")
        with mock.patch('ws.core.mcp_command', return_value=server), mock.patch.object(Path, 'cwd', return_value=self.repo):
            self.assertTrue(core.client_connected(workspace, 'codex'))

    def test_codex_client_connected_rejects_invalid_enabled_value(self):
        self.start_ok('--yes')
        workspace = core.find_root(); server = core.mcp_command(workspace)
        config = self.repo / '.codex/config.toml'
        config.write_text(core.codex_mcp_config(workspace).replace('enabled = true', 'enabled = "false"'))
        with mock.patch.object(Path, 'cwd', return_value=self.repo): self.assertFalse(core.client_connected(workspace, 'codex'))

    def test_codex_client_connected_parses_final_enabled_scalar_without_newline(self):
        self.start_ok('--yes')
        workspace = core.find_root(); server = core.mcp_command(workspace)
        config = self.repo / '.codex/config.toml'
        config.write_text('[mcp_servers.ai-dev-workspace]\ncommand = ' + json.dumps(server['command']) + '\nargs = ' + json.dumps(server['args']) + '\nenabled = true')
        with mock.patch.object(Path, 'cwd', return_value=self.repo): self.assertTrue(core.client_connected(workspace, 'codex'))

    def test_global_codex_write_allows_server_key_inside_other_table(self):
        self.start_ok('--yes')
        workspace = core.find_root(); config = self.home / '.codex/config.toml'; config.parent.mkdir()
        original = '[other]\nmcp_servers = {}\n'; config.write_text(original)
        with mock.patch.object(Path, 'cwd', return_value=self.repo):
            result = core._connect_config(workspace, 'codex', write=True)
        self.assertTrue(result['connected'])
        self.assertIn('[mcp_servers.ai-dev-workspace]', config.read_text())
        self.assertEqual(config.with_name('config.toml.ws-backup').read_text(), original)

    def test_start_does_not_overwrite_config_created_during_confirmation(self):
        config = self.repo / '.codex/config.toml'
        def create_config():
            config.parent.mkdir(); config.write_text('model = "created during prompt"\n'); return 'y'
        with mock.patch('builtins.input', side_effect=create_config):
            self.assertEqual(self.start()[0], 2)
        self.assertEqual(config.read_text(), 'model = "created during prompt"\n')
        self.assertFalse((self.repo / '.ws-start.json').exists())

    def test_start_does_not_overwrite_record_created_during_confirmation(self):
        record = self.repo / '.ws-start.json'
        def create_record(): record.write_text('{"user": "keep"}\n'); return 'y'
        with mock.patch('builtins.input', side_effect=create_record): self.assertEqual(self.start()[0], 2)
        self.assertEqual(record.read_text(), '{"user": "keep"}\n')

    def old_start(self):
        self.start_ok('--yes')
        config = self.repo / '.codex/config.toml'; config.unlink(missing_ok=True)
        link = self.repo / '.ws-start.json'; state = json.loads(link.read_text()); state['files'].pop('.codex/config.toml', None)
        old = base64.b64decode(state['exclude_block']); block = old.replace(b'/.codex/config.toml\n', b'')
        exclude = Path(state['exclude']); exclude.write_bytes(exclude.read_bytes().replace(old, block))
        state['exclude_block'] = base64.b64encode(block).decode(); link.write_text(json.dumps(state))
        return config, exclude

    def test_codex_migration_refuses_tracked_start_record(self):
        self.old_start()
        link = self.repo / '.ws-start.json'
        subprocess.run(['git', 'add', '-f', '.ws-start.json'], check=True)
        before = link.read_bytes()
        self.assertEqual(self.start('--yes')[0], 2)
        self.assertEqual(link.read_bytes(), before)
        self.assertFalse((self.repo / '.codex/config.toml').exists())

    def test_codex_migration_preserves_record_edited_during_confirmation(self):
        self.old_start()
        link = self.repo / '.ws-start.json'
        def edit_record():
            state = json.loads(link.read_text()); state['concurrent_note'] = 'keep'; link.write_text(json.dumps(state)); return 'y'
        with mock.patch('builtins.input', side_effect=edit_record):
            self.assertEqual(self.start()[0], 2)
        self.assertEqual(json.loads(link.read_text())['concurrent_note'], 'keep')
        self.assertFalse((self.repo / '.codex/config.toml').exists())

    def test_start_rechecks_tracked_targets_after_confirmation(self):
        config = self.repo / '.codex/config.toml'; config.parent.mkdir()
        original = b'model = "fixture"\n'; config.write_bytes(original)
        def track_config():
            rule = self.repo / '.claude/rules/ai-dev-workspace.md'; rule.parent.mkdir(parents=True); rule.write_text('Tracked concurrently\n')
            subprocess.run(['git', 'add', '-f', str(rule)], check=True); return 'y'
        with mock.patch('builtins.input', side_effect=track_config):
            self.assertEqual(self.start()[0], 2)
        self.assertEqual(config.read_bytes(), original)
        self.assertFalse((self.repo / '.ws-start.json').exists())

    def test_existing_start_gets_codex_connection_after_one_confirm(self):
        config, _ = self.old_start()
        hooks = (self.repo / '.codex/hooks.json').read_bytes()
        with mock.patch('builtins.input', return_value='n') as ask: self.start_ok()
        ask.assert_called_once(); self.assertFalse(config.exists())
        with mock.patch('builtins.input', return_value='y') as ask: self.start_ok()
        ask.assert_called_once(); self.assertTrue(core.client_connected(core.find_root(), 'codex'))
        self.assertEqual((self.repo / '.codex/hooks.json').read_bytes(), hooks)
        self.start_ok('--undo'); self.assertEqual(subprocess.check_output(['git', 'status', '--porcelain']), b'')

    def test_codex_migration_undo_recovers_interrupted_exclusion_write(self):
        _, exclude = self.old_start(); write = core.atomic_write
        def interrupted(target, data):
            if Path(target).resolve() == exclude.resolve(): raise OSError('fixture interrupted exclude write')
            return write(target, data)
        with mock.patch('ws.repo.core.atomic_write', side_effect=interrupted): self.assertEqual(self.start('--yes')[0], 2)
        self.start_ok('--undo')
        self.assertEqual(subprocess.check_output(['git', 'status', '--porcelain']), b'')

    def test_new_start_undo_recovers_interrupted_exclusion_write(self):
        exclude = self.repo / '.git/info/exclude'; before = exclude.read_bytes(); write = core.atomic_write
        def interrupted(target, data):
            if Path(target).resolve() == exclude.resolve(): raise OSError('fixture interrupted first exclude write')
            return write(target, data)
        with mock.patch('ws.repo.core.atomic_write', side_effect=interrupted): self.assertEqual(self.start('--yes')[0], 2)
        self.start_ok('--undo'); self.assertEqual(exclude.read_bytes(), before)
        self.assertEqual(subprocess.check_output(['git', 'status', '--porcelain']), b'')

    def test_new_start_undo_recovers_when_partial_exclude_line_preexisted(self):
        exclude = self.repo / '.git/info/exclude'; before = b'/.ws-start.json\n'
        exclude.write_bytes(before); write = core.atomic_write
        def interrupted(target, data):
            if Path(target).resolve() == exclude.resolve():
                exclude.write_bytes(data[:data.find(b'/.claude/rules/')])
                raise OSError('fixture interrupted first exclude write')
            return write(target, data)
        with mock.patch('ws.repo.core.atomic_write', side_effect=interrupted): self.assertEqual(self.start('--yes')[0], 2)
        self.start_ok('--undo')
        self.assertEqual(exclude.read_bytes(), before)
        self.assertEqual(subprocess.check_output(['git', 'status', '--porcelain']), b'')

    def test_start_keeps_existing_tracked_codex_config_and_backup(self):
        config = self.repo / '.codex/config.toml'; config.parent.mkdir(); config.write_text('model="fixture"\n')
        backup = config.with_name('config.toml.ws-backup'); backup.write_text('Earlier backup\n')
        subprocess.run(['git', 'add', '.codex/config.toml'], check=True)
        self.start_ok('--yes')
        self.assertEqual(config.read_text(), 'model="fixture"\n'); self.assertEqual(backup.read_text(), 'Earlier backup\n')
        self.start_ok('--undo')
        self.assertEqual(config.read_text(), 'model="fixture"\n'); self.assertEqual(backup.read_text(), 'Earlier backup\n')

    def test_codex_start_refuses_project_config_symlink(self):
        target = self.repo / '.codex/config.toml'; target.parent.mkdir()
        outside = self.home / 'config.toml'; outside.write_text('model = "fixture"\n')
        target.symlink_to(outside)
        self.assertEqual(self.start('--yes')[0], 2)
        self.assertTrue(target.is_symlink())
        self.assertEqual(outside.read_text(), 'model = "fixture"\n')

    def test_migration_refuses_a_link_to_another_workspace(self):
        config, _ = self.old_start(); other = self.home / 'other'; core.init(other, 'other', clients=[])
        link = self.repo / '.ws-start.json'; state = json.loads(link.read_text()); state['workspace'] = str(other); link.write_text(json.dumps(state))
        self.assertEqual(self.start('--yes')[0], 2); self.assertFalse(config.exists()); self.assertEqual(core.task_list(other), [])

    def test_migration_keeps_a_config_created_after_confirmation(self):
        config, exclude = self.old_start(); write = core.atomic_write
        def edited(target, data):
            result = write(target, data)
            if Path(target).resolve() == exclude.resolve(): config.write_text('User edit\n')
            return result
        with mock.patch('ws.repo.core.atomic_write', side_effect=edited): self.assertEqual(self.start('--yes')[0], 2)
        self.assertEqual(config.read_text(), 'User edit\n')

    def test_detected_secondary_clients_share_confirmation_and_private_undo(self):
        detected = [dict(assistant=c, cli_available=True, apps=[]) for c in ('cursor', 'copilot', 'gemini')]
        with mock.patch('ws.setup.detect', return_value=detected), mock.patch('builtins.input', return_value='y') as ask:
            code, output, preview = self.start()
        ask.assert_called_once(); self.assertEqual(code, 0)
        self.assertIn('normally shared', preview); self.assertIn('local VS Code', preview)
        for name, event in (('.cursor/hooks.json', 'sessionStart'), ('.github/hooks/ws.json', 'SessionStart'), ('.gemini/settings.json', 'SessionStart')):
            hooks = json.loads((self.repo / name).read_text())['hooks']
            self.assertIn(event, hooks); self.assertIn(name, preview)
        for name in ('.cursor/mcp.json', '.vscode/mcp.json', '.github/copilot-instructions.md', '.cursor/rules/ws-current-task.mdc', 'GEMINI.md'):
            self.assertTrue((self.repo / name).exists()); self.assertIn(name, preview)
        self.assertTrue((self.repo / '.cursor/rules/ws-current-task.mdc').read_text().startswith('---\n'))
        self.assertEqual(subprocess.check_output(['git', 'status', '--porcelain']), b'')
        self.start_ok('--undo')
        self.assertEqual(subprocess.check_output(['git', 'status', '--porcelain']), b'')
        with mock.patch('ws.setup.detect', return_value=detected): self.assertEqual(self.start('--yes', '--undo', '--dry-run')[0], 2)

    def test_doctor_sees_claude_connected_in_a_started_repo(self):
        self.start_ok('--yes'); root = core.find_root()
        self.assertTrue(core.client_connected(root, 'claude'))
        self.assertTrue(core.doctor(root)['configured_clients']['claude'])
        self.assertFalse(core.client_connected(root, 'claude', global_only=True))  # ws connect still writes the workspace file
        (self.repo / '.mcp.json').write_text('{}')
        self.assertFalse(core.client_connected(root, 'claude'))  # recorded file no longer carries the entry
        (self.repo / '.mcp.json').unlink(); self.assertFalse(core.client_connected(root, 'claude'))
        record = self.repo / '.ws-start.json'; state = json.loads(record.read_text()); state['plugin'] = True
        record.write_text(json.dumps(state)); self.assertTrue(core.client_connected(root, 'claude'))  # the plugin brings the MCP server

    def test_global_codex_connection_skips_manual_paste_and_project_creation(self):
        config = self.repo / '.codex/config.toml'; config.parent.mkdir(); original = b'not TOML: \xff'; config.write_bytes(original)
        self.start_ok('--yes'); root = core.find_root()
        global_config = self.home / '.codex/config.toml'; global_config.parent.mkdir()
        global_config.write_text(core.codex_mcp_config(root)); global_before = global_config.read_bytes()
        code, output, preview = self.start('--yes')
        self.assertEqual(code, 0); self.assertIn('configured via global config', output)
        self.assertNotIn('manual step pending', output + preview); self.assertNotIn('[mcp_servers', preview)
        report = core.doctor(root); self.assertTrue(report['configured_clients']['codex'])
        self.assertEqual(report['codex_manual_pending'], []); self.assertNotIn('manual step pending', cli.text_doctor(report))
        self.assertEqual(config.read_bytes(), original); self.start_ok('--undo')
        config.unlink(); code, output, preview = self.start('--yes')
        self.assertEqual(code, 0); self.assertIn('configured via global config', output); self.assertFalse(config.exists())
        self.assertEqual(global_config.read_bytes(), global_before)
        global_config.unlink(); config.write_text(core.codex_mcp_config(root))
        self.assertTrue(core.client_connected(root, 'codex'))
        config.unlink(); self.start_ok('--undo')
