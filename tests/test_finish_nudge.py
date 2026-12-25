import io
import json
import datetime
from unittest import mock
from test_ws import Base
from ws import cli, core
from testutil import run_ws


def use(name, **data):
    return {'type': 'tool_use', 'name': name, 'input': data}


SHELL = {'id': 'task-001', 'type': 'shell', 'status': 'running', 'description': 'tests', 'command': 'sleep 60'}
DAILY = {'id': 'cron-001', 'schedule': '0 9 * * 1-5', 'recurring': True, 'prompt': 'check the build'}
ONCE = {'id': 'cron-002', 'schedule': '30 14 22 12 *', 'recurring': False, 'prompt': 'check the build'}


class FinishNudgeTests(Base):
    def make_stale(self):
        core.claim(self.root, 'T-1', 'synthetic')
        path = core.task_path(self.root, 'T-1')
        text = path.read_text()
        stamp = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=31)).isoformat()
        path.write_text(text.replace('claimed_at: ' + core.parse_meta(text)['claimed_at'], 'claimed_at: ' + stamp))

    def shell_nudge(self, *args):
        proc = run_ws('nudge', *args, cwd=self.root)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def nudge_hook(self, session_id, *args, event='PreCompact'):
        proc = run_ws('nudge', '--hook', *args, cwd=self.root,
                      input=json.dumps({'hook_event_name': event, 'session_id': session_id}))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        if event == 'PreCompact' and not args: return proc.stdout.strip()
        return json.loads(proc.stdout) if proc.stdout.strip() else {}

    def test_precompact_stale_claim_is_plain_summary_instruction(self):
        self.make_stale()
        result = run_ws('nudge', '--hook', cwd=self.root,
                        input=json.dumps({'hook_event_name': 'PreCompact', 'session_id': 'session-test'}))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Keep in the summary:', result.stdout)
        self.assertIn('T-1', result.stdout)
        self.assertIn('ws checkpoint T-1 --status in_progress --next "<exact next step>"', result.stdout)
        self.assertNotIn('systemMessage', result.stdout)
        with self.assertRaises(json.JSONDecodeError): json.loads(result.stdout)

    def test_precompact_preserves_repeat_guard_without_inventing_a_checkpoint(self):
        with mock.patch.object(core, 'nudge', return_value='Task T-1: stop: two failed attempts'):
            result = run_ws('nudge', '--hook', cwd=self.root,
                            input=json.dumps({'hook_event_name': 'PreCompact', 'session_id': 'session-test'}))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, 'Keep in the summary: Task T-1: stop: two failed attempts\n')

    def stop_hook(self, **extra):
        transcript = self.root / 'edited.jsonl'
        transcript.write_text(json.dumps({'type': 'assistant', 'message': {'content': [use('Edit', file_path='a.py')]}}) + '\n')
        proc = run_ws('nudge', '--hook', cwd=self.root, input=json.dumps(
            {'hook_event_name': 'Stop', 'session_id': 'session-test', 'transcript_path': str(transcript), **extra}))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def save(self):
        core.claim(self.root, 'T-1', 'synthetic')
        with mock.patch.dict('os.environ', USER='synthetic'):
            core.checkpoint(self.root, 'T-1', 'in_progress', 'Run the synthetic check.')

    def test_a_claim_is_not_a_save_while_waiting(self):
        core.claim(self.root, 'T-1', 'synthetic')
        result = self.stop_hook(background_tasks=[SHELL])
        self.assertEqual(result['decision'], 'block')
        self.assertEqual(self.stop_hook(background_tasks=[SHELL], stop_hook_active=True), {})
        self.assertEqual(core.nudge(self.root), '')  # a fresh claim alone still does not count as stale

    def test_an_old_checkpoint_with_a_fresh_claim_is_not_a_fresh_save(self):
        self.save()
        path = core.task_path(self.root, 'T-1')
        stamp = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=31)).isoformat()
        path.write_text(core.set_meta(path.read_text(), {'checkpoint_at': stamp}))
        self.assertEqual(self.stop_hook(background_tasks=[SHELL])['decision'], 'block')
        self.assertEqual(core.nudge(self.root), '')  # as before: the claim is what keeps the plain nudge quiet

    def test_the_automatic_first_checkpoint_of_a_branch_task_is_not_a_save(self):
        core.claim(self.root, 'T-1', 'synthetic')
        with mock.patch.dict('os.environ', USER='synthetic'):
            core.checkpoint(self.root, 'T-1', 'in_progress', core.BRANCH_NEXT)
        self.assertEqual(self.stop_hook(background_tasks=[SHELL])['decision'], 'block')

    def test_remember_is_a_save_while_waiting(self):
        core.claim(self.root, 'T-1', 'synthetic')
        core.remember(self.root, 'keep the synthetic cache', 'T-1')
        self.assertEqual(self.stop_hook(background_tasks=[SHELL]), {})

    def test_stop_is_quiet_while_waiting_after_a_recent_save(self):
        self.save()
        self.assertEqual(self.stop_hook()['decision'], 'block')  # without waiting, these edits are asked about
        for extra in ({'background_tasks': [SHELL], 'session_crons': []}, {'session_crons': [ONCE]},
                      {'session_crons': [DAILY, ONCE]}):
            with self.subTest(extra=extra):
                self.assertEqual(self.stop_hook(**extra), {})

    def test_waiting_does_not_silence_an_old_save(self):
        self.make_stale()
        for extra in ({'background_tasks': [SHELL]}, {'session_crons': [ONCE]}):
            with self.subTest(extra=extra):
                result = self.stop_hook(**extra)
                self.assertEqual(result['decision'], 'block')
                self.assertIn('T-1', result['reason'])

    def test_a_recurring_cron_alone_is_not_waiting(self):
        self.save()
        self.assertEqual(self.stop_hook(session_crons=[DAILY])['decision'], 'block')

    def test_waiting_without_a_readable_save_time_asks_as_before(self):
        self.save()
        path = core.task_path(self.root, 'T-1')
        path.write_text(core.set_meta(path.read_text(), {'checkpoint_at': 'soon'}))
        self.assertEqual(self.stop_hook(background_tasks=[SHELL])['decision'], 'block')

    def test_stop_asks_as_before_when_nothing_is_waiting_or_fields_are_odd(self):
        self.make_stale()
        for extra in ({}, {'background_tasks': [], 'session_crons': []}, {'background_tasks': None, 'session_crons': 'soon'},
                      {'background_tasks': {'id': 'x'}, 'session_crons': [1, None]}):
            with self.subTest(extra=extra):
                result = self.stop_hook(**extra)
                self.assertEqual(result['decision'], 'block')
                self.assertIn('T-1', result['reason'])

    def test_waiting_stop_keeps_the_repeat_guard_and_captures_decisions(self):
        task = {'background_tasks': [{'id': 'task-001', 'type': 'subagent', 'status': 'running'}]}
        with mock.patch.object(core, 'repeat_guard', return_value='Task T-1: stop: two failed attempts'), \
                mock.patch.object(core, 'capture_decisions') as capture, \
                mock.patch.object(core, 'saved_recently', return_value=True), \
                mock.patch.object(core, 'stdin_json', return_value={'hook_event_name': 'Stop', 'session_id': 's',
                                                                  'last_assistant_message': 'Next step: review the summary.', **task}), \
                mock.patch('sys.stdout', new_callable=io.StringIO) as stdout:
            self.assertEqual(cli.main(['--workspace-root', str(self.root), 'nudge', '--hook']), 0)
        self.assertEqual(json.loads(stdout.getvalue()), {'decision': 'block', 'reason': 'Task T-1: stop: two failed attempts'})
        capture.assert_called_once()
        self.assertEqual(capture.call_args.kwargs['last_assistant_message'], 'Next step: review the summary.')

    def test_session_end_still_uses_json_system_message(self):
        with mock.patch.object(core, 'nudge', return_value='synthetic reminder'):
            result = run_ws('nudge', '--hook', cwd=self.root,
                            input=json.dumps({'hook_event_name': 'SessionEnd', 'session_id': 'session-test'}))
        self.assertEqual(json.loads(result.stdout), {'systemMessage': 'synthetic reminder'})

    def test_precompact_without_a_stale_claim_is_empty(self):
        result = run_ws('nudge', '--hook', cwd=self.root,
                        input=json.dumps({'hook_event_name': 'PreCompact', 'session_id': 'session-test'}))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, '')

    def test_pause_is_scoped_to_session_and_resume_restores_its_nudge(self):
        self.make_stale()
        future = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=31)).isoformat()
        with mock.patch.object(core, 'now', return_value=future):
            self.assertEqual(self.nudge_hook('session-a', '--pause'), {})
            self.assertEqual(self.nudge_hook('session-a'), '')
            self.assertIn('T-1', self.nudge_hook('session-b'))
            self.assertEqual(self.nudge_hook('session-a', '--resume'), {})
            self.assertIn('T-1', self.nudge_hook('session-a'))

    def test_pause_expires_after_24_hours(self):
        self.make_stale()
        now = datetime.datetime.now(datetime.timezone.utc)
        with mock.patch.object(core, 'now', return_value=now.isoformat()):
            self.nudge_hook('session-a', '--pause')
        later = (now + datetime.timedelta(hours=24, seconds=1)).isoformat()
        with mock.patch.object(core, 'now', return_value=later):
            self.assertIn('T-1', self.nudge_hook('session-a'))

    def test_shell_pause_binds_to_first_hook_session_and_resume_clears_it(self):
        self.make_stale()
        future = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=31)).isoformat()
        with mock.patch.object(core, 'now', return_value=future):
            self.shell_nudge('--pause')
            self.assertEqual(self.nudge_hook('session-a'), '')
            self.assertIn('T-1', self.nudge_hook('session-b'))
            self.shell_nudge('--resume')
            self.assertIn('T-1', self.nudge_hook('session-a'))

    def test_pending_pause_expires_after_10_minutes(self):
        self.make_stale()
        now = datetime.datetime.now(datetime.timezone.utc)
        with mock.patch.object(core, 'now', return_value=now.isoformat()):
            self.shell_nudge('--pause')
        later = (now + datetime.timedelta(minutes=10, seconds=1)).isoformat()
        with mock.patch.object(core, 'now', return_value=later):
            self.assertIn('T-1', self.nudge_hook('session-a'))

    def test_paused_session_still_gets_repeat_guard(self):
        core.nudge_pause(self.root, 'session-a', paused=True)
        with mock.patch.object(core, 'repeat_guard', return_value='repeat guard'):
            self.assertEqual(core.nudge(self.root, 'session-a'), 'repeat guard')

    def test_pause_with_clock_skew_beyond_24_hours_fails_open(self):
        core.nudge_pause(self.root, 'session-a', paused=True)
        skewed = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=30)).isoformat()
        with mock.patch.object(core, 'now', return_value=skewed):
            self.assertFalse(core.nudge_paused(self.root, 'session-a'))

    def stop(self, uses, **payload):
        path = self.root / 'session.jsonl'
        path.write_text(json.dumps({'type': 'assistant', 'message': {'content': uses}}) + '\n')
        proc = run_ws('nudge', '--hook', cwd=self.root,
                      input=json.dumps(dict(hook_event_name='Stop', transcript_path=str(path), **payload)))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def test_edits_without_task_update_ask_once_for_a_checkpoint(self):
        core.claim(self.root, 'T-1', 'synthetic')
        reply = self.stop([use('Read', file_path='a.py'), use('Edit', file_path='a.py')])
        self.assertEqual(reply['decision'], 'block')
        self.assertIn('ws checkpoint T-1', reply['reason'])
        self.assertEqual(self.stop([use('Edit', file_path='a.py')], stop_hook_active=True), {})

    def test_recorded_unrelated_or_read_only_sessions_are_left_alone(self):
        self.assertEqual(self.stop([use('Edit', file_path='a.py')]), {})  # no local claim: nothing to update
        core.claim(self.root, 'T-1', 'synthetic')
        for uses in ([use('Read', file_path='a.py')],
                     [use('Edit'), use('mcp__ai-dev-workspace__checkpoint', task='T-1')],
                     [use('Write'), use('Bash', command='ws checkpoint T-1 --status done --next "Nothing."')],
                     [use('Edit'), use('Skill', skill='handoff')]):
            with self.subTest(uses=[u['name'] for u in uses]):
                self.assertEqual(cli.unrecorded_work(self.root, uses), '')

    def test_only_executed_ws_check_or_checkpoint_suppresses_reminder(self):
        core.claim(self.root, 'T-1', 'synthetic'); core.checkpoint(self.root, 'T-1', 'in_progress', 'Go on')  # without a step a check is not enough
        for command in ('ws check -- x', 'ws check --next "y" -- x',
                        'ws --workspace-root /tmp/memory check -- x', 'ws --workspace-root=/tmp/memory check -- x',
                        'ws check -- pytest --help', 'ws checkpoint T-1 --status done',
                        'true && ws check -- x'):
            with self.subTest(command=command):
                self.assertEqual(cli.unrecorded_work(self.root, [use('Edit'), use('Bash', command=command)]), '')
        for command in ('echo "ws check -- x"', 'cat /tmp/ws/check', 'echo ws checkpoint',
                        'ws checking -- x', 'echo /tmp/ws/checkpoint'):
            with self.subTest(command=command):
                self.assertIn('Files changed', cli.unrecorded_work(self.root, [use('Edit'), use('Bash', command=command)]))

    def test_stop_reminder_names_repeatable_check_and_objective(self):
        core.claim(self.root, 'T-1', 'synthetic')
        text = cli.unrecorded_work(self.root, [use('Edit')])
        for expected in ('ws check [--next "..."] -- <test>', 'ws checkpoint T-1 --status in_progress --next "..."',
                         'objective met', '[<test> &&] ws checkpoint T-1 --status done'):
            self.assertIn(expected, text)

    def test_several_local_claims_are_ambiguous(self):
        core.task_new(self.root, 'T-2', 'Second synthetic task')
        core.claim(self.root, 'T-1', 'synthetic'); core.claim(self.root, 'T-2', 'synthetic')
        self.assertEqual(cli.unrecorded_work(self.root, [use('Edit')]), '')
