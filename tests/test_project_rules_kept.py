"""`ws start` must not replace the project's AGENTS.md in Codex or Claude; upgrades remove the files that did."""
import base64
import contextlib
import hashlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from testutil import seeded_repo
from ws import cli

RULE = '.claude/rules/ai-dev-workspace.md'
OLD = ('CLAUDE.local.md', 'AGENTS.override.md')


class ProjectRulesKeptTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / 'home'; self.home.mkdir()
        self.repo = Path(temp.name) / 'repo'; self.repo.mkdir()
        patch = mock.patch.dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home), CODEX_HOME=str(self.home / '.codex'), WS_OFFLINE='1')
        patch.start(); self.addCleanup(patch.stop)
        seeded_repo(self.repo, 'feature/synthetic', {'AGENTS.md': 'User rules remain.\n'})
        old = Path.cwd(); os.chdir(self.repo); self.addCleanup(os.chdir, old)
        detection = mock.patch('ws.setup.detect', return_value=[]); detection.start(); self.addCleanup(detection.stop)

    def ws(self, *args, stdin=None, expect=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), mock.patch('sys.stdin', io.StringIO(stdin or '')):
            code = cli.main(list(args))
        self.assertEqual(code, expect, out.getvalue() + err.getvalue())
        return out.getvalue() + err.getvalue()

    def record(self):
        return json.loads((self.repo / '.ws-start.json').read_text(encoding='utf-8'))

    def old_setup(self, own=None):
        """Today's setup rewritten as 0.4.0/0.4.1 left it: the two instruction files instead of the Claude rules file."""
        own = own or {}
        for name, data in own.items(): (self.repo / name).write_bytes(data)
        self.ws('start', '--yes', '--no-import')
        state = self.record()
        (self.repo / RULE).unlink(); del state['files'][RULE]
        exclude = Path(state['exclude'])
        block = base64.b64decode(state['exclude_block'])
        grown = block.replace(('/' + RULE).encode(), b'/CLAUDE.local.md\n/AGENTS.override.md')
        exclude.write_bytes(exclude.read_bytes().replace(block, grown))
        state['exclude_block'] = base64.b64encode(grown).decode()
        state['directories'] = [name for name in state['directories'] if name != '.claude/rules']
        for name, first in zip(OLD, (b'@AGENTS.md\n', b'Read AGENTS.md for repo rules when it exists.\n')):
            before = own.get(name)
            data = (before or b'') + b'\n' + first + b'Private task memory: somewhere\n'
            (self.repo / name).write_bytes(data)
            state['files'][name] = {'before': base64.b64encode(before).decode() if before else None, 'sha': hashlib.sha256(data).hexdigest()}
        state['kit_version'] = '0.4.1'
        (self.repo / '.ws-start.json').write_text(json.dumps(state), encoding='utf-8')

    def test_setup_leaves_agents_md_the_only_repo_instruction_file(self):
        self.ws('start', '--yes', '--no-import')
        for name in (*OLD, 'CLAUDE.md', '.claude/CLAUDE.md'):
            self.assertFalse((self.repo / name).exists(), name)
        rule = (self.repo / RULE).read_text(encoding='utf-8')
        self.assertIn('Private task memory:', rule)
        self.assertNotIn('User rules remain', rule)
        self.assertNotIn('AGENTS.md', rule)
        self.assertIn('/' + RULE, Path(self.record()['exclude']).read_text(encoding='utf-8'))
        self.ws('start', '--undo')
        self.assertFalse((self.repo / '.claude').exists())

    def test_codex_session_start_carries_the_instructions(self):
        self.ws('start', '--yes', '--no-import')
        root = self.record()['workspace']
        payload = json.dumps({'hook_event_name': 'SessionStart', 'session_id': 's', 'cwd': str(self.repo), 'source': 'startup'})
        for client, expected in (('codex', 1), ('cursor', 0)):
            out = self.ws('--workspace-root', root, 'brief', '--hook', '--client', client, stdin=payload)
            self.assertEqual(out.count('call the MCP `remember` tool'), expected, out)
        context = json.loads(self.ws('--workspace-root', root, 'brief', '--hook', '--client', 'codex', stdin=payload))['hookSpecificOutput']['additionalContext']
        self.assertIn('Task feature-synthetic', context)
        self.assertIn('Private task memory: ' + root, context)

    def test_upgrade_removes_the_old_files_and_keeps_the_users_text(self):
        for own in ({}, {'CLAUDE.local.md': b'My Claude notes.\n', 'AGENTS.override.md': b'My Codex notes.\n'}):
            with self.subTest(own=bool(own)):
                self.old_setup(own)
                output = self.ws('start', '--yes')
                self.assertNotIn('Local edits', output)
                for name in OLD:
                    self.assertEqual((self.repo / name).read_bytes() if (self.repo / name).exists() else None, own.get(name), name)
                    self.assertNotIn(name, self.record()['files'])
                    self.assertNotIn('/' + name, Path(self.record()['exclude']).read_text(encoding='utf-8'))
                self.assertIn('Private task memory:', (self.repo / RULE).read_text(encoding='utf-8'))
                self.ws('start', '--undo')
                self.assertFalse((self.repo / RULE).exists())
                for name in OLD:
                    if own: self.assertEqual((self.repo / name).read_bytes(), own[name]); (self.repo / name).unlink()

    def test_upgrade_keeps_an_edited_old_file_and_says_why_it_matters(self):
        self.old_setup()
        target = self.repo / 'AGENTS.override.md'
        target.write_bytes(target.read_bytes() + b'my own line\n')
        kept = target.read_bytes()
        output = self.ws('start', '--yes', expect=2)  # partial setup, as for any edited file
        self.assertEqual(target.read_bytes(), kept)
        self.assertIn('AGENTS.override.md stops Codex from reading your AGENTS.md', output)
        self.assertFalse((self.repo / 'CLAUDE.local.md').exists())
        target.unlink()  # the advice: delete it and run ws start again
        self.ws('start', '--yes')
        self.assertNotIn('AGENTS.override.md', self.record()['files'])
        self.assertFalse(target.exists())

    def test_upgrade_says_when_the_users_claude_md_hides_agents_md(self):
        for text, warned in (('Own rules.\n', True), ('@AGENTS.md\n', False)):
            with self.subTest(warned=warned):
                (self.repo / 'CLAUDE.md').write_text(text, encoding='utf-8')
                self.old_setup()
                output = self.ws('start', '--yes')
                self.assertEqual('add the line @AGENTS.md' in output, warned, output)
                self.ws('start', '--undo')


if __name__ == '__main__':
    unittest.main()
