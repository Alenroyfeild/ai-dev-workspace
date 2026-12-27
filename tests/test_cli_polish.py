import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from testutil import QUIET_GIT


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / 'bin/ws'


class CliPolishTests(unittest.TestCase):
    def run_ws(self, *args, env=None, cwd=ROOT):
        return subprocess.run([sys.executable, str(CLI), *args], cwd=cwd, env=env,
                              text=True, capture_output=True)

    def test_setup_help_explains_workspace_prerequisite(self):
        result = self.run_ws('setup', '--help')
        self.assertEqual(result.returncode, 0, result.stderr)
        for phrase in ('existing workspace', 'ws start', 'ws init <dir>', '--detect'):
            with self.subTest(phrase=phrase): self.assertIn(phrase, result.stdout)

    def test_short_help_only_shows_daily_commands_and_all_help_keeps_rest(self):
        short = self.run_ws('--help')
        self.assertEqual(short.returncode, 0, short.stderr)
        usage = next(line for line in short.stdout.splitlines() if line.startswith('usage:'))
        self.assertEqual(usage, 'usage: ws [options] COMMAND ...')
        self.assertNotIn('init', usage)
        for command in ('start', 'status', 'task', 'claim', 'checkpoint', 'search', 'lesson', 'doctor'):
            self.assertIn('    ' + command, short.stdout)
        for command in ('init', 'route', 'tools', 'delegate', 'feedback', 'upgrade'):
            self.assertNotIn('    ' + command, short.stdout)
        invalid = self.run_ws('not-a-command')
        self.assertIn('COMMAND ...', invalid.stderr)
        self.assertNotIn('{start,remember,checkpoint,brief,check,demo,status,resume,task,claim,search,lesson,doctor}', invalid.stderr)

        full = self.run_ws('help', 'all')
        self.assertEqual(full.returncode, 0, full.stderr)
        for command in ('init', 'start', 'status', 'task', 'claim', 'checkpoint', 'search', 'doctor',
                        'route', 'tools', 'delegate', 'feedback', 'upgrade'):
            self.assertIn('    ' + command, full.stdout)

    def test_tutorial_uses_a_fresh_temp_demo_folder(self):
        tutorial = (ROOT / 'docs/TUTORIAL.md').read_text()
        self.assertIn('mktemp -d', tutorial)
        for unsafe in ('~/code/demo-app', 'git add .', '> README.md'):
            self.assertNotIn(unsafe, tutorial)
        self.assertLess(tutorial.index('mktemp -d'), tutorial.index('## 2. Connect the repo'))
        self.assertLess(tutorial.index('## 7. Clean up'), tutorial.index('<!-- videos:start -->'))
        self.assertNotIn('remove the earlier demo workspace', tutorial)  # never steer readers to delete an older workspace
        self.assertIn('Leave any earlier demo workspace alone', tutorial)
        self.assertIn('The line `Your saved notes stay in` tells you where', tutorial)

    def test_tutorial_explains_setup_without_an_assistant_cli(self):
        tutorial = (ROOT / 'docs/TUTORIAL.md').read_text()
        connect = tutorial.split('## 2. Connect the repo', 1)[1].split('## 3.', 1)[0]
        self.assertIn('`configured (CLI not found)`', connect)
        self.assertIn('continue with the manual `ws` commands', connect)

    @staticmethod
    def _tutorial_step_one():
        text = (ROOT / 'docs/TUTORIAL.md').read_text()
        start = text.index('```sh\n', text.index('Now make a fresh demo repo')) + len('```sh\n')
        return text[start:text.index('\n```', start)] + '\n'

    @staticmethod
    def _clean_git(*args, cwd):
        env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
        env['GIT_OPTIONAL_LOCKS'] = '0'
        result = subprocess.run(['git', *QUIET_GIT, *args], cwd=cwd, env=env, text=True, capture_output=True)
        return result.stdout.strip() or result.stderr.strip()

    @staticmethod
    def _tree_hashes(root):
        import hashlib
        return {str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in sorted(Path(root).rglob('*')) if path.is_file()}

    def _isolation_run(self, shell, with_ws):
        # with_ws: only WS_ROOT is inherited, so a failure points at ws, not Git; otherwise only the Git variables are
        python_dir = str(Path(sys.executable).resolve().parent)
        path = os.pathsep.join(['/usr/bin', '/bin', python_dir])
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp).resolve()
            sentinel, workspace, home, work = tmp / 'sentinel', tmp / 'sentinel-ws', tmp / 'home', tmp / 'work'
            for folder in (sentinel, workspace, home, work): folder.mkdir()
            (sentinel / 'keep.txt').write_text('keep\n')
            (sentinel / 'staged.txt').write_text('staged\n')
            git = lambda *args: self._clean_git(*args, cwd=sentinel)
            git('init', '-q', '-b', 'main')
            git('add', 'keep.txt')
            git('-c', 'user.name=S', '-c', 'user.email=s@example.invalid', '-c', 'commit.gpgSign=false', 'commit', '-q', '-m', 'Sentinel')
            git('add', 'staged.txt')
            (workspace / 'workspace.json').write_text('{"name": "sentinel", "repos": []}\n')
            (workspace / 'notes.md').write_text('# sentinel notes\n')
            snapshot = lambda: (git('rev-parse', 'HEAD'), git('symbolic-ref', '--short', 'HEAD'), git('ls-files', '-s'),
                                git('log', '--oneline'), self._tree_hashes(sentinel), self._tree_hashes(workspace))
            before = snapshot()
            script = self._tutorial_step_one()
            if with_ws:
                script += (f'ws() {{ "{sys.executable}" "{CLI}" "$@"; }}\n'
                           'ws start --yes --assistants codex --no-import >/dev/null &&\n'
                           'ws remember "Use argon2 for password hashing, not bcrypt" >/dev/null &&\n'
                           'ws checkpoint my-first-task --status in_progress --next "Add the rate limit" >/dev/null\n')
            env = {'PATH': path, 'HOME': str(home), 'TMPDIR': str(tmp), 'LANG': 'C.UTF-8'}
            if with_ws: env['WS_ROOT'] = str(workspace)
            else: env.update(GIT_DIR=str(sentinel / '.git'), GIT_WORK_TREE=str(sentinel), GIT_INDEX_FILE=str(sentinel / '.git/index'))
            result = subprocess.run([shell, '-c', script], cwd=work, env=env, text=True, capture_output=True)
            after = snapshot()
            detail = f'{shell} rc={result.returncode}\nstdout={result.stdout}\nstderr={result.stderr}'
            labels = ('HEAD', 'branch', 'index', 'log', 'sentinel repo files', 'sentinel workspace files')
            for label, old, new in zip(labels, before, after):
                self.assertEqual(old, new, f'{label} of the sentinel changed under {shell}\n{detail}')
            self.assertEqual(result.returncode, 0, detail)
            demo = result.stdout.strip().splitlines()[-1].removeprefix('Demo ready: ')
            self.assertEqual(self._clean_git('rev-parse', '--show-toplevel', cwd=demo), str(Path(demo).resolve()), detail)
            self.assertEqual(self._clean_git('symbolic-ref', '--short', 'HEAD', cwd=demo), 'my-first-task', detail)
            self.assertEqual(self._clean_git('log', '--format=%s', cwd=demo), 'Start demo', detail)
            if with_ws:
                self.assertTrue(list((home / '.ai-dev-workspace').glob('demo-app*/workspace.json')), detail)

    def test_tutorial_step_one_ignores_inherited_git_variables(self):
        shells = [s for s in ('bash', 'sh', 'dash', 'zsh') if any((Path(d) / s).exists() for d in ('/usr/bin', '/bin'))]
        if not shells: self.skipTest('no POSIX shell found')
        for shell in shells:
            with self.subTest(shell=shell): self._isolation_run(shell, with_ws=False)

    def test_tutorial_ws_steps_ignore_inherited_ws_root(self):
        shells = [s for s in ('bash', 'sh', 'dash', 'zsh') if any((Path(d) / s).exists() for d in ('/usr/bin', '/bin'))]
        if not shells: self.skipTest('no POSIX shell found')
        for shell in shells:
            with self.subTest(shell=shell): self._isolation_run(shell, with_ws=True)

    def test_readme_is_short_and_points_to_extended_docs(self):
        readme = (ROOT / 'README.md').read_text()
        experimental = (ROOT / 'docs/ADVANCED.md').read_text().split('## Experimental features\n', 1)[1].split('\n## ', 1)[0]
        lines = readme.splitlines()
        self.assertLessEqual(len(lines), 180)
        first_17 = '\n'.join(lines[:17])  # who it is for and one real result, then the Quick start
        self.assertIn('**Tired of explaining your Git branch again in every new session?** Set `ws` up once in your project and approve its hooks. '
                      'After that, Claude Code or Codex runs the commands for you: a new session can start with your branch\'s saved notes, and is told to '
                      'save your decisions and next step. An assistant can miss something, so for what matters, say "save this with ws". Local Markdown files.', first_17)
        self.assertIn('## Quick start', first_17)
        self.assertIn('ws check -- ', first_17)
        self.assertIn('<!-- Demo GIF -->', readme)
        sections = ('## Quick start', '## Everyday commands', '## Results', '## Compatibility', '## Example', '## Features',
                    '## How it works', '## Compared with', '## Privacy & safety', '## Documentation',
                    '## Status & contributing')
        self.assertEqual(sorted(readme.index(section) for section in sections),
                         [readme.index(section) for section in sections])
        self.assertLessEqual(readme.index('## Results'), len('\n'.join(lines[:57])))  # Results follows the commands
        self.assertIn('docs/OVERVIEW.md', readme)
        self.assertIn('cd path/to/your/repository &&\n', readme)  # a wrong path must stop the block, not set up the current folder
        self.assertNotIn('git switch -c', readme.split('## Quick start',1)[1].split('## Everyday commands',1)[0])
        self.assertIn('docs/TUTORIAL.md#1-install-and-make-a-demo-repo', readme)
        self.assertIn('Here the task name is `my-first-task`; other branch names can map to different task IDs.', (ROOT / 'docs/TUTORIAL.md').read_text())
        compatibility = readme.split('## Compatibility', 1)[1].split('\n## ', 1)[0]
        for status in ('Claude Code | supported, tested live on macOS | CI-tested',
                       'Codex | supported, tested live on macOS | CI-tested'):
            self.assertIn(status, compatibility)
        for other in ('Cursor', 'Copilot (VS Code)', 'Gemini CLI', 'Antigravity'):
            self.assertNotIn('| ' + other + ' |', compatibility)  # no table row: not live-tested
        self.assertIn('docs/EXPERIMENTAL.md', compatibility)
        for status in ('Cursor | fixture-tested (CI); live reports welcome | CI-tested',
                       'Copilot (VS Code) | fixture-tested (CI); live reports welcome | CI-tested',
                       'Gemini CLI | fixture-tested (CI); live reports welcome | CI-tested',
                       'Antigravity | Preview, fixture-tested; rules, MCP, SessionStart/PreToolUse hooks; no automatic capture | CI-tested'):
            self.assertIn(status, experimental)
        self.assertIn('docs/EXPERIMENTAL.md', readme.split('## Features', 1)[1].split('\n## ', 1)[0])
        self.assertIn('[Something broke]', readme)
        self.assertIn('https://github.com/Alenroyfeild/ai-dev-workspace/issues/new?template=bug.yml', readme)
        self.assertNotIn('## FAQ', readme)

    def test_text_reports_and_default_json(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); home = root / 'home'; home.mkdir()
            fake_bin = root / 'bin'; fake_bin.mkdir()
            provider = fake_bin / 'codex'; provider.write_text('#!/bin/sh\nexit 97\n'); provider.chmod(0o755)
            env = dict(os.environ, HOME=str(home), USER='demo')
            env['PATH'] = str(fake_bin) + os.pathsep + env['PATH']
            init = self.run_ws('init', str(root / 'workspace'), '--name', 'cli-demo', env=env)
            self.assertEqual(init.returncode, 0, init.stderr)
            env['WS_ROOT'] = str(root / 'workspace')
            status = self.run_ws('status', env=env)
            self.assertEqual(json.loads(status.stdout)['workspace'], 'cli-demo')
            self.assertIsInstance(json.loads(self.run_ws('doctor', env=env).stdout), dict)
            self.assertIn('provider', json.loads(self.run_ws('route', 'explorer', env=env).stdout))
            status_text = self.run_ws('status', '--text', env=env)
            self.assertIn('Workspace: cli-demo', status_text.stdout)
            doctor_text = self.run_ws('doctor', '--text', env=env)
            self.assertIn('Core:', doctor_text.stdout)
            route_text = self.run_ws('route', '--text', env=env)
            self.assertIn('Role:', route_text.stdout)

    def test_connection_probe_keeps_the_bom_tolerant_json_reader(self):
        from ws import core
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            (workspace / 'workspace.json').write_text('{}', encoding='utf-8')
            data = {'mcpServers': {'ai-dev-workspace': core.mcp_command(workspace)}}
            (workspace / '.mcp.json').write_text('\ufeff' + json.dumps(data), encoding='utf-8')
            self.assertTrue(core.client_connected(workspace, 'claude'))

    def test_doctor_verdict_json_flag_and_empty_preset_parentheses(self):
        from ws import cli
        good = {'core': {'python3': True, 'git': True}, 'workspace': '/w', 'valid': True,
                'setup': {'preset': 'not selected', 'assistants': []}, 'configured_clients': {'claude': True, 'codex': True, 'cursor': False}}
        lines = cli.text_doctor(good).splitlines()
        self.assertEqual(lines[0], 'OK: workspace valid; Claude configured; Codex configured')
        self.assertIn('Setup preset: not selected', lines); self.assertNotIn('()', '\n'.join(lines))
        bad = cli.text_doctor(dict(good, configured_clients={'claude': False})).splitlines()[0]
        self.assertTrue(bad.startswith('Needs attention: no assistant connected'), bad); self.assertIn('ws start', bad)
        self.assertTrue(cli.text_doctor(dict(good, valid=False)).startswith('Needs attention: workspace invalid'))
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary) / 'home'; home.mkdir(); workspace = Path(temporary) / 'workspace'
            env = dict(os.environ, HOME=str(home), USER='demo', WS_ROOT=str(workspace))
            self.assertEqual(self.run_ws('init', str(workspace), '--name', 'v', env=env).returncode, 0)
            with mock.patch.object(cli, 'human', return_value=True), contextlib.redirect_stdout(io.StringIO()) as stream:
                self.assertEqual(cli.main(['--workspace-root', str(workspace), 'doctor', '--json']), 0)
            self.assertIsInstance(json.loads(stream.getvalue()), dict)  # --json beats a terminal
            with mock.patch.object(cli, 'human', return_value=True), contextlib.redirect_stdout(io.StringIO()) as stream:
                cli.main(['--workspace-root', str(workspace), 'doctor'])
            self.assertTrue(stream.getvalue().startswith(('OK:', 'Needs attention:')), stream.getvalue()[:80])  # terminal default is text

    def test_doctor_text_does_not_call_optional_tools_missing(self):
        from ws import cli
        report = {'core': {}, 'workspace': '/w', 'valid': True, 'toolbox': [{'name': 'codeburn'}, {'name': 'graphify'}]}
        text = cli.text_doctor(report)
        self.assertNotIn('Missing', text)
        self.assertNotIn('Optional tools', text)
        self.assertNotIn('codeburn', text)
        self.assertNotIn('graphify', text)
        self.assertEqual(text, cli.text_doctor({**report, 'toolbox': []}))
        self.assertEqual([tool['name'] for tool in report['toolbox']], ['codeburn', 'graphify'])

    def test_unreadable_workspace_keeps_json_and_actionable_doctor_verdict(self):
        from ws import cli
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary) / 'home'; home.mkdir()
            workspace = Path(temporary) / 'workspace'; workspace.mkdir()
            (workspace / 'workspace.json').write_text('{ invalid', encoding='utf-8')
            env = dict(HOME=str(home), USERPROFILE=str(home), WS_OFFLINE='1')
            with mock.patch.dict(os.environ, env), mock.patch.object(cli, 'human', return_value=True):
                for mode in ('--json', '--text'):
                    with self.subTest(mode=mode), contextlib.redirect_stdout(io.StringIO()) as stream:
                        self.assertEqual(cli.main(['--workspace-root', str(workspace), 'doctor', mode]), 0)
                        output = stream.getvalue()
                        if mode == '--json':
                            report = json.loads(output)
                            self.assertIn('workspace.json is unreadable', report['workspace_error'])
                            verdict = cli.doctor_verdict(report)
                        else:
                            verdict = output.splitlines()[0]
                        self.assertTrue(verdict.startswith('Needs attention: workspace.json is unreadable'), verdict)
                        self.assertIn('fix or restore', verdict)

    def test_doctor_verdict_asks_for_ws_upgrade_when_workspace_is_older(self):
        from ws import cli, core
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary) / 'workspace'
            env = dict(os.environ, HOME=temporary)
            self.assertEqual(self.run_ws('init', str(workspace), '--name', 'u', env=env).returncode, 0)
            self.assertFalse(core.doctor(workspace)['upgrade_due'])
            cfg = core.config(workspace); cfg['kit_version'] = '0.0.1'
            (workspace / 'workspace.json').write_text(json.dumps(cfg))
            report = core.doctor(workspace)
            self.assertTrue(report['upgrade_due'])
            self.assertTrue(cli.text_doctor(report).startswith('Needs attention: workspace was written by an older kit. Next: ws upgrade --dry-run'))

    def test_ws_error_includes_next_command(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary) / 'workspace'
            env = dict(os.environ, HOME=temporary)
            init = self.run_ws('init', str(workspace), '--name', 'error-demo', env=env)
            self.assertEqual(init.returncode, 0, init.stderr)
            env['WS_ROOT'] = str(workspace)
            result = self.run_ws('search', 'x', env=env)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('Next: run `ws search --help`', result.stderr)  # names the failing command

    def test_connect_codex_explains_preview_and_project_skills(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            home, workspace, repo = base / 'home', base / 'workspace', base / 'repo'
            home.mkdir(); repo.mkdir()
            env = dict(os.environ, HOME=str(home), USER='fixture')
            initialized = self.run_ws('init', str(workspace), '--repo', str(repo), env=env)
            self.assertEqual(initialized.returncode, 0, initialized.stderr)
            result = self.run_ws('connect', 'codex', env=env, cwd=workspace)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('preview only; not applied', result.stderr)
            self.assertIn('ws connect codex --write', result.stderr)
            self.assertIn('Project skills: available', result.stderr)


if __name__ == '__main__':
    unittest.main()
