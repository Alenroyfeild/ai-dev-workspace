import contextlib
import io
import json
import os
import random
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT))
from ws import cli, core, upgrade  # noqa: E402
from mcp import server  # noqa: E402
from testutil import run_ws


class PasteGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / 'workspace'
        core.init(self.root, 'synthetic')

    def tearDown(self):
        self.tmp.cleanup()

    def invoke_hook(self, client, payload):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr), \
                mock.patch('sys.stdin', io.StringIO(payload if isinstance(payload, str) else json.dumps(payload))):
            code = cli.main(['--workspace-root', str(self.root), 'paste', '--hook', '--client', client])
        return code, stdout.getvalue(), stderr.getvalue()

    def test_paste_reads_stdin_redacts_and_prints_only_digest(self):
        raw = 'error: password=' + 'S' * 20 + '\nordinary context\n'
        proc = subprocess.run([sys.executable, str(KIT / 'bin/ws'), '--workspace-root', str(self.root), 'paste'],
                              cwd=self.root, input=raw, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        digest = json.loads(proc.stdout)
        self.assertIn('distinct_problem_lines', digest)
        self.assertNotEqual(proc.stdout, raw)
        saved = list((self.root / '.ws/inbox').glob('*.log'))
        self.assertEqual(len(saved), 1)
        self.assertNotIn('S' * 20, saved[0].read_text())
        self.assertIn('[REDACTED]', saved[0].read_text())
        self.assertIn('.ws/', (self.root / '.gitignore').read_text())

    LEFT_OUT, OPEN = 'What stood between `<private>` and `</private>` was left out.', 'A `<private>` without its end hides nothing here.'

    def paste(self, raw):
        with mock.patch('sys.stdin', io.StringIO(raw)), contextlib.redirect_stdout(io.StringIO()) as printed:
            self.assertEqual(cli.main(['--workspace-root', str(self.root), 'paste']), 0)
        return json.loads(printed.getvalue()), max((self.root / '.ws/inbox').glob('*.log')).read_text(encoding='utf-8')

    def test_paste_leaves_out_each_private_part_that_has_its_end(self):
        for raw, kept, said in (('error: a\n<private>error: hush</private>\nerror: b\n', 'error: a\n(private)\nerror: b\n', self.LEFT_OUT),
                                ('a <private>hush <PRIVATE>hush</private> hush</private> b\n', 'a (private) b\n', self.LEFT_OUT),  # one inside another
                                ('a </private> b <private>hush\nhush</private> c\n', 'a </private> b (private) c\n', self.LEFT_OUT),  # an end that closes nothing
                                ('user <private> in\nerror: b <private>hush</private>\n', 'user (private)\n', self.LEFT_OUT),  # from the first mark that is open
                                ('<private>\nhush\nuser <private> in\n</private>\nto <private>\n', '(private)\nto <private>\n', self.LEFT_OUT + ' ' + self.OPEN),  # a log inside a closed part
                                ('<private-ip>10.0.0.5</private-ip>\n', '<private-ip>10.0.0.5</private-ip>\n', None),  # another name
                                ('{"a": "<private>hush<\\/private>"}\n', '{"a": "(private)"}\n', self.LEFT_OUT), ('<private why="x">hush</ private > b\n', '(private) b\n', self.LEFT_OUT),
                                ('error: a\n<private>error: b\n', 'error: a\n<private>error: b\n', self.OPEN), ('error: a\n', 'error: a\n', None)):
            with self.subTest(raw=raw):
                digest, saved = self.paste(raw); self.assertEqual((saved, digest.get('private')), (kept, said)); self.assertNotIn('hush', json.dumps(digest))

    def test_an_apple_log_keeps_its_lines(self):
        """macOS and iOS write a bare <private> for each value that the system hides, and never an end."""
        log = ['user <private> signed in'] + [f'step {n} for <private>' for n in range(100)] + ['<Error>: Fatal error: index out of range in CartView.swift:88']
        digest, saved = self.paste('\n'.join(log) + '\n'); self.assertEqual(saved.splitlines(), log); self.assertEqual(digest['problems'], ['L102 (x1): <Error>: Fatal error: index out of range in CartView.swift:#'])
        log.insert(50, '<private>my note: hush</private>'); digest, saved = self.paste('\n'.join(log) + '\n')  # from the first mark to that end: too much is the safe side
        self.assertEqual(saved.splitlines(), ['user (private)'] + log[51:]); self.assertIn('CartView.swift', digest['problems'][0])

    def test_nothing_that_somebody_closed_shows(self):
        rnd = random.Random(1225)
        def part(deep=0): return '<private>' + ''.join(rnd.choice((lambda: 'hush', lambda: 'to <private>\n', lambda: part(deep + 1) if deep < 3 else '', lambda: '\n'))() for _ in range(rnd.randrange(5))) + 'hush</private>'
        for _ in range(3000):
            pieces = [rnd.choice((part, lambda: 'at <private>\n', lambda: 'seen\n'))() for _ in range(rnd.randrange(7))]; end = 'last <private> line'; text = ''.join(pieces) + end
            shown = core.leave_out_private(text)[0]; self.assertNotIn('hush', shown, text); self.assertTrue(shown.endswith(end), text)
            if 'hush' not in text: self.assertEqual(shown, text)
            self.assertEqual(core.leave_out_private(text, keep_lines=True)[0].count('\n'), text.count('\n'))

    def test_the_hook_leaves_a_private_part_of_a_long_prompt_out(self):
        prompt = 'why does it fail?\n<private>hush</private>\n' + 'line\n' * 200
        for client in ('claude', 'codex'):
            with self.subTest(client=client):
                said = ''.join(map(str, self.invoke_hook(client, {'prompt': prompt})))  # Claude Code reads the reason from the error output
                saved = max((self.root / '.ws/inbox').glob('*.log')).read_text(encoding='utf-8'); self.assertIn(self.LEFT_OUT, said); self.assertNotIn('hush', said + saved); self.assertIn('(private)', saved)

    def test_the_digest_of_a_file_leaves_private_parts_out_and_keeps_the_line_numbers(self):
        path = self.root / 'app.log'; path.write_text('error: a\n<private>error: hush\nerror: hush</private>\nerror: b\n', encoding='utf-8')
        digest = core.digest_file(path, root=self.root); self.assertEqual(digest['private'], self.LEFT_OUT); self.assertNotIn('hush', json.dumps(digest)); self.assertEqual(digest['problems'], ['L1 (x1): error: a', 'L4 (x1): error: b'])
        self.assertEqual([core.digest_file(path, root=self.root, focus=word)['focus_matches'] for word in ('hush', 'error')], [[], ['L1: error: a', 'L4: error: b']]); path.write_text('{"<private>hush</private>": 1}', encoding='utf-8')
        self.assertEqual(core.digest_file(path, root=self.root)['json_shape'], {'(private)': 'int'})

    def test_the_command_that_the_hook_names_works_where_the_user_stands(self):
        repo = Path(self.tmp.name) / 'my shop'; (repo / 'src/deep').mkdir(parents=True); subprocess.run(['git', 'init', '-q', str(repo)], check=True)
        env = {**os.environ, 'HOME': self.tmp.name, 'USERPROFILE': self.tmp.name}; run = lambda *args, cwd=repo, **more: run_ws(*args, cwd=cwd, env=env, **more)
        done = run('start', '--yes', '--no-import', '--assistants', 'claude'); self.assertEqual(done.returncode, 0, done.stderr)
        said = run('paste', '--hook', input=json.dumps({'prompt': 'line\n' * 200 + 'Error: boom\n'})); command = re.search(r'`(ws digest \S+ --focus) ', said.stdout + said.stderr)[1]
        for folder in (repo, repo / 'src/deep'):
            with self.subTest(folder=folder.name):
                got = run(*command.split()[1:], 'boom', cwd=folder); self.assertEqual(got.returncode, 0, got.stderr); self.assertEqual(json.loads(got.stdout)['focus_matches'], ['L201: Error: boom'])
        own = repo / '.ws/inbox/mine.log'; own.parent.mkdir(parents=True); own.write_text('Error: mine\n', encoding='utf-8'); self.assertIn('Error: mine', run('digest', '.ws/inbox/mine.log').stdout)  # a file where you stand comes first
        self.assertEqual(run('digest', '.ws/inbox/none.log').returncode, 2)

    def test_paste_bounds_stdin_read_before_saving(self):
        class TrackingInput(io.StringIO):
            def __init__(self, value):
                super().__init__(value)
                self.read_size = None
            def read(self, size=-1):
                self.read_size = size
                return super().read(size)
        source = TrackingInput('x' * 100)
        err = io.StringIO()
        with mock.patch.object(core, 'MAX_READ_BYTES', 3), mock.patch('sys.stdin', source), \
                contextlib.redirect_stderr(err):
            self.assertEqual(cli.main(['--workspace-root', str(self.root), 'paste']), 2)
        self.assertEqual(source.read_size, 4)
        self.assertIn('50 MB', err.getvalue())
        self.assertFalse(list((self.root / '.ws/inbox').glob('*.log')))

    def test_empty_piped_stdin_is_rejected_without_reading_clipboard(self):
        err = io.StringIO()
        with mock.patch('sys.stdin', io.StringIO('')), mock.patch.object(core, 'clipboard_text', side_effect=AssertionError('must not read clipboard')), \
                contextlib.redirect_stderr(err):
            self.assertEqual(cli.main(['--workspace-root', str(self.root), 'paste']), 2)
        self.assertIn('No input on stdin', err.getvalue())
        self.assertFalse(list((self.root / '.ws/inbox').glob('*.log')))

    def test_empty_clipboard_is_rejected(self):
        err = io.StringIO()
        with mock.patch('sys.stdin', mock.Mock(isatty=lambda: True)), mock.patch.object(core, 'clipboard_text', return_value=''), \
                contextlib.redirect_stderr(err):
            self.assertEqual(cli.main(['--workspace-root', str(self.root), 'paste']), 2)
        self.assertIn('Clipboard is empty', err.getvalue())
        self.assertFalse(list((self.root / '.ws/inbox').glob('*.log')))

    def test_paste_reads_clipboard_when_stdin_is_interactive(self):
        stdout = io.StringIO()
        process = mock.Mock(stdout=io.BytesIO(b'clipboard text'), returncode=0)
        with mock.patch.object(core.shutil, 'which', side_effect=lambda name: '/usr/bin/pbpaste' if name == 'pbpaste' else None), \
                mock.patch.object(core.subprocess, 'Popen', return_value=process), \
                mock.patch('sys.stdin', mock.Mock(isatty=lambda: True)), contextlib.redirect_stdout(stdout):
            self.assertEqual(cli.main(['--workspace-root', str(self.root), 'paste']), 0)
        self.assertIn('distinct_problem_lines', stdout.getvalue())
        self.assertEqual(list((self.root / '.ws/inbox').glob('*.log'))[0].read_text(), 'clipboard text')

    def test_focus_matches_precede_deterministic_digest_and_mcp_accepts_focus(self):
        path = self.root / 'focus.log'
        path.write_text('noise\nkeep this\nerror: failed\n')
        result = core.digest_file(path, focus='keep', root=self.root)
        self.assertEqual(list(result)[3], 'focus_matches')
        self.assertEqual(result['focus_matches'], ['L2: keep this'])
        long = self.root / 'long-match.log'
        long.write_text('x' * 3000 + 'needle' + 'y' * 1000)
        snippet = core.digest_file(long, focus='needle', root=self.root)['focus_matches'][0]
        self.assertIn('needle', snippet)
        secret_line = self.root / 'secret-match.log'
        secret = 'A' * 300 + 'needle' + 'B' * 100
        secret_line.write_text('password=' + secret)
        focused = core.digest_file(secret_line, focus='needle', root=self.root)['focus_matches']
        self.assertEqual(len(focused), 1)
        self.assertNotIn(secret, focused[0])
        self.assertIn('[REDACTED]', focused[0])
        self.assertEqual(result['distinct_problem_lines'], 1)
        many = self.root / 'many.log'
        many.write_text('\n'.join(f'hit {n}' for n in range(100)))
        focused = core.digest_file(many, max_lines=2, focus='hit', root=self.root)['focus_matches']
        self.assertEqual(focused, ['L1: hit 0', 'L2: hit 1'])
        proc = run_ws('--workspace-root', self.root, 'digest', path, '--focus', 'keep', cwd=self.root)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)['focus_matches'], ['L2: keep this'])
        with self.assertRaises(core.WsError): core.digest_file(path, focus='[', root=self.root)
        long_line = self.root / 'long.log'
        long_line.write_text('a' * 50000)
        with self.assertRaisesRegex(core.WsError, 'simple regular expressions'):
            core.digest_file(long_line, focus='a.*z', root=self.root)
        self.assertEqual(core.digest_file(path, focus='kee{1,3}p', root=self.root)['focus_matches'], ['L2: keep this'])
        ambiguous = ''.join('(a|aa)' for _ in range(12)) + 'b'
        with self.assertRaisesRegex(core.WsError, 'simple regular expressions'):
            core.digest_file(path, focus=ambiguous, root=self.root)
        for unsafe in ('(a+)+$', 'a*a*a*a*a*b', '(a|aa)+$'):
            with self.subTest(focus=unsafe), self.assertRaisesRegex(core.WsError, 'simple regular expressions'):
                core.digest_file(path, focus=unsafe, root=self.root)
        reply = server.handle(self.root, {'jsonrpc': '2.0', 'method': 'tools/call', 'id': 1, 'params': {
            'name': 'digest_file', 'arguments': {'path': str(path), 'focus': 'keep'}}})
        self.assertEqual(json.loads(reply['result']['content'][0]['text'])['focus_matches'], ['L2: keep this'])

    def test_all_documented_prompt_hooks_block_oversized_prompts(self):
        cases = [('claude', 'UserPromptSubmit'), ('codex', 'UserPromptSubmit'),
                 ('cursor', 'beforeSubmitPrompt'), ('gemini', 'BeforeAgent')]
        prompt = 'line\n' * 151
        for client, event in cases:
            with self.subTest(client=client):
                if client in ('cursor', 'gemini'): core.connect(self.root, client)
                relative = {'claude': '.claude/settings.json', 'codex': '.codex/hooks.json',
                            'cursor': '.cursor/hooks.json', 'gemini': '.gemini/settings.json'}[client]
                hooks = json.loads((self.root / relative).read_text())['hooks']
                self.assertIn(event, hooks)
                handler = hooks[event][0] if client == 'cursor' else hooks[event][0]['hooks'][0]
                command = handler['command']
                self.assertIn(' paste --hook --client ' + client, command)
                argv = shlex.split(core.MISSING_WS_GUARD.sub('', command))  # Claude's shell tail is not part of argv
                if argv[0] == 'powershell.exe': argv = core.encoded_hook_args(argv)
                payload = {'prompt': prompt, 'hook_event_name': event}
                if client == 'cursor': payload['attachments'] = []
                proc = subprocess.run(argv, cwd=self.root, input=json.dumps(payload), capture_output=True, text=True, timeout=15)
                code, stdout, stderr = proc.returncode, proc.stdout, proc.stderr
                blocked = stderr if client == 'claude' else json.loads(stdout)
                self.assertIn('ws digest', str(blocked))
                self.assertEqual(code, 2 if client == 'claude' else 0)
                if client == 'codex': self.assertEqual(blocked['decision'], 'block')
                if client == 'cursor': self.assertFalse(blocked['continue'])
                if client == 'gemini': self.assertEqual(blocked['decision'], 'deny')
                saved = list((self.root / '.ws/inbox').glob('*.log'))
                self.assertTrue(saved)
                self.assertEqual(len(saved[-1].read_text().splitlines()), 151)

    def test_invalid_hook_payloads_are_allowed_for_each_client(self):  # a hook that cannot read its input must not block every prompt
        for client in ('claude', 'codex', 'cursor', 'gemini'):
            for payload in ('{', {}, {'prompt': 7}):
                with self.subTest(client=client, payload=payload):
                    code, stdout, stderr = self.invoke_hook(client, payload)
                    self.assertEqual((code, json.loads(stdout)), (0, {}))

    def test_claude_turns_no_person_typed_are_not_blocked(self):
        report = 'finding\n' * 200
        prompts = (f'<task-notification>\n<task-id>a1</task-id>\n<result>{report}</result>\n</task-notification>',
                   f'<system-reminder>\n{report}</system-reminder>',
                   f'<agent-message from="reviewer">\n{report}</agent-message>',
                   f'Another Claude session sent a message:\n{report}')
        for prompt in prompts:
            with self.subTest(prompt=prompt[:30]):
                code, stdout, stderr = self.invoke_hook('claude', {'hook_event_name': 'UserPromptSubmit', 'prompt': prompt})
                self.assertEqual((code, stdout, stderr), (0, '{}\n', ''))
        self.assertFalse(list((self.root / '.ws/inbox').glob('*.log')))

    def test_wrapper_shapes_seen_in_real_sessions_pass(self):
        report = 'finding\n' * 200
        prompts = (f'<task-notification>\n<task-id>a1</task-id>\n<result>{report}</result>\n</task-notification>',
                   f'<agent-message from="builder">\n{report}</agent-message>',
                   f'Another Claude session sent a message:\n<agent-message from="builder">\n{report}</agent-message>')
        for prompt in prompts:
            with self.subTest(prompt=prompt[:60]):
                code, stdout, stderr = self.invoke_hook('claude', {'hook_event_name': 'UserPromptSubmit', 'prompt': prompt})
                self.assertEqual((code, stdout, stderr), (0, '{}\n', ''))

    def test_large_pastes_that_only_mention_a_wrapper_are_still_blocked(self):
        log = 'error line\n' * 200
        prompts = (log,
                   'why does this fail?\n<task-notification>\n' + log + '</task-notification>',
                   '  <system-reminder>\n' + log + '</system-reminder>',
                   '<task-notification>\n' + log,  # never closed
                   '<agent-message>\n' + log + '</system-reminder>',
                   '<task-notifications>\n' + log + '</task-notifications>')
        for prompt in prompts:
            with self.subTest(prompt=prompt[:30]):
                code, _, stderr = self.invoke_hook('claude', {'hook_event_name': 'UserPromptSubmit', 'prompt': prompt})
                self.assertEqual(code, 2)
                self.assertIn('ws digest', stderr)

    def test_other_clients_still_block_wrapper_shaped_prompts(self):
        prompt = '<task-notification>\n' + 'line\n' * 200 + '</task-notification>'
        for client in ('codex', 'cursor', 'gemini'):
            with self.subTest(client=client):
                code, stdout, _ = self.invoke_hook(client, {'prompt': prompt})
                self.assertIn('ws digest', stdout)

    def test_size_limit_raw_bypass_and_short_prompt(self):
        event = 'UserPromptSubmit'
        too_big = 'x' * (12 * 1024 + 1)
        code, stdout, stderr = self.invoke_hook('codex', {'hook_event_name': event, 'prompt': too_big})
        self.assertEqual(json.loads(stdout)['decision'], 'block')
        self.assertEqual(len(list((self.root / '.ws/inbox').glob('*.log'))), 1)
        code, stdout, _ = self.invoke_hook('codex', {'hook_event_name': event, 'prompt': too_big + '\n!raw'})
        self.assertEqual(json.loads(stdout)['decision'], 'block')
        self.assertEqual(len(list((self.root / '.ws/inbox').glob('*.log'))), 2)
        code, stdout, stderr = self.invoke_hook('codex', {'hook_event_name': event, 'prompt': '!raw\n' + too_big})
        self.assertEqual((code, stdout), (0, '{}\n'))
        self.assertEqual(len(list((self.root / '.ws/inbox').glob('*.log'))), 2)
        code, stdout, _ = self.invoke_hook('codex', {'hook_event_name': event, 'prompt': 'short prompt'})
        self.assertEqual((code, stdout), (0, '{}\n'))

    def test_hook_bounds_json_read_and_blocks_oversized_input(self):
        class TrackingInput(io.StringIO):
            def __init__(self, value):
                super().__init__(value)
                self.read_size = None
            def read(self, size=-1):
                self.read_size = size
                return super().read(size)
        source = TrackingInput(json.dumps({'prompt': 'too large'}))
        stdout = io.StringIO()
        with mock.patch.object(core, 'MAX_READ_BYTES', 3), mock.patch('sys.stdin', source), \
                contextlib.redirect_stdout(stdout):
            self.assertEqual(cli.main(['--workspace-root', str(self.root), 'paste', '--hook', '--client', 'codex']), 0)
        self.assertEqual(source.read_size, 4)
        self.assertEqual(json.loads(stdout.getvalue())['decision'], 'block')

    def test_clipboard_reader_stops_at_size_limit(self):
        class Process:
            def __init__(self):
                self.stdout = io.BytesIO(b'x' * 100)
                self.returncode = 0
                self.killed = False
            def wait(self, timeout=None): return self.returncode
            def kill(self):
                self.killed = True
                self.returncode = -9
        process = Process()
        with mock.patch.object(core, 'MAX_READ_BYTES', 3), \
                mock.patch.object(core.shutil, 'which', side_effect=lambda name: '/fake/pbpaste' if name == 'pbpaste' else None), \
                mock.patch.object(core.subprocess, 'Popen', return_value=process):
            with self.assertRaisesRegex(core.WsError, '50 MB'):
                core.clipboard_text()
        self.assertTrue(process.killed)

    def test_clipboard_reader_tries_next_available_command(self):
        class Process:
            def __init__(self, data, code):
                self.stdout = io.BytesIO(data)
                self.returncode = code
            def wait(self, timeout=None): return self.returncode
            def kill(self): self.returncode = -9
        processes = [Process(b'', 1), Process(b'fallback text', 0)]
        which = lambda name: '/fake/' + name if name in ('pbpaste', 'xclip') else None
        with mock.patch.object(core.shutil, 'which', side_effect=which), \
                mock.patch.object(core.subprocess, 'Popen', side_effect=processes):
            self.assertEqual(core.clipboard_text(), 'fallback text')

    def test_clipboard_text_decodes_utf8_strictly(self):
        class Process:
            def __init__(self, data):
                self.stdout = io.BytesIO(data)
                self.returncode = 0
            def wait(self, timeout=None): return self.returncode
            def kill(self): self.returncode = -9
        for data, valid in ((b'caf\xc3\xa9', True), (b'caf\xff', False)):
            with self.subTest(valid=valid), \
                    mock.patch.object(core.shutil, 'which', side_effect=lambda name: '/fake/pbpaste' if name == 'pbpaste' else None), \
                    mock.patch.object(core.subprocess, 'Popen', return_value=Process(data)):
                if valid: self.assertEqual(core.clipboard_text(), 'café')
                else:
                    with self.assertRaisesRegex(core.WsError, 'valid UTF-8'):
                        core.clipboard_text()

    def test_block_response_survives_prompt_save_limit(self):
        prompt = 'x' * (12 * 1024 + 1)
        for client in ('claude', 'codex', 'cursor', 'gemini'):
            with self.subTest(client=client), mock.patch.object(core, 'paste_save', side_effect=core.WsError('synthetic write failure')):
                code, stdout, stderr = self.invoke_hook(client, {'hook_event_name': 'UserPromptSubmit', 'prompt': prompt})
                response = stderr if client == 'claude' else json.loads(stdout)
                self.assertIn('short question', str(response))
                self.assertEqual(code, 2 if client == 'claude' else 0)
                if client == 'codex': self.assertEqual(response['decision'], 'block')
                if client == 'cursor': self.assertFalse(response['continue'])
                if client == 'gemini': self.assertEqual(response['decision'], 'deny')
        self.assertFalse(list((self.root / '.ws/inbox').glob('*.log')))

    def test_local_summary_is_gated_by_configured_pack(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), mock.patch.object(cli.subprocess, 'run', side_effect=AssertionError('must not run')):
            self.assertEqual(cli.main(['--workspace-root', str(self.root), 'digest', str(KIT / 'kit.json'), '--local-summary']), 2)
        self.assertIn('local-llm pack', err.getvalue())
        config = core.config(self.root); config['packs'].append('local-llm')
        (self.root / 'workspace.json').write_text(json.dumps(config))
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout), mock.patch.object(cli.subprocess, 'run',
                return_value=subprocess.CompletedProcess([], 0, 'password=verylongsecretvalue\n', '')) as run:
            self.assertEqual(cli.main(['--workspace-root', str(self.root), 'digest', str(KIT / 'kit.json'), '--local-summary']), 0)
        summary = json.loads(stdout.getvalue())['local_summary']
        self.assertIn('[REDACTED]', summary)
        self.assertEqual(run.call_args.args[0][1], str(KIT / 'packs/local-llm/summarize.py'))
        self.assertNotIn('verylongsecretvalue', stdout.getvalue())

    def test_local_summary_errors_are_redacted(self):
        config = core.config(self.root); config['packs'].append('local-llm')
        (self.root / 'workspace.json').write_text(json.dumps(config))
        err = io.StringIO()
        failed = subprocess.CompletedProcess([], 1, '', 'token=verylongsecretvalue')
        with contextlib.redirect_stderr(err), mock.patch.object(cli.subprocess, 'run', return_value=failed):
            self.assertEqual(cli.main(['--workspace-root', str(self.root), 'digest', str(KIT / 'kit.json'), '--local-summary']), 2)
        self.assertNotIn('verylongsecretvalue', err.getvalue())
        self.assertIn('[REDACTED]', err.getvalue())

    def test_local_summary_launch_errors_are_redacted_without_partial_output(self):
        config = core.config(self.root); config['packs'].append('local-llm')
        (self.root / 'workspace.json').write_text(json.dumps(config))
        stdout, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(err), \
                mock.patch.object(cli.subprocess, 'run', side_effect=OSError('password=verylongsecretvalue')):
            self.assertEqual(cli.main(['--workspace-root', str(self.root), 'digest', str(KIT / 'kit.json'), '--local-summary']), 2)
        self.assertEqual(stdout.getvalue(), '')
        self.assertNotIn('verylongsecretvalue', err.getvalue())

    def test_upgrade_adds_guard_without_replacing_a_user_prompt_hook(self):
        desired = core.memory_hooks(self.root, 'codex')
        old = json.loads(json.dumps(desired))
        del old['hooks']['UserPromptSubmit']
        user_hook = {'hooks': [{'type': 'command', 'command': 'user-prompt-hook'}]}
        old['hooks']['UserPromptSubmit'] = [user_hook]
        merged = json.loads(upgrade.hooks(json.dumps(old), json.dumps(desired)))
        self.assertEqual(merged['hooks']['UserPromptSubmit'][0], user_hook)
        self.assertIn('paste --hook --client codex', merged['hooks']['UserPromptSubmit'][1]['hooks'][0]['command'])


if __name__ == '__main__':
    unittest.main()
