import argparse
import re
import subprocess
import sys
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT))

# Long options that no `ws <command>` code span in docs/COMMANDS.md lists yet. Each is a known gap,
# not an internal flag: delete the entry when the docs gain it (a stale entry fails the test below).
GAP = 'known docs gap: no `ws <command>` row lists it yet'
UNDOCUMENTED_FLAGS = {
    ('ws status', '--json'): GAP, ('ws guard', '--client'): GAP, ('ws unshare', '--author'): GAP,
    ('ws sync', '--automatic'): GAP, ('ws team', '--verify-with'): GAP, ('ws team', '--no-auto-pull'): GAP,
    ('ws release', '--worker'): GAP, ('ws release', '--token'): GAP,
    ('ws checkpoint', '--expected-sha'): GAP, ('ws checkpoint', '--worker'): GAP, ('ws checkpoint', '--token'): GAP,
    ('ws remember', '--yes'): GAP, ('ws remember', '--author'): GAP,
    ('ws know add', '--yes'): GAP, ('ws know add', '--author'): GAP,
    ('ws lesson add', '--yes'): GAP, ('ws lesson add', '--author'): GAP,
    ('ws import claude-mem', '--db'): GAP, ('ws import claude-mem', '--project'): GAP, ('ws import claude-mem', '--apply'): GAP,
    ('ws brief', '--hook'): GAP, ('ws brief', '--client'): GAP, ('ws paste', '--hook'): GAP, ('ws paste', '--client'): GAP,
    **{('ws run log', f): GAP for f in ('--model', '--tokens-in', '--tokens-out', '--seconds', '--result', '--note',
                                        '--worker-role', '--effort', '--check', '--files', '--verdict', '--findings')},
}


def parser_options():
    """(command path, long option) for every subcommand option in the real argparse tree."""
    from ws import cli
    seen = {}
    def capture(self, *args, **kwargs):
        seen['parser'] = self
        raise SystemExit(0)
    original = cli.WsParser.parse_args
    cli.WsParser.parse_args = capture
    try:
        cli.main(['status'])
    except SystemExit:
        pass
    finally:
        cli.WsParser.parse_args = original
    found = []
    def walk(parser, path):
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                for name, sub in action.choices.items():
                    walk(sub, path + [name])
            elif path:
                found.extend((' '.join(['ws'] + path), o) for o in action.option_strings if o.startswith('--') and o != '--help')
    walk(seen['parser'], [])
    return found


def option_documented(docs, command, option):
    """True if a code span `ws <command> ...` carries the option, or a table row for the command has a code span with it."""
    opt = re.compile(re.escape(option) + r'(?![\w-])')
    for line in docs.splitlines():
        spans = re.findall(r'`([^`]+)`', line)
        own = [s for s in spans if re.match(re.escape(command) + r'(?![\w-])', s)]
        if any(opt.search(s) for s in own):
            return True
        if own and re.match(r'\|\s*`' + re.escape(command) + r'(?![\w-])', line) and any(opt.search(s) for s in spans):
            return True
    return False


def parser_commands():
    """Top-level command names from `ws help all` (indented four spaces under Commands)."""
    out = subprocess.run([sys.executable, str(KIT / 'bin/ws'), 'help', 'all'], capture_output=True, text=True, check=True).stdout
    return re.findall(r'^    ([a-z][a-z-]*)(?:\s{2,}|$)', out.split('\nCommands:')[1], re.M)


def documented(docs, name):
    return re.search(r'`ws ' + re.escape(name) + r'(?=[\s`\[<"])', docs) is not None


def core_command_paths(text):
    """Count command paths outside explicitly Experimental Markdown sections."""
    kept, experimental_level, fenced = [], None, False
    tick = chr(96)
    for line in text.splitlines():
        if line.startswith(tick * 3):
            fenced = not fenced
            continue
        heading = re.match(r'^(#{1,6})\s+(.+)', line) if not fenced else None
        if heading:
            level, title = len(heading[1]), heading[2]
            if experimental_level is not None and level <= experimental_level:
                experimental_level = None
            if re.search(r'\bExperimental\b', title, re.I):
                experimental_level = min(experimental_level or level, level)
        if experimental_level is None:
            kept.extend([line] if fenced else re.findall(tick + '([^' + tick + ']+)' + tick, line))
    commands = set()
    groups = {'task', 'lesson', 'know', 'sessions', 'import', 'team', 'pack', 'worker', 'run', 'help', 'feedback'}
    code = '\n'.join(kept)
    for match in re.finditer(r'\bws[ \t]+([a-z][a-z-]*)(?:[ \t]+([a-z][a-z-]*))?(?:[ \t]+([a-z][a-z-]*))?', code):
        path = ['ws', match[1]]
        if match[1] in groups and match[2]:
            path.append(match[2])
            if match[1] == 'run' and match[2] == 'import' and match[3]:
                path.append(match[3])
        commands.add(' '.join(path))
    return commands


class CommandsDocTests(unittest.TestCase):
    def test_readme_and_reference_expose_at_most_ten_core_command_paths(self):
        union = set()
        for name in ('README.md', 'docs/COMMANDS.md'):
            paths = core_command_paths((KIT / name).read_text(encoding='utf-8'))
            with self.subTest(file=name):
                self.assertLessEqual(len(paths), 10, sorted(paths))
            union.update(paths)
        self.assertLessEqual(len(union), 10, sorted(union))

    def test_command_count_tracks_subcommands_flags_and_section_boundaries(self):
        tick = chr(96)
        text = ('## Core\nws task find branch\nws start --yes\nws start --undo\n'
                '## Experimental\nws task import input\n### Details\nws team sync\n'
                '## Other\nws lesson add "text"\n')
        text = '\n'.join(tick + line + tick if line.startswith('ws ') else line for line in text.splitlines())
        text = text.replace('## Experimental', tick * 3 + 'sh\nws brief\n' + tick * 3 + '\n## Experimental')
        self.assertEqual(core_command_paths(text), {'ws task find', 'ws start', 'ws brief', 'ws lesson add'})

    def test_every_top_level_command_is_in_commands_md(self):
        docs = (KIT / 'docs/COMMANDS.md').read_text(encoding='utf-8')
        names = parser_commands()
        self.assertGreater(len(names), 30, names)
        self.assertEqual([n for n in names if not documented(docs, n)], [], 'add these commands to docs/COMMANDS.md')

    def test_every_long_option_is_in_commands_md_or_allowlisted_with_a_reason(self):
        docs = (KIT / 'docs/COMMANDS.md').read_text(encoding='utf-8')
        options = parser_options()
        self.assertGreater(len(options), 150, len(options))
        missing = [o for o in options if not option_documented(docs, *o) and o not in UNDOCUMENTED_FLAGS]
        self.assertEqual(missing, [], 'document these flags in docs/COMMANDS.md (or allowlist one with a reason)')
        stale = [o for o in UNDOCUMENTED_FLAGS if o not in options or option_documented(docs, *o)]
        self.assertEqual(stale, [], 'remove these from UNDOCUMENTED_FLAGS: documented now, or the flag is gone')
        self.assertTrue(all(UNDOCUMENTED_FLAGS.values()))

    def test_option_check_reads_code_spans_not_other_commands(self):
        docs = '| `ws upgrade [--diff]` | x. Run `ws start` first. |\n| `ws start [--yes]` | y |\n'
        self.assertFalse(option_documented(docs, 'ws start', '--diff'))
        self.assertTrue(option_documented(docs, 'ws start', '--yes'))
        self.assertFalse(option_documented('`ws startx --yes`', 'ws start', '--yes'))

    def test_check_catches_a_missing_name(self):
        self.assertFalse(documented('`ws status` and `ws start --yes`', 'nudge'))
        self.assertTrue(documented('| `ws nudge` | x |', 'nudge'))


if __name__ == '__main__':
    unittest.main()
