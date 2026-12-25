"""ws doctor names an instruction file that is gone or cannot load, with a command that restores it."""
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from testutil import seeded_repo
from ws import codex_rules, core

BIN = Path(__file__).resolve().parents[1] / 'bin' / 'ws'
RULE = '.claude/rules/ai-dev-workspace.md'
POSIX = os.name != 'nt'


class Case(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.home = self.base / 'home dir'; self.home.mkdir()
        shim = self.base / 'shim'; shim.mkdir()
        (shim / 'ws').write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} -B {shlex.quote(str(BIN))} "$@"\n', encoding='utf-8')
        (shim / 'ws').chmod(0o755)
        patch = mock.patch.dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home), CODEX_HOME=str(self.home / '.codex'),
                                WS_OFFLINE='1', PYTHONDONTWRITEBYTECODE='1', PATH=str(shim) + os.pathsep + os.environ['PATH'])
        patch.start(); self.addCleanup(patch.stop)
        os.environ.pop('CLAUDE_CONFIG_DIR', None)
        self.root = self.home / 'work space'

    def ws(self, repo, *args, code=0):
        run = subprocess.run([sys.executable, '-B', str(BIN), *args], cwd=repo, capture_output=True, encoding='utf-8', errors='replace', timeout=60)
        if code is not None: self.assertEqual(run.returncode, code, run.stdout + run.stderr)
        return run

    def start(self, name='my repo', clients='claude,codex', guards=False):
        repo = self.base / name
        seeded_repo(repo, 'feature/' + name.replace(' ', '-'), {'README.md': 'fixture\n'})
        if not self.root.exists(): core.init(self.root, 'fixture', repos=[str(repo)], clients=[])
        else:
            config = core.config(self.root); config['repos'].append(str(repo))
            (self.root / 'workspace.json').write_text(json.dumps(config), encoding='utf-8')
        if guards: core.pack_add(self.root, 'guards')
        self.ws(repo, 'start', '--yes', '--workspace', str(self.root), '--assistants', clients, '--no-import')
        return repo

    def report(self):
        return json.loads(self.ws(self.base, '--workspace-root', str(self.root), 'doctor').stdout)

    def verdict(self):
        return self.ws(self.base, '--workspace-root', str(self.root), 'doctor', '--text').stdout.splitlines()[0]

    def found(self):
        return [(i['file'], i['state']) for i in self.report()['repo_instruction_files']]

    def command(self):
        return self.report()['repo_instruction_files'][0]['command']


class DoctorInstructionFileTests(Case):
    @unittest.skipUnless(POSIX, 'the repair is run in sh')
    def test_a_deleted_file_is_named_and_the_printed_command_restores_it(self):
        self.start('first', guards=True)
        repo = self.start('second repo')
        for name, mark in ((RULE, b'Private task memory: '), (codex_rules.NAME, b'prefix_rule(')):
            with self.subTest(name):
                (repo / name).unlink()
                line = self.verdict()
                self.assertTrue(line.startswith('Needs attention: '), line)
                self.assertIn(f'instruction file {name} is missing in {repo}.', line)
                command = line.split('`')[1]
                run = subprocess.run(['sh', '-c', command], cwd=self.base, stdin=subprocess.DEVNULL, capture_output=True, encoding='utf-8', errors='replace', timeout=120)
                self.assertEqual(run.returncode, 0, command + '\n' + run.stdout + run.stderr)
                self.assertIn(mark, (repo / name).read_bytes())
                self.assertTrue(self.verdict().startswith('OK'), self.verdict())

    @unittest.skipUnless(POSIX, 'the repair is run in sh')
    def test_the_command_repairs_a_second_worktree_and_keeps_the_shared_memory_without_importing(self):
        main = self.start(clients='claude')
        other = self.base / 'second tree'
        subprocess.run(['git', '-C', str(main), 'worktree', 'add', '-q', '-b', 'feature/second', str(other)], check=True)
        self.ws(other, 'start', '--yes', '--assistants', 'claude', '--no-import')
        record = json.loads((other / '.ws-start.json').read_bytes()); del record['import_memory']  # a record from an older version
        (other / '.ws-start.json').write_text(json.dumps(record), encoding='utf-8')
        saved = self.home / '.claude/projects' / ''.join(c if c.isalnum() else '-' for c in str(other)) / 'memory'
        saved.mkdir(parents=True); (saved / 'MEMORY.md').write_text('refused-note\n', encoding='utf-8')
        (other / RULE).unlink()
        self.assertEqual([(i['repo'], i['file']) for i in self.report()['repo_instruction_files']], [(str(other), RULE)])
        self.assertIn('--no-import', self.command())
        run = subprocess.run(['sh', '-c', self.command()], cwd=self.base, stdin=subprocess.DEVNULL, capture_output=True, encoding='utf-8', errors='replace', timeout=120)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertEqual(json.loads((other / '.ws-start.json').read_bytes())['workspace'], str(self.root))
        self.assertTrue((main / RULE).is_file() and (other / RULE).is_file())
        self.assertTrue(self.verdict().startswith('OK'), self.verdict())
        self.assertFalse(any(b'refused-note' in p.read_bytes() for p in self.root.rglob('*') if p.is_file()))

    def test_a_branch_with_two_tasks_is_still_reported(self):
        repo = self.start()
        core.task_new(self.root, 'second', 'Second', branch='feature/my-repo', repo=str(repo))
        (repo / RULE).unlink()
        self.assertEqual(self.found(), [(RULE, 'missing')])
        if POSIX:  # one of the two is setup's untouched task: `ws start` takes the other one, so its command works
            run = subprocess.run(['sh', '-c', self.command()], cwd=self.base, stdin=subprocess.DEVNULL, capture_output=True, encoding='utf-8', errors='replace', timeout=120)
            self.assertEqual(run.returncode, 0, run.stderr); self.assertTrue((repo / RULE).is_file()); (repo / RULE).unlink()
        core.task_new(self.root, 'third', 'Third', branch='feature/my-repo', repo=str(repo))  # two of their own: `ws start` stops
        self.assertEqual(self.command(), '')
        self.assertTrue(self.verdict().startswith('Needs attention: '), self.verdict())

    def test_done_tasks_do_not_make_doctor_read_the_task_list_again_and_again(self):
        repo = self.start()
        for n in range(5):
            core.task_new(self.root, f'old-{n}', 'Old')
            path = core.task_path(self.root, f'old-{n}')
            core.atomic_write(path, core.set_meta(path.read_text(encoding='utf-8'), {'status': 'done'}))
        (repo / RULE).unlink()
        with mock.patch.object(core, 'task_list', wraps=core.task_list) as listed:
            self.assertEqual(len(core.instruction_file_report(self.root)), 1)
        self.assertLessEqual(listed.call_count, 2)

    def test_damaged_files_are_reported_without_a_command(self):
        repo = self.start()
        target = repo / RULE
        for label, state, damage in (('empty', 'no_block', lambda: target.write_bytes(b'')),
                                     ('own text', 'no_block', lambda: target.write_text('mine\n', encoding='utf-8')),
                                     ('folder', 'unreadable', lambda: (target.unlink(), target.mkdir()))):
            with self.subTest(label):
                damage()
                self.assertEqual(self.found(), [(RULE, state)])
                self.assertEqual(self.command(), '')
                self.assertIn('Next: look at ' + RULE + ' first', self.verdict())

    def test_no_command_beside_a_hand_edited_file_a_done_task_or_a_detached_head(self):
        repo = self.start(clients='claude,gemini')
        (repo / RULE).unlink()
        gemini = (repo / 'GEMINI.md').read_bytes()
        (repo / 'GEMINI.md').write_bytes(gemini + b'mine\n')
        with self.subTest('edited'):
            self.assertEqual(self.command(), '')
            self.assertIn('look at GEMINI.md first', self.verdict())
        (repo / 'GEMINI.md').write_bytes(gemini)
        servers = (repo / '.mcp.json').read_bytes()
        for broken in (b'{', b'[]'):
            (repo / '.mcp.json').write_bytes(broken)
            with self.subTest(broken):
                self.assertEqual(self.command(), '')
                self.assertIn('look at .mcp.json first', self.verdict())
        (repo / '.mcp.json').write_bytes(json.dumps({**json.loads(servers), 'mine': 1}).encode())
        with self.subTest('own key in valid JSON'): self.assertIn('ws start --undo', self.command())
        (repo / '.mcp.json').write_bytes(servers)
        record = core.task_path(self.root, 'feature-my-repo'); text = record.read_text(encoding='utf-8')
        core.atomic_write(record, core.set_meta(text, {'status': 'done', 'claimed_by': '', 'claim_token': ''}))
        with self.subTest('done task'): self.assertEqual(self.command(), '')
        core.atomic_write(record, text)
        subprocess.run(['git', '-C', str(repo), 'checkout', '-q', '--detach'], check=True)
        with self.subTest('detached'): self.assertEqual(self.command(), '')

    def test_added_text_unchosen_moved_and_tracked_files_are_not_reported(self):
        repo = self.start(clients='claude')
        path = repo / RULE
        path.write_bytes(b'\xef\xbb\xbf' + path.read_bytes() + b'mine\n')
        (repo / 'GEMINI.md').write_bytes(b'')
        with self.subTest('added text, unchosen assistant'):
            self.assertEqual(self.found(), [])
            self.assertTrue(self.verdict().startswith('OK'), self.verdict())
        (repo / 'CLAUDE.local.md').write_bytes(path.read_bytes()); path.unlink()
        with self.subTest('moved to CLAUDE.local.md'): self.assertEqual(self.found(), [])
        (repo / 'CLAUDE.local.md').unlink()
        path.write_text('team rule\n', encoding='utf-8')
        subprocess.run(['git', '-C', str(repo), 'add', '-f', RULE], check=True)
        with self.subTest('tracked'): self.assertEqual(self.found(), [])

    def test_never_started_undone_absent_foreign_and_corrupt_records(self):
        repo = self.start()
        never = self.base / 'never'; seeded_repo(never, 'main', {'README.md': 'x\n'})
        config = core.config(self.root); config['repos'] += [str(never), str(self.base / 'no disk' / 'repo')]
        (self.root / 'workspace.json').write_text(json.dumps(config), encoding='utf-8')
        (repo / RULE).unlink()
        record = repo / '.ws-start.json'; saved = record.read_bytes()
        for label, data in (('other workspace', json.dumps(dict(json.loads(saved), workspace=str(self.base / 'other')))), ('corrupt', '{')):
            with self.subTest(label):
                record.write_text(data, encoding='utf-8')
                self.assertEqual(self.found(), [])
        record.write_bytes(saved)
        self.ws(repo, 'start', '--undo')
        with self.subTest('undone, never started, absent'):
            self.assertEqual(self.found(), [])
            self.assertFalse((self.base / 'no disk').exists())

    def test_doctor_keeps_its_keys_and_writes_nothing(self):
        repo = self.start()
        keys = set(self.report())
        (repo / RULE).unlink()
        tree = lambda: {str(p): (p.lstat().st_mtime_ns, p.read_bytes() if p.is_file() else None) for base in (repo, self.root) for p in base.rglob('*')}
        before = tree()
        self.assertEqual(set(self.report()), keys)
        self.verdict()
        self.assertEqual(tree(), before)


if __name__ == '__main__':
    unittest.main()
