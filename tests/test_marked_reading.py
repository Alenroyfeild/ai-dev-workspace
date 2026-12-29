"""A line that somebody marks private in a task file by hand is left out by `ws resume`, `ws task show`, `ws search` and `ws export --handoff`; the file keeps it."""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

import test_closed_followup
from test_ws import Base
from mcp import server
from ws import core, portable_export, recall, resume, sharing

MARKED = ('Decision: pay hiddenword monthly #private', '/private Decision: pay hiddenword monthly', '- /private pay hiddenword monthly', '> - /PRIVATE pay hiddenword monthly',
          '1) /private pay hiddenword monthly', 'Pay hiddenword #Private monthly', '| `#private` | hiddenword |', '`x = 1  #private` hiddenword')
PLAIN = ('/private/tmp/shownword.log is new', '- /private-api/shownword returns 500', 'The class has #privateField shownword', 'Send shownword to /private only later')


class MarkedReadingTests(Base):
    def setUp(self):
        super().setUp(); self.path = core.existing_task_path(self.root, 'T-1')

    def fill(self, **sections):
        text = self.path.read_text(encoding='utf-8')
        for name, body in sections.items(): text = core.set_section(text, name.replace('_', ' '), body)
        self.path.write_text(text, encoding='utf-8')

    def cli(self, *arguments):
        return subprocess.run([sys.executable, str(Path(__file__).resolve().parents[1] / 'bin/ws'), '--workspace-root', str(self.root), *arguments],
                              capture_output=True, text=True, encoding='utf-8', timeout=60, env={**os.environ, 'WS_OFFLINE': '1', 'PYTHONIOENCODING': 'utf-8'})

    def tool(self, name, **arguments):
        return json.dumps(server.handle(self.root, {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': name, 'arguments': arguments}}))

    def pages(self):
        """What the four commands and the tools of the assistant print about the task."""
        return {'resume': resume.build(self.root, 'T-1'), 'brief tool': self.tool('brief', id='T-1'), 'task show': core.task_read(self.root, 'T-1', shown=True)['text'],
                'start here': core.start_here(self.root, 'T-1'), 'read_task tool': self.tool('read_task', id='T-1'), 'export': portable_export.render_handoff(self.root, 'T-1'),
                'search': json.dumps(core.search(self.root, 'hiddenword shownword weekly'))}

    def test_the_four_commands_leave_a_marked_line_out_and_the_file_keeps_it(self):
        self.fill(Handoff='Decision: Use cents\nDecision: pay hiddenword monthly #private\n/private ask hiddenword first\nDecision: Export as CSV weekly'); before = self.path.read_bytes()
        for arguments in (('resume', 'T-1'), ('task', 'show', 'T-1'), ('task', 'show', 'T-1', '--section', 'Handoff'), ('task', 'show', 'T-1', '--start-here'), ('search', 'weekly'), ('export', 'T-1', '--handoff')):
            with self.subTest(arguments):
                said = self.cli(*arguments); self.assertEqual(said.returncode, 0, said.stderr)
                self.assertNotIn('hiddenword', said.stdout + said.stderr); self.assertIn('Export as CSV weekly', said.stdout)
        self.assertEqual(core.search(self.root, 'hiddenword'), []); self.assertEqual(self.path.read_bytes(), before)

    def test_each_form_is_read_as_the_brief_reads_it(self):
        for line in (*MARKED, *PLAIN):
            with self.subTest(line):
                block = f'{core.CAPTURE_CONSTRAINT_LABEL}\n- Do not touch the importer.\n{line}'  # as a session stands in the file, one line changed by hand
                self.assertEqual('\n'.join(core._shown_clauses(block)[0]).count('word'), int(line in PLAIN))
                self.fill(Blockers=f'The key is missing weekly\n{line}\nThe draft waits weekly')
                for name, page in self.pages().items():
                    self.assertNotIn('hiddenword', page, name); self.assertIn('The draft waits weekly', page, name)
                    if line in PLAIN: self.assertIn('shownword', page, name)
                self.assertIn(line, self.path.read_text(encoding='utf-8').splitlines())

    def test_no_other_command_prints_a_marked_line_either(self):
        """`ws brief`, the text for a pull request, the lists over all tasks, and a save that names what it did not find."""
        marks = ('{} #private', '/private {}', '- /private {}'); core.claim(self.root, 'T-1', 'synthetic'); core.checkpoint(self.root, 'T-1', 'review', 'Write the export')
        commands = (('brief',), ('brief', '--full'), ('pr-notes', 'T-1'), ('task', 'list'), ('task', 'find', 'crash'), ('recap',), ('status',), ('needs-you',), ('task', 'criteria', 'T-1'),
                    ('lesson', 'suggest'), ('remember', '--task', 'T-1', '--replaces', 'nothing like it', 'Use euros'), ('remember', '--task', 'T-1', '--replaces', 'hiddenword', 'Use euros'))
        for mark in marks:
            self.fill(Objective=mark.format('goal hiddenword'), Handoff='Decision: Use cents\n' + mark.format('Decision: pay hiddenword monthly') + '\nDecision: Export as CSV weekly',
                      Do_not_redo='- Rounding the total weekly\n' + mark.format('asking hiddenword failed'), Failures=mark.format('hiddenword said no twice'), Blockers='The key is missing weekly\n' + mark.format('hiddenword is late'),
                      Next_action=mark.format('Call hiddenword'), Checks=mark.format('hiddenword looked at it'), Evidence=mark.format('- hiddenword saw it'),
                      Acceptance_criteria='- [ ] It exports weekly\n- [ ] ' + ('hiddenword agrees #private' if mark[0] == '{' else '/private hiddenword agrees'))
            before = self.path.read_bytes()
            for arguments in commands:
                with self.subTest(mark=mark, command=arguments):
                    said = self.cli(*arguments); self.assertNotIn('hiddenword', (said.stdout + said.stderr).replace("'hiddenword'", '')); self.assertNotIn('Traceback', said.stderr)
            self.assertIn('Export as CSV weekly', self.cli('brief').stdout); self.assertIn('(private)', self.cli('task', 'criteria', 'T-1').stdout); self.assertEqual(self.path.read_bytes(), before)

    def test_text_for_the_team_leaves_it_out_behind_a_list_sign_too(self):
        for line in MARKED: self.assertEqual(sharing.portable(self.root, f'Weekly export\n{line}\nUse cents'), 'Weekly export\nUse cents', line)
        self.assertIn('is new', sharing.portable(self.root, 'Weekly export\n/private/tmp/shownword.log is new'))

    def test_a_marked_title_is_not_in_the_lists(self):
        self.path.write_text(self.path.read_text(encoding='utf-8').replace('# Fix crash', '# Fix hiddenword #private'), encoding='utf-8')
        for arguments in (('brief',), ('task', 'list'), ('recap',), ('status',), ('needs-you',), ('pr-notes', 'T-1'), ('resume', 'T-1')):
            with self.subTest(arguments): said = self.cli(*arguments); self.assertNotIn('hiddenword', said.stdout + said.stderr); self.assertNotIn('Traceback', said.stderr)

    def test_a_lesson_marked_by_hand_is_not_shown(self):
        core.lesson_add(self.root, 'Close the file before the rename'); path = next((self.root / 'vault').rglob('Learnings.md'))
        path.write_text(path.read_text(encoding='utf-8').rstrip('\n') + '\n- 2026-12-01 Call hiddenword before the rename #private\n', encoding='utf-8')
        for arguments in (('lesson', 'search', 'rename'), ('brief',)):
            with self.subTest(arguments): said = self.cli(*arguments); self.assertNotIn('hiddenword', said.stdout + said.stderr)
        self.assertIn('Close the file', self.cli('lesson', 'search', 'rename').stdout)

    def test_search_keeps_the_numbers_of_the_lines(self):
        self.fill(Handoff='\n'.join(['Decision: Use cents', *MARKED, 'Decision: Export as CSV weekly'])); text = self.path.read_text(encoding='utf-8')
        number = next(n for n, line in enumerate(text.splitlines(), 1) if 'weekly' in line)
        found = next(hit for hit in core.search(self.root, 'weekly') if hit['path'].endswith(self.path.name))
        self.assertEqual(found['lines'], [f'{number}: Decision: Export as CSV weekly'])
        self.assertEqual(core.without_marked(text).count('\n'), text.count('\n'))

    def test_a_marked_decision_keeps_its_number(self):
        self.fill(Handoff='Decision: Use cents\nDecision: pay hiddenword monthly #private\nDecision: Export as CSV weekly')
        self.assertEqual([core.task_item(self.root, 'T-1', n) for n in (1, 2, 3)], ['Decision: Use cents', '(private)', 'Decision: Export as CSV weekly'])

    def test_a_marked_next_step_is_called_hidden_and_stands_in_no_command(self):
        self.fill(Next_action='Ask hiddenword #private')
        self.assertIn('Next action: Saved text hidden by private markers.', self.pages()['resume']); self.assertIn('Saved next step hidden by private markers.', self.pages()['export'])
        self.fill(Next_action='Write the export weekly\nAsk hiddenword #private')
        for name, page in self.pages().items(): self.assertNotIn('hiddenword', page, name); self.assertIn('Write the export weekly', page, name)

    def test_a_marked_heading_does_not_move_its_text_into_the_section_above(self):
        self.fill(Next_action='Write the export'); text = self.path.read_text(encoding='utf-8'); self.assertEqual(text.count('\n## Handoff\n'), 1)
        self.path.write_text(text.replace('\n## Handoff\n', '\n## Customer hiddenword #private\nowntext\n\n## Handoff\n'), encoding='utf-8'); pages = self.pages()
        for name, page in pages.items(): self.assertNotIn('hiddenword', page, name)
        for name in ('resume', 'export', 'start here'): self.assertNotIn('owntext', pages[name], name)
        self.assertEqual(core.task_read(self.root, 'T-1', ['Next action'], shown=True)['sections']['Next action'], 'Write the export')

    def test_what_only_a_chat_holds_does_not_become_saved(self):
        for heading, end, label in (('### Captured 2026-12-03 (unverified transcript)', 'captured', 'Captured'), ('### Imported 2026-12-03 (unverified, from claude)', 'imported', 'Imported')):
            with self.subTest(label):
                self.fill(Handoff=f'Decision: Use cents\n\n{heading} #private\n- Export as CSV weekly\n- ask hiddenword #private\n<!-- /ws:{end} -->'); pages = self.pages()
                for name, page in pages.items(): self.assertNotIn('hiddenword', page, name)
                self.assertIn(f'## {label} context (unverified)\n\n>     - Export as CSV weekly', pages['export']); self.assertIn('(unverified): - Export as CSV weekly', pages['search'])

    def test_a_marked_line_takes_the_rest_of_a_key_along(self):
        first = '-----BEGIN ' + 'PRIVATE KEY-----'; self.fill(Blockers=f'{first} #private\n{"hiddenword" * 5}\n{first.replace("BEGIN", "END")}\nThe draft waits weekly')
        for name, page in self.pages().items(): self.assertNotIn('hiddenword', page, name); self.assertIn('The draft waits weekly', page, name)

    def test_a_folder_or_a_branch_with_that_word_in_its_name_is_no_mark(self):
        text = core.set_meta(self.path.read_text(encoding='utf-8'), {'branch': 'fix/shop#private', 'repo': 'shop#private'}); self.path.write_text(text, encoding='utf-8')
        read = core.task_read(self.root, 'T-1', ['Handoff'], shown=True); self.assertEqual((read['meta']['branch'], read['meta']['repo']), ('fix/shop#private', 'shop#private'))
        self.assertIn('Branch: fix/shop#private.', core.start_here(self.root, 'T-1')); self.assertIn('Repository: shop#private', portable_export.render_handoff(self.root, 'T-1'))

    def test_a_save_keeps_a_marked_line_that_nobody_saw(self):
        """Who saves read the section without it, so nobody decided to drop it. The file is the place to take it out."""
        core.claim(self.root, 'T-1', 'local'); marked = ('- ask hiddenword #private', '/private call hiddenword first')
        for name in ('Blockers', 'Evidence', 'Findings', 'Risks', 'Handoff', 'Next action'):
            with self.subTest(name):
                self.fill(**{name.replace(' ', '_'): f'Old words\n{marked[0]}\nmore old words\n{marked[1]}'})
                for new in ('Seen on Monday weekly', 'Seen on Friday weekly'):  # the second time nothing is added
                    said = self.cli('checkpoint', 'T-1', '--status', 'in_progress', '--next', *((new,) if name == 'Next action' else ('Go on', '--note', f'{name}={new}')))
                    self.assertEqual(said.returncode, 0, said.stderr); self.assertNotIn('hiddenword', said.stdout + said.stderr); text = self.path.read_text(encoding='utf-8')
                    self.assertEqual(core.section(text, name), '\n'.join([new, '<private>', *marked, '</private>']))
                    self.assertEqual(core.task_read(self.root, 'T-1', [name], shown=True)['sections'][name], new)  # the old words are gone
                    for page, shown in {**self.pages(), 'brief': core.brief(self.root, 'T-1'), 'list': json.dumps(core.task_list(self.root))}.items(): self.assertNotIn('hiddenword', shown, page)

    def test_a_save_keeps_a_marked_line_once_wherever_it_stood(self):
        core.claim(self.root, 'T-1', 'local'); key = '-----BEGIN ' + 'PRIVATE KEY-----'
        cases = {'a decision': ('Handoff', 'Decision: pay hiddenword monthly #private\nOld words'), 'a dead end': ('Do not redo', 'call hiddenword #private\n  because of the price\n- Retry in a loop'), 'a failure': ('Failures', '- /private hiddenword was slow'),
                 'a point': ('Acceptance criteria', '- [ ] hiddenword signs #private'), 'beside a private part': ('Blockers', 'Ask <private>partword</private> about hiddenword #private\nOld words'),
                 'above a private part': ('Risks', 'hiddenword pays #private <private>\npartword knows\n</private>\nOld words'), 'below a rule': ('Findings', '---\nnote: hiddenword #private\n---\nOld words'), 'a key': ('Findings', f'{key} #private\n{"hiddenword" * 5}\n{key.replace("BEGIN", "END")}\nOld words')}
        for case, (name, body) in cases.items():
            with self.subTest(case):
                self.fill(**{name.replace(' ', '_'): body}); count = body.count('hiddenword')
                for new in ('Seen on Monday weekly', 'Seen on Friday weekly'):
                    core.checkpoint(self.root, 'T-1', 'in_progress', 'Go on', notes={name: new}); text = self.path.read_text(encoding='utf-8'); now = core.section(text, name)
                    self.assertEqual((now.count('hiddenword'), now.count('partword')), (count, body.count('partword')), now); self.assertNotIn('Old words', now); self.assertFalse(core._left_open(text), now)
                    for page, shown in self.pages().items(): self.assertNotIn('hiddenword', shown, page); self.assertNotIn('partword', shown, page)
                    self.assertIn(new, core.task_read(self.root, 'T-1', [name], shown=True)['sections'][name])

    def test_a_section_with_other_line_ends_keeps_it_as_well(self):
        """`ws checkpoint` hands over plain line ends; who calls with others must not lose the line either."""
        for end in ('\r\n', '\r'):
            with self.subTest(repr(end)):
                now = core.section(core._put_section('## Blockers\n' + end.join(['Old words', '', '- ask hiddenword #private', 'last old words']), 'Blockers', 'New words'), 'Blockers')
                self.assertEqual([now.count(part) for part in ('- ask hiddenword #private', 'New words', 'ld words')], [1, 1, 0], now)

    def test_a_check_keeps_a_marked_line_too(self):
        core.claim(self.root, 'T-1', 'local')
        for name, arguments in (('Next action', ('--next', 'Seen on Monday weekly')), ('Evidence', ('--note', 'Evidence=Seen on Monday weekly')), ('Findings', ('--note', 'Findings=Seen on Monday weekly'))):
            with self.subTest(name):
                self.fill(**{name.replace(' ', '_'): 'Old words\n- ask hiddenword #private'}); said = self.cli('check', '--task', 'T-1', *arguments, '--', sys.executable, '-c', 'pass')
                self.assertEqual(said.returncode, 0, said.stderr); self.assertNotIn('hiddenword', said.stdout + said.stderr); now = core.section(self.path.read_text(encoding='utf-8'), name)
                self.assertEqual([now.count(part) for part in ('<private>\n- ask hiddenword #private\n</private>', 'hiddenword', 'Seen on Monday weekly', 'Old words')], [1, 1, 1, 0], now)

    def test_a_marked_line_that_is_sent_back_stands_there_once(self):
        core.claim(self.root, 'T-1', 'local'); self.fill(Blockers='Old words\n- ask hiddenword #private')
        core.checkpoint(self.root, 'T-1', 'in_progress', 'Go on', notes={'Blockers': 'New words\n- ask hiddenword #private'})
        self.assertEqual(core.section(self.path.read_text(encoding='utf-8'), 'Blockers'), 'New words\n- ask hiddenword #private')
        self.fill(Findings='- call hiddenword first #private'); said = self.cli('checkpoint', 'T-1', '--status', 'in_progress', '--next', 'Go on', '--note', 'Findings=- call hiddenword first #private')
        self.assertEqual(said.returncode, 0, said.stderr); self.assertNotIn('ws task show', said.stderr)  # that page would not show it

    def test_a_handoff_that_is_read_and_sent_back_keeps_the_marked_line_in_its_session(self):
        core.claim(self.root, 'T-1', 'local')
        block = f'<!-- ws:captured:0123456789abcdef -->\n### Captured 2026-12-03 (unverified transcript)\n{core.CAPTURE_CONSTRAINT_LABEL}\n- Do not touch the importer.\n- Never mail hiddenword. #private\n<!-- /ws:captured -->'
        for name, sent in (('as it was read', lambda text: text), ('without its empty lines', lambda text: '\n'.join(filter(None, text.split('\n'))))):
            with self.subTest(name):
                self.fill(Handoff=f'Decision: Use cents\nOld words\n\n{block}'); read = core.task_read(self.root, 'T-1', ['Handoff'], shown=True)['sections']['Handoff']; self.assertNotIn('hiddenword', read)
                core.checkpoint(self.root, 'T-1', 'in_progress', 'Go on', notes={'Handoff': sent(read).replace('Old words', 'Seen on Monday weekly')}); now = core.section(self.path.read_text(encoding='utf-8'), 'Handoff')
                self.assertEqual([now.count(part) for part in ('hiddenword', 'Use cents', 'the importer', '### Captured', 'Seen on Monday weekly', 'Old words')], [1, 1, 1, 1, 1, 0], now); self.assertEqual(block in now, name == 'as it was read', now)
                for page, shown in {**self.pages(), 'brief': core.brief(self.root, 'T-1')}.items(): self.assertNotIn('hiddenword', shown, page)

    def test_the_search_tool_of_the_assistant_leaves_it_out_too(self):
        self.fill(Handoff='Decision: Export as CSV weekly\n/private ask hiddenword first'); found = self.tool('search_vault', detail='vault/Tasks/T-1.md')
        self.assertNotIn('hiddenword', found); self.assertIn('Export as CSV weekly', found); self.assertEqual(recall.search(self.root, 'hiddenword'), [])


class MarkedClosedTaskTests(unittest.TestCase):
    """The last evidence of a task that was just closed stands on the page of the next one."""
    setUp, git, close, append, capture, corrected_main_task = (vars(test_closed_followup.ClosedFollowupTests)[name] for name in ('setUp', 'git', 'close', 'append', 'capture', 'corrected_main_task'))

    def test_a_marked_line_of_the_closed_task_stays_out(self):
        task = self.corrected_main_task()[0]; path = core.task_path(self.root, task)
        path.write_text(core.set_section(path.read_text(encoding='utf-8'), 'Evidence', 'One run was fine.\nhiddenword said so #private'), encoding='utf-8')
        for page, shown in {'resume': resume.build(self.root, 'main'), 'resume tool': resume.build(self.root, 'main', mcp=True), 'brief': core.brief(self.root, 'main')}.items():
            self.assertIn(f'Recently closed: {task}', shown, page); self.assertIn('One run was fine.', shown, page); self.assertNotIn('hiddenword', shown, page)


if __name__ == '__main__':
    unittest.main()
