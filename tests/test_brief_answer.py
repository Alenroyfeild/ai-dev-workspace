import unittest
import json
import subprocess
import sys
from mcp import server
from test_ws import Base
from testutil import run_ws
from ws import core


class BriefAnswerTests(Base):
    def test_pickup_contains_saved_answer_without_a_read_call(self):
        core.claim(self.root, 'T-1', 'fixture')
        receipt = 'fixture-' + 'ab12' * 8
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Finish release.json with lane-violet and ' + receipt,
                        notes={'Blockers':'Await review', 'Do not redo':'Never retry prepare.py: receipt becomes invalid.',
                               'Evidence':'Old result\nPrepared rows [2,4]; replacement receipt ' + receipt + '\nVisible test passed.',
                               'Handoff':'Background detail. ' * 100})
        before = core.task_path(self.root, 'T-1').read_bytes()
        brief = core.brief(self.root)
        for fact in ('lane-violet', receipt, 'Await review', 'Never retry prepare.py', 'Prepared rows [2,4]', 'Visible test passed.'):
            self.assertIn(fact, brief)
        self.assertLessEqual(len(brief), 2000)
        self.assertLess(len(brief.split()), 200)
        self.assertEqual(core.task_path(self.root, 'T-1').read_bytes(), before)

    def test_brief_character_cap_in_cli_and_hook_payload(self):
        core.claim(self.root, 'T-1', 'fixture')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'x' * 4000, notes={'Evidence':'saved ' + 'z' * 4000})
        result = run_ws('--workspace-root', self.root, 'brief')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLessEqual(len(result.stdout), 2000)
        self.assertIn('truncated', result.stdout)
        hook = subprocess.run([sys.executable, str(core.KIT/'bin/ws'), '--workspace-root', str(self.root), 'brief', '--hook', '--client', 'codex'], input=json.dumps({'hook_event_name':'SessionStart','cwd':str(self.root)}), capture_output=True, text=True, check=True)
        self.assertLessEqual(len(json.loads(hook.stdout)['hookSpecificOutput']['additionalContext']), 2000)

    def test_large_read_results_are_bounded_and_have_drilldown(self):
        core.claim(self.root, 'T-1', 'fixture')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Continue fixture', notes={'Handoff':'Large saved detail ' * 400})
        for i in range(15): core.task_new(self.root, 'M-'+str(i), 'Matching fixture '+str(i))
        for name,args in [('read_task',{'id':'T-1','sections':[]}), ('find_task',{'ref':'Matching'}), ('brief',{})]:
            result = server.handle(self.root, {'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':name,'arguments':args}})['result']
            self.assertFalse(result['isError'])
            text = result['content'][0]['text']
            self.assertLessEqual(len(text), 2000)
            if name != 'brief':
                got = json.loads(text)
                self.assertIn('more', got[-1] if isinstance(got, list) else got)
        result = run_ws('--workspace-root', self.root, 'task', 'find', 'Matching')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLessEqual(len(result.stdout), 2000)
        self.assertIn('more', json.loads(result.stdout)[-1])

    def test_evidence_stays_private_and_explicit_drilldown_stays_available(self):
        core.claim(self.root, 'T-1', 'fixture')
        hidden = 'private-evidence-canary'
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Inspect fixture', notes={
            'Evidence':'<private>' + hidden + '</private>\nVisible evidence.',
            'Handoff':'Long saved detail ' * 400})
        brief = core.brief(self.root)
        self.assertIn('Visible evidence.', brief)
        self.assertNotIn(hidden, brief)
        result = run_ws('--workspace-root', self.root, 'task', 'show', 'T-1', '--section', 'Handoff')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertGreater(len(result.stdout), 2000)


class ReadResultShapeTests(unittest.TestCase):
    def test_long_list_stays_a_list_with_a_final_marker(self):
        from ws.answers import read_result
        value = [{'id': f'T-{i}', 'next': 'x' * 400} for i in range(20)]
        out = read_result(value, 'more here')
        self.assertIsInstance(out, list)
        self.assertEqual(out[0]['id'], 'T-0')
        self.assertEqual(out[-1], {'truncated': True, 'more': 'more here'})

    def test_mcp_hints_need_no_shell(self):
        import importlib.util, pathlib
        spec = importlib.util.spec_from_file_location('srv', pathlib.Path(__file__).resolve().parents[1] / 'mcp/server.py')
        srv = importlib.util.module_from_spec(spec); spec.loader.exec_module(srv)
        for name, hint in srv.MCP_MORE.items():
            self.assertNotIn('ws ', hint, name)
