"""An update stopped between two writes is finished by the next `ws start`; an edit made meanwhile is kept."""
import base64
import hashlib
import json
import os
import shutil
import unittest
from pathlib import Path
from unittest import mock

import test_project_rules_kept as rules
from testutil import rmtree_owned
from ws import core

RULE, CONFIG = rules.RULE, '.codex/config.toml'


class Stop(BaseException):
    pass


class StoppedUpdateTests(unittest.TestCase):
    setUp, ws, record, old_setup = (rules.ProjectRulesKeptTests.__dict__[n] for n in ('setUp', 'ws', 'record', 'old_setup'))

    def age(self, *names, own_line=b''):
        """Rewrite files as an older version left them: other text, recorded as ws's own."""
        state = self.record()
        for name in names:
            entry = state['files'][name]
            data = (self.repo / name).read_bytes()
            data = data.replace(b'enabled = true\n', b'') if name == CONFIG else data + b'older text\n'
            entry['sha'] = hashlib.sha256(data).hexdigest()
            if own_line and name == CONFIG:
                entry['block_sha'] = entry['sha']
                data = own_line + data
            (self.repo / name).write_bytes(data)
        state['kit_version'] = '0.4.1'
        (self.repo / '.ws-start.json').write_text(json.dumps(state), encoding='utf-8')

    def update(self, stop=None):
        """`ws start`, dying before the first write `stop(path, number)` names; a dead process writes nothing after it."""
        real, seen = core.atomic_write, []
        def write(target, *args, **kwargs):
            seen.append(Path(target))
            if stop and (Stop in seen or stop(Path(target), len(seen))):
                seen.append(Stop)
                raise Stop
            return real(target, *args, **kwargs)
        with mock.patch('ws.core.atomic_write', write):
            try: self.ws('start', '--yes', '--no-import')
            except Stop: pass
        return len(seen)

    def assert_finished(self):
        output = self.ws('start', '--yes', '--no-import')
        state = self.record()
        self.assertEqual(state['kit_version'], core.kit_meta()['version'], output)
        self.assertNotIn('exclude_was', state)
        self.assertEqual([n for n, e in state['files'].items() if 'was' in e], [], output)
        for name, entry in state['files'].items():
            self.assertEqual(hashlib.sha256((self.repo / name).read_bytes()).hexdigest(), entry['sha'], name + '\n' + output)
        exclude = Path(state['exclude']).read_bytes()
        self.assertEqual(exclude.count(base64.b64decode(state['exclude_block'])), 1, output)
        for name in rules.OLD:
            self.assertEqual(('/' + name).encode() in exclude, name in state['files'], name)

    def stops(self, prepare):
        """Run prepare() once, then yield every write number of the update, each time from the same prepared state."""
        prepare()
        base, keep = self.repo.parent, self.repo.parent.with_name(self.repo.parent.name + '-keep')
        shutil.copytree(base, keep, symlinks=True); self.addCleanup(rmtree_owned, keep, keep)
        def back():
            os.chdir(base.parent)
            for child in base.iterdir(): rmtree_owned(child, base)
            shutil.copytree(keep, base, symlinks=True, dirs_exist_ok=True)
            os.chdir(self.repo)
        total = self.update()
        self.assertGreater(total, 2)
        for number in range(1, total + 1):
            back()
            self.update(lambda target, n, at=number: n == at)
            yield number
        back()

    def test_a_rewritten_file_and_codex_config(self):
        def prepare():
            self.ws('start', '--yes', '--no-import')
            self.age(RULE, CONFIG)
        for number in self.stops(prepare):
            with self.subTest(write=number): self.assert_finished()

    def test_a_codex_config_with_the_users_own_line(self):
        def prepare():
            self.ws('start', '--yes', '--no-import')
            self.age(CONFIG, own_line=b'model = "mine"\n')
        for number in self.stops(prepare):
            with self.subTest(write=number):
                self.ws('start', '--yes', '--no-import')
                text = (self.repo / CONFIG).read_bytes()
                self.assertIn(b'model = "mine"', text)
                self.assertIn(b'enabled = true', text)
                self.assertEqual(self.record()['kit_version'], core.kit_meta()['version'])
                self.ws('start', '--undo', '--yes')
                self.assertEqual((self.repo / CONFIG).read_bytes().strip(), b'model = "mine"')

    def test_a_line_added_to_the_codex_config_after_the_stop(self):
        def prepare():
            self.ws('start', '--yes', '--no-import')
            self.age(RULE, CONFIG)
        for number in self.stops(prepare):
            with self.subTest(write=number):
                config = self.repo / CONFIG
                config.write_bytes(b'model = "mine"\n' + config.read_bytes())
                self.assertNotIn('Kept your edits', self.ws('start', '--yes', '--no-import'))
                self.assertTrue(config.read_bytes().startswith(b'model = "mine"\n'))
                self.assertIn(b'enabled = true', config.read_bytes())
                self.assertEqual(self.record()['kit_version'], core.kit_meta()['version'])

    def test_undo_gives_back_a_line_added_after_the_stop(self):
        self.ws('start', '--yes', '--no-import')
        self.age(CONFIG)
        self.update(lambda target, n: target.name == 'config.toml')
        config = self.repo / CONFIG
        config.write_bytes(b'model = "mine"\n' + config.read_bytes())
        self.ws('start', '--yes', '--no-import')
        self.ws('start', '--undo', '--yes')
        self.assertEqual(config.read_bytes().strip(), b'model = "mine"')

    def test_a_change_inside_our_codex_block_after_the_stop_is_kept(self):
        self.ws('start', '--yes', '--no-import')
        self.age(CONFIG)
        self.update(lambda target, n: target.name == 'config.toml')
        config = self.repo / CONFIG
        edited = config.read_bytes() + b'startup_timeout_sec = 99\n'
        config.write_bytes(edited)
        self.assertIn('Kept your edits', self.ws('start', '--yes', '--no-import', expect=2))
        self.assertEqual(config.read_bytes(), edited)

    def test_undo_after_a_stopped_rewrite(self):
        def prepare():
            self.ws('start', '--yes', '--no-import')
            self.age(RULE, CONFIG)
        for number in self.stops(prepare):
            with self.subTest(write=number):
                self.ws('start', '--undo', '--yes')
                self.assertEqual(sorted(p.name for p in self.repo.iterdir()), ['.git', 'AGENTS.md'])

    def test_files_added_and_removed_by_the_update(self):
        for number in self.stops(self.old_setup):
            with self.subTest(write=number): self.assert_finished()

    def test_the_users_own_instruction_file_is_given_back(self):
        for number in self.stops(lambda: self.old_setup({'AGENTS.override.md': b'My own override.\n'})):
            with self.subTest(write=number):
                self.assert_finished()
                self.assertEqual((self.repo / 'AGENTS.override.md').read_bytes(), b'My own override.\n')

    def test_an_edit_made_after_the_stop_is_kept(self):
        def prepare():
            self.ws('start', '--yes', '--no-import')
            self.age(RULE)
        prepare()
        self.update(lambda target, n: target.name == Path(RULE).name)
        edited = (self.repo / RULE).read_bytes() + b'my own note\n'
        (self.repo / RULE).write_bytes(edited)
        output = self.ws('start', '--yes', '--no-import', expect=2)
        self.assertIn('Kept your edits', output)
        self.assertEqual((self.repo / RULE).read_bytes(), edited)
        self.assertIn('restore or delete', self.ws('start', '--undo', '--yes', expect=2))
        self.assertEqual((self.repo / RULE).read_bytes(), edited)

    def lacking(self, name):
        """Today's setup rewritten as an older one that never wrote `name`."""
        self.ws('start', '--yes', '--no-import')
        state = self.record()
        (self.repo / name).unlink(); del state['files'][name]
        exclude, block = Path(state['exclude']), base64.b64decode(state['exclude_block'])
        smaller = block.replace(('/' + name + '\n').encode(), b'')
        exclude.write_bytes(exclude.read_bytes().replace(block, smaller))
        state.update(exclude_block=base64.b64encode(smaller).decode(), kit_version='0.4.1')
        (self.repo / '.ws-start.json').write_text(json.dumps(state), encoding='utf-8')

    def stopped_then_users_file(self, name, mine):
        self.lacking(name)
        self.update(lambda target, n: target == self.repo.resolve() / name)
        self.assertIn(name, self.record()['files'])
        (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / name).write_bytes(mine)

    MINE = (('.mcp.json', b'{"mcpServers": {"mine": {"command": "x"}}}\n'), (RULE, b'my own rule\n'))

    def test_undo_leaves_a_file_ws_never_wrote(self):
        for name, mine in self.MINE:
            with self.subTest(name):
                self.stopped_then_users_file(name, mine)
                output = self.ws('start', '--undo', '--yes')
                self.assertNotIn(name, output)
                self.assertEqual((self.repo / name).read_bytes(), mine)
                (self.repo / name).unlink()

    def test_the_next_start_treats_a_file_ws_never_wrote_as_one_from_before_setup(self):
        for name, mine in self.MINE:
            with self.subTest(name):
                self.stopped_then_users_file(name, mine)
                output = self.ws('start', '--yes', '--no-import')
                self.assertNotIn('Kept', output)
                data, state = (self.repo / name).read_bytes(), self.record()
                if name == RULE:
                    self.assertTrue(data.startswith(mine + b'\n'), data)
                    self.assertIn(b'Private task memory:', data)
                else:
                    self.assertEqual(sorted(json.loads(data)['mcpServers']), ['ai-dev-workspace', 'mine'])
                self.assertEqual(base64.b64decode(state['files'][name]['before']), mine)
                self.assertEqual(state['kit_version'], core.kit_meta()['version'])
                self.assertIn('/' + name, Path(state['exclude']).read_text(encoding='utf-8'))  # as a first ws start does
                self.ws('start', '--undo', '--yes')
                self.assertEqual((self.repo / name).read_bytes(), mine)
                (self.repo / name).unlink()

    def test_a_file_ws_will_not_write_is_not_hidden_from_git(self):
        self.lacking(RULE)
        self.update(lambda target, n: target == self.repo.resolve() / RULE)
        (self.repo / RULE).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / 'my-rule.md').write_bytes(b'mine\n')
        os.symlink(self.repo / 'my-rule.md', self.repo / RULE)
        self.ws('start', '--yes', '--no-import')
        state = self.record()
        self.assertNotIn(RULE, state['files'])
        self.assertNotIn('/' + RULE, Path(state['exclude']).read_text(encoding='utf-8'))
        self.ws('start', '--undo', '--yes')
        self.assertTrue((self.repo / RULE).is_symlink())
        self.assertEqual((self.repo / 'my-rule.md').read_bytes(), b'mine\n')

    def test_a_file_ws_wrote_before_the_stop_and_the_user_edited_is_still_kept_and_named(self):
        for name in ('.mcp.json', RULE):
            with self.subTest(name):
                self.lacking(name)
                wrote = []
                def after_it(target, n, wrote=wrote, name=name):  # die at the first write after ws wrote the file
                    if wrote: return True
                    if target == self.repo.resolve() / name: wrote.append(n)
                    return False
                self.update(after_it)
                edited = (self.repo / name).read_bytes() + (b'my note\n' if name == RULE else b'\n')
                (self.repo / name).write_bytes(edited)
                if name == RULE:
                    self.assertIn('review: ' + name, self.ws('start', '--yes', '--no-import', expect=2))
                    self.assertEqual((self.repo / name).read_bytes(), edited)
                    self.assertIn('Kept edited local files: ' + name, self.ws('start', '--undo', '--yes', expect=2))
                    self.assertEqual((self.repo / name).read_bytes(), edited)
                else:  # a merged file: ws's entry is still taken out by undo
                    self.ws('start', '--yes', '--no-import')
                    self.assertIn(name, self.record()['files'])
                    self.ws('start', '--undo', '--yes')
                    self.assertFalse((self.repo / name).exists())

    def test_undo_after_a_stop_removes_only_our_parts(self):
        clean = None
        def prepare():
            nonlocal clean
            clean = (self.repo / '.git/info/exclude').read_bytes()
            self.old_setup()
            (self.repo / RULE).parent.rmdir()  # an older setup never made it
        for number in self.stops(prepare):
            with self.subTest(write=number):
                self.ws('start', '--undo', '--yes')
                self.assertEqual((self.repo / '.git/info/exclude').read_bytes(), clean)
                self.assertEqual(sorted(p.name for p in self.repo.iterdir()), ['.git', 'AGENTS.md'])


if __name__ == '__main__':
    unittest.main()
