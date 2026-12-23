"""Short help views; the original parsers remain the complete option reference."""
import argparse
from . import core


def compact(parser, daily):
    if parser.prog == 'ws':
        choices = next(a.choices for a in parser._actions if isinstance(a, argparse._SubParsersAction))
        actions = next(a._choices_actions for a in parser._actions if isinstance(a, argparse._SubParsersAction))
        descriptions = {a.dest: a.help for a in actions}
        rows = ''.join(f'    {name:<12}{descriptions[name]}\n' for name in daily if name in choices)
        rows += ('    needs-you   what is waiting on you\n'
                 '    task criteria  "done when" points\n')
        return ('Examples:\n'
                '  ws start --dry-run\n'
                '  ws resume\n'
                '  ws task find T-1\n'
                '  ws claim T-1\n'
                '  ws checkpoint T-1 --status done\n\n'
                'usage: ws [options] {' + ','.join(daily) + '}\n\nDaily:\n' + rows + '\n'
                'Options: --workspace-root DIR selects memory; --version prints version; -h shows help.\n'
                'Updating? `ws update`, then `ws upgrade --dry-run`, `ws upgrade --yes`, then `ws start` in each repo.\n'
                'More: `ws help all` lists every command; `ws COMMAND --help` shows options.\n')
    if parser.prog == 'ws task':
        return ('Examples:\n'
                '  ws task find T-1\n'
                '  ws task show T-1 --section "Next action"\n'
                '  ws task new T-1 "Fix login"\n'
                '  ws task list\n\n'
                'Commands:\n'
                '    find    match ID, branch or title\n'
                '    show    read a record; --section NAME narrows it\n'
                '    new     create ID TITLE; --objective, --branch, --repo are optional\n'
                '    list    list status, claim and next action\n\n'
                'More commands and options: ws help all task\n'
                'Full leaf options: ws help all task show (or any other subcommand).\n')
    if parser.prog == 'ws checkpoint':
        return ('Examples:\n'
                '  ws checkpoint --status done\n'
                '  ws checkpoint T-1 --status done\n'
                '  ws checkpoint T-1 --status in_progress --next "Test input"\n'
                '  ws checkpoint T-1 --status review --next "Review PR" --note "Evidence=Tests pass"\n\n'
                'ID defaults to your only local claim.\n'
                '--status STATUS  required; aliases (complete, wip) save canonical status\n'
                '--next TEXT      required unless status resolves to done\n'
                '--note NAME=TEXT repeat to save notes\n'
                'Statuses: ' + ', '.join(core.STATUSES) + '\n'
                'Valid note sections: ' + ', '.join(core.NOTE_SECTIONS) + '\n\n'
                'Less used: --expected-sha SHA rejects stale writes; --worker NAME overrides identity;\n'
                '--token TOKEN overrides the locally saved claim token.\n'
                'All options: ws help all checkpoint\n')
    return None


def full(root, path):
    parser = root
    for name in path:
        choices = next((a.choices for a in parser._actions if isinstance(a, argparse._SubParsersAction)), {})
        if name not in choices: root.error('unknown help path: ' + ' '.join(path))
        parser = choices[name]
    parser._full_help = True
    if parser is root: parser.formatter_class = argparse.HelpFormatter
    return parser
