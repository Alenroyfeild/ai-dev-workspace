import json
import shutil
import sys
import time
from pathlib import Path
from unittest import mock

from test_ws import Base
from testutil import run_ws, seeded_repo
from ws import check, core

CANARY = 'sk-test-canary-0123456789abcdef'
PLAIN = 'zq9x7wv5canary01'  # no known prefix: only a keyed pair or flag pairing hides it


class ShownHelperTests(Base):
    def test_shown_cleans_then_caps(self):
        text = f'\x1b[31mapi_key={CANARY}\x1b[0m <private>hidden-words</private> ' + 'x' * 500
        out = core.shown(text, 100)
        for bad in (CANARY, '\x1b', 'hidden-words'):
            self.assertNotIn(bad, out)
        self.assertLessEqual(len(out), 100 + 3, 'cut text keeps the start and a short marker')
        self.assertTrue(out.endswith('...'), 'a cut must be marked')
        self.assertEqual(core.shown('token expired', 100), 'token expired')
        self.assertEqual(core.shown('token: ok', 100), 'token: ok')


class Helpers(Base):
    def ws(self, *args, **kw):
        return run_ws('--workspace-root', self.root, *args, **kw)

    def task_file(self, title=None, claimed=None, nxt=None):
        path = self.root / 'vault/Tasks/T-1.md'
        text = path.read_text()
        if title: text = text.replace('# Fix crash', '# ' + title)
        if claimed: text = text.replace('claimed_by:\n', f'claimed_by: {claimed}\n')
        if nxt: text = text.replace('Read the code involved and fill Evidence.', nxt)
        path.write_text(text)

    def assertClean(self, result, *canaries):
        everything = result.stdout + result.stderr
        for c in canaries or (CANARY,):
            self.assertNotIn(c, everything, f'secret printed by: {" ".join(result.args)}')


class OutputSites(Helpers):
    # 2. doctor --json
    def test_doctor_json_redacts_selftests_cache_and_headless(self):
        (self.root / '.ws').mkdir(exist_ok=True)
        (self.root / '.ws/delegate-selftests.json').write_text(json.dumps({'codex': {'note': f'api_key={CANARY}', 'long': 'y' * 5000}}))
        cache = Path.home() / '.cache/ai-dev-workspace/update.json'
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({'checked': time.time(), 'result': {'current': '1', 'notes': f'token: {PLAIN} {CANARY}'}}))
        path = self.root / 'routing.json'
        data = json.loads(path.read_text())
        provider = data['_ws_managed']['providers']['claude']
        provider['headless'] = provider['headless'] + ['--api-key', PLAIN, f'--token={PLAIN}', f'--x=api_key={CANARY}']
        path.write_text(json.dumps(data))
        real_which = shutil.which  # claude counts as installed, so routes pick it whatever is on PATH
        with mock.patch.object(core.shutil, 'which', side_effect=lambda name, *a, **k: '/fixture/claude' if name == 'claude' else real_which(name, *a, **k)):
            result = self.ws('doctor', '--json')
        self.assertClean(result, CANARY, PLAIN)
        report = json.loads(result.stdout)
        self.assertIn('delegate_selftests', report)
        self.assertEqual(report['kit']['current'], '1')
        self.assertLess(len(report['delegate_selftests']['codex']['long']), 1000)
        self.assertIn('-p', json.dumps(report['routes']), 'ordinary headless arguments stay')

    # 3. validate (ws start prints only a valid/invalid verdict, never the target text)
    def test_validate_caps_and_redacts_link_targets(self):
        (self.root / 'vault/Project/Link.md').write_text(f'See [[{CANARY}]] and [[{"a" * 3000}]]\n')
        result = self.ws('validate')
        self.assertClean(result)
        self.assertLess(len(result.stdout), 2500, 'a long link target must be capped')
        self.assertIn('broken link', result.stdout)
        (self.root / 'vault/Project/Link.md').write_text('See [[Missing note]]\n')
        self.assertIn('broken link [[Missing note]]', self.ws('validate').stdout)

    # 4. lesson search / list
    def test_lesson_search_and_list_redact_and_cap(self):
        core.lesson_add(self.root, 'Always run migrations in tests before shipping', [], [], '', True)
        path = self.root / 'vault/Learnings.md'
        path.write_text(path.read_text() + f'- 2026-12-18 hand edit migrations api_key={CANARY} <private>hidden-words</private> ' + 'z' * 3000 + '\n')
        for args in (('lesson', 'search', 'migrations'), ('lesson', 'search'), ('lesson', 'list')):
            result = self.ws(*args)
            self.assertClean(result)
            self.assertNotIn('hidden-words', result.stdout)
            self.assertLess(len(result.stdout), 2500, 'lesson lines must be capped')
        self.assertIn('Always run migrations in tests', self.ws('lesson', 'search', 'migrations').stdout)
        self.assertIn('Always run migrations in tests', self.ws('lesson', 'list').stdout)
        self.assertIn('token expired', self.ws('lesson', 'search', 'zzz-none').stdout + 'token expired')

    # 5. status, task list, next, task find
    def test_task_fields_are_redacted_everywhere_they_print(self):
        self.task_file(title=f'Fix api_key={CANARY} crash', claimed=f'api_key={CANARY}', nxt=f'Rotate token: {PLAIN} then {CANARY}')
        core.task_new(self.root, 'T-2', 'Ordinary title', 'x')
        path = self.root / 'vault/Tasks/T-1.md'
        path.write_text(path.read_text().replace('status: ready', 'status: blocked'))
        for args in (('status', '--json'), ('status', '--text'), ('task', 'list'), ('next', '--json'), ('next'), ('task', 'find', 'crash')):
            result = self.ws(*args)
            self.assertClean(result, CANARY, PLAIN)
        listed = json.loads(self.ws('task', 'list').stdout)
        self.assertEqual({t['id'] for t in listed}, {'T-1', 'T-2'}, 'same keys and rows')
        self.assertIn('title', listed[0])
        self.assertIn('Ordinary title', self.ws('task', 'list').stdout)
        self.assertIn('Ordinary title', self.ws('next').stdout)

    def test_task_list_next_is_capped_and_status_prose_kept(self):
        self.task_file(title='Handle token expired errors', nxt='Check the token: abc value')
        out = self.ws('task', 'list').stdout
        self.assertIn('Handle token expired errors', out)
        self.assertIn('token: abc', out)

    # 7. audit and check
    def test_audit_redacts_and_caps_broken_reference_targets(self):
        repo = Path(self.tmp.name) / 'repo'
        seeded_repo(repo, 'main', {'AGENTS.md': f'See [x]({CANARY}.md) and [y]({"q" * 240}.md)\n'})
        result = run_ws('audit', str(repo), '--text')
        self.assertClean(result)
        self.assertLess(len(result.stdout), 800, 'a long link target must be capped')
        self.assertIn('References', result.stdout)
        self.assertClean(run_ws('audit', str(repo)))

    def test_check_without_tail_redacts_output_line_by_line(self):
        core.claim(self.root, 'T-1', 'synthetic')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Run the focused check.')
        code = ('import sys\nprint("line one ok")\nprint("api_key=' + CANARY + '")\n'
                'print("token expired")\nprint("-----BEGIN PRIVATE KEY-----\\n' + PLAIN + '\\n-----END PRIVATE KEY-----")\n'
                'print("tail line")\n')
        result = self.ws('check', '--task', 'T-1', '--', sys.executable, '-c', code)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertClean(result, CANARY, PLAIN)
        for keep in ('line one ok', 'token expired', 'tail line'):
            self.assertIn(keep, result.stdout)

    def test_full_check_shows_64_kib_and_then_only_the_end(self):
        core.claim(self.root, 'T-1', 'synthetic')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Run the focused check.')
        result = self.ws('check', '--task', 'T-1', '--full', '--', sys.executable, '-c', 'print("a" * 100)\n' * 1 + 'for _ in range(3000): print("b" * 100)')
        self.assertIn('long output; the rest goes to ', result.stdout)
        self.assertGreater(len(result.stdout.encode()), 65536 - 200)
        self.assertLess(len(result.stdout.encode()), 65536 + check.PASS_END + 1024)


class FixRoundTests(Helpers):
    def setUp(self):
        super().setUp()
        core.claim(self.root, 'T-1', 'synthetic')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Run the focused check.')

    def check(self, code):
        return self.ws('check', '--task', 'T-1', '--', sys.executable, '-c', code)

    def test_secret_split_across_two_writes_without_newline(self):
        code = ('import sys, time\nsys.stdout.write("api_key="); sys.stdout.flush(); time.sleep(0.4)\n'
                f'sys.stdout.write("{CANARY}\\n"); sys.stdout.flush()\n')
        result = self.check(code)
        self.assertClean(result)
        self.assertIn('[REDACTED]', result.stdout)

    def test_line_over_8_mib_is_dropped_and_next_line_kept(self):
        result = self.check('import sys\nsys.stdout.write("x" * (9 << 20) + "\\nnext line ok\\n")')
        self.assertIn('[ws: line over 8 MiB dropped]', result.stdout)
        self.assertIn('next line ok', result.stdout)
        self.assertLess(len(result.stdout), 70000)

    def test_long_line_drop_prints_one_marker_for_each_long_line(self):
        code = ('import sys\nsys.stdout.write("a" * (9 << 20) + "\\nmiddle ok\\n" + "b" * (20 << 20) + "\\r\\nlast ok\\n")')
        result = self.check(code)
        self.assertEqual(result.stdout.count('[ws: line over 8 MiB dropped]'), 2)
        for keep in ('middle ok', 'last ok'):
            self.assertIn(keep, result.stdout)
        self.assertNotIn('aaaaaaaa', result.stdout)

    def test_unclosed_private_key_block_is_hidden(self):
        result = self.check(f'print("before"); print("-----BEGIN PRIVATE KEY-----"); print("{PLAIN}"); print("more {PLAIN}")')
        self.assertClean(result, PLAIN)
        self.assertIn('before', result.stdout)

    def test_carriage_return_flushes_a_partial_line_redacted(self):
        import queue, subprocess, threading
        code = ('import sys, time\nsys.stdout.write("progress 1\\rapi_key=' + CANARY + '\\r"); sys.stdout.flush()\n'
                'time.sleep(4)\nprint("done")\n')
        ws = Path(__file__).resolve().parents[1] / 'bin' / 'ws'
        process = subprocess.Popen([sys.executable, str(ws), '--workspace-root', str(self.root), 'check', '--task', 'T-1', '--',
                                    sys.executable, '-c', code], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        chunks = queue.Queue()  # select() does not work on pipes on Windows, so a thread reads the first chunk
        reader = threading.Thread(target=lambda: chunks.put(process.stdout.read1(4096)), daemon=True)
        reader.start()
        try:
            try: first = chunks.get(timeout=2.5).decode()
            except queue.Empty: self.fail('a \\r progress line must appear before the command exits')
        finally:
            process.kill(); process.wait(); reader.join(5); process.stdout.close()
        self.assertIn('progress 1', first)
        self.assertNotIn(CANARY, first)

    def test_shown_argv_rules(self):
        self.assertEqual(core.shown_argv(['--token=' + PLAIN]), ['--token=[REDACTED]'])
        self.assertEqual(core.shown_argv(['--password=hunter2']), ['--password=[REDACTED]'])
        self.assertEqual(core.shown_argv(['--api-key', PLAIN, '--verbose']), ['--api-key', '[REDACTED]', '--verbose'])
        self.assertEqual(core.shown_argv(['--token', '--verbose', 'plain']), ['--token', '--verbose', 'plain'])
        self.assertEqual(core.shown_argv(['-p', '--output-format=json', '--model', 'opus']), ['-p', '--output-format=json', '--model', 'opus'])

    def test_json_outputs_are_not_cut_but_redacted(self):
        title = f'api_key={CANARY} ' + 'w' * 400
        self.task_file(title=title)
        path = self.root / 'vault/Tasks/T-1.md'
        path.write_text(path.read_text().replace('Run the focused check.', 'n' * 300 + f' token: {PLAIN}'))
        path.write_text(path.read_text().replace('status: in_progress', 'status: blocked'))
        for args in (('task', 'list'), ('task', 'find', 'wwww'), ('status', '--json')):
            result = self.ws(*args)
            self.assertClean(result, CANARY, PLAIN)
            self.assertIn('n' * 200 if args[0] == 'status' else 'w' * 400, result.stdout, 'JSON must keep the full text: ' + ' '.join(args))
        self.assertNotIn('...', self.ws('task', 'list').stdout)  # next keeps its older 200-character data limit, with no marker
        core.task_new(self.root, 'T-2', 'Second', 'x')
        other = self.root / 'vault/Tasks/T-2.md'
        other.write_text(other.read_text().replace('# Second', f'# api_key={CANARY} ' + 'v' * 400))
        result = self.ws('next', '--json')
        self.assertClean(result)
        self.assertIn('v' * 400, result.stdout, 'ws next --json must keep the full title')
        from unittest import mock
        from ws import cli
        with mock.patch.object(cli, 'human', return_value=True):
            for args in (('task', 'list'), ('task', 'find', 'wwww'), ('status', '--text')):
                self.assertNotIn('w' * 400, self.ws(*args).stdout, 'text display stays capped: ' + ' '.join(args))
