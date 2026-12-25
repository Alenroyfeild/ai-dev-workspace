"""Every `ws ...` command that the program prints in backticks is one that the program understands."""
import ast
import contextlib
import io
import re
import shlex
import unittest
from pathlib import Path
from unittest import mock

from ws import cli

WS = Path(cli.__file__).resolve().parent
COMPUTED = {'n': '1'}  # the value of `{n}`; every other computed part stands for an ID or a name
FIRST = {'ws pack ': 'add', 'ws team ': 'init'}  # a computed word right after these is a subcommand


def parser():
    """The real parser: `ws` builds it inside main(), just before it reads the arguments."""
    class Built(Exception): pass
    def stop(self, *_args, **_more): raise Built(self)
    with mock.patch.object(cli.WsParser, 'parse_args', stop):
        try: cli.main(['brief'])
        except Built as built: return built.args[0]
    raise AssertionError('ws no longer reads its arguments with WsParser.parse_args')


def texts(tree):
    """(line, text) of every string that is not a docstring; computed parts of an f-string get a value."""
    skip = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)) and node.body and isinstance(node.body[0], ast.Expr): skip.add(id(node.body[0].value))
        if isinstance(node, ast.JoinedStr):
            text = ''
            for part in node.values:
                if isinstance(part, ast.Constant): text += part.value
                else:
                    name = part.value.id if isinstance(part.value, ast.Name) else ''
                    text += next((word for start, word in FIRST.items() if text.endswith(start)), COMPUTED.get(name, 'T-1'))
            skip.update(id(inner) for inner in ast.walk(node))
            yield node.lineno, text
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip: yield node.lineno, node.value


def printed(folder):
    found = {}
    for file in sorted(folder.glob('*.py')):
        for line, text in texts(ast.parse(file.read_text(encoding='utf-8'))):
            for command in re.findall(r'`(ws [a-z][^`\n]*)`', text): found.setdefault(command, f'{file.name}:{line}')
    return {c: place for c, place in found.items() if c.split()[1] != 'help'}  # `ws help` is answered before the parser


def complaint(understand, command):
    """'' when the parser takes the command; a bare name such as `ws remember` may leave out what it needs."""
    words = shlex.split(re.sub(r'<[^<>]*>', 'T-1', command).replace('[', '').replace(']', ''))[1:]
    said = io.StringIO()
    with contextlib.redirect_stderr(said), contextlib.redirect_stdout(io.StringIO()):
        try: left = understand.parse_known_args(words)[1]
        except SystemExit:
            text = said.getvalue()
            return '' if 'arguments are required' in text and not any(w.startswith('-') or w == 'T-1' for w in words) else text.strip()
    return f'not understood: {" ".join(left)}' if left else ''


class AdviceUnderstoodTests(unittest.TestCase):
    def test_every_printed_command_is_understood(self):
        understand, commands = parser(), printed(WS)
        self.assertGreater(len(commands), 60)  # the search still finds them
        for command, place in commands.items():
            with self.subTest(command=command, place=place): self.assertEqual(complaint(understand, command), '')

    def test_a_wrong_command_is_noticed(self):
        understand = parser()
        for command in ('ws upgrade --yess', 'ws remembr "<decision>"', 'ws checkpoint --next "<step>"', 'ws task shw T-1', 'ws claim --task T-1'):
            with self.subTest(command=command): self.assertNotEqual(complaint(understand, command), '')


if __name__ == '__main__':
    unittest.main()
