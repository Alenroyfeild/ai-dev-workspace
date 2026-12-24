import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_start
from ws import cli, core


class OneTimeCopyTests(unittest.TestCase):
    """`uvx` and `pipx run` keep their copy of ws in a cache that is cleared: a hook that points there is dead later."""
    setUp = test_start.StartTests.setUp
    start = test_start.StartTests.start

    def test_start_from_a_one_time_copy_writes_nothing_and_says_how_to_install(self):
        with mock.patch.object(core, 'one_time_copy', return_value=True):
            code, out, err = self.start('--yes', '--no-import')
            self.assertEqual(code, 2, out + err)
            self.assertIn('uv tool install ai-dev-workspace', err)
            self.assertIn('pipx install ai-dev-workspace', err); self.assertIn('This is a temporary copy of ws', err); self.assertIn('then run the same command again', err)
            self.assertFalse((self.repo / '.ws-start.json').exists())
            self.assertFalse((self.home / '.ai-dev-workspace').exists())
            code, out, err = self.start('--dry-run', '--no-import')  # looking is fine
            self.assertEqual(code, 0, err)
            self.assertIn('uv tool install ai-dev-workspace', err)
        code, out, err = self.start('--yes', '--no-import')
        self.assertEqual(code, 0, err)
        self.assertNotIn('temporary copy', err)
        with mock.patch.object(core, 'one_time_copy', return_value=True):  # undo must work from anywhere
            code, out, err = self.start('--undo', '--yes')
            self.assertEqual(code, 0, err)
            self.assertFalse((self.repo / '.ws-start.json').exists())

    def test_a_repository_that_is_set_up_is_not_rewired_to_a_one_time_copy(self):
        code, out, err = self.start('--yes', '--no-import')
        self.assertEqual(code, 0, err)
        (self.repo / '.claude/settings.local.json').unlink()  # something ws start would repair

        def files():
            return {p.relative_to(self.tmp.name).as_posix(): p.read_bytes() for p in Path(self.tmp.name).rglob('*')
                    if p.is_file() and '.git' not in p.parts}

        before = files()
        with mock.patch.object(core, 'one_time_copy', return_value=True):
            code, out, err = self.start('--yes', '--no-import')
            self.assertEqual(code, 2, out + err)
            self.assertIn('uv tool install ai-dev-workspace', err)
            self.assertEqual(files(), before)
            code, out, err = self.start('--dry-run', '--no-import')
            self.assertIn('uv tool install ai-dev-workspace', err)
            self.assertEqual(files(), before)
            code, out, err = self.start('--undo', '--yes')
            self.assertEqual(code, 0, err)
            self.assertFalse((self.repo / '.ws-start.json').exists())

    def test_other_commands_that_wire_an_assistant_stop_too(self):
        def ws(*args):
            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err): code = cli.main(list(args))
            return code, err.getvalue()

        def files():
            return {p.relative_to(self.tmp.name).as_posix(): p.read_bytes() for p in Path(self.tmp.name).rglob('*') if p.is_file()}

        there, fresh = str(self.home / 'there'), self.home / 'fresh'
        self.assertEqual(ws('init', there)[0], 0)
        before = files()
        with mock.patch.object(core, 'one_time_copy', return_value=True):
            for args in (('init', str(fresh)), ('--workspace-root', there, 'connect', 'codex'), ('--workspace-root', there, 'connect', 'claude', '--write'),
                         ('--workspace-root', there, 'setup', '--assistants', 'claude', '--apply'), ('--workspace-root', there, 'upgrade', '--yes'),
                         ('--workspace-root', there, 'pack', 'add', 'codex-worker')):
                with self.subTest(args=args):
                    code, err = ws(*args)
                    self.assertEqual(code, 2, err)
                    self.assertIn('uv tool install ai-dev-workspace', err)
            self.assertEqual(files(), before)
            self.assertFalse(fresh.exists())
            for args in (('setup', '--assistants', 'claude'), ('upgrade', '--dry-run'), ('brief',)):  # looking is fine
                with self.subTest(args=args): self.assertEqual(ws('--workspace-root', there, *args)[0], 0)
        self.assertEqual(ws('init', str(fresh))[0], 0)

    def test_only_code_that_lies_in_the_copy_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            prefix = Path(tmp) / '.cache/uv/archive-v0/abc'; prefix.mkdir(parents=True)
            with mock.patch.object(core, 'KIT', Path(tmp) / 'clone'):
                self.assertFalse(core.one_time_copy(prefix))  # a git clone run by an interpreter from uv's cache
            with mock.patch.object(core, 'KIT', prefix / 'lib/site-packages/ws'):
                self.assertTrue(core.one_time_copy(prefix))
                self.assertTrue(core.one_time_copy(Path(tmp) / 'overlay'))  # `uv run --with`: the code still lies in the cache

    def test_which_folders_are_one_time_copies(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, metadata, expected in (
                    ('.cache/uv/archive-v0/RL_jnaN5YJnCfYGY', None, True), ('.cache/uv/environments-v2/1f0c', None, True),
                    ('.cache/uv/builds-v0/.tmpAb12', None, True), ('.local/share/uv/tools/ai-dev-workspace', 'uv-receipt.toml', False),
                    ('.cache/pipx/0123456789abcde', 'pipx_metadata.json', True), ('.local/pipx/.cache/0123456789abcde', 'pipx_metadata.json', True),
                    ('.local/pipx/venvs/ai-dev-workspace', 'pipx_metadata.json', False), ('Library/Caches/pipx/0123456789abcde', None, True),
                    ('.local/share/pipx/venvs/ai-dev-workspace', 'pipx_metadata.json', False), ('.ws', None, False), ('usr', None, False)):
                with self.subTest(name=name):
                    folder = Path(tmp) / name
                    folder.mkdir(parents=True)
                    if metadata: (folder / metadata).write_text('{}', encoding='utf-8')
                    with mock.patch.object(core, 'KIT', folder / 'lib/ws'):
                        self.assertIs(core.one_time_copy(folder), expected)

    def test_an_installed_copy_made_of_links_into_the_cache_is_installed(self):
        # `uv tool install` with UV_LINK_MODE=symlink: the files are links into uv's cache, the folder is the tool's own.
        with tempfile.TemporaryDirectory() as tmp:
            tool, cache = Path(tmp) / 'uv/tools/ai-dev-workspace', Path(tmp) / 'cache/uv/archive-v0/abc'
            here = str(tool / 'lib/site-packages/ws/core.py')
            with mock.patch.object(core, 'KIT', cache / 'ws'), mock.patch.object(core, '__file__', here):
                self.assertFalse(core.one_time_copy(tool))
                self.assertTrue(core.one_time_copy(Path(tmp) / 'cache/uv/builds-v0/xyz'))  # `uv run --with`: the code is only in the cache
            with mock.patch.object(core, 'KIT', cache / 'ws'), mock.patch.object(core, '__file__', str(cache / 'lib/ws/core.py')):
                self.assertTrue(core.one_time_copy(cache))  # uvx
