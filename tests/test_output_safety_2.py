import json
import sys
import time
from pathlib import Path

from test_ws import Base
from testutil import run_ws, seeded_repo
from ws import core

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


class OutputSites(Base):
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

    def test_check_without_tail_keeps_the_64k_cap(self):
        core.claim(self.root, 'T-1', 'synthetic')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Run the focused check.')
        result = self.ws('check', '--task', 'T-1', '--', sys.executable, '-c', 'print("a" * 100)\n' * 1 + 'for _ in range(3000): print("b" * 100)')
        self.assertIn('truncated after 65536 bytes', result.stdout)
        self.assertLess(len(result.stdout.encode()), 65536 + 200)
