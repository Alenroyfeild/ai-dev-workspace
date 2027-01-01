import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT))
from ws import core


def code_block(path, heading):
    lines = path.read_text(encoding='utf-8').splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(heading))
    opening = next(i for i in range(start + 1, len(lines)) if lines[i].startswith('```'))
    closing = next(i for i in range(opening + 1, len(lines)) if lines[i].startswith('```'))
    return '\n'.join(lines[opening + 1:closing]) + '\n'


@unittest.skipIf(os.name == 'nt', 'The documented quick-start shell blocks use POSIX syntax.')
class DocsSmokeTests(unittest.TestCase):
    def test_readme_places_limits_next_to_memory_and_privacy_claims(self):
        text = (KIT / 'README.md').read_text(encoding='utf-8')
        lines = (text + '\n' + (KIT / 'docs/OVERVIEW.md').read_text(encoding='utf-8')).splitlines()
        line = lambda marker: next(value for value in lines if marker in value)
        self.assertIn('bounded', line('**Switch Claude Code ↔ Codex'))
        self.assertIn('unverified', line('| Session brief |'))
        self.assertIn('explicit', line('| Decisions & handoffs |'))
        self.assertIn('bounded', line('| Dead ends |'))
        self.assertIn('user asks or approves', line('| Lessons |'))
        experimental = (KIT / 'docs/ADVANCED.md').read_text(encoding='utf-8').split('## Experimental features\n', 1)[1].split('\n## ', 1)[0].splitlines()
        self.assertIn('4096', next(value for value in experimental if '| `ws digest`' in value))  # Experimental, not in the README
        privacy = text.split('## Privacy & safety', 1)[1].split('## ', 1)[0]
        self.assertIn('names or amounts', privacy)
        self.assertIn('WS_OFFLINE=1', privacy)
        self.assertIn('once a day', privacy)

    def test_pack_docs_explain_private_pack_removal(self):
        docs = (KIT / 'docs/COMMANDS.md').read_text(encoding='utf-8')
        self.assertIn('`ws pack remove <name>`', docs)
        self.assertIn('private pack', docs.lower())
        self.assertIn('edited files are kept', docs.lower())

    def test_run_log_docs_list_supported_result_values(self):
        docs = (KIT / 'docs/COMMANDS.md').read_text(encoding='utf-8')
        self.assertIn('`--result ok|failed|rejected|accepted|skipped`', docs)

    def test_quick_start_blocks_run_in_throwaway_workspaces(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp); home = base / 'home'; fakebin = base / 'bin'
            home.mkdir(); fakebin.mkdir()
            (home / 'code').mkdir()
            demo_temp = base / 'demo temp'; demo_temp.mkdir()
            (home / 'code/myapp').mkdir()
            ws = fakebin / 'ws'; ws.symlink_to(KIT / 'bin/ws')
            pipx = fakebin / 'pipx'
            pipx.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$PIPX_LOG"\n')
            pipx.chmod(0o755)
            git = fakebin / 'git'
            git.write_text(f'''#!/usr/bin/env python3
import os, sys
args = sys.argv[1:]
if args[:1] == ['clone'] and args[1].startswith('https://github.com/Alenroyfeild/ai-dev-workspace'):
    args[1] = os.environ['WS_KIT_SOURCE']
os.execv({shutil.which('git')!r}, [{shutil.which('git')!r}, *args])
''')
            git.chmod(0o755)
            env = dict(os.environ, HOME=str(home), USER='synthetic', PATH=str(fakebin) + os.pathsep + os.environ['PATH'],
                       PIPX_LOG=str(base / 'pipx.log'), WS_KIT_SOURCE=str(KIT),
                       TMPDIR=str(demo_temp), GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=str(base / 'gitconfig'),
                       GIT_AUTHOR_NAME='Synthetic', GIT_AUTHOR_EMAIL='synthetic@example.invalid',
                       GIT_COMMITTER_NAME='Synthetic', GIT_COMMITTER_EMAIL='synthetic@example.invalid')
            subprocess.run([shutil.which('git'), 'init', '-q', '-b', 'synthetic'], cwd=home / 'code/myapp', env=env, check=True)
            commands = (
                (KIT / 'docs/TUTORIAL.md', '## 2. Connect the repo', base),
                (KIT / 'docs/SETUP.md', '## 1. Install the kit', base),
                (KIT / 'docs/SETUP.md', '## 2. Create a workspace', base),
            )
            for document, heading, cwd in commands:
                block = code_block(document, heading)
                if document.name == 'TUTORIAL.md':  # the real install needs the network; ws is already on PATH here
                    block = (code_block(document, 'Run the offline demo:') + code_block(document, 'Now make a fresh demo repo') + block
                             + code_block(document, '## 3. Session 1: save a decision and a next step')
                             + code_block(document, 'The following is the manual fallback for saving where you are')
                             + code_block(document, '## 4. Session 2: what the next assistant sees'))
                result = subprocess.run(['/bin/bash', '-e', '-c', block], cwd=cwd,
                                        env=env, input='y\n', text=True, capture_output=True, timeout=30)
                self.assertEqual(result.returncode, 0, f'{document.name} {heading}: {result.stderr}')
                if document.name == 'TUTORIAL.md':  # the new session's brief shows what the first session saved
                    self.assertIn('retry wrapper', result.stdout)
                    self.assertIn('retry test', result.stdout)
                    self.assertIn('Raw requests were tried; they duplicate writes', result.stdout)
            workspace = base / 'my-workspace'
            core.init(workspace, 'team-smoke')
            core.task_new(workspace, 'T-1', 'Synthetic task')
            remote = base / 'team.git'
            subprocess.run([shutil.which('git'), 'init', '--bare', str(remote)], check=True, capture_output=True)
            env['WORKSPACE_REMOTE'] = str(remote)
            result = subprocess.run(['/bin/bash', '-e', '-c', code_block(KIT / 'docs/TEAM.md', '## Set up')],
                                    cwd=base, env=env, text=True, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, f'TEAM.md setup: {result.stderr}')
            claim = re.search(r'`(ws claim[^`]+)`', (KIT / 'docs/TEAM.md').read_text(encoding='utf-8'))
            self.assertIsNotNone(claim)
            result = subprocess.run(['/bin/bash', '-e', '-c', claim[1]], cwd=workspace, env=env,
                                    text=True, capture_output=True, timeout=15)
            self.assertEqual(result.returncode, 0, f'TEAM.md claim: {result.stderr}')

    def test_the_block_for_your_own_repository(self):
        """Setup and saving are separate; the second block is run only after confirmed setup."""
        quick = (KIT / 'README.md').read_text(encoding='utf-8').split('## Quick start', 1)[1].split('\n## ', 1)[0]
        for block in re.findall(r'```bash\n(.*?)```', quick, re.S):
            self.assertNotIn('#', block)  # an interactive zsh passes "# text" on as words, it is no comment there
        block = code_block(KIT / 'README.md', '`command not found: ws`')
        self.assertLessEqual(len(block.strip().splitlines()), 5)
        self.assertNotIn('ws remember', block)
        self.assertNotIn('ws brief', block)
        save = code_block(KIT / 'README.md', '**2. Let your assistant save.** Only after setup confirms')
        self.assertIn('<your actual decision>', save)
        self.assertIn('<your actual next step>', save)
        self.assertIn('ws brief', save)
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            fakebin = base / 'bin'; fakebin.mkdir(); (fakebin / 'ws').symlink_to(KIT / 'bin/ws')
            for shell in [name for name in ('sh', 'bash', 'zsh') if shutil.which(name)]:
                for branch, answer, path in (('main', 'y\n', None), ('fix', 'y\n', None), ('fix', '\n', None), ('fix', 'y\n', 'path/to/your/repository')):
                    with self.subTest(shell=shell, branch=branch, answer=answer, path=path):
                        place = Path(tempfile.mkdtemp(dir=base)); home = place / 'home'; home.mkdir()
                        repo = place / 'my orders'; repo.mkdir()
                        env = dict(os.environ, HOME=str(home), PATH=str(fakebin) + os.pathsep + os.environ['PATH'], WS_OFFLINE='1',
                                   GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=str(base / 'gitconfig'))
                        subprocess.run(['git', 'init', '-q', '-b', branch], cwd=repo, env=env, check=True)
                        typed = block if path else block.replace('path/to/your/repository', '"' + str(repo) + '"')
                        result = subprocess.run([shell, '-c', typed], cwd=repo, env=env, input=answer, text=True, capture_output=True, timeout=60)
                        if path or answer == '\n':
                            if path:
                                self.assertNotEqual(result.returncode, 0, result.stdout)
                            self.assertFalse((home / '.ai-dev-workspace').exists())
                            self.assertFalse((repo / '.ws-start.json').exists())
                        else:
                            self.assertEqual(result.returncode, 0, result.stderr)
                            self.assertIn('Set up:', result.stdout)
                            self.assertTrue((repo / '.ws-start.json').exists())
                            real_save = save.replace('<your actual decision>', 'Keep the totals row fixed').replace('<your actual next step>', 'Test the empty table')
                            saved = subprocess.run([shell, '-c', real_save], cwd=repo, env=env,
                                                   text=True, capture_output=True, timeout=60)
                            self.assertEqual(saved.returncode, 0, saved.stderr)
                            self.assertIn('Decision: Keep the totals row fixed', saved.stdout)
                            self.assertIn('Next action: Test the empty table', saved.stdout)
                            self.assertIn('Task ' + branch, saved.stdout)

    def test_demo_blocks_require_step_one_marker(self):
        tutorial = code_block(KIT / 'docs/TUTORIAL.md', '## 2. Connect the repo')
        step_one = code_block(KIT / 'docs/TUTORIAL.md', 'Now make a fresh demo repo')
        shells = [name for name in ('sh', 'bash', 'dash', 'zsh') if shutil.which(name)]
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            home = base / 'home'; home.mkdir()
            temp = base / 'temp with space'; temp.mkdir()
            fakebin = base / 'bin'; fakebin.mkdir()
            sentinel = base / 'unrelated'; sentinel.mkdir()
            calls = base / 'calls'
            ws = fakebin / 'ws'
            ws.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$WS_TEST_CALLS"\n')
            ws.chmod(0o755)
            env = {'HOME': str(home), 'TMPDIR': str(temp), 'WS_TEST_CALLS': str(calls),
                   'PATH': str(fakebin) + os.pathsep + os.environ['PATH'], 'GIT_CONFIG_NOSYSTEM': '1'}
            subprocess.run(['git', 'init', '-q', '-b', 'my-first-task'], cwd=sentinel, env=env, check=True)
            for shell in shells:
                for label, block in (('tutorial', tutorial),):
                    for demo_dir in (None, str(sentinel)):
                        with self.subTest(shell=shell, block=label, demo_dir=demo_dir):
                            calls.unlink(missing_ok=True)
                            run_env = dict(env)
                            if demo_dir is not None:
                                run_env['demo_dir'] = demo_dir
                            result = subprocess.run([shell, '-c', block], cwd=sentinel, env=run_env,
                                                    input='y\n', text=True, capture_output=True, timeout=15)
                            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                            self.assertFalse(calls.exists(), 'ws must not run in an unrelated repo')
                            self.assertIn('step 1', result.stderr)
                    with self.subTest(shell=shell, block=label, demo_dir='fresh'):
                        calls.unlink(missing_ok=True)
                        result = subprocess.run([shell, '-c', step_one + block], cwd=sentinel, env=env,
                                                input='y\n', text=True, capture_output=True, timeout=15)
                        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                        self.assertIn('start', calls.read_text())
                        demo = next(line.removeprefix('Demo ready: ') for line in result.stdout.splitlines()
                                    if line.startswith('Demo ready: '))
                        self.assertTrue((Path(demo) / '.git/ws-tutorial-ready').is_file())

    def test_the_text_for_the_assistant_previews_and_asks_before_it_writes(self):
        """The text gives an assistant the commands; the order is the safety: plan, yes, then the same setup."""
        text = (KIT / 'docs/SETUP.md').read_text(encoding='utf-8').split('```text\nSet up ws', 1)[1].split('```', 1)[0]
        steps = [' '.join(step.split()) for step in re.split(r'(?m)^\d\. ', text)[1:]]
        self.assertEqual(len(steps), 5)
        self.assertRegex(steps[0], r'show me `pipx install ai-dev-workspace` and wait for my yes')
        self.assertIn('Then wait for my yes', steps[1])
        plan, write = (re.search(r'`(ws start [^`]*)`', step)[1] for step in steps[1:3])
        self.assertEqual(plan.replace('--dry-run', '--yes'), write)  # what was shown is what is written
        self.assertRegex(steps[2], '^Only after that yes run')
        self.assertIn('Never approve hooks or permissions for me', steps[4])

    def test_save_blocks_stop_when_setup_not_completed(self):
        tutorial = KIT / 'docs/TUTORIAL.md'
        blocks = [code_block(tutorial, '## 3. Session 1: save a decision and a next step'),
                  code_block(tutorial, 'The following is the manual fallback for saving where you are')]
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp).resolve()
            (base / '.git').mkdir()
            (base / '.git/ws-tutorial-ready').touch()
            calls = base / 'calls'
            ws = base / 'ws'
            ws.write_text('#!/bin/sh\nprintf "called" >> "$WS_TEST_CALLS"\n')
            ws.chmod(0o755)
            env = dict(os.environ, demo_dir=str(base), WS_TEST_CALLS=str(calls),
                       PATH=str(base) + os.pathsep + os.environ['PATH'])
            for block in blocks:
                denied = subprocess.run(['/bin/bash', '-e', '-c', block], env=env,
                                        cwd=base, text=True, capture_output=True)
                self.assertNotEqual(denied.returncode, 0)
                self.assertFalse(calls.exists())
            (base / '.ws-start.json').write_text('{}')
            for block in blocks:
                approved = subprocess.run(['/bin/bash', '-e', '-c', block], env=env,
                                          cwd=base, text=True, capture_output=True)
                self.assertEqual(approved.returncode, 0, approved.stderr)
            self.assertEqual(calls.read_text(), 'calledcalled')

    def test_checkpoint_help_and_errors_list_valid_note_sections(self):
        expected = ', '.join(core.REQUIRED + ('Findings', 'Failures', 'Risks', 'Do not redo'))
        help_result = subprocess.run([sys.executable, str(KIT / 'bin/ws'), 'checkpoint', '--help'],
                                     cwd=KIT, text=True, capture_output=True)
        self.assertEqual(help_result.returncode, 0)
        self.assertIn(expected, ' '.join(help_result.stdout.split()))
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'w'; core.init(root, 'smoke'); core.task_new(root, 'T-1', 'Synthetic')
            bad = subprocess.run([sys.executable, str(KIT / 'bin/ws'), 'checkpoint', 'T-1', '--status', 'in_progress',
                                  '--next', 'Inspect the fixture', '--note', 'Nope=x'], cwd=root, text=True, capture_output=True)
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn('Valid note sections: ' + expected, bad.stderr)


    def test_first_exercise_stands_in_the_tutorial_and_video_links(self):
        readme = (KIT / 'README.md').read_text(encoding='utf-8')
        tutorial = (KIT / 'docs/TUTORIAL.md').read_text(encoding='utf-8')
        for phrase in ('Use the retry wrapper, not raw requests',
                       'Add the retry test in tests/test_api.py',
                       'Raw requests were tried; they duplicate writes',
                       '--assistants codex --no-import'):
            self.assertIn(phrase, tutorial)
        self.assertIn('git switch -q -c my-first-task', tutorial)
        self.assertIn('docs/TUTORIAL.md#1-install-and-make-a-demo-repo', readme)
        self.assertIn('cd "${demo_dir:?', tutorial)
        self.assertNotIn('<!-- videos:start -->', readme)
        self.assertIn('docs/video/README.md#watch-published-videos', readme)
