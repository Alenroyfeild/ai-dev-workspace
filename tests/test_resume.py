"""One bounded, private-safe resume result for CLI and existing MCP brief."""
import json
from unittest import mock

from mcp import server
from test_ws import Base
from testutil import run_ws
from ws import core


class ResumeTests(Base):
    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'synthetic')
        core.lesson_add(self.root, 'Fix crash: check the synthetic failure first')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Review the synthetic result.',
                        notes={'Blockers': 'Waiting for a synthetic review.',
                               'Handoff': 'Decision: keep the synthetic router.',
                               'Evidence': 'Synthetic check passed.'})
        notice = [{'kind': 'fixture', 'message': 'A synthetic notice exists.', 'suggest': 'ws status'}]
        patch = mock.patch.object(core, 'notices', return_value=notice)
        patch.start(); self.addCleanup(patch.stop)

    def mcp(self, **arguments):
        return server.handle(self.root, {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                                         'params': {'name': 'brief', 'arguments': arguments}})

    def test_one_result_contains_task_checkpoint_lessons_notices_and_commands(self):
        result = run_ws('--workspace-root', self.root, 'resume', 'T-1')
        self.assertEqual(result.returncode, 0, result.stderr)
        for value in ('T-1', 'in_progress', 'Review the synthetic result.', 'Waiting for a synthetic review.',
                      'Last checkpoint', 'keep the synthetic router', 'Fix crash: check the synthetic failure first',
                      'A synthetic notice exists.', 'ws status', 'ws checkpoint T-1 --status in_progress --next',
                      'ws checkpoint T-1 --status done'):
            with self.subTest(value=value): self.assertIn(value, result.stdout)
        self.assertLessEqual(len(result.stdout), 3000)
        decoded = json.loads(self.mcp(id='T-1')['result']['content'][0]['text'])
        self.assertEqual(decoded.rstrip('\n'), result.stdout.rstrip('\n'))
        names = [item['name'] for item in server.handle(self.root,
            {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})['result']['tools']]
        self.assertEqual(len(names), 7)

    def test_private_spans_and_secret_values_are_not_in_resume(self):
        path = core.task_path(self.root, 'T-1'); text = path.read_text()
        text = core.set_section(text, 'Blockers', 'Visible blocker. <private>HIDDEN_CANARY</private>')
        text = core.set_section(text, 'Handoff', 'Visible handoff. <private>HIDDEN_HANDOFF</private>')
        path.write_text(text)
        result = run_ws('--workspace-root', self.root, 'resume', 'T-1')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('HIDDEN_CANARY', result.stdout)
        self.assertNotIn('HIDDEN_HANDOFF', result.stdout)
        self.assertNotIn('HIDDEN_CANARY', json.dumps(self.mcp(id='T-1')))

    def test_old_commands_still_work_and_brief_has_checkpoint_line(self):
        for args in (('task', 'show', 'T-1'), ('brief',), ('notices',)):
            result = run_ws('--workspace-root', self.root, *args)
            self.assertEqual(result.returncode, 0, result.stderr)
        result = run_ws('--workspace-root', self.root, 'brief')
        self.assertIn('ws checkpoint T-1 --status in_progress --next', result.stdout)
        self.assertIn('ws checkpoint T-1 --status done', result.stdout)

    def test_formatter_contains_same_fields_and_bounded_notices(self):
        from ws import resume
        notice = [{'message': 'A synthetic notice exists.', 'suggest': 'ws status'}]
        result = resume.build(self.root, 'T-1', notices=notice)
        for value in ('T-1', 'in_progress', 'Review the synthetic result.', 'Waiting for a synthetic review.',
                      'Last checkpoint', 'keep the synthetic router', 'Fix crash: check the synthetic failure first',
                      'A synthetic notice exists.', 'ws status', 'ws checkpoint T-1 --status in_progress --next',
                      'ws checkpoint T-1 --status done'):
            with self.subTest(value=value): self.assertIn(value, result)
        self.assertLessEqual(len(result), resume.MAX_CHARS)

    def test_formatter_bounds_large_fields_and_filters_private_action(self):
        from ws import resume
        path = core.task_path(self.root, 'T-1'); text = path.read_text()
        text = core.set_section(text, 'Next action', 'Visible <private>HIDDEN_NEXT</private> action')
        text = core.set_section(text, 'Handoff', ('Long synthetic handoff ' * 3000) + '<private>HIDDEN_HANDOFF</private>')
        text = core.set_section(text, 'Blockers', 'Large blocker ' * 2000)
        path.write_text(text)
        result = resume.build(self.root, 'T-1', notices=[{'message': 'Notice ' * 5000} for _ in range(4)])
        self.assertLessEqual(len(result), resume.MAX_CHARS)
        self.assertNotIn('HIDDEN_NEXT', result)
        self.assertNotIn('HIDDEN_HANDOFF', result)
        self.assertNotIn('--status in_progress --next', result)
        self.assertIn('exact command unavailable', result)

    def test_ready_checkpoint_command_preserves_the_exact_action(self):
        import shlex
        from ws import resume
        action = "Review the synthetic result; keep the user's quote."
        core.checkpoint(self.root, 'T-1', 'in_progress', action)
        result = resume.build(self.root, 'T-1')
        command = next(line.removeprefix('Checkpoint: ') for line in result.splitlines()
                       if line.startswith('Checkpoint: ws checkpoint T-1 --status in_progress'))
        args = shlex.split(command)
        self.assertEqual(args[-1], action)
        saved = run_ws('--workspace-root', self.root, *args[1:])
        self.assertEqual(saved.returncode, 0, saved.stderr)
        self.assertEqual(core.task_read(self.root, 'T-1', ['Next action'])['sections']['Next action'], action)

    def test_private_multiline_lesson_never_leaks(self):
        from ws import resume
        path = core.vault(self.root) / 'Learnings.md'
        with path.open('a', encoding='utf-8') as out:
            out.write('- 2026-11-30 Fix crash <private>\n- 2026-11-30 Fix crash HIDDEN_LESSON_CANARY\n</private>\n')
        result = resume.build(self.root, 'T-1')
        self.assertNotIn('HIDDEN_LESSON_CANARY', result)

    def test_latest_handoff_survives_long_history(self):
        from ws import resume
        path = core.task_path(self.root, 'T-1'); text = path.read_text()
        text = core.set_section(text, 'Handoff', ('Old synthetic context.\n' * 300) + 'Decision: keep the newest synthetic correction.')
        path.write_text(text)
        result = resume.build(self.root, 'T-1')
        self.assertIn('Decision: keep the newest synthetic correction.', result)
        self.assertLessEqual(len(result), resume.MAX_CHARS)

    def test_worst_case_shell_quoting_stays_bounded(self):
        from ws import resume
        action = "' " * 99 + "x"
        core.checkpoint(self.root, 'T-1', 'in_progress', action,
                        notes={'Handoff': 'h ' * 5000, 'Evidence': 'e ' * 5000, 'Blockers': 'b ' * 5000})
        notices = [{'message': 'm ' * 5000, 'suggest': 's ' * 5000} for _ in range(3)]
        result = resume.build(self.root, 'T-1', notices=notices)
        self.assertLessEqual(len(result), resume.MAX_CHARS)

    @__import__('unittest').skipIf(__import__('os').name == 'nt', 'POSIX shell quoting check')
    def test_ready_checkpoint_command_does_not_execute_saved_action_as_shell(self):
        import os
        import subprocess
        from ws import resume
        marker = self.root.parent / 'shell-injection-marker'
        action = 'Review $(touch ' + str(marker) + ') before proceeding.'
        core.checkpoint(self.root, 'T-1', 'in_progress', action)
        line = next(line.removeprefix('Checkpoint: ') for line in resume.build(self.root, 'T-1').splitlines()
                    if line.startswith('Checkpoint: ws checkpoint T-1 --status in_progress'))
        env = dict(os.environ, WS_ROOT=str(self.root), WS_OFFLINE='1', PATH=str(core.KIT / 'bin') + os.pathsep + os.environ['PATH'])
        result = subprocess.run(['/bin/sh', '-c', line], cwd=self.root, env=env, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(marker.exists())
        self.assertEqual(core.task_read(self.root, 'T-1', ['Next action'])['sections']['Next action'], action)

    def test_mcp_brief_is_the_same_bounded_resume_result(self):
        from ws import resume
        notice = [{'kind': 'fixture', 'message': 'A synthetic notice exists.', 'suggest': 'ws status'}]
        expected = resume.build(self.root, 'T-1', notices=notice)
        reply = self.mcp(id='T-1')
        self.assertNotIn('error', reply)
        self.assertFalse(reply['result']['isError'])
        self.assertEqual(json.loads(reply['result']['content'][0]['text']), expected)

    def test_no_task_and_unknown_task_are_unambiguous(self):
        from ws import resume
        from pathlib import Path
        empty = Path(self.tmp.name) / 'empty-workspace'; core.init(empty, 'fixture')
        text = resume.build(empty, notices=[{'message': 'Synthetic notice.'}])
        self.assertIn('No task selected', text)
        self.assertIn('Synthetic notice.', text)
        self.assertNotIn('ws checkpoint', text)
        with self.assertRaisesRegex(core.WsError, 'No task'):
            resume.build(empty, 'MISSING')

    def test_resume_is_discoverable_in_cli_help(self):
        result = run_ws('--help')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('resume', result.stdout)

    def test_private_span_surrounding_task_title_does_not_leak(self):
        from ws import resume
        path = core.task_path(self.root, 'T-1'); text = path.read_text()
        text = text.replace('# Fix crash\n', '<private>\n# HIDDEN_TITLE_CANARY\n</private>\n', 1)
        path.write_text(text)
        result = resume.build(self.root, 'T-1')
        self.assertNotIn('HIDDEN_TITLE_CANARY', result)

    def test_oversized_newest_handoff_is_not_replaced_by_older_lines(self):
        from ws import resume
        path = core.task_path(self.root, 'T-1'); text = path.read_text()
        text = core.set_section(text, 'Handoff', 'Old synthetic context.\n' + ('newest ' * 500) + 'LATEST_END_CANARY.')
        path.write_text(text)
        result = resume.build(self.root, 'T-1')
        self.assertIn('LATEST_END_CANARY.', result)
        self.assertLessEqual(len(result), resume.MAX_CHARS)

    def test_private_next_never_blocks_the_safe_done_example(self):
        from ws import resume
        path = core.task_path(self.root, 'T-1'); text = path.read_text()
        path.write_text(core.set_section(text, 'Next action', 'Visible <private>HIDDEN_NEXT</private> action'))
        result = resume.build(self.root, 'T-1')
        self.assertNotIn('HIDDEN_NEXT', result)
        self.assertIn('ws checkpoint T-1 --status done', result)
        self.assertNotIn('--status in_progress --next', result)

    def test_conflicting_or_other_workers_claim_has_no_ready_checkpoint_command(self):
        from ws import resume
        claim = self.root / '.ws/claims/T-1.json'; claim.unlink()
        result = resume.build(self.root, 'T-1')
        self.assertNotIn('Checkpoint: ws checkpoint', result)
        self.assertIn('claim', result.lower())

    def test_non_executable_control_characters_never_enter_ready_command(self):
        from ws import resume
        commands = resume.checkpoint_commands('T-1', 'unsafe\x00action')
        self.assertFalse(any('--status in_progress' in command for command in commands))
        self.assertTrue(any('--status done' in command for command in commands))
