"""Reading a task or searching leaves out what stands in <private>; the file keeps it."""
import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

from test_ws import Base
from mcp import server
from ws import core, portable_export, resume

HANDOFF = ('Decision: Use cents\n<private>\nDecision: pay hiddenword monthly\nReason: hiddenreason\n</private>\n'
           'Decision: Export as CSV <private>for hiddenclient</private> weekly')


class PrivateReadingTests(Base):
    def setUp(self):
        super().setUp()
        self.path = core.existing_task_path(self.root, 'T-1')
        self.path.write_bytes(core.set_section(self.path.read_text(encoding='utf-8'), 'Handoff', HANDOFF).encode('utf-8'))  # with the line ends that ws writes, on Windows too

    def cli(self, *arguments):
        return subprocess.run([sys.executable, str(Path(__file__).resolve().parents[1] / 'bin/ws'), '--workspace-root', str(self.root), *arguments],
                              capture_output=True, text=True, encoding='utf-8', timeout=60, env={**os.environ, 'WS_OFFLINE': '1', 'PYTHONIOENCODING': 'utf-8'})

    def ask(self, method, params):
        return server.handle(self.root, {'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params})

    def assertClean(self, text, *shown):
        for word in ('hiddenword', 'hiddenreason', 'hiddenclient', 'private>'): self.assertNotIn(word, text)
        for word in shown: self.assertIn(word, text)

    def test_task_show_leaves_private_parts_out(self):
        self.assertClean(self.cli('task', 'show', 'T-1').stdout, 'Decision: Use cents', 'Export as CSV', 'weekly', '## Next action')
        self.assertClean(self.cli('task', 'show', 'T-1', '--section', 'Handoff').stdout, 'Decision: Use cents', 'weekly')
        self.assertIn('hiddenreason', self.path.read_text(encoding='utf-8'))

    def test_search_does_not_find_or_show_them_and_keeps_the_line_numbers(self):
        self.assertClean(self.cli('search', 'hiddenword').stdout)
        found = self.cli('search', 'weekly').stdout
        self.assertClean(found, 'Export as CSV')
        number = next(n for n, line in enumerate(self.path.read_text(encoding='utf-8').splitlines(), 1) if 'weekly' in line)
        self.assertIn(f'{number}: Decision: Export as CSV', found)

    def test_the_tools_of_the_assistant_leave_them_out(self):
        for arguments in ({'id': 'T-1'}, {'id': 'T-1', 'sections': ['Handoff']}):
            self.assertClean(json.dumps(self.ask('tools/call', {'name': 'read_task', 'arguments': arguments})), 'Use cents')
        core.claim(self.root, 'T-1', 'tester')  # the list names claimed tasks only
        uri = next(r['uri'] for r in self.ask('resources/list', {})['result']['resources'] if r['name'] == 'T-1')
        self.assertClean(json.dumps(self.ask('resources/read', {'uri': uri})), 'Use cents')

    def fill(self, **sections):
        text = self.path.read_text(encoding='utf-8')
        for name, body in sections.items(): text = core.set_section(text, name.replace('_', ' '), body)
        self.path.write_text(text, encoding='utf-8')

    def said(self):
        """The brief, the resume page and the page of the tool."""
        core.claim(self.root, 'T-1', 'local')
        return core.brief(self.root, 'T-1'), resume.build(self.root, 'T-1'), resume.build(self.root, 'T-1', mcp=True)

    def test_a_private_part_that_hides_other_sections_says_so(self):
        ways = {'without an end': ('<private>hiddenword', 'A private part under "Blockers" has no end and hides "Next action", "Handoff" and "Do not redo". Ask the user to close it in '),
                'over a heading': ('<private>hiddenword\n\n## Own hiddenreason', 'A private part under "Blockers" also hides "Next action". If that is not meant, ask the user to close it before that heading, in ')}
        for name, (body, line) in ways.items():
            with self.subTest(name):
                self.fill(Blockers='None yet.', Next_action='Write the export', Handoff='Decision: Use cents', Do_not_redo='Floats')
                text = self.path.read_text(encoding='utf-8').replace('None yet.\n', body + '\n', 1)
                if name == 'over a heading': text = text.replace('## Handoff', '</private>\n## Handoff', 1)
                self.path.write_text(text, encoding='utf-8')
                for page in self.said():
                    self.assertEqual(page.count(line), 1, page); self.assertIn(self.path.name, page.split(line)[1].splitlines()[0])
                    for word in ('hiddenword', 'hiddenreason', 'Own', 'private>'): self.assertNotIn(word, page)
                saved = self.cli('checkpoint', 'T-1', '--status', 'in_progress', '--next', 'Write the import')
                if name == 'without an end': self.assertIn(line, saved.stdout + saved.stderr)
                else:  # the save closes the part before the heading, so the new step can be read
                    self.assertNotIn('A private part', saved.stdout + saved.stderr)
                    for page in self.said(): self.assertIn('Write the import', page); self.assertNotIn('hidden', page.replace('hidden by private markers', ''))
                self.assertNotIn('Run `ws task show', saved.stdout + saved.stderr)

    def test_a_part_without_its_end_is_named_first(self):
        """It hides everything below it, so it counts more than a finished part above it."""
        self.fill(Next_action='Write the export', Handoff='Decision: Use cents'); text = self.path.read_text(encoding='utf-8'); order = re.findall(r'(?m)^## (.+)$', text)
        text = core.set_section(core.set_section(text, order[0], '<private>\nhiddenword'), order[1], 'hiddenword</private>'); at = text.index('## Handoff\n') + len('## Handoff\n')
        self.path.write_text(text[:at] + '<private>hiddenword\n' + text[at:], encoding='utf-8')
        for page in self.said(): self.assertIn('A private part under "Handoff" has no end and hides ', page); self.assertNotIn('hiddenword', page)

    def test_it_names_the_place_where_the_part_begins(self):
        self.fill(Risks='The key may expire', Failures='Floats lost a cent'); clean = self.path.read_text(encoding='utf-8'); self.assertLess(clean.index('## Risks'), clean.index('## Failures'))
        for heading, place in (('## Risks\n', 'under "Risks"'), ('## Customer hiddenname\n', 'under another heading'), ('## Risks\n<private>\n## Own hiddenname\n</private>\n', 'under "Risks"')):
            with self.subTest(place):
                self.path.write_text(clean.replace('## Risks\n', heading + '<private>hiddenword\n', 1), encoding='utf-8')
                for page in self.said():
                    self.assertIn(f'A private part {place} has no end and hides ', page)
                    for word in ('hiddenword', 'hiddenname'): self.assertNotIn(word, page)

    def test_every_command_that_saves_says_it(self):
        core.claim(self.root, 'T-1', 'local'); self.fill(Next_action='Write the export', Blockers='<private>hiddenword')
        for args in (('remember', 'Use whole cents'), ('check', '--task', 'T-1', '--next', 'Go on', '--', sys.executable, '-c', 'pass'), ('check', '--task', 'T-1', '--', sys.executable, '-c', 'pass'), ('check', '--task', 'T-1', '--', sys.executable, '-c', 'raise SystemExit(1)'),
                     ('task', 'criteria', 'T-1', 'add', 'The export opens in a sheet'), ('task', 'criteria', 'T-1', 'pass', '1', '--evidence', 'opened it'), ('checkpoint', 'T-1', '--status', 'in_progress', '--next', 'Go on'), ('checkpoint', 'T-1', '--status', 'done')):
            with self.subTest(args[:5]):
                said = self.cli(*args); self.assertEqual((said.stdout + said.stderr).count('A private part under "Blockers" has no end and hides '), 1, said.stdout + said.stderr); self.assertNotIn('hiddenword', said.stdout + said.stderr)
        listed = self.cli('task', 'criteria', 'T-1'); self.assertNotIn('A private part', listed.stdout + listed.stderr)  # that saves nothing

    def test_a_private_part_inside_one_section_says_nothing(self):
        for body in ('None yet. <private>hiddenword</private>', '<private>\nhiddenword\n## Own heading\n</private>\nNone yet.'):
            self.fill(Blockers='None yet.', Next_action='Write the export', Handoff='Decision: Use cents'); text = self.path.read_text(encoding='utf-8')
            self.path.write_text(text.replace(core.section(text, 'Blockers'), body, 1), encoding='utf-8')
            for page in self.said(): self.assertNotIn('A private part', page)

    def test_the_list_of_tasks_leaves_them_out(self):
        """`ws needs-you`, `ws status` and the tool `find_task` take the next step from this list."""
        step = 'Write the export <private>for hiddenclient</private> weekly\n<private>\nask hiddenword\n</private>'
        for state in ('review', 'blocked'):
            with self.subTest(state):
                core.checkpoint(self.root, 'T-1', state, 'Go on.'); self.fill(Next_action=step, Blockers='The key is missing <private>hiddenreason</private>' if state == 'blocked' else 'None yet.')
                for arguments in (('needs-you',), ('needs-you', '--text'), ('task', 'list'), ('task', 'find', 'T-1'), ('status',), ('assist',)): self.assertClean(self.cli(*arguments).stdout)
                self.assertClean(self.cli('needs-you').stdout, 'The key is missing' if state == 'blocked' else 'Write the export', 'weekly' if state == 'review' else '')
                self.assertClean(json.dumps(self.ask('tools/call', {'name': 'find_task', 'arguments': {'ref': 'T-1'}})), 'Write the export')

    def test_a_private_open_point_still_counts_as_open(self):
        core.checkpoint(self.root, 'T-1', 'review', 'None.'); self.fill(Acceptance_criteria='- [x] It runs\n<private>\n- [ ] ask hiddenclient\n</private>')
        found = json.loads(self.cli('needs-you').stdout); self.assertEqual([item['id'] for item in found['items']], ['T-1']); self.assertClean(json.dumps(found))

    def test_a_task_with_something_private_open_is_not_called_finished(self):
        failed = '- Check failed (exit 1): hiddenword at 1234567 on 2026-01-05T10:00:00Z'
        for sections in ({'Blockers': '<private>hiddenclient must sign</private>'}, {'Next_action': 'None. <private>Ask for hiddenword</private>'}, {'Evidence': f'<private>\n{failed}\n</private>'}):
            with self.subTest(sections):
                self.tearDown(); self.setUp(); core.checkpoint(self.root, 'T-1', 'review', 'None.'); self.assertEqual(json.loads(self.cli('needs-you').stdout)['items'], [])
                self.fill(**sections); found = json.loads(self.cli('needs-you').stdout); self.assertEqual([item['id'] for item in found['items']], ['T-1']); self.assertClean(json.dumps(found))

    def test_a_private_point_counts_wherever_it_stands(self):
        for body, told in (('- [x] It runs\n- [ ] <private>hiddenclient signs</private>', [(True, 'It runs'), (False, '(private)')]), ('- [ ] <private>hiddenclient signs</private>\n- [x] It runs', [(False, '(private)'), (True, 'It runs')]),
                           ('- [x] <private>hiddenword</private> — evidence: seen\n- [ ]<private>hiddenword</private> odd\n- [ ] It runs', [(True, '(private)'), (False, 'It runs')]), ('Text first\n  - [ ] indented\n- [ ] It runs', [(False, 'It runs')])):
            with self.subTest(body):
                self.fill(Acceptance_criteria=body); self.assertEqual(core._criteria(self.path.read_text(encoding='utf-8')), told)
        self.fill(Acceptance_criteria='- [x] It runs\n- [ ] <private>hiddenclient signs</private>'); core.claim(self.root, 'T-1', 'tester')
        self.assertClean(core.brief(self.root, 'T-1'), 'Done when: 1 of 2 open.')
        text = self.cli('checkpoint', 'T-1', '--status', 'done'); self.assertClean(text.stdout + text.stderr, '2. (private)')

    def test_the_recap_leaves_them_out(self):
        self.fill(Do_not_redo='- Retry in a loop\n<private>\n- call hiddenclient\n</private>\n- Poll <private>hiddenword</private> weekly', Failures='<private>\n- hiddenreason')
        self.assertClean(self.cli('recap').stdout, 'Retry in a loop', 'Poll', 'Use cents')

    def test_a_password_beside_a_private_part_is_left_out_too(self):
        """Without its private first word an address no longer looks like one, and its password looked like ordinary text."""
        self.fill(Blockers='The copy runs on <private>postgres</private>://admin:hiddenword@db/x now'); core.claim(self.root, 'T-1', 'local')
        for command in (('brief',), ('resume',), ('task', 'show', 'T-1'), ('search', 'copy'), ('export', '--handoff')):
            with self.subTest(command): self.assertClean(self.cli(*command).stdout, 'The copy runs on', 'db/x now')
        for name in ('brief', 'read_task'):
            with self.subTest(name): self.assertClean(json.dumps(self.ask('tools/call', {'name': name, 'arguments': {'id': 'T-1'}})), 'The copy runs on', 'db/x now')
        self.assertIn('hiddenword', self.path.read_text(encoding='utf-8'))

    def test_a_private_next_step_is_told_the_same_way_on_every_page(self):
        for name, sections in {'the whole step': {'Next_action': '<private>ask hiddenclient</private>'}, 'a part without its end above it': {'Next_action': 'Ask hiddenclient', 'Blockers': '<private>hiddenword'}}.items():
            with self.subTest(name):
                self.fill(**sections); brief, *pages = self.said()
                for page in (brief, *pages): self.assertClean(page, 'Next action: Saved text hidden by private markers.'); self.assertNotIn('Not saved yet', page); self.assertNotIn('no next action saved yet', page)
                for page in pages: self.assertIn('Checkpoint: exact command unavailable; review the saved next action first.', page)

    def test_a_section_with_only_private_text_is_not_called_none(self):
        hidden = 'Saved text hidden by private markers.'; must = 'hiddenclient must sign'
        ways = {'Blockers': {f'<private>{must}</private>': hidden, f'- <private>{must}</private>\n- <private>hiddenword</private>': hidden, f'None yet. <private>{must}</private>': hidden, 'None yet.': 'None yet.', '': 'None', 'The key is missing <private>hiddenword</private>': 'The key is missing'},
                'Handoff': {'<private>\nDecision: pay hiddenword\n</private>': hidden, '- <private>hiddenreason</private>': hidden, '': 'None', 'Decision: Use cents <private>for hiddenclient</private>': 'Decision: Use cents'},
                'Evidence': {'<private>hiddenclient saw it</private>': hidden, '': 'None', 'The export ran <private>for hiddenclient</private>': 'The export ran'}}
        for name, bodies in ways.items():
            for body, said in bodies.items():
                with self.subTest(name, body=body):
                    self.fill(**{name: body})
                    for page in self.said()[1:]: self.assertClean(page, f'\n{name}: {said}\n')
        for handoff, said in (('Decision: Use cents', hidden), ('', 'None')):  # a part without its end hides what stands below it, and nothing where nothing stands
            with self.subTest('a part without its end', handoff=handoff):
                self.fill(Blockers='<private>hiddenword', Handoff=handoff)
                for page in self.said()[1:]: self.assertClean(page, f'\nBlockers: {hidden}\n', f'\nHandoff: {said}\n')

    def test_the_exported_handoff_does_not_call_a_private_note_none(self):
        none, hidden = 'None recorded.', 'Saved text hidden by private markers.'
        ran = '- Check failed with exit code 1: python3 test.py'  # `ws check` wrote it: history, not something to leave out next time
        ways = {'nothing is saved': ({}, none, none), 'only a run of a check': ({'Failures': ran}, none, none),
                'a private blocker': ({'Blockers': '<private>hiddenclient must sign</private>'}, hidden, none),
                'beside the words of the template': ({'Blockers': 'None yet. <private>hiddenclient must sign</private>'}, hidden, none),
                'a private list': ({'Do_not_redo': '<private>\n- call hiddenclient\n</private>'}, none, hidden),
                'a private point of a list': ({'Do_not_redo': '- <private>call hiddenclient</private>'}, none, hidden),
                'a private failure beside a run': ({'Failures': ran + '\n<private>\n- hiddenreason\n</private>'}, none, hidden),
                'a part without its end': ({'Blockers': '<private>hiddenword', 'Do_not_redo': 'Floats'}, hidden, hidden),
                'a part without its end above nothing': ({'Blockers': '<private>hiddenword'}, hidden, none),
                'something to read is there': ({'Blockers': 'The key is missing <private>hiddenword</private>', 'Do_not_redo': '- Floats\n<private>\n- hiddenword\n</private>'}, 'The key is missing', 'Floats')}
        for name, (sections, blockers, rejected) in ways.items():
            with self.subTest(name):
                self.tearDown(); self.setUp(); self.fill(**sections); page = portable_export.render_handoff(self.root, 'T-1'); self.assertClean(page)
                for heading, said in (('Blockers', blockers), ('Do not redo', rejected)): self.assertEqual(page.split(f'## {heading}\n\n')[1].split('\n\n')[0].strip('> \n'), said, page)

    def test_the_list_of_criteria_leaves_them_out_and_keeps_the_numbers(self):
        self.fill(Acceptance_criteria='- [ ] It runs\n<private>\nlate\u2028now\u2028soon\n- [ ] ask hiddenclient\n</private>\n- [x] Export <private>hiddenword</private> weekly')
        told = json.loads(self.cli('task', 'criteria', 'T-1').stdout); self.assertClean(json.dumps(told), 'It runs', 'weekly'); self.assertEqual([item['text'] for item in told['criteria']], ['It runs', '(private)', 'Export   weekly']); self.assertEqual((told['met'], told['total']), (1, 3))
        core.claim(self.root, 'T-1', 'tester'); told = self.cli('task', 'criteria', 'T-1', 'pass', '2', '--evidence', 'asked'); self.assertEqual(told.returncode, 0, told.stderr); self.assertIn('- [x] ask hiddenclient — evidence: asked', self.path.read_text(encoding='utf-8'))
        self.fill(Acceptance_criteria='- [ ] It runs\n<private>\n- [ ] ask hiddenclient', Evidence='<private>\n- Check failed (exit 1): hiddenword at 1234567 on 2026-01-05T10:00:00Z\n- Check passed (exit 0): hiddenreason at 1234567 on 2026-01-05T10:01:00Z\n</private>'); told = self.cli('checkpoint', 'T-1', '--status', 'done'); self.assertClean(told.stdout + told.stderr, '1. It runs; 2. (private)')
        for text in (core.brief(self.root, 'T-1'), self.cli('resume', 'T-1').stdout): self.assertClean(text, 'Fix crash')

    def test_a_part_without_its_end_hides_the_sections_below_it(self):
        text = self.path.read_text(encoding='utf-8').replace('</private>\n', '\n').replace('<private>for hiddenclient</private>', '')
        self.path.write_text(core.set_section(text, 'Do not redo', '- hiddenclient paid'), encoding='utf-8')
        self.assertClean(json.dumps(core.task_read(self.root, 'T-1', ['Handoff', 'Do not redo'], shown=True)['sections']), 'Use cents')

    def test_the_sha_is_the_one_of_the_file(self):
        raw = self.path.read_bytes().decode('utf-8')
        for sections in (None, ['Handoff']): self.assertEqual(core.task_read(self.root, 'T-1', sections, shown=True)['sha'], core.digest_text(raw))


if __name__ == '__main__':
    unittest.main()
