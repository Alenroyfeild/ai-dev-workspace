"""Guard: the SessionStart hook output stays under the smallest client cap (10,000 chars), even for a worst-case record."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fixtures.long_workspace import create
from testutil import rmtree_owned
from ws import core

KIT = Path(__file__).resolve().parents[1]
CAP = 10000  # Claude Code additionalContext and Codex hook output (about 2,500 tokens)


def words(n, size=0):
    return ' '.join(('x' * size) if size else f'word{i}' for i in range(n))


class ClientContextCapTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='ws-caps-')
        self.addCleanup(lambda: (rmtree_owned(self.temp.name, self.temp.name), self.temp.cleanup()))
        home = Path(self.temp.name).resolve() / 'home'
        self.workspace, self.repo = create(home)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(('WS_', 'GIT_')) and k != 'PYTHONPATH'}
        self.env.update(HOME=str(home), USERPROFILE=str(home), CODEX_HOME=str(home / '.codex'),
                        CLAUDE_CONFIG_DIR=str(home / '.claude'), WS_OFFLINE='1', PYTHONDONTWRITEBYTECODE='1',
                        GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
        patch = mock.patch.dict(os.environ, self.env, clear=True)
        patch.start(); self.addCleanup(patch.stop)

    def brief_task_id(self):
        """The task id the SessionStart brief reads (`core.session_task` may pick the branch task, not `main`)."""
        out = self.hook('claude')
        match = re.search(r'^Task (\S+?):', out['hookSpecificOutput']['additionalContext'], re.M)
        self.assertTrue(match, out)
        return match.group(1)

    def make_worst_case(self, size, index=True, rich=False):
        path = self.workspace / f'vault/Tasks/{self.brief_task_id()}.md'
        head = path.read_text(encoding='utf-8').split('## Blockers')[0]
        if not index:  # a short Handoff keeps the brief off the compact index path, so the per-field word and char caps apply
            if rich:  # every optional field filled, so the word limit of the whole text is what binds
                head = head.replace('## Acceptance criteria\n', '## Acceptance criteria\n- [ ] ' + words(40, size) + '\n', 1)
                head = head.replace('## Evidence\n', '## Evidence\n' + '\n'.join(f'- Evidence {i}: ' + words(100, size) for i in range(4)) + '\n', 1)
            path.write_text(head
                            + '## Blockers\n- ' + words(300, size) + '\n\n## Next action\n' + words(3000, size)
                            + '\n\n## Handoff\nDecision: ' + words(70, size) + '\n\n## Do not redo\n'
                            + '\n'.join(f'- Do not redo {i}: ' + words(200, size) for i in range(8))
                            + ('\n\n## Imported memory\n' + '\n'.join('- ' + words(3, size) for _ in range(30)) if rich else '') + '\n',
                            encoding='utf-8')
        else:
            path.write_text(head + '## Blockers\n' + '\n'.join(f'- Blocker {i}: ' + words(300, size) for i in range(30))
                            + '\n\n## Next action\n' + words(3000, size) + '\n\n## Handoff\n'
                            + '\n'.join([f'Checkpoint {i:03d} (2026-10-01): ' + words(200, size) for i in range(60)]
                                        + [f'Decision: decision {i} ' + words(150, size) for i in range(80)])
                            + '\n\n## Do not redo\n' + '\n'.join(f'- Do not redo {i}: ' + words(200, size) for i in range(80)) + '\n',
                            encoding='utf-8')
        for i in range(10):
            (self.workspace / f'vault/Tasks/T{i}.md').write_text(
                f'---\nid: T{i}\nformat: 1\nstatus: in_progress\nscope: private\ncreated: 2026-10-01\nupdated: 2026-10-01\n'
                f'branch:\nrepo:\nclaimed_by:\nclaim_token:\nclaimed_at:\n---\n\n# Other {i} {words(100, size)}\n\n'
                f'## Next action\n{words(100, size)}\n', encoding='utf-8')

    def hook(self, client):
        event = 'sessionStart' if client == 'cursor' else 'SessionStart'
        run = subprocess.run([sys.executable, str(KIT / 'bin/ws'), 'brief', '--hook', '--client', client], cwd=self.repo,
                             env=self.env, text=True, capture_output=True, timeout=120,
                             input=json.dumps({'hook_event_name': event, 'session_id': 's-' + client, 'cwd': str(self.repo)}))
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def check(self, size, max_words=None, index=True, max_chars=CAP, rich=False):
        self.make_worst_case(size, index, rich)
        lengths = {}
        for client in ('claude', 'codex', 'cursor'):
            out = self.hook(client)
            field = out.get('additional_context') or out.get('hookSpecificOutput', {}).get('additionalContext') or ''
            if client == 'codex':  # the fixed rules block Claude gets from its rules file; bounded here, then measured apart
                field, mark, rules = field.partition('\n\nPrivate task memory: ')
                self.assertTrue(mark and len(rules) < 1000, rules)
            self.assertTrue(field, client)
            self.assertNotIn('Not saved yet', field, f'{client}: the brief read an empty task, not the worst-case record')
            self.assertGreater(len(field), 300, f'{client}: the brief is too small to be the worst-case record')
            self.assertLessEqual(len(field), max_chars, client)
            lengths[client] = len(field)
            if max_words:
                bare = [line for line in field.splitlines() if not line.startswith('Done when: ')]  # that line has words of its own
                self.assertEqual(len(field.splitlines()) - len(bare), int(rich))
                self.assertLessEqual(len(' '.join(bare).split()), max_words, f'{client}: the brief word cap is not holding')
                self.assertLess(len(field.split()), 280, client)  # what the docs promise
            self.assertLessEqual(len(out.get('systemMessage', '')), CAP, client)
        print(f'size={size} brief chars per client: {lengths}', file=sys.stderr)

    def test_worst_case_record_stays_under_client_caps(self):
        self.check(0)

    def test_unspaced_long_tokens_stay_under_client_caps(self):
        self.check(500)  # 52,000 tokens x 500 chars is about 26 MB, under core.MAX_READ_BYTES (50 MB); at 5000 the record is unreadable

    def test_many_short_words_stay_under_the_word_cap(self):
        self.check(1, max_words=279 - core.DONE_WHEN_WORDS, index=False, rich=True)  # one-letter words fit the char clips, so only the word cap (BRIEF_TOTAL_WORDS, 280) holds the size

    def test_long_fields_stay_under_the_char_clips(self):
        self.check(500, index=False, max_chars=1600)  # clipped real output is about 1,200; unclipped it is about 2,000


if __name__ == '__main__':
    unittest.main()
