import contextlib
import io
import json
import os
import re
import shlex
import subprocess
import sys
import unittest
from unittest import mock
import test_branch_task
from ws import cli, core, resume
from mcp import server


class DefaultBranchTaskTests(unittest.TestCase):
    setUp = test_branch_task.BranchTaskTests.setUp
    git = test_branch_task.BranchTaskTests.git
    hook = test_branch_task.BranchTaskTests.hook

    def pending(self, task='BENCH-1', repo=None):
        core.task_new(self.root, task, 'Finish interrupted rollout', repo=repo or str(self.root))
        # Benchmark setup has status in_progress but never claims the record.
        core.checkpoint(self.root, task, 'in_progress', 'Inspect seed three')
        return core.task_path(self.root, task).read_bytes()

    def test_seed_three_two_implicit_checkpoints_and_fresh_session(self):
        self.git('switch', '-qc', 'main')
        before = self.pending()
        message = 'Open tasks for this repo: BENCH-1 (Finish interrupted rollout) — ws claim BENCH-1'
        hook = self.hook()
        for _ in range(2):
            err = io.StringIO()
            with mock.patch.dict(os.environ, WS_ROOT=str(self.root)), mock.patch('pathlib.Path.cwd', return_value=self.root):
                with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                    code = cli.main(['--workspace-root', str(self.root), 'checkpoint', '--status', 'in_progress', '--next', 'Seed three next'])
            self.assertEqual(code, 2)
            self.assertIn('ws claim BENCH-1', err.getvalue())
        self.assertEqual([t['id'] for t in core.task_list(self.root)], ['BENCH-1'])
        self.assertEqual(core.task_path(self.root, 'BENCH-1').read_bytes(), before)
        self.assertIn(message, hook)
        fresh = subprocess.run([sys.executable, str(core.KIT / 'bin/ws'), '--workspace-root', str(self.root), 'brief', '--hook', '--client', 'codex'], input=json.dumps({'hook_event_name':'SessionStart','cwd':str(self.root)}), capture_output=True, text=True, check=True, cwd=self.root)
        self.assertIn(message, json.loads(fresh.stdout)['hookSpecificOutput']['additionalContext'])
        core.claim(self.root, 'BENCH-1', 'fixture')
        self.assertIn('Inspect seed three', self.hook())
        core.checkpoint(self.root, None, 'in_progress', 'Resume seed three')
        self.assertIn('Resume seed three', self.hook())

    def test_mcp_without_id_lists_claim_commands(self):
        self.git('switch', '-qc', 'master')
        self.pending(); self.pending('BENCH-2')
        reply = server.handle(self.root, {'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':'checkpoint','arguments':{'status':'in_progress','next':'Inspect fixture'}}})
        result = reply['result']
        self.assertTrue(result['isError'])
        self.assertIn('ws claim BENCH-1', result['content'][0]['text'])
        self.assertIn('ws claim BENCH-2', result['content'][0]['text'])

    def test_two_local_claims_print_commands_that_succeed_as_written(self):
        self.git('switch', '-qc', 'main')
        self.pending(); self.pending('BENCH-2')
        for task in ('BENCH-1', 'BENCH-2'):
            core.claim(self.root, task, 'fixture')
        self.assertEqual(core.sole_local_claim(self.root), '')
        error = io.StringIO()
        with contextlib.redirect_stderr(error), contextlib.redirect_stdout(io.StringIO()):
            code = cli.main(['--workspace-root', str(self.root), 'checkpoint',
                             '--status', 'in_progress', '--next', 'Continue fixture'])
        self.assertEqual(code, 2)
        message = error.getvalue().strip().removeprefix('ws: ').removesuffix('. Next: run `ws checkpoint --help`.')
        reply = server.handle(self.root, {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
            'params': {'name': 'checkpoint', 'arguments': {'status': 'in_progress', 'next': 'Continue fixture'}}})
        self.assertTrue(reply['result']['isError'])
        self.assertEqual(reply['result']['content'][0]['text'], 'WsError: ' + message)
        commands = re.findall(r'`(ws [^`]+)`', message)
        self.assertEqual(len(commands), 4, message)
        for task, claim, checkpoint in zip(('BENCH-1', 'BENCH-2'), commands[::2], commands[1::2]):
            self.assertEqual(claim, 'ws claim ' + task)
            self.assertTrue(checkpoint.startswith('ws checkpoint ' + task + ' --status '))
            self.assertIn('<exact next action>', checkpoint)
            checkpoint = checkpoint.replace('<exact next action>', 'Continue fixture')  # the bare placeholder is refused
            for command in (claim, checkpoint):
                with mock.patch.dict(os.environ, USER='fixture', USERNAME='fixture'), \
                        contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(cli.main(['--workspace-root', str(self.root), *shlex.split(command)[1:]]), 0)
            self.assertEqual(core.sole_local_claim(self.root), '')
            self.assertEqual(core.task_read(self.root, task, ['Next action'])['sections']['Next action'], 'Continue fixture')

    def test_a_second_task_does_not_hide_the_task_of_the_branch_without_a_word(self):
        self.git('switch', '-qc', 'main')
        self.hook()
        mine = core.sole_local_claim(self.root)
        core.task_new(self.root, 'add-dark-mode', 'Add dark mode', repo=str(self.root))
        core.claim(self.root, 'add-dark-mode', 'fixture')
        core.checkpoint(self.root, 'add-dark-mode', 'in_progress', 'Add the theme toggle')
        self.assertNotIn('belongs to this branch too', core.brief(self.root))  # setup's own task holds nothing yet
        core.checkpoint(self.root, mine, 'in_progress', 'Write the refund test', notes={'Handoff': 'Decision: Totals are integer cents'})
        for text in (core.brief(self.root), self.hook()):
            self.assertIn(f'Task {mine} belongs to this branch too: `ws resume {mine}`', text)
            self.assertIn('ws claim add-dark-mode', text)
        self.assertIn('Totals are integer cents', resume.build(self.root, mine))

    def test_origin_head_default_and_feature_branch_compatibility(self):
        self.git('switch', '-qc', 'integration')
        self.git('update-ref', 'refs/remotes/origin/integration', 'HEAD')
        self.git('symbolic-ref', 'refs/remotes/origin/HEAD', 'refs/remotes/origin/integration')
        self.pending()
        self.assertIn('ws claim BENCH-1', self.hook())
        self.assertFalse(any(t['id'].startswith('BR-') for t in core.task_list(self.root)))
        self.git('switch', '-q', 'feature/a')
        self.hook()
        self.assertTrue(any(t['branch']=='feature/a' for t in core.task_list(self.root)))

    def test_no_open_branchless_task_or_other_repo_keeps_branch_creation(self):
        self.git('switch', '-qc', 'trunk')
        self.pending(repo=str(self.home))
        self.hook()
        self.assertTrue(any(t['branch']=='trunk' for t in core.task_list(self.root)))
