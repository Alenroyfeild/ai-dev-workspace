"""Guard: the SessionStart hook output stays under the smallest client cap (10,000 chars), even for a worst-case record."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fixtures.long_workspace import create
from testutil import rmtree_owned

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

    def make_worst_case(self, size):
        path = self.workspace / 'vault/Tasks/main.md'
        head = path.read_text(encoding='utf-8').split('## Blockers')[0]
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

    def check(self, size):
        self.make_worst_case(size)
        for client in ('claude', 'codex', 'cursor'):
            out = self.hook(client)
            field = out.get('additional_context') or out.get('hookSpecificOutput', {}).get('additionalContext') or ''
            self.assertTrue(field, client)
            self.assertLessEqual(len(field), CAP, client)
            self.assertLessEqual(len(out.get('systemMessage', '')), CAP, client)

    def test_worst_case_record_stays_under_client_caps(self):
        self.check(0)

    def test_unspaced_long_tokens_stay_under_client_caps(self):
        self.check(5000)


if __name__ == '__main__':
    unittest.main()
