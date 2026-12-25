import unittest

from testutil import run_ws as ws


class DailyHelpTests(unittest.TestCase):
    def test_help_tells_a_new_user_how_to_see_every_command(self):
        for args in (('--help',), ('help',)):
            result = ws(*args)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('ws help all', result.stdout)
            self.assertNotIn('init ', result.stdout)  # still the short daily list

    def test_daily_command_options_all_have_help_text(self):
        for args, words in ((('checkpoint',), ('--next', '--note', '--token')), (('claim',), ('--worker',)), (('remember',), ('--team', '--author')),
                            (('know', 'add'), ('--team', '--category')), (('lesson', 'add'), ('--tag', '--team')),
                            (('feedback', 'add'), ('--kind',)), (('upgrade',), ('--dry-run',)), (('search',), ('--category',))):
            text = ' '.join(ws(*args, '--help').stdout.split())
            for word in words:
                self.assertRegex(text, rf'{word}\b[^-]*?[a-z]{{3,}}', (args, word))
                self.assertNotRegex(text, rf'{word}(?: [A-Z]+)? (?=-)', (args, word))  # next option follows directly: no help

    def test_task_and_know_subcommands_are_described(self):
        for group, names in (('task', ('new', 'list', 'find', 'show')), ('know', ('add', 'list', 'show')), ('lesson', ('add', 'search'))):
            text = ws(group, '--help').stdout
            for name in names:
                line = next(l for l in text.splitlines() if l.startswith(f'    {name} '))
                self.assertGreater(len(line.split(None, 1)[1].strip()), 8, (group, name))

    def test_start_checkpoint_task_lesson_help_show_examples(self):
        for args, example in ((('start',), 'ws start --undo'), (('checkpoint',), 'ws checkpoint --status'),
                              (('task',), 'ws task new'), (('lesson',), 'ws lesson add')):
            text = ws(*args, '--help').stdout
            self.assertIn('Examples:', text, args); self.assertIn(example, text, args)
        self.assertIn('Valid note sections', ws('checkpoint', '--help').stdout)
        self.assertIn('private', ws('start', '--help').stdout.split('Examples:')[0])  # has a description

    def test_daily_help_lists_brief(self):
        daily = ws('--help').stdout.split('Daily:', 1)[1]
        self.assertRegex(daily, r'(?m)^\s+brief\s+')

    def test_core_commands_are_discoverable_from_short_help(self):
        top = ws('--help').stdout
        for command in ('start', 'remember', 'checkpoint', 'brief', 'check', 'task', 'claim', 'release'):
            self.assertRegex(top, rf'(?m)^\s+{command}\s+')
        task = ws('task', '--help').stdout
        for command in ('new', 'list', 'show'):
            self.assertRegex(task, rf'(?m)^\s+{command}\s+')
        no_args = ws()
        self.assertIn('ws help', no_args.stderr)

    def test_short_help_lists_demo(self):
        self.assertIn('demo', ws('--help').stdout.split('Daily:')[1])


if __name__ == '__main__':
    unittest.main()
