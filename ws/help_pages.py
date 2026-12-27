"""Short help views; the original parsers remain the complete option reference."""
import argparse
from . import core


def compact(parser, daily):
    if parser.prog == 'ws':
        choices = next(a.choices for a in parser._actions if isinstance(a, argparse._SubParsersAction))
        actions = next(a._choices_actions for a in parser._actions if isinstance(a, argparse._SubParsersAction))
        descriptions = {a.dest: a.help for a in actions}
        short = {'start': 'connect project to saved task notes', 'remember': 'save a decision',
                 'checkpoint': 'save status and next step', 'brief': 'read the short saved summary',
                 'check': 'run a test and save its result', 'demo': 'try offline in a temporary folder',
                 'resume': 'read fuller notes to continue', 'status': 'summary of saved tasks',
                 'task': 'find or read task records', 'claim': 'select a task', 'release': 'give task back (does not delete it)',
                 'search': 'search saved text', 'lesson': 'save or find a reusable lesson',
                 'doctor': 'check setup'}
        rows = ''.join(f'    {name:<12}{short.get(name, descriptions[name])}\n' for name in daily if name in choices)
        rows += ('    needs-you   what is waiting on you\n'
                 '    task criteria  "done when" points\n')
        return ('Examples: first week in a Git project\n'
                '  ws start\n'
                '  ws remember "Use integer cents"\n'
                '  ws checkpoint --status in_progress --next "Write totals test"\n'
                '  ws brief\n'
                '  ws check -- <your test command>\n'
                'Preview setup first: ws start --dry-run. Only one assistant: --assistants codex.\n\n'
                'usage: ws [options] COMMAND ...\n\nDaily:\n' + rows + '\n'
                'Options: --workspace-root DIR selects memory; --version prints version; -h shows help.\n'
                'Updating? `ws update`, then in each repo `ws upgrade --dry-run`, `ws upgrade --yes` and `ws start`.\n'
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
