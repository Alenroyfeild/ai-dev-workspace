"""Actionable diagnostics keep refusal behavior while explaining recovery."""
import ast
import re

from test_ws import Base
from ws import cards, core


class CardDiagnosticTests(Base):
    def test_oversized_index_has_an_actionable_single_line(self):
        path = self.root.resolve() / 'oversized-index.md'
        path.write_text('x' * (1024 * 1024 + 1))
        with self.assertRaises(core.WsError) as caught:
            cards.managed(self.root.resolve(), path, 'replacement')
        self.assertEqual(str(caught.exception),
                         'Index artifact exceeds 1 MiB. Use a backup and move the oversized index aside before retrying.')
        self.assertEqual(path.stat().st_size, 1024 * 1024 + 1)

    def test_private_index_refusal_has_safe_action(self):
        path = self.root.resolve() / 'shared-index.md'
        path.write_text('Public <private>synthetic secret</private> text')
        before = path.read_bytes()
        with self.assertRaises(core.WsError) as caught:
            cards.managed(self.root.resolve(), path, 'replacement', public=True)
        self.assertEqual(str(caught.exception),
                         'Shared index contains nonportable or private text. Use a redacted, portable index before retrying.')
        self.assertEqual(path.read_bytes(), before)

    def test_unmanaged_index_refusal_preserves_data_and_gives_action(self):
        path = self.root.resolve() / 'unmanaged-index.md'; path.write_text('synthetic user data')
        with self.assertRaises(core.WsError) as caught:
            cards.managed(self.root.resolve(), path, 'replacement')
        self.assertEqual(str(caught.exception),
                         'Unmanaged or malformed index/card. Use a backup and move it aside before rebuilding.')
        self.assertEqual(path.read_text(), 'synthetic user data')

    def test_card_error_sources_include_an_action_marker(self):
        path = core.KIT / 'ws/cards.py'; source = path.read_text(encoding='utf-8')
        tree = ast.parse(source)
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
                 and isinstance(n.func, ast.Attribute) and n.func.attr == 'WsError']
        self.assertEqual(len(calls), 6)
        for call in calls:
            expr = ast.get_source_segment(source, call.args[0])
            with self.subTest(line=call.lineno):
                self.assertRegex(expr, r'(?i)\b(?:use|run)\b|\bws\s')


# Modules whose error literals are audited; add a module here once its messages all state a fix.
AUDITED = ('core.py', 'cli.py', 'cards.py', 'claude_mem.py', 'repo.py', 'setup.py')
_VERBS = (r'use|run|pass|choose|remove|shorten|claim|release|reopen|commit|stash|review|retry|fix|rephrase|simplify|re-save|'
          r'trim|add|set|check|see|restore|delete|rename|create|edit|ask')
# A message states a fix when it has a ws command, a backtick or --flag; an imperative verb opening a clause after ; . or :
# (or the whole message); or an explicit list of valid values.
ACTION = re.compile(r'(?i)\bws\s|`|(?<![\w-])--[a-z]|^(?:use|run|pass|choose|remove|shorten|retry|rephrase|simplify|trim|claim|release|reopen|commit|stash)\b|[;.:]\s+(?:' + _VERBS + r')\b|'
                    r'Available:|Valid (?:note )?sections:|must be one of|is one of|Expected .* like')


def _literal(node):
    """The constant text of a str or f-string argument; None when the message is fully dynamic."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str): return node.value
    if isinstance(node, ast.JoinedStr): return ''.join(v.value if isinstance(v, ast.Constant) else '{}' for v in node.values)
    return None


class ErrorSourceAuditTests(Base):
    def test_audited_error_messages_state_a_fix_on_one_line(self):
        failures, examined = [], 0
        for name in AUDITED:
            path = core.KIT / 'ws' / name; tree = ast.parse(path.read_text(encoding='utf-8'))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call) or not node.args: continue
                func = node.func
                called = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ''
                if called not in ('WsError', 'error'): continue
                text = _literal(node.args[0])
                if text is None: continue
                examined += 1
                if not ACTION.search(text) or '\n' in text: failures.append(f'{name}:{node.lineno}: {text}')
                if name in ('repo.py', 'setup.py') and len(text) >= 200:
                    failures.append(f'{name}:{node.lineno}: message is {len(text)} chars')
        self.assertGreater(examined, 150)  # guards against the walk silently finding nothing
        self.assertEqual(failures, [])


class CommonErrorSnapshots(Base):
    """Representative everyday CLI failures stay refusals and end with one short line that says what to do."""
    def test_common_errors_offer_single_line_recovery(self):
        from testutil import run_ws
        cases = [('statuz',), ('checkpoint', 'T-1'), ('checkpoint', 'T-1', '--status', 'potato', '--next', 'Inspect'),
                 ('checkpoint', 'T-1', '--status', 'in_progress'), ('task', 'show', 'MISSING'), ('task', 'new', '../bad', 'Title'),
                 ('remember', 'Keep it safe'), ('task', 'show', 'T-1', '--section', 'Oops'), ('pack', 'add', 'not-a-pack'),
                 ('lesson', 'review', '--days', '-1')]
        for args in cases:
            with self.subTest(args=args):
                result = run_ws('--workspace-root', self.root, *args)
                self.assertEqual(result.returncode, 2)
                last = result.stderr.strip().splitlines()[-1]
                self.assertLess(len(last), 200)
                # argparse names the valid choices or the missing flag; ws errors name an action.
                self.assertRegex(last, ACTION.pattern + r'|choose from|arguments are required')


class ImportDiagnosticTests(Base):
    def test_missing_database_names_a_specific_recovery(self):
        from ws import claude_mem
        with self.assertRaises(core.WsError) as caught:
            claude_mem.preview(self.root / 'missing.db', 'synthetic')
        self.assertEqual(str(caught.exception),
                         'Use an existing SQLite file of at most 256 MiB and an exact source project.')

    def test_unknown_schema_names_a_specific_recovery(self):
        import contextlib
        import sqlite3
        from ws import claude_mem
        path = self.root / 'empty.db'
        with contextlib.closing(sqlite3.connect(path)): pass
        with self.assertRaises(core.WsError) as caught:
            claude_mem.preview(path, 'synthetic')
        self.assertEqual(str(caught.exception),
                         'Unrecognized claude-mem observations schema. Use a supported SQLite export; nothing imported.')

    def test_missing_text_fields_lists_supported_columns(self):
        import contextlib
        import sqlite3
        from ws import claude_mem
        path = self.root / 'no-text.db'
        with contextlib.closing(sqlite3.connect(path)) as db, db:
            db.execute('CREATE TABLE observations(id INTEGER, project TEXT, type TEXT, created_at TEXT)')
        with self.assertRaises(core.WsError) as caught:
            claude_mem.preview(path, 'synthetic')
        self.assertEqual(str(caught.exception),
                         'No supported observation text columns. Use an export with title, subtitle, narrative, facts or text.')

    def test_preview_releases_the_file_after_a_refusal(self):
        import contextlib
        import os
        import sqlite3
        from ws import claude_mem
        path = self.root / 'locked.db'
        with contextlib.closing(sqlite3.connect(path)) as db, db:
            db.execute('CREATE TABLE observations(id INTEGER, project TEXT, type TEXT, created_at TEXT)')
        with self.assertRaises(core.WsError):
            claude_mem.preview(path, 'synthetic')
        # On Windows an open connection makes this fail; on POSIX it passes anyway.
        os.replace(path, self.root / 'moved.db')
        (self.root / 'moved.db').unlink()

    def test_unreadable_database_names_a_specific_recovery(self):
        from ws import claude_mem
        path = self.root / 'invalid.db'; path.write_text('not a SQLite file')
        with self.assertRaises(core.WsError) as caught:
            claude_mem.preview(path, 'synthetic')
        self.assertEqual(str(caught.exception),
                         'SQLite source is unreadable or unsupported. Use a readable, supported checkpointed SQLite export; nothing imported.')

    def test_changed_source_requires_a_fresh_preview(self):
        import contextlib
        import io
        from unittest import mock
        from ws import claude_mem
        before = [{'kind': 'decision', 'text': 'before'}]
        after = [{'kind': 'decision', 'text': 'after'}]
        with mock.patch.object(claude_mem, 'preview', side_effect=[before, after]), \
                mock.patch('builtins.input', return_value='y'), contextlib.redirect_stdout(io.StringIO()), \
                self.assertRaises(core.WsError) as caught:
            claude_mem.import_store(self.root, self.root / 'synthetic.db', 'synthetic', apply=True)
        self.assertEqual(str(caught.exception),
                         'Source changed after preview. Run the import preview again with the same --db and --project.')

    def test_import_error_literals_have_action_and_fit_on_one_line(self):
        path = core.KIT / 'ws/claude_mem.py'; source = path.read_text(encoding='utf-8')
        calls = [node for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Attribute) and node.func.attr == 'WsError']
        self.assertEqual(len(calls), 6)
        for call in calls:
            with self.subTest(line=call.lineno):
                self.assertIsInstance(call.args[0], ast.Constant)
                message = call.args[0].value
                self.assertRegex(message, r'(?i)\b(?:use|run)\b|\bws\s')
                self.assertEqual(len(message.splitlines()), 1)
                self.assertLess(len(message), 200)


class ActionRuleTests(Base):
    def test_descriptions_of_a_problem_do_not_count_as_a_fix(self):
        for text in ('Cannot open file.', 'Invalid capture state.', 'Check failed.', 'Unable to set the value.',
                     'Could not start the task.', 'Open failed.'):
            with self.subTest(text=text):
                self.assertIsNone(ACTION.search(text))

    def test_statements_of_a_fix_count(self):
        for text in ('Task not found. Run ws task list to see ids.', 'Title too long; shorten it.', 'Pass --status with a valid value.'):
            with self.subTest(text=text):
                self.assertIsNotNone(ACTION.search(text))
