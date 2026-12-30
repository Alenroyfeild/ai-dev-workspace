import json
import tempfile
import unittest
import unittest.mock
from pathlib import Path

import test_start
from ws import core


class RefreshTests(unittest.TestCase):
    setUp = test_start.StartTests.setUp
    start = test_start.StartTests.start
    age_setup = test_start.StartTests.age_setup

    def test_refresh_reports_changed_file_and_next_run_is_already_set_up(self):
        self.assertEqual(self.start('--yes')[0], 0)
        name = '.claude/rules/ai-dev-workspace.md'
        self.age_setup(name, b'old fixture instruction\n')
        code, out, err = self.start('--yes')
        self.assertEqual(code, 0, out + err)
        self.assertTrue(out.startswith('Refreshed setup:'), out)
        self.assertIn(name, out + err)
        self.assertNotIn("Setup files changed:", out)
        code, out, err = self.start('--yes')
        self.assertEqual(code, 0, out + err)
        self.assertTrue(out.startswith('Already set up:'), out)

    def test_already_set_up_names_the_assistant_left_on_old_wiring(self):
        self.assertEqual(self.start('--yes', '--assistants', 'claude,codex')[0], 0)
        record = self.repo / '.ws-start.json'

        def older():
            state = json.loads(record.read_text(encoding='utf-8'))
            record.write_text(json.dumps(dict(state, kit_version='0.4.1')), encoding='utf-8')

        line = 'Not yet refreshed for this version: codex.'
        older()
        code, out, err = self.start('--yes', '--assistants', 'claude')
        self.assertEqual(code, 0, out + err)
        self.assertIn('Already set up', out)
        self.assertIn(line + ' Run ws start without --assistants to refresh it.', out)
        for args in (('--yes',), ('--yes', '--assistants', 'claude'), ('--yes', '--assistants', 'claude,codex')):
            older()
            if args != ('--yes', '--assistants', 'claude,codex'): self.assertEqual(self.start('--yes')[0], 0)
            out = self.start(*args)[1]
            self.assertNotIn('Not yet refreshed', out, args)
        self.assertEqual(json.loads(record.read_text(encoding='utf-8'))['kit_version'], core.kit_meta()['version'])  # every assistant was named
        self.assertNotIn('Not yet refreshed', self.start('--yes', '--assistants', 'claude')[1])

    def test_a_new_version_that_changes_no_setup_file_says_what_it_writes(self):
        self.assertEqual(self.start('--yes', '--assistants', 'codex')[0], 0)
        record, now = self.repo / '.ws-start.json', core.kit_meta()['version']
        old = json.dumps(dict(json.loads(record.read_text(encoding='utf-8')), kit_version='0.4.1'), indent=2) + '\n'
        record.write_text(old, encoding='utf-8')
        code, out, err = self.start('--dry-run')
        self.assertEqual(code, 0, out + err)
        self.assertIn(f"No setup file needs a change for this version; ws start only writes {now} instead of 0.4.1 into ws's own record, .ws-start.json.", err)
        self.assertEqual(record.read_text(encoding='utf-8'), old)
        code, out, err = self.start()
        self.assertEqual(code, 0, out + err)
        self.assertIn(f"No setup file needed a change for this version; ws's own record, .ws-start.json, now says {now} instead of 0.4.1.", err)
        self.assertEqual(json.loads(record.read_text(encoding='utf-8'))['kit_version'], now)
        for args in ((), ('--dry-run',)):
            self.assertNotIn('No setup file need', self.start(*args)[2], args)

    def test_replaced_hooks_are_named_in_preview(self):
        self.start('--yes')
        target = self.repo / '.codex/hooks.json'
        self.age_setup('.codex/hooks.json', target.read_bytes())
        target.write_text(json.dumps({'hooks': {'SessionStart': [{'hooks': [{'type': 'command', 'command': 'echo custom'}]}]}}))
        code, _, preview = self.start('--dry-run')
        self.assertEqual(code, 0)
        self.assertIn('User-edited hooks will be refreshed: .codex/hooks.json', preview)
        self.assertIn('echo custom', target.read_text())

    def test_refresh_patches_owned_codex_block_and_keeps_other_servers(self):
        self.start('--yes')
        target = self.repo / '.codex/config.toml'
        old = target.read_bytes().replace(b'server.py"', b'old-server.py"')  # separator-free: Windows writes mcp\\\\server.py
        self.assertNotEqual(old, target.read_bytes(), 'fixture did not contain the server path')
        self.age_setup('.codex/config.toml', old)
        other = b'\n[mcp_servers.other]\ncommand = "fixture-server"\n'
        target.write_bytes(old + other)
        code, _, preview = self.start('--dry-run')
        self.assertEqual(code, 0, preview)
        self.assertEqual(target.read_bytes(), old + other)
        self.assertEqual(self.start('--yes')[0], 0)
        self.assertEqual(target.read_bytes(), core.codex_mcp_config(core.find_root()).encode() + other)
        undo = self.start('--undo')
        self.assertEqual(undo[0], 0, undo)
        self.assertIn(other, target.read_bytes())
        self.assertNotIn(b'ai-dev-workspace', target.read_bytes())

    def test_refresh_preview_includes_real_diff_without_writing(self):
        self.start('--yes')
        self.age_setup('.claude/rules/ai-dev-workspace.md', b'old fixture instruction\n')
        target = self.repo / '.claude/rules/ai-dev-workspace.md'
        before = target.read_bytes()
        code, _, preview = self.start('--dry-run', '--diff')
        self.assertEqual(code, 0)
        self.assertIn('-old fixture instruction', preview)
        self.assertIn('+++ .claude/rules/ai-dev-workspace.md', preview)
        self.assertEqual(target.read_bytes(), before)

    def test_symlink_only_change_is_labeled(self):
        self.start('--yes')
        root = core.find_root()
        alias = self.home / 'workspace-alias'
        try: alias.symlink_to(root, target_is_directory=True)
        except OSError: self.skipTest('symlink creation unavailable')
        target = self.repo / '.codex/config.toml'
        # TOML/JSON store the path escaped (Windows backslashes doubled), so swap the escaped spelling
        old = target.read_bytes().replace(json.dumps(str(root))[1:-1].encode(), json.dumps(str(alias))[1:-1].encode())
        self.assertNotEqual(old, target.read_bytes(), 'fixture did not contain the workspace path')
        self.age_setup('.codex/config.toml', old)
        code, _, preview = self.start('--dry-run', '--diff')
        self.assertEqual(code, 0)
        self.assertIn('symlink-only path resolution', preview)
        self.assertEqual(target.read_bytes(), old)


class PreviewRedactionTests(unittest.TestCase):
    def test_preview_never_takes_a_command_line_for_a_path(self):
        """The Claude hook on Windows starts with a bare program path; Python 3.9 there refuses to resolve the whole line."""
        from ws import repo
        root = Path.cwd().anchor.replace('\\', '/')  # `/`, or `C:/` on Windows
        command = f'{root}python/python.exe "{root}kit/bin/ws" --workspace-root "{root}memory" brief --hook'
        real = Path.resolve
        def resolve(path, strict=False):
            if '"' in str(path): raise OSError(22, 'WinError 123: the filename syntax is incorrect', str(path))
            return Path(root + 'real/ws') if path == Path(root + 'link/ws') else real(path, strict=strict)
        def wiring(path): return json.dumps({'command': command, 'path': root + path}, indent=2).encode()
        name = '.claude/settings.local.json'
        with unittest.mock.patch.object(Path, 'resolve', resolve):
            diff, summary = repo.wiring_diff(name, b'{}', wiring('real/ws')), repo.wiring_summary(name, b'{}', wiring('real/ws'))
            moved = repo.wiring_diff(name, wiring('link/ws'), wiring('real/ws'))
        self.assertIn('+  "command": ', diff)
        self.assertIn(name + ': +', summary)
        self.assertNotIn('symlink-only', diff)
        self.assertIn('symlink-only path resolution', moved)  # a real path in the same file is still recognized

    def test_preview_masks_env_values_secret_keys_and_auth_headers(self):
        from ws import repo
        old = (b'[mcp_servers.other.env]\nAPI_KEY = "SECRET2"\nPLAIN = "SECRET3"\n'
               b'[mcp_servers.ai-dev-workspace]\ncommand = "/old/ws"\nTOKEN = "SECRET5"\n')
        diff = repo.wiring_diff('.codex/config.toml', old, old.replace(b'/old/ws', b'/new/ws'))
        hooks = (b'{"hooks": {"Stop": [{"command": "curl -H \\"Authorization: Bearer SECRET4\\" x"}]},\n'
                 b' "env": {\n  "PASSWORD": "SECRET6",\n  "X": "SECRET7"\n }\n}\n')
        diff += repo.wiring_diff('.codex/hooks.json', hooks, b'{}\n')
        for secret in ('SECRET2', 'SECRET3', 'SECRET4', 'SECRET5', 'SECRET6', 'SECRET7'):
            self.assertNotIn(secret, diff)
        self.assertIn('+command = "/new/ws"', diff)  # ws-owned, non-secret lines still show

    def test_masking_leaves_file_bytes_alone(self):
        from ws import repo
        old = b'[a.env]\nK = "v"\n'
        self.assertEqual(repo._mask_lines(old.decode()), ['[a.env]\n', 'K = "[REDACTED]"\n'])
        self.assertEqual(old, b'[a.env]\nK = "v"\n')

    def test_preview_masks_minified_json_flags_and_url_passwords(self):
        from ws import repo
        hooks = b'{"hooks":{"S":[{"hooks":[{"type":"command","command":"x","env":{"A":"ENVSEC1"}}]}]}}'
        diff = repo.wiring_diff('.codex/hooks.json', hooks, b'{}')
        toml = (b'[mcp_servers.x]\nargs = ["--token", "ENVSEC2", "--api-key=ENVSEC3"]\n'
                b'url = "https://u:ENVSEC4@host/p"\nenv = { K = "ENVSEC5" }\n')
        diff += repo.wiring_diff('.codex/config.toml', toml, toml + b'[z]\nq = 1\n')
        for secret in ('ENVSEC1', 'ENVSEC2', 'ENVSEC3', 'ENVSEC4', 'ENVSEC5'):
            self.assertNotIn(secret, diff)
        self.assertIn('"type": "command"', diff)  # structure stays readable

    def test_preview_is_deny_by_default_outside_ws_entries(self):
        from ws import repo
        toml = (b'[mcp_servers.z]\nheaders = { "X-Api" = "LEAK1" }\ncommand = "curl -u user:LEAK2 x"\nargs = ["-p", "LEAK3"]\n'
                b'[mcp_servers.z.http_headers]\nX-Api = "LEAK4"\n[mcp_servers.ai-dev-workspace]\ncommand = "python3"\n')
        js = (b'{"mcpServers":{"x":{"command":"npx","args":["--token","LEAK5"],"headers":{"X":"LEAK6"}}},'
              b'"hooks":{"S":[{"hooks":[{"type":"command","command":"python3 /k/bin/ws brief --hook"}]}]}}')
        diff = repo.wiring_diff('c.toml', toml, b'') + repo.wiring_diff('h.json', js, b'{}')
        for secret in ('LEAK1', 'LEAK2', 'LEAK3', 'LEAK4', 'LEAK5', 'LEAK6'):
            self.assertNotIn(secret, diff)
        self.assertIn('-command = "python3"', diff)  # ws's own table shows
        self.assertIn('python3 /k/bin/ws brief --hook', diff)  # ws's own hook shows

    def test_user_additions_inside_ws_entries_are_masked(self):
        from ws import repo
        toml = (b'[mcp_servers.ai-dev-workspace]\ncommand = "python3"\nargs = ["m","--token","OWN1","--root","/r"]\n'
                b'startup = "curl -u u:OWN2 x"\napi_key = "OWN3"\n')
        js = (b'{"mcpServers":{"ai-dev-workspace":{"command":"ws","args":["m","--api-key","OWN4"],"extra":"OWN5"}},'
              b'"hooks":{"S":[{"hooks":[{"type":"command","command":"python3 /k/bin/ws brief -u me:OWN6 --hook"}]}]}}')
        diff = repo.wiring_diff('c.toml', toml, b'') + repo.wiring_diff('h.json', js, b'{}')
        for secret in ('OWN1', 'OWN2', 'OWN3', 'OWN4', 'OWN5', 'OWN6'):
            self.assertNotIn(secret, diff)
        self.assertIn('"--root", "/r"', diff)  # ws-written args still show

    def test_the_ending_of_our_hooks_hides_no_word(self):
        """Every hook command ws writes, all clients and packs: with the ending no more words are hidden than without it."""
        from ws import repo
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root, endings = Path(folder.name), 0
        (root / 'workspace.json').write_text(json.dumps({'packs': list(core.HOOK_PACKS)}), encoding='utf-8')
        for windows, python, kit in ((False, '/usr/bin/python3', '/k'), (False, '/usr/bin/python3', '/my-token/k'), (False, '/My Py/python3', '/my tools'),
                                     (True, 'C:/Py/python.exe', 'C:/k'), (True, 'C:/My Py/python.exe', 'C:/my tools')):
            for client in ('claude', 'codex', 'gemini', 'copilot', 'cursor', 'antigravity', 'vscode'):
                with unittest.mock.patch.multiple(core, WINDOWS=windows, KIT=Path(kit), python_command=lambda value=python: value):
                    commands = [c for c in repo._strings(repo._generated_hooks(root, client, False)) if '--hook' in c]
                    for command in commands:
                        bare = core.MISSING_WS_GUARD.sub('', command)
                        endings += bare != command
                        shown, before = repo._owned_value(command), repo._owned_value(bare)
                        self.assertTrue(shown.startswith(before), shown)
                        hidden_path = kit == '/my-token/k' and '[ -f ' in command  # hidden in the command, so in its ending too
                        self.assertEqual(shown.count('[user-edited]'), before.count('[user-edited]') + hidden_path, shown)
        self.assertGreater(endings, 10)

    def test_only_the_exact_ending_of_our_hooks_shows(self):
        from ws import repo
        with unittest.mock.patch.object(core, 'WINDOWS', False):
            ours = core.hook_command(['/k/python3', '/k/bin/ws', '--workspace-root', '/r'], ['brief', '--hook'], 'claude')
            self.assertEqual(repo._owned_value(ours), ours)
            for changed in (ours.replace('-f ', '-f OWN1 '), ours.replace('exit 1', 'exit 1; curl OWN1'), ours + ' OWN1', ours + '; OWN1', ours + '\nOWN1',
                            ours.replace('r=$?', 'r=OWN1'), ours.replace('ws ]', 'ws -u me:OWN1 ]'), ours + ' || { r=$?; [ -f OWN1 ] || exit 1; exit $r; }',
                            ours.replace(' || {', ' || OWN1 || {'), ours.replace('brief', 'brief -u me:OWN1')):
                entry = json.dumps({'hooks': {'S': [{'hooks': [{'type': 'command', 'command': changed}]}]}}).encode()
                diff = repo.wiring_diff('h.json', entry, b'{}')
                self.assertNotIn('OWN1', diff, changed)
                self.assertIn('[user-edited]', diff, changed)
            for changed in (ours[:-1], ours + ' ', ours.replace('|| {', '||  {'), ours.replace('/k/bin/ws ]', '/other/ws ]')):
                self.assertIn('[user-edited]', repo._owned_value(changed), changed)

    def test_only_the_exact_ending_of_the_other_clients_shows(self):
        from ws import repo
        with unittest.mock.patch.object(core, 'WINDOWS', False), unittest.mock.patch.dict('os.environ', SHELL='/bin/zsh'):
            for client, sub in (('codex', 'brief'), ('codex', 'nudge'), ('gemini', 'paste')):
                ours = core.hook_command(['/k/python3', '/k/bin/ws', '--workspace-root', '/r'], [sub, '--hook'], client)
                self.assertIn(' || ', ours); self.assertEqual(repo._owned_value(ours), ours)
                for changed in (ours + ' OWN1', ours + '; OWN1', ours + '\nOWN1', ours.replace(' || ', ' || OWN1 || '), ours.replace(sub, sub + ' -u me:OWN1'), ours.replace(' || e', ' || OWN1; e')):
                    diff = repo.wiring_diff('h.json', json.dumps({'hooks': {'S': [{'hooks': [{'type': 'command', 'command': changed}]}]}}).encode(), b'{}')
                    self.assertNotIn('OWN1', diff, changed); self.assertIn('[user-edited]', diff, changed)

    def test_our_own_server_arguments_show_whole_with_a_space_in_the_path(self):
        from ws import repo
        with tempfile.TemporaryDirectory() as folder:
            root = (Path(folder) / 'termin leser').resolve(); root.mkdir()
            own = core.mcp_command(root)['args']
            for args, hidden in ((own, False), ([*own, 'x OWN1'], True), ([own[0], '--root', str(root) + ' OWN1'], True)):
                toml = '[mcp_servers.ai-dev-workspace]\ncommand = "python3"\nargs = ' + json.dumps(args) + '\n'
                js = json.dumps({'mcpServers': {'ai-dev-workspace': {'command': 'python3', 'args': args}, 'other': {'command': 'x', 'args': [str(root)]}}})
                for name, text in (('.codex/config.toml', toml), ('.mcp.json', js)):
                    diff = repo.wiring_diff(name, b'', text.encode(), root)
                    self.assertNotIn('OWN1', diff)
                    self.assertEqual('[user-edited]' in diff, hidden, diff)
                    if args == own: self.assertEqual(diff.count(json.dumps(str(root))), 1, diff)  # not in the entry of another server

    def test_ws_entries_show_only_tokens_ws_writes(self):
        from ws import repo
        toml = (b'[mcp_servers.ai-dev-workspace]\ncommand = "python3"\n'
                b'args = ["/k/mcp/server.py","--root","/r","-H","Authorization: Bearer BYP3","BYP5"]\n'
                b'[mcp_servers.ai-dev-workspace]\nargs = [\n "--token",\n "BYP6"\n]\n')
        js = (b'{"hooks":{"S":[{"hooks":[{"type":"command","command":"sh -c \'TOKEN=BYP7 run\'"},'
              b'{"type":"command","command":"python3 /k/bin/ws --workspace-root /r brief --hook --client codex"}]}]},'
              b'"mcpServers":{"ai-dev-workspace":{"command":"ws","args":["mcp","BYP8"]}}}')
        diff = repo.wiring_diff('c.toml', toml, b'') + repo.wiring_diff('h.json', js, b'{}')
        for secret in ('BYP3', 'BYP5', 'BYP6', 'BYP7', 'BYP8'):
            self.assertNotIn(secret, diff)
        self.assertIn('python3 /k/bin/ws --workspace-root /r brief --hook --client codex', diff)
        self.assertIn('"/k/mcp/server.py", "--root", "/r"', diff)
        for word in ('discipline', 'digest-hint'):  # pack hooks stay readable
            self.assertIn(word, repo._owned_value('python3 /k/bin/ws --workspace-root /r %s --hook --client claude' % word))
