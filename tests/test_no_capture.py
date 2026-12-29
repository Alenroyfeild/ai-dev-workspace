"""`ws start --no-capture`: nothing is saved from the chats, and every save works as in the usual setup."""
import contextlib
import datetime
import io
import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock
from mcp import server
from ws import cli, core, repo as repo_module, resume
import test_branch_task
import test_closed_followup
import test_start

SAYS = 'Nothing is saved from your chats. Only what you or your assistant save on purpose is kept.'
USUAL = 'Decisions you say in a chat are picked up as unverified; `--no-capture` turns that off.'
CHOICE = {'capture': False, 'branch_tasks': True}  # what the option writes


class Terminal(io.StringIO):
    def isatty(self): return True


def on_disk(root, word):
    """The files of the private folder that hold `word`."""
    return [p.relative_to(root).as_posix() for p in root.rglob('*')
            if p.is_file() and '.git' not in p.relative_to(root).parts and word in p.read_bytes().decode('utf-8', 'replace')]


class FollowUpWithoutCaptureTests(unittest.TestCase):
    """The same session goes on after its task is done. With capture off no word of it may reach the disk."""
    setUp = test_branch_task.BranchTaskTests.setUp
    git = test_branch_task.BranchTaskTests.git
    close = test_closed_followup.ClosedFollowupTests.close
    append = test_closed_followup.ClosedFollowupTests.append
    resume = test_closed_followup.ClosedFollowupTests.resume
    claude_closed = test_closed_followup.ClosedFollowupTests.claude_closed
    claude_append = test_closed_followup.ClosedFollowupTests.claude_append

    def set(self, settings):
        (self.root / 'workspace.json').write_text(json.dumps({**core.config(self.root), **settings}), encoding='utf-8')

    def codex(self, settings):
        self.set(settings); task, sid, source = self.close()
        before = core.task_path(self.root, task).read_bytes()
        self.append(source, 'Correction: always use violet instead.', 'Next step: paint it violet.')
        core.capture_decisions(self.root, str(source), 'codex', task, sid)  # its own stop
        self.resume('00000000-0000-4000-8000-000000000099')  # a new session looks back at the one that finished the task
        return before == core.task_path(self.root, task).read_bytes(), on_disk(self.root, 'violet')

    def claude(self, settings):
        self.set(settings); task, sid, source = self.claude_closed()
        before = core.task_path(self.root, task).read_bytes()
        self.claude_append(source, sid, 'Correction: always use violet instead.')
        for event in ('PreCompact', 'Stop', 'SessionEnd'):
            payload = {'hook_event_name': event, 'session_id': sid, 'transcript_path': str(source), 'last_assistant_message': 'Next step: paint it violet.'}
            with mock.patch('sys.stdin', io.StringIO(json.dumps(payload))), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(['--workspace-root', str(self.root), 'nudge', '--hook']), 0)
        return before == core.task_path(self.root, task).read_bytes(), on_disk(self.root, 'violet')

    def test_a_codex_follow_up_saves_no_words(self): self.assertEqual(self.codex(CHOICE), (True, []))

    def test_a_codex_follow_up_saves_no_words_with_the_old_setting(self): self.assertEqual(self.codex({'capture': False}), (True, []))

    def test_a_claude_follow_up_saves_no_words(self): self.assertEqual(self.claude(CHOICE), (True, []))

    def test_a_claude_follow_up_saves_no_words_with_the_old_setting(self): self.assertEqual(self.claude({'capture': False}), (True, []))

    # With capture on the same steps do save the words, else the four tests above would prove nothing.

    def test_with_capture_on_the_codex_follow_up_is_saved(self): same, found = self.codex({}); self.assertFalse(same); self.assertTrue(found)

    def test_with_capture_on_the_claude_follow_up_is_saved(self): same, found = self.claude({}); self.assertFalse(same); self.assertTrue(found)


class NoCaptureTests(unittest.TestCase):
    setUp = test_start.StartTests.setUp
    start = test_start.StartTests.start
    age_setup = test_start.StartTests.age_setup

    def ws(self, *args, code=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): found = cli.main(list(args))
        if code is not None: self.assertEqual(found, code, out.getvalue() + err.getvalue())
        return out.getvalue() + err.getvalue()

    def set_up(self, *args, code=0):
        found, out, err = self.start('--no-import', '--assistants', 'claude', *args); self.assertEqual(found, code, out + err)
        if (record := self.repo / '.ws-start.json').exists(): self.root = Path(json.loads(record.read_text(encoding='utf-8'))['workspace'])
        return out + err

    def asked(self, reply, *args):
        """`ws start` with an answer: what stood there before the question, and all of it."""
        out, err, seen = io.StringIO(), io.StringIO(), []
        def answer(*_): seen.append(err.getvalue()); return reply
        with mock.patch('builtins.input', answer), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(cli.main(['start', '--no-import', '--assistants', 'claude', *args]), 0, err.getvalue())
        return ''.join(seen), out.getvalue() + err.getvalue()

    def settings(self): return {key: value for key, value in core.config(self.root).items() if key in CHOICE}

    def only_the_old_setting(self):
        (self.root / 'workspace.json').write_text(json.dumps({**{k: v for k, v in core.config(self.root).items() if k not in CHOICE}, 'capture': False}), encoding='utf-8')

    def branch(self, name): subprocess.run(['git', '-C', str(self.repo), 'switch', '-q', '-c', name], check=True, capture_output=True)

    def hook(self, command, event, sid, code=0, client='claude', **payload):
        out = io.StringIO(); text = json.dumps({'hook_event_name': event, 'session_id': sid, 'cwd': str(self.repo), **payload})
        with mock.patch('sys.stdin', io.StringIO(text)), contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main([command, '--hook', '--client', client]), code)
        return out.getvalue()

    def chat(self, sid):
        """A chat full of decisions, with work in it."""
        path = self.home / '.claude/projects/example' / (sid + '.jsonl'); path.parent.mkdir(parents=True, exist_ok=True)
        rows = [{'type': 'user', 'sessionId': sid, 'message': {'content': 'Decision: always use violet. We must never drop the violet table.'}},
                {'type': 'assistant', 'sessionId': sid, 'message': {'content': [{'type': 'tool_use', 'id': 'a', 'name': 'Read', 'input': {}},
                                                                                {'type': 'text', 'text': 'Next step: paint the violet door.'}]}}]
        path.write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8'); return path

    def whole_session(self, sid):
        """Start, one save, a compact, a stop and an end; returns whether the task stayed the same after the save, and where the chat is found."""
        self.hook('brief', 'SessionStart', sid); self.ws('remember', 'Money is integer cents')
        task = core.sole_local_claim(self.root); before = core.task_path(self.root, task).read_bytes(); path = self.chat(sid)
        for event in ('PreCompact', 'Stop', 'SessionEnd'):
            self.hook('nudge', event, sid, transcript_path=str(path), last_assistant_message='Next step: paint the violet door.')
        return before == core.task_path(self.root, task).read_bytes(), on_disk(self.root, 'violet')

    # The option and its line

    def test_the_line_stands_before_the_question_and_a_no_writes_nothing(self):
        before, _ = self.asked('n', '--no-capture')
        self.assertIn(SAYS, before); self.assertNotIn(USUAL, before); self.assertFalse((self.repo / '.ws-start.json').exists()); self.assertFalse((self.home / '.ai-dev-workspace').exists())

    def test_the_option_writes_both_settings(self):
        said = self.set_up('--yes', '--no-capture'); self.assertIn(SAYS, said); self.assertEqual(self.settings(), CHOICE)

    def test_without_the_option_nothing_changes_and_the_preview_names_it(self):
        before, _ = self.asked('y'); self.root = core.find_root(None)
        self.assertIn(USUAL, before); self.assertNotIn(SAYS, before); self.assertEqual(self.settings(), {})

    def test_no_text_says_that_the_chats_are_not_read(self):  # the reminder at the stop still counts the tools in the chat file
        for args in ((), ('--no-capture',)):
            with self.subTest(args): self.assertNotRegex(self.set_up('--dry-run', *args), r'(?i)\b(?:not|never) read\b')

    def without_the_option(self, said):
        """The printed `ws start` commands that lost the option: who copies one would lose the choice."""
        printed = [line for line in re.findall(r'ws start[^`(;\n]*', said) if '--undo' not in line]
        self.assertTrue(printed, said); return [line for line in printed if '--no-capture' not in line]

    def test_every_printed_command_keeps_the_option(self): self.assertEqual(self.without_the_option(self.set_up('--dry-run', '--no-capture')), [])

    def test_a_terminal_says_the_same(self):  # its preview may be shorter
        for args, line in (((), USUAL), (('--no-capture',), SAYS)):
            with self.subTest(args):
                out, err = Terminal(), Terminal()
                with mock.patch('builtins.input', return_value='n'), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    self.assertEqual(cli.main(['start', '--no-import', '--assistants', 'claude', *args]), 0)
                self.assertIn(line, err.getvalue().split('Apply this setup?')[0])
                if args: self.assertEqual(self.without_the_option(err.getvalue()), [])

    def test_a_refused_folder_names_a_command_that_keeps_the_option(self):
        own = self.home / 'elsewhere'; own.mkdir(); subprocess.run(['git', 'init', '-q', str(own)], check=True, capture_output=True)
        other = self.home / 'other'; core.init(other, 'other', repos=[str(own)], clients=[])
        with self.assertRaises(core.WsError) as refused: repo_module.start(workspace=str(other), assistants='claude', no_capture=True)
        self.assertIn('--no-capture', str(refused.exception))

    # Saves work as always

    def test_the_first_save_on_a_new_branch_works(self):
        self.set_up('--yes', '--no-capture'); self.branch('feat/second')
        said = self.ws('remember', 'The export is CSV'); self.assertRegex(said, r'Created and claimed task BR-[0-9a-f]{10} for branch feat/second\.')
        self.assertIn('The export is CSV', self.ws('brief'))
        self.branch('feat/third'); reply = server.handle(self.root, {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': 'remember', 'arguments': {'text': 'The import is CSV'}}})
        self.assertFalse(reply['result'].get('isError'), reply); self.assertIn('The import is CSV', self.ws('brief'))  # an assistant saves the same way

    def test_three_branches_each_in_a_new_session_need_no_other_command(self):
        self.set_up('--yes', '--no-capture')
        for number in (1, 2, 3):
            with self.subTest(number):
                self.branch(f'feat/{number}'); self.hook('brief', 'SessionStart', f'session-{number}')
                self.ws('remember', f'Decision number {number}')
                self.ws('checkpoint', '--status', 'in_progress', '--next', f'Do step {number}', '--note', f'Do not redo=Way {number} is slow')
                self.ws('check', '--', sys.executable, '-c', f'print({number})')
                task = core.task_read(self.root, core.sole_local_claim(self.root))
                self.assertEqual(core.parse_meta(task['text'])['branch'], f'feat/{number}')
                for words in (f'Decision number {number}', f'Do step {number}', f'Way {number} is slow'): self.assertIn(words, task['text'])
                self.assertTrue(core.section(task['text'], 'Evidence').strip())
                self.assertIn(f'Do step {number}', self.hook('brief', 'SessionStart', f'again-{number}'))

    def test_brief_and_resume_say_that_the_first_save_makes_the_task(self):
        self.set_up('--yes', '--no-capture'); self.branch('second-task')
        self.assertEqual(core._branch_hint(self.root), 'Branch second-task has no task yet: the first ws remember or ws checkpoint creates and claims it.')
        self.assertIn("the first save creates or claims this branch's task", resume.build(self.root, notices=[]))

    def test_the_reminder_to_save_stays(self):  # it asks after work, not after mere talk: for that the stop still counts the tools in the chat file
        later = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=31)).isoformat()
        for args in ((), ('--no-capture',)):
            with self.subTest(args):
                self.set_up('--yes', *args); self.ws('remember', 'Money is integer cents'); work = self.chat('11111111-1111-4111-8111-111111111111')
                asked, answered = [json.loads(line) for line in work.read_text(encoding='utf-8').splitlines()]; answered['message']['content'].pop(0)
                talk = work.with_name('talk.jsonl'); talk.write_text(json.dumps(asked) + '\n' + json.dumps(answered) + '\n', encoding='utf-8')
                with mock.patch.object(core, 'now', return_value=later):
                    reply = json.loads(self.hook('nudge', 'Stop', 's', transcript_path=str(work)))
                    self.assertEqual(reply.get('decision'), 'block', reply); self.assertIn('Please checkpoint', reply['reason'])
                    self.assertNotIn('decision', json.loads(self.hook('nudge', 'Stop', 's', transcript_path=str(talk))))

    # Nothing is saved from the chats

    def test_a_chat_full_of_decisions_changes_no_byte(self):
        self.set_up('--yes', '--no-capture'); self.branch('feat/second')
        self.assertEqual(self.whole_session('11111111-1111-4111-8111-111111111111'), (True, []))

    def test_the_same_chat_is_picked_up_in_the_usual_setup(self):  # else the test above would prove nothing
        self.set_up('--yes'); self.branch('feat/second')
        same, found = self.whole_session('11111111-1111-4111-8111-111111111111'); self.assertFalse(same); self.assertTrue(found)

    def codex_goes_on(self, *change):
        """A Codex chat that was captured once, then `ws start` with `change`, then more words, then the start of the next session, which looks back."""
        self.set_up('--yes'); sid = '00000000-0000-4000-8000-000000000001'; path = self.home / '.codex/sessions' / f'rollout-{sid}.jsonl'; path.parent.mkdir(parents=True)
        def say(word):
            rows = [{'type': 'message', 'role': 'user', 'content': [{'type': 'input_text', 'text': f'Decision: always use {word}.'}]}, {'type': 'function_call', 'name': 'shell', 'arguments': '{}'},
                    {'type': 'message', 'role': 'assistant', 'content': [{'type': 'output_text', 'text': f'Next step: paint it {word}.'}]}]
            with path.open('a', encoding='utf-8') as chat: chat.writelines(json.dumps({'type': 'response_item', 'payload': row}) + '\n' for row in rows)
        path.write_text(json.dumps({'type': 'session_meta', 'payload': {'id': sid, 'timestamp': core.now()}}) + '\n', encoding='utf-8')
        self.hook('brief', 'SessionStart', sid, client='codex'); say('amber'); self.hook('nudge', 'Stop', sid, client='codex', transcript_path=str(path))
        self.assertTrue(on_disk(self.root, 'amber')); self.set_up('--yes', *change); say('violet')
        self.hook('brief', 'SessionStart', '00000000-0000-4000-8000-000000000002', client='codex')
        return on_disk(self.root, 'violet')

    def test_a_chat_that_goes_on_after_the_change_is_not_picked_up(self): self.assertEqual(self.codex_goes_on('--no-capture'), []); self.assertTrue(on_disk(self.root, 'amber'))  # what was saved stays

    def test_without_the_change_it_is_picked_up(self): self.assertTrue(self.codex_goes_on())  # else the test above would prove nothing

    def test_a_long_message_passes_and_is_not_saved(self):
        self.set_up('--yes', '--no-capture'); long = 'the violet log line\n' * 400
        self.assertEqual(json.loads(self.hook('paste', 'UserPromptSubmit', 's', prompt=long)), {}); self.assertEqual(on_disk(self.root, 'violet'), [])
        with mock.patch('sys.stdin', io.StringIO(long)): self.ws('paste')  # somebody who runs the command saves on purpose
        self.assertEqual(len(on_disk(self.root, 'violet')), 1)

    # The choice stays

    def test_start_again_an_update_and_undo_keep_the_choice_and_name_it(self):
        self.set_up('--yes', '--no-capture')
        self.assertIn(SAYS, self.set_up('--yes')); self.assertEqual(self.settings(), CHOICE)
        self.age_setup('.claude/rules/ai-dev-workspace.md', b'Old text.\n')
        before, _ = self.asked('y'); self.assertIn(SAYS, before); self.assertEqual(self.settings(), CHOICE)
        (self.root / 'workspace.json').write_text(json.dumps({**core.config(self.root), 'kit_version': '0.4.2'}), encoding='utf-8')
        self.ws('upgrade', '--yes'); self.assertEqual(core.config(self.root)['kit_version'], core.kit_meta()['version']); self.assertEqual(self.settings(), CHOICE)
        self.ws('start', '--undo'); before, _ = self.asked('y'); self.assertIn(SAYS, before); self.assertNotIn(USUAL, before); self.assertEqual(self.settings(), CHOICE)

    def test_a_setup_that_was_stopped_has_the_choice_already(self):
        with mock.patch.object(repo_module, 'record_file', side_effect=OSError('fixture stopped')): self.set_up('--yes', '--no-capture', code=2)
        self.assertEqual(self.settings(), CHOICE)  # before the first hook is written
        before, _ = self.asked('y'); self.assertIn(SAYS, before); self.assertEqual(self.settings(), CHOICE)

    def test_a_repair_with_the_option_writes_it(self):
        with mock.patch.object(repo_module, 'record_file', side_effect=OSError('fixture stopped')): self.set_up('--yes', code=2)
        self.assertEqual(self.settings(), {}); before, _ = self.asked('y', '--no-capture'); self.assertIn(SAYS, before); self.assertEqual(self.settings(), CHOICE)

    def test_a_setup_that_exists_can_change_after_a_question(self):
        self.set_up('--yes'); before, said = self.asked('n', '--no-capture'); self.assertIn('`--no-capture` was not applied. ' + USUAL, said)
        self.assertIn(SAYS, before); self.assertIn('stays in your notes', before); self.assertIn('ws task show', before); self.assertEqual(self.settings(), {})
        said = self.set_up('--dry-run', '--no-capture'); self.assertIn('preview only, run ws start --no-capture to apply it', said); self.assertEqual(self.settings(), {})
        files = {p: p.read_bytes() for p in self.repo.rglob('*') if p.is_file() and '.git' not in p.relative_to(self.repo).parts}
        _, said = self.asked('y', '--no-capture'); self.assertIn('Refreshed setup', said); self.assertEqual(self.settings(), CHOICE)
        self.assertEqual({p: p.read_bytes() for p in files}, files)  # the hooks stay the same text, so no assistant asks for an approval again
        with mock.patch('builtins.input', side_effect=AssertionError('asked twice')): self.set_up('--no-capture')  # nothing left to change

    def test_a_second_worktree_has_the_same_choice(self):
        self.set_up('--yes'); side = self.repo.with_name('side'); subprocess.run(['git', '-C', str(self.repo), 'worktree', 'add', '-q', '-b', 'side', str(side)], check=True, capture_output=True)
        os.chdir(side); before, _ = self.asked('y', '--no-capture')  # its first setup joins the notes of the other one
        self.assertIn(SAYS, before); self.assertIn('for every folder that uses it', before); self.assertEqual(self.settings(), CHOICE)
        os.chdir(self.repo); self.assertIn(SAYS, self.set_up('--yes'))

    # Only `"capture": false`, as before

    def test_the_old_setting_alone_keeps_its_meaning(self):
        self.set_up('--yes'); self.only_the_old_setting(); self.branch('feat/second')
        self.hook('brief', 'SessionStart', 's'); tasks = [t['id'] for t in core.task_list(self.root)]; self.assertEqual(len(tasks), 1)
        said = self.set_up('--yes'); self.assertNotIn(SAYS, said); self.assertEqual(self.settings(), {'capture': False})
        self.hook('paste', 'UserPromptSubmit', 's', code=2, prompt='the violet log line\n' * 400); self.assertEqual(len(on_disk(self.root, 'violet')), 1)  # held back and saved, as before

    # doctor

    def test_doctor_says_it_in_one_line_and_finds_no_fault(self):
        self.set_up('--yes'); usual = self.ws('doctor', '--text', code=None).splitlines()[0]
        self.set_up('--yes', '--no-capture'); self.branch('feat/second'); self.whole_session('11111111-1111-4111-8111-111111111111')
        lines = self.ws('doctor', '--text', code=None).splitlines()
        self.assertEqual([line for line in lines if 'chats' in line], [SAYS])
        self.assertNotIn('disabled_by_config', '\n'.join(lines)); self.assertEqual(lines[0].split()[0], usual.split()[0])

    def test_the_pages_say_the_same_sentence(self):
        for page in ('README.md', 'docs/COMMANDS.md', 'docs/OVERVIEW.md', 'docs/SETUP.md'):
            with self.subTest(page):
                text = (core.KIT / page).read_text(encoding='utf-8'); self.assertIn('`ws start --no-capture`: Nothing is saved from your chats.', text)
                self.assertNotRegex(text, r'(?i)\bchats? (?:is|are) (?:not|never) read\b')


if __name__ == '__main__':
    unittest.main()
