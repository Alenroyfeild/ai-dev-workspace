"""ws start and ws doctor check the hook files setup writes, and a rerun repairs them (0.4.0 setup truthfulness)."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from ws import cli, repo as repo_module
from testutil import seeded_repo

CODEX, CLAUDE = '.codex/hooks.json', '.claude/settings.local.json'


class StartRepairTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / 'home'; self.home.mkdir()
        self.repo = Path(self.tmp.name) / 'repo'; self.repo.mkdir()
        patch = mock.patch.dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home), CODEX_HOME=str(self.home / '.codex'), WS_OFFLINE='1')
        patch.start(); self.addCleanup(patch.stop)
        seeded_repo(self.repo, 'feature/synthetic', {'AGENTS.md': 'User rules remain.\n'})
        self.old = Path.cwd(); os.chdir(self.repo); self.addCleanup(os.chdir, self.old)
        detection = mock.patch('ws.setup.detect', return_value=[]); detection.start(); self.addCleanup(detection.stop)
        real = __import__('shutil').which  # the assistant CLIs are found on every host, so output never depends on what is installed
        found = mock.patch('ws.core.shutil.which', side_effect=lambda name, *a, **k: '/fixture/bin/' + name if name in ('claude', 'codex') else real(name, *a, **k))
        found.start(); self.addCleanup(found.stop)

    def run_ws(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): code = cli.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def start(self, *args): return self.run_ws('start', '--yes', *args)

    def doctor(self):
        code, out, err = self.run_ws('doctor', '--json')
        return code, json.loads(out)

    def verdict(self):
        return self.run_ws('doctor', '--text')[1].splitlines()[0]

    def hook_states(self):
        return {(i['client']): i['state'] for i in self.doctor()[1]['repo_hook_files']}

    @staticmethod
    def ws_hooks(node):
        """The ws-generated hook commands inside parsed JSON, found with ws's own detector (no path or launcher text assumed)."""
        if isinstance(node, dict): return ([node['command']] if repo_module._is_ws_hook(node) else []) + [c for v in node.values() for c in StartRepairTests.ws_hooks(v)]
        if isinstance(node, list): return [c for v in node for c in StartRepairTests.ws_hooks(v)]
        return []

    def full(self):
        code, out, err = self.start('--assistants', 'claude,codex'); self.assertEqual(code, 0, out + err)

    # ---- doctor (dot1)
    def test_doctor_healthy_reports_ok_files(self):
        self.full()
        self.assertEqual(self.hook_states(), {'claude': 'ok', 'codex': 'ok'})
        self.assertEqual(self.verdict(), 'OK: workspace valid; Claude configured; Codex configured')

    def test_doctor_flags_missing_corrupt_and_unwired_hook_files(self):
        self.full()
        for name, client, label in ((CODEX, 'codex', 'Codex'), (CLAUDE, 'claude', 'Claude')):
            original = (self.repo / name).read_bytes()
            for how, state, content in (('removed', 'missing', None), ('corrupt', 'unreadable', b'{'), ('emptied', 'unwired', b'{}')):
                with self.subTest(name=name, how=how):
                    if content is None: (self.repo / name).unlink()
                    else: (self.repo / name).write_bytes(content)
                    self.assertEqual(self.hook_states()[client], state)
                    line = self.verdict()
                    self.assertTrue(line.startswith('Needs attention:'), line)
                    self.assertIn(name, line); self.assertIn(label, line)
                    self.assertNotIn(label + ' configured', line)
                    self.assertEqual(self.doctor()[0], 0)
                    (self.repo / name).write_bytes(original)
        self.assertEqual(self.verdict(), 'OK: workspace valid; Claude configured; Codex configured')

    def test_doctor_and_status_versions_name_an_unfinished_undo(self):
        self.full()
        rule = self.repo / '.claude/rules/ai-dev-workspace.md'
        ours = rule.read_bytes()
        rule.write_bytes(ours + b'my own note\n')
        self.assertEqual(self.run_ws('start', '--undo', '--yes')[0], 2)
        row = json.loads(self.run_ws('status', '--versions', '--json')[1])['repos'][0]
        self.assertEqual((row['state'], row['next']), ('undo_unfinished', 'ws start --undo'))
        self.assertIn('undo unfinished', self.run_ws('status', '--versions', '--text')[1])
        line = self.verdict()
        self.assertIn('undo is unfinished', line); self.assertIn('`ws start --undo`', line); self.assertNotIn('--no-import', line)
        self.assertIn('Undo unfinished', self.run_ws('doctor', '--text')[1])
        rule.write_bytes(ours)
        self.assertEqual(self.run_ws('start', '--undo', '--yes')[0], 0)
        self.assertNotIn('unfinished', self.verdict())

    def test_doctor_names_an_interrupted_setup_like_status_versions(self):
        self.full()
        record = self.repo / '.ws-start.json'
        state = json.loads(record.read_text(encoding='utf-8'))
        state['complete'] = False  # killed between the last file and the finished mark
        record.write_text(json.dumps(state), encoding='utf-8')
        row = json.loads(self.run_ws('status', '--versions', '--json')[1])['repos'][0]
        self.assertEqual(row['state'], 'interrupted')
        line = self.verdict()
        self.assertTrue(line.startswith('Needs attention:'), line)
        self.assertIn('interrupted', line); self.assertIn(row['next'], line)
        (self.repo / CODEX).unlink()  # the interruption explains the missing file, so it is still named first
        self.assertIn('interrupted', self.verdict())
        self.assertIn(row['next'], self.run_ws('doctor', '--text')[1])
        self.assertEqual(self.run_ws('start', '--yes', '--no-import')[0], 0)
        self.assertEqual(self.verdict(), 'OK: workspace valid; Claude configured; Codex configured')

    def test_doctor_next_step_restores_the_file(self):
        self.full()
        (self.repo / CODEX).unlink()
        line = self.verdict()
        self.assertIn('ws start --yes --assistants claude,codex', line)
        self.start('--assistants', 'claude,codex')
        self.assertEqual(self.verdict(), 'OK: workspace valid; Claude configured; Codex configured')

    def test_doctor_claude_in_plugin_mode_is_not_flagged(self):
        settings = self.home / '.claude/settings.json'; settings.parent.mkdir()
        settings.write_text(json.dumps({'enabledPlugins': {repo_module.PLUGIN: True}}))
        self.full()
        self.assertFalse((self.repo / CLAUDE).exists())  # the plugin brings Claude's hooks
        self.assertNotIn('claude', self.hook_states())
        self.assertEqual(self.hook_states(), {'codex': 'ok'})
        self.assertTrue(self.verdict().startswith('OK'), self.verdict())
        (self.repo / CODEX).unlink()
        self.assertTrue(self.verdict().startswith('Needs attention: Codex hook file'))

    # ---- start repair (dot2 A-D)
    def test_rerun_restores_a_removed_hook_file_and_keeps_user_content(self):
        self.full()
        data = {'mine': 1, 'hooks': {'Stop': [{'hooks': [{'type': 'command', 'command': 'echo mine'}]}]}}  # the user's own entry; ws entries are gone
        (self.repo / CODEX).write_text(json.dumps(data))
        self.assertEqual(self.hook_states()['codex'], 'unwired')
        code, out, err = self.start()
        self.assertEqual(code, 0, out + err)
        self.assertRegex(out, r'Codex: (?:configured|setup saved; verify in a fresh Codex session\.)')
        restored = json.loads((self.repo / CODEX).read_text())
        self.assertEqual(restored['mine'], 1)
        self.assertIn('echo mine', json.dumps(restored)); self.assertTrue(self.ws_hooks(restored))
        self.assertEqual(self.hook_states()['codex'], 'ok')
        self.assertEqual(self.run_ws('start', '--undo', '--yes')[0], 0)
        self.assertFalse((self.repo / '.ws-start.json').exists())
        left = (self.repo / CODEX).read_text(); self.assertIn('echo mine', left); self.assertEqual(self.ws_hooks(json.loads(left)), [])  # undo removes ws's entries, not the user's

    def test_rerun_after_removed_file_is_scenario_d(self):
        self.full()
        (self.repo / CODEX).unlink()
        code, out, err = self.start()
        self.assertEqual(code, 0, out + err)
        self.assertTrue(out.startswith('Refreshed setup:'), out)
        self.assertTrue((self.repo / CODEX).is_file()); self.assertEqual(self.hook_states(), {'claude': 'ok', 'codex': 'ok'})

    def test_rerun_after_interrupted_first_setup_matches_a_clean_run(self):  # scenario C
        (self.repo / '.claude').write_text('blocker')
        code, out, err = self.start('--assistants', 'claude')
        self.assertEqual(code, 2, out + err)
        (self.repo / '.claude').unlink()
        code, out, err = self.start('--assistants', 'claude,codex')
        self.assertEqual(code, 0, out + err)
        self.assertNotIn('manual step pending', out); self.assertNotIn('Partial', out)
        self.assertIn('Claude: configured', out); self.assertRegex(out, r'Codex: (?:configured|setup saved; verify in a fresh Codex session\.)')
        self.assertTrue((self.repo / CLAUDE).is_file()); self.assertTrue((self.repo / CODEX).is_file()); self.assertTrue((self.repo / '.codex/config.toml').is_file())
        self.assertEqual(self.hook_states(), {'claude': 'ok', 'codex': 'ok'})
        self.assertEqual(self.verdict(), 'OK: workspace valid; Claude configured; Codex configured')
        again = self.start('--assistants', 'claude,codex')
        self.assertEqual(again[0], 0); self.assertTrue(again[1].startswith('Already set up'))

    def test_rerun_after_blocked_codex_step_finishes_like_a_clean_run(self):  # scenario B
        self.start('--assistants', 'claude')
        (self.repo / '.codex').write_text('blocker')
        self.assertNotEqual(self.start('--assistants', 'claude,codex')[0], 0)
        (self.repo / '.codex').unlink()
        code, out, err = self.start('--assistants', 'claude,codex')
        self.assertEqual(code, 0, out + err)
        self.assertNotIn('manual step pending', out)
        self.assertRegex(out, r'Codex: (?:configured|setup saved; verify in a fresh Codex session\.)')
        self.assertTrue((self.repo / CODEX).is_file()); self.assertTrue((self.repo / '.codex/config.toml').is_file())
        self.assertEqual(self.hook_states(), {'claude': 'ok', 'codex': 'ok'})

    def test_corrupt_hook_file_is_never_overwritten(self):
        self.full()
        (self.repo / CODEX).write_text('{')
        code, out, err = self.start()
        self.assertNotEqual(code, 0)
        self.assertEqual((self.repo / CODEX).read_text(), '{')
        self.assertIn(CODEX, err); self.assertNotRegex(out, r'Codex: (?:configured|setup saved)')
        self.assertIn('Codex: NOT configured', out)
        self.assertEqual(self.hook_states()['codex'], 'unreadable')

    def test_corrupt_codex_file_does_not_stop_claude_repair(self):
        self.full()
        (self.repo / CODEX).write_text('{'); (self.repo / CLAUDE).unlink()
        code, out, err = self.start()
        self.assertNotEqual(code, 0)
        self.assertTrue((self.repo / CLAUDE).is_file()); self.assertEqual((self.repo / CODEX).read_text(), '{')
        self.assertIn('Claude: configured', out)

    def test_failed_add_does_not_record_codex_and_retry_installs_all_files(self):
        self.assertEqual(self.start('--assistants', 'claude')[0], 0)
        record = self.repo / '.ws-start.json'
        before = record.read_bytes()
        local = self.repo / '.claude/rules/ai-dev-workspace.md'
        held = self.home / 'held'
        local.rename(held)
        code, out, err = self.start('--assistants', 'codex')
        self.assertEqual(code, 2, out + err)
        self.assertNotRegex(out, r'Codex: (?:configured|setup saved)')
        self.assertEqual(record.read_bytes(), before)
        held.rename(local)
        self.assertEqual(self.start('--assistants', 'codex')[0], 0)
        self.assertEqual(json.loads(record.read_text())['assistants'], ['claude', 'codex'])
        for name in (CLAUDE, CODEX, '.claude/rules/ai-dev-workspace.md', '.codex/config.toml'):
            self.assertTrue((self.repo / name).is_file(), name)
        self.assertEqual(self.hook_states(), {'claude': 'ok', 'codex': 'ok'})

    def test_doctor_retry_repairs_previously_recorded_but_unwritten_codex(self):
        self.assertEqual(self.start('--assistants', 'claude')[0], 0)
        record = self.repo / '.ws-start.json'
        state = json.loads(record.read_text())
        state['assistants'].append('codex')  # a failed addition on the previous version
        record.write_text(json.dumps(state))
        self.assertIn('ws start --yes --assistants claude,codex', self.verdict())
        before = record.read_bytes()
        code, out, err = self.run_ws('start', '--dry-run', '--assistants', 'claude,codex')
        self.assertEqual(code, 0, err)
        self.assertNotRegex(out, r'Codex: (?:configured|setup saved)')
        self.assertEqual(record.read_bytes(), before)
        self.assertFalse((self.repo / CODEX).exists())
        self.full()
        self.assertEqual(self.hook_states()['codex'], 'ok')
        self.assertTrue((self.repo / '.claude/rules/ai-dev-workspace.md').is_file())
        self.assertTrue((self.repo / '.codex/config.toml').is_file())
        self.assertEqual(self.start('--undo')[0], 0)
        self.assertFalse((self.repo / CODEX).exists())

    def test_older_kit_cannot_record_a_new_client_without_installing_it(self):
        self.assertEqual(self.start('--assistants', 'claude')[0], 0)
        record = self.repo / '.ws-start.json'
        state = json.loads(record.read_text())
        state['kit_version'] = '99.0.0'
        record.write_text(json.dumps(state))
        before = record.read_bytes()
        self.assertEqual(self.start('--assistants', 'codex')[0], 2)
        self.assertEqual(record.read_bytes(), before)
        self.assertFalse((self.repo / CODEX).exists())

    def interrupted_custom_workspace(self):
        root = self.home / 'my workspace'
        args = ('--workspace', str(root), '--assistants', 'claude')
        self.assertEqual(self.start(*args)[0], 0)
        self.assertEqual(self.run_ws('remember', 'Use retry wrapper')[0], 0)
        self.assertEqual(self.run_ws('checkpoint', '--status', 'in_progress', '--next', 'Add retry test',
                                     '--note', 'Do not redo=Raw requests failed')[0], 0)
        self.assertEqual(self.start('--undo')[0], 0)
        blocker = self.repo / '.claude'
        blocker.write_text('fixture')
        self.assertEqual(self.start(*args)[0], 2)
        blocker.unlink()
        self.assertFalse(json.loads((self.repo / '.ws-start.json').read_text())['complete'])
        return root.resolve()

    def test_doctor_retry_preserves_custom_workspace_and_handoff(self):
        root = self.interrupted_custom_workspace()
        self.assertIn('setup was interrupted', self.verdict())  # interrupted comes first, with the step status --versions gives
        self.assertIn('Next: run `ws start` in that repo.', self.verdict())
        self.assertEqual(self.start('--assistants', 'claude')[0], 0)
        self.assertEqual(Path(json.loads((self.repo / '.ws-start.json').read_text())['workspace']), root)
        self.assertFalse((self.home / '.ai-dev-workspace' / self.repo.name).exists())
        code, brief, err = self.run_ws('brief')
        self.assertEqual(code, 0, err)
        for fact in ('Use retry wrapper', 'Add retry test', 'Raw requests failed'):
            self.assertIn(fact, brief)

    def test_conflicting_workspace_fails_before_undo(self):
        root = self.interrupted_custom_workspace()
        other = self.home / 'elsewhere'
        files = [self.repo / n for n in ('.ws-start.json', '.git/info/exclude')]
        before = [f.read_bytes() for f in files]
        for flag in ('--dry-run', '--yes'):
            code, out, err = self.run_ws('start', flag, '--workspace', str(other))
            self.assertEqual(code, 2, out + err)
            self.assertIn('--workspace', err)
            self.assertEqual([f.read_bytes() for f in files], before)
            self.assertFalse(other.exists())
        self.assertEqual(self.start('--workspace', str(root), '--assistants', 'claude,codex')[0], 0)
        self.assertIn('Add retry test', self.run_ws('brief')[1])

    def broken_setup(self, *args):
        """A first setup that stopped before it imported anything."""
        with mock.patch('ws.repo.memory_import.apply', side_effect=OSError('fixture interrupted import')):
            self.assertEqual(self.start('--assistants', 'codex', *args)[0], 2)

    def imported(self):
        root = Path(json.loads((self.repo / '.ws-start.json').read_text(encoding='utf-8'))['workspace'])
        return list((root / 'vault/Knowledge').glob('import-*.md'))

    def answer(self, *replies, args=()):
        seen, out, err = [], io.StringIO(), io.StringIO()
        queue = list(replies)
        def reply(*_):
            seen.append(err.getvalue()); return queue.pop(0)
        with mock.patch('builtins.input', reply), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(['start', *args])
        return code, out.getvalue() + err.getvalue(), seen

    def snapshot(self):
        return {p.relative_to(self.repo).as_posix(): p.read_bytes() for p in self.repo.rglob('*') if p.is_file()}

    def test_a_repair_keeps_no_import(self):
        for drop in (False, True):  # a record from an older version has no import choice
            with self.subTest(drop=drop):
                self.broken_setup('--no-import')
                if drop:
                    record = json.loads((self.repo / '.ws-start.json').read_text(encoding='utf-8')); record.pop('import_memory', None)
                    (self.repo / '.ws-start.json').write_text(json.dumps(record), encoding='utf-8')
                code, output, seen = self.answer('y', 'y', 'y')
                self.assertEqual((code, len(seen)), (0, 1), output)
                self.assertEqual(self.imported(), [], output)
                self.assertEqual(self.start('--undo')[0], 0)

    def test_a_repair_asks_separately_before_importing(self):
        question = 'Also import these files into private memory? The repair works without it. [y/N] '
        for replies, wanted in ((('y', 'n'), False), (('y', ''), False), (('y', 'y'), True)):
            with self.subTest(replies=replies):
                self.broken_setup()
                code, output, seen = self.answer(*replies)
                self.assertEqual((code, len(seen)), (0, 2), output)
                self.assertIn('AGENTS.md', seen[1]); self.assertIn(question, output)
                self.assertEqual(bool(self.imported()), wanted, output)
                for path in self.imported(): path.unlink()
                self.assertEqual(self.start('--undo')[0], 0)
        self.broken_setup()
        code, out, err = self.start()
        self.assertEqual(code, 0, out + err)
        self.assertIn('This repair imports no memory; to import it, run `ws start --undo`, then `ws start`.', err)
        self.assertEqual(self.imported(), [])

    def test_ctrl_c_at_the_import_question_applies_no_repair(self):
        self.broken_setup()
        before, replies, err = self.snapshot(), ['y'], io.StringIO()
        def reply(*_):
            if replies: return replies.pop()
            raise KeyboardInterrupt
        with mock.patch('builtins.input', reply), contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as stopped:
            cli.main(['start'])
        self.assertEqual(stopped.exception.code, 130)
        self.assertEqual(err.getvalue().splitlines()[-1], 'ws: Stopped; the repair was not applied.')
        self.assertEqual((self.snapshot(), self.imported()), (before, []))

    def test_a_repair_shows_its_plan_before_it_asks_or_changes_anything(self):
        self.broken_setup()
        (self.repo / CODEX).unlink()
        before = self.snapshot()
        for args in ((), ('--diff',)):
            code, out, err = self.run_ws('start', '--dry-run', *args)
            self.assertEqual((code, self.snapshot()), (0, before), out + err)
            self.assertIn(CODEX, err); self.assertEqual('+++ ' in err, bool(args))
        code, output, seen = self.answer('n', args=('--diff',))
        self.assertEqual(self.snapshot(), before, output)
        self.assertEqual(len(seen), 1); self.assertIn('+++ ', seen[0]); self.assertIn(CODEX, seen[0])

    def test_session_start_requires_hook_mode_and_keeps_other_user_hooks(self):
        self.full()
        path = self.repo / CODEX
        data = json.loads(path.read_text())
        entries = data['hooks']['SessionStart'][0]['hooks']
        original = entries[0]['command']
        if ' brief --hook' in original:
            entries[0]['command'] = original.replace(' brief --hook', ' brief')
        else:  # Windows paths with shell metacharacters use an encoded launcher.
            args = repo_module.core.encoded_hook_args(original.split())
            args.remove('--hook')
            entries[0]['command'] = repo_module.core.encoded_hook_command(args)
        entries.append({'type': 'command', 'command': 'echo mine'})
        path.write_text(json.dumps(data))
        self.assertEqual(self.hook_states()['codex'], 'unwired')
        self.assertIn(CODEX, self.verdict())
        before = path.read_bytes()
        self.assertNotRegex(self.run_ws('start', '--dry-run')[1], r'Codex: (?:configured|setup saved)')
        self.assertEqual(path.read_bytes(), before)
        self.full()
        commands = [h['command'] for g in json.loads(path.read_text())['hooks']['SessionStart'] for h in g['hooks']]
        self.assertCountEqual(commands, [original, 'echo mine'])
        self.assertEqual(self.hook_states()['codex'], 'ok')

    def test_user_brief_wrapper_is_still_a_valid_session_start(self):
        (self.repo / 'session.sh').write_text('exec ws brief --hook --client codex\n')
        path = self.repo / CODEX
        path.parent.mkdir()
        groups = [{'hooks': [{'type': 'command', 'command': 'sh session.sh'}]}]
        before = json.dumps({'hooks': {'SessionStart': groups}}).encode()
        path.write_bytes(before)
        self.full()
        self.assertEqual(self.hook_states()['codex'], 'ok')
        self.assertEqual(json.loads(path.read_text())['hooks']['SessionStart'], groups)
        self.assertEqual(self.start('--undo')[0], 0)
        self.assertEqual(path.read_bytes(), before)

    def test_healthy_rerun_changes_nothing(self):
        self.full()
        before = {n: (self.repo / n).read_bytes() for n in (CLAUDE, CODEX, '.ws-start.json', '.codex/config.toml')}
        code, out, err = self.start()
        self.assertEqual(code, 0); self.assertTrue(out.startswith('Already set up'), out)
        self.assertEqual(before, {n: (self.repo / n).read_bytes() for n in before})

    def test_dry_run_writes_nothing_when_repair_is_needed(self):
        self.full()
        (self.repo / CODEX).unlink()
        record = (self.repo / '.ws-start.json').read_bytes()
        code, out, err = self.run_ws('start', '--dry-run')
        self.assertFalse((self.repo / CODEX).exists())
        self.assertEqual(record, (self.repo / '.ws-start.json').read_bytes())
        (self.repo / '.claude').rename(self.repo / '.claude-gone'); (self.repo / CODEX).parent.rename(self.repo / '.codex-gone')
        state = json.loads((self.repo / '.ws-start.json').read_text()); state['complete'] = False
        (self.repo / '.ws-start.json').write_text(json.dumps(state))
        before = (self.repo / '.ws-start.json').read_bytes()
        self.run_ws('start', '--dry-run')
        self.assertEqual(before, (self.repo / '.ws-start.json').read_bytes())
        self.assertFalse((self.repo / CODEX).exists())

    # ---- review round: partial loss, dry-run status, undo from interrupted, precedence, exit code, symlinks
    def drop_session_start(self, name):
        data = json.loads((self.repo / name).read_text())
        data['hooks']['SessionStart'] = [{'hooks': [{'type': 'command', 'command': 'echo mine'}]}]  # ws brief hook replaced by the user's own
        data['mine'] = 1
        (self.repo / name).write_text(json.dumps(data))

    def test_partial_hook_loss_is_flagged_and_repaired_keeping_user_entries(self):
        self.full()
        for client, name in (('codex', CODEX), ('claude', CLAUDE)):
            with self.subTest(client):
                self.drop_session_start(name)
                self.assertEqual(self.hook_states()[client], 'unwired')
                self.assertTrue(self.verdict().startswith('Needs attention:'), self.verdict())
                code, out, err = self.start()
                self.assertEqual(code, 0, out + err)
                data = json.loads((self.repo / name).read_text())
                self.assertEqual(data['mine'], 1)
                commands = json.dumps(data['hooks']['SessionStart'])
                self.assertIn('echo mine', commands); self.assertIn('brief', [repo_module._hook_subcommand(c) for c in self.ws_hooks(data['hooks']['SessionStart'])])
                self.assertEqual(self.hook_states()[client], 'ok')
        self.assertTrue(self.verdict().startswith('OK'))

    def test_dry_run_does_not_claim_a_corrupt_file_is_configured(self):
        self.full()
        (self.repo / CODEX).write_text('{')
        code, out, err = self.run_ws('start', '--dry-run')
        self.assertNotRegex(out, r'Codex: (?:configured|setup saved)'); self.assertIn('Codex: NOT configured', out)
        self.assertEqual((self.repo / CODEX).read_text(), '{')

    def test_undo_right_after_an_interrupted_setup_restores_the_repo(self):
        import subprocess
        (self.repo / '.claude/rules').mkdir(parents=True)
        (self.repo / '.claude/rules/ai-dev-workspace.md').write_bytes(b'mine\n')
        before = subprocess.check_output(['git', 'status', '--porcelain']); kept = (self.repo / 'AGENTS.md').read_bytes()
        with mock.patch('ws.repo.record_file', side_effect=OSError('fixture interrupted write')):
            self.assertEqual(self.start()[0], 2)
        code, out, err = self.run_ws('start', '--undo', '--yes')
        self.assertEqual(code, 0, out + err)
        self.assertEqual(subprocess.check_output(['git', 'status', '--porcelain']), before)
        self.assertEqual((self.repo / '.claude/rules/ai-dev-workspace.md').read_bytes(), b'mine\n'); self.assertEqual((self.repo / 'AGENTS.md').read_bytes(), kept)
        self.assertFalse((self.repo / '.ws-start.json').exists()); self.assertFalse((self.repo / CODEX).exists())

    def test_hook_file_problem_beats_a_pending_codex_manual_step_in_the_verdict(self):
        self.full()
        (self.repo / CLAUDE).unlink()
        with mock.patch('ws.repo.codex_pending', return_value=[str(self.repo / '.codex/config.toml')]):
            line = self.verdict()
        self.assertIn(CLAUDE, line); self.assertNotIn('manual step', line.split('Next:')[0])

    def test_doctor_exit_code_for_hook_file_problems_stays_zero(self):
        self.full()
        (self.repo / CODEX).write_text('{')
        self.assertEqual(self.run_ws('doctor', '--text')[0], 0); self.assertEqual(self.run_ws('doctor', '--json')[0], 0)

    def test_symlinked_hook_file_is_named_as_a_symlink_and_never_written_through(self):
        self.full()
        outside = Path(self.tmp.name) / 'outside.json'; outside.write_text('{"x": 1}')
        for inside in (False, True):
            target = self.repo / CODEX; target.unlink()
            link_to = (self.repo / 'real.json') if inside else outside
            if inside: link_to.write_text('{"x": 1}')
            target.symlink_to(link_to)
            line = self.verdict()
            self.assertIn('symlink', line); self.assertNotIn('valid JSON', line); self.assertNotIn('declared roots', line)
            self.assertIn('regular file', line)
            code, out, err = self.start()
            self.assertNotEqual(code, 0); self.assertIn('symlink', err); self.assertNotIn('declared roots', err)
            self.assertEqual(link_to.read_text(), '{"x": 1}')
            target.unlink()
            (self.repo / 'real.json').unlink(missing_ok=True) if hasattr(Path, 'unlink') else None
            self.start()

    def test_ws_hook_detector_rejects_lookalikes_and_accepts_generated_commands(self):
        import pathlib
        root = Path(self.tmp.name) / 'ws-root'
        real = None
        for client in ('claude', 'codex'):
            for entries in repo_module._generated_hooks(root, client, False)['hooks'].values():
                for entry in entries:
                    for hook in entry.get('hooks', [entry]):
                        self.assertTrue(repo_module._is_ws_hook(hook), hook['command'])
                        real = real or hook['command']
        for fake in ('echo ws brief --hook --client codex', '# ws nudge --hook', 'sh -c "ws brief --hook"', "echo 'ws brief --hook'", 'true ws', 'echo ' + real):
            with self.subTest(fake):
                self.assertFalse(repo_module._is_ws_hook({'command': fake}))
                data = {'hooks': {'SessionStart': [{'hooks': [{'type': 'command', 'command': fake}]}]}}
                self.assertFalse(repo_module._has_every_ws_hook(data, repo_module._generated_hooks(root, 'codex', False), self.repo))
        windows = '"C:\\Python39\\python.exe" "D:\\a\\kit\\bin\\ws" --workspace-root "D:\\w" brief --hook --client codex'
        with mock.patch('ws.repo.core.WINDOWS', True), mock.patch('ws.repo.Path', pathlib.PureWindowsPath):
            self.assertTrue(repo_module._is_ws_hook({'command': windows}))
            self.assertFalse(repo_module._is_ws_hook({'command': 'echo ' + windows}))
        self.full()
        (self.repo / CODEX).write_text(json.dumps({'hooks': {'SessionStart': [{'hooks': [{'type': 'command', 'command': 'echo ' + real}]}]}}))
        self.assertEqual(self.hook_states()['codex'], 'unwired')

    def test_hooks_still_fail_open(self):
        self.full()
        for name in (CLAUDE, CODEX):
            for groups in json.loads((self.repo / name).read_text())['hooks'].values():
                for group in groups:
                    for hook in group.get('hooks', [group]):
                        self.assertTrue(repo_module._is_ws_hook(hook), hook)


if __name__ == '__main__':
    unittest.main()
