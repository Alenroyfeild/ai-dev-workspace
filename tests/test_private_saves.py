"""Text marked private is refused by every command that saves text into a task record, in the same words."""
import contextlib
import io
import json
import re
import subprocess
import sys
import unittest

from ws import check, cli, core
import test_start

REFUSED = 'Not saved: the text is marked private; pass the text without #private to save it.'


class PrivateSavesTests(unittest.TestCase):
    setUp = test_start.StartTests.setUp

    def started(self):
        code, _, err = test_start.StartTests.start(self, '--yes')
        self.assertEqual(code, 0, err)
        self.root = core.find_root(None)
        self.path = core.task_path(self.root, core.claimed_task_id(self.root))

    def run_ws(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try: code = cli.main(list(args))
            except core.WsError as exc: return 2, out.getvalue(), str(exc)
        return code, out.getvalue(), err.getvalue()

    def refused(self, *args):
        before = core.read_exact(self.path)
        code, out, err = self.run_ws(*args)
        self.assertNotEqual(code, 0, out)
        self.assertIn(REFUSED, err)
        self.assertEqual(core.read_exact(self.path), before)

    def test_a_checkpoint_refuses_what_remember_refuses(self):
        self.started()
        self.refused('remember', '#private SECRET')
        save = ('checkpoint', '--status', 'in_progress', '--next')
        self.refused(*save, 'call them #private SECRET')
        self.refused(*save, '/private SECRET')
        for note in ('Handoff=Start\nDecision: keep ints\n#private SECRET', 'Handoff=Start\n/private SECRET', 'Handoff=- /PRIVATE SECRET',
                     'Failures=SECRET #Private', 'Do not redo=- SECRET #private', 'Blockers=#private SECRET'):
            with self.subTest(note=note): self.refused(*save, 'Go on', '--note', note)

    def test_words_and_paths_that_only_look_like_the_mark_are_saved(self):
        self.started()
        note = 'Handoff=Read /private/tmp/build.log\n/private/tmp/build.log is new\nThe class has #privateField and #privately\n<private>SECRET</private> stays out'
        code, _, err = self.run_ws('checkpoint', '--status', 'in_progress', '--next', '/private/tmp/build.log: read it', '--note', note)
        self.assertEqual(code, 0, err)
        text = core.read_exact(self.path)
        for kept in ('/private/tmp/build.log: read it', '/private/tmp/build.log is new', '#privateField', 'stays out'): self.assertIn(kept, text)
        self.assertNotIn('SECRET', text)

    def test_marks_behind_list_signs_and_odd_spaces_are_refused_by_both(self):
        self.started()
        for text in ('\u00a0/private SECRET', '\ufeff/private SECRET', '1. /private SECRET', '- [ ] /private SECRET', '+ /private SECRET', '> /private SECRET',
                     '**/private** SECRET', '_/private_ SECRET', '_#private_ SECRET', 'First line\n/private SECRET',
                     '# /private SECRET', '### /private SECRET', '| /private SECRET | x |', '1) /private SECRET', '1)/private SECRET', '(2) /private SECRET', 'a) /private SECRET', '| # | /private SECRET |'):
            with self.subTest(text=text):
                self.refused('remember', text)
                self.refused('checkpoint', '--status', 'in_progress', '--next', 'Go on', '--note', f'Handoff=Start\n{text}')

    def test_names_that_begin_like_the_mark_are_saved(self):
        self.started()
        lines = ['/private-api/users returns 500', '- /private.env is ignored', 'this.#private_key is unset', '`/private` hides a prompt', '| Folder | /srv/private/logs |', '# Users/private data', 'v1.2 /private is no mark in a sentence']
        code, _, err = self.run_ws('checkpoint', '--status', 'in_progress', '--next', 'Go on', '--note', 'Handoff=' + '\n'.join(lines))
        self.assertEqual(code, 0, err)
        for line in lines: self.assertIn(line, core.read_exact(self.path))

    def test_an_old_mark_does_not_block_a_save_without_an_id_after_a_release(self):
        self.started()
        old = core.set_section(core.read_exact(self.path), 'Handoff', 'Old line #private')
        core.atomic_write(self.path, core.set_section(old, 'Do not redo', '- Old idea #private'))
        local = core.task_read(self.root, self.path.stem, ['Next action'])['meta']
        core.release(self.root, self.path.stem, local['claimed_by'], local['claim_token'])
        self.refused('checkpoint', '--status', 'in_progress', '--next', 'Go on', '--note', 'Handoff=SECRET #private')
        self.assertFalse(core.task_read(self.root, self.path.stem, ['Next action'])['meta'].get('claimed_by'))
        code, _, err = self.run_ws('checkpoint', '--status', 'in_progress', '--next', 'Go on', '--note', 'Handoff=Old line #private\nNew line',
                                   '--note', 'Do not redo=Old idea #private')
        self.assertEqual(code, 0, err)
        self.assertIn('New line', core.read_exact(self.path))

    def test_an_old_mark_in_the_record_does_not_block_later_saves(self):
        self.started()
        old = core.set_section(core.read_exact(self.path), 'Handoff', 'Old line #private\nPlain line')
        old = core.set_section(core.set_section(old, 'Evidence', 'Seen by hand #private'), 'Next action', 'Go on #private')
        core.atomic_write(self.path, old)
        code, _, err = self.run_ws('checkpoint', '--status', 'in_progress', '--next', 'Go on #private', '--note', 'Handoff=Old line #private\nPlain line\nNew line')
        self.assertEqual(code, 0, err)
        self.assertIn('New line', core.read_exact(self.path))
        self.refused('checkpoint', '--status', 'in_progress', '--next', 'Go on', '--note', 'Handoff=Old line #private\nSECRET #private')
        code, _, err = self.run_ws('check', '--', sys.executable, '-c', 'pass')
        self.assertEqual(code, 0, err)
        self.assertIn(check.CHECK_LINE, core.read_exact(self.path))

    def test_what_is_private_stays_when_its_section_gets_a_new_text(self):
        """Nobody who saves can see it, so nobody decided to drop it. The file is the place to take it out."""
        self.started(); text = core.read_exact(self.path); names = ('Next action', 'Blockers', 'Handoff', 'Evidence')
        for name in names: text = core.set_section(text, name, f'Old words <private>SECRET in it</private> here\n<private>SECRET of {name}</private>')
        core.atomic_write(self.path, text)
        for _ in range(2):  # the second time nothing is added
            code, _, err = self.run_ws('checkpoint', '--status', 'in_progress', '--next', 'New step', '--note', 'Blockers=New blocker', '--note', 'Handoff=New note', '--note', 'Evidence=New proof')
            self.assertEqual(code, 0, err); text = core.read_exact(self.path)
            for name, new in zip(names, ('New step', 'New blocker', 'New note', 'New proof')):
                with self.subTest(name):
                    body = core.section(text, name); self.assertEqual(body.count(f'<private>SECRET of {name}</private>'), 1, body); self.assertNotIn('Old words', body); self.assertNotIn('SECRET in it', body)  # part of the replaced sentence
                    self.assertEqual(core.section(core.strip_private(text), name).strip(), new)

    def test_a_private_part_stays_whole_in_every_form_somebody_writes(self):
        """Behind the signs of a list, beside another one, with lines that the new text happens to hold too, and without its end."""
        self.started(); clean = core.read_exact(self.path); new = 'Annual report has 1500 rows'
        forms = {'numbered': '1. Wait\n2. <private>SECRET costs 500</private>\n3. Go', 'checkbox': '- [ ] Wait\n- [ ] <private>SECRET first</private>', 'quote': '> <private>SECRET said no</private>',
                 'two on a line': 'Wait\n<private>SECRET one</private> <private>SECRET two</private>', 'after a long one': '<private>SECRET a\nb</private> <private>SECRET c</private>',
                 'short lines': 'Wait\n<private>\nSECRET at most:\n500\n\nAnn\n</private>', 'the same line': f'<private>\nSECRET\n{new}\n</private>', 'behind text': 'Wait <private>SECRET\nb</private>', 'no end': 'Wait\n<private>\nSECRET pays\n500', 'a mark without its last sign': 'Wait\n<private\nSECRET is ill\n</private>', 'no end in a sentence': 'Ask <private>SECRET first'}
        words = lambda text: [word for start, end in core._private_parts(text) for word in core._open_text(text[start:end]).split()]
        for form, body in forms.items():
            for name in ('Next action', 'Blockers', 'Handoff', 'Evidence', 'Risks'):
                with self.subTest(form, section=name):
                    text = core.set_section(clean, name, body); core.atomic_write(self.path, text); before = words(core.section(text, name)); self.assertIn('SECRET', before)
                    for _ in range(2):  # the second time nothing is added
                        step, note = (new, []) if name == 'Next action' else ('Go on', ['--note', f'{name}={new}'])
                        code, _, err = self.run_ws('checkpoint', '--status', 'in_progress', '--next', step, *note); self.assertEqual(code, 0, err)
                        text = core.read_exact(self.path); self.assertEqual(words(core.section(text, name)), before); self.assertNotIn('SECRET', core.strip_private(text))
                        self.assertEqual(core.section(core.strip_private(text), name).strip(), new); self.assertEqual(core._left_open(text), form.startswith('no end'))

    def test_a_part_from_the_section_above_is_closed_before_the_heading_that_gets_a_text(self):
        """The new text can be read, every private word stays private and in the file, and what stands below stays in sight."""
        self.started(); clean = core.read_exact(self.path); order = re.findall(r'(?m)^## (.+)$', clean); new = 'Annual report'
        words = lambda text: sorted(word for start, end in core._private_parts(text) for word in core._open_text(text[start:end]).split() if word.startswith('SECRET'))
        forms = {'ends there': ('- open\n<private>\nSECRET1', 'SECRET2 b\n</private>\n- seen', 'low'), 'inside a line': ('Waiting <private>for SECRET1', 'and SECRET2</private> seen', 'low'),
                 'goes on': ('- open\n<private>\nSECRET1', '- SECRET2 b', 'SECRET3\n</private>\nlow'), 'begins at its end': ('- open\n<private>', 'SECRET2</private>', 'low'),
                 'ends at its start': ('- open <private>SECRET1', '</private>\n- seen', 'low'), 'two in one': ('- open\n<private>SECRET1 <private>SECRET1b', 'SECRET2</private> SECRET2b\n</private>\n- seen', 'low')}
        for name in ('Next action', 'Blockers', 'Handoff', 'Evidence', 'Findings'):
            at = order.index(name); above, below = order[at - 1], order[at + 1]
            saves = [('checkpoint', '--status', 'in_progress', '--next', new)] if name == 'Next action' else [('checkpoint', '--status', 'in_progress', '--next', 'Go on', '--note', f'{name}={new}')]
            if name == 'Handoff': saves.append(('remember', new))
            if name == 'Evidence': saves += [('check', '--next', 'Go on', '--', sys.executable, '-c', 'pass'), ('check', '--', sys.executable, '-c', 'pass')]
            for form, bodies in forms.items():
                for save in saves:
                    with self.subTest(form, section=name, save=save[0]):
                        text = clean
                        for each, body in zip((above, name, below), bodies): text = core.set_section(text, each, body)
                        core.atomic_write(self.path, text); before = words(text); self.assertTrue(before)
                        for _ in range(2):  # the second time nothing is added
                            code, out, err = self.run_ws(*save); self.assertEqual(code, 0, err); text = core.read_exact(self.path); seen = core.strip_private(text)
                            self.assertEqual(words(text), before); self.assertNotIn('SECRET', seen + out + err); self.assertFalse(core._left_open(text))
                            self.assertIn(new if save[0] != 'check' else 'Check passed', core.section(seen, name))
                            if below != 'Next action': self.assertIn('low', seen)  # else the save replaces it
                            self.assertEqual(re.findall(r'(?m)^## (.+)$', text), order)

    def test_a_handoff_that_is_read_and_sent_back_loses_no_private_word(self):
        """The usual way of an assistant: read it, add a line, save it. It never sees the private words, so it cannot bring them."""
        block = '<!-- ws:captured:0123456789abcdef -->\n### Captured 2026-01-05 (unverified transcript)\nUser constraints:\n- Never edit the lock file{}\n<!-- /ws:captured -->'
        records = {'two that read the same': 'Decision: <private>SECRET1 Ann</private>\nDecision: <private>SECRET2 Bob</private>', 'three': 'Decision: ask <private>SECRET1</private>\nReason: she knows\nDecision: ask <private>SECRET2</private>\nDecision: ask <private>SECRET3</private>',
                   'in the reason': 'Decision: use cents\nReason: cheaper <private>SECRET1 said so</private>', 'in a second line': 'Decision: use cents\n  only for <private>SECRET1</private> now',
                   'in front of it': '<private>SECRET1</private> Decision: use cents', 'between decision and reason': 'Decision: use cents\n<private>SECRET1</private>\nReason: Seen in the bank file',
                   'the same line in two parts': '<private>\nDecision: SECRET1\nAnn\n500\n</private>\nOpen\n<private>\nSECRET2:\nAnn\n12\n500\n</private>',
                   'begins in a session': block.format('\n<private>SECRET1') + '\nSECRET2</private>\nDecision: use cents', 'ends in a session': '<private>SECRET1\n' + block.format('\nSECRET2</private>') + '\nDecision: use cents'}
        self.started(); clean = core.read_exact(self.path)
        words = lambda text: sorted(word for start, end in core._private_parts(text) for word in core._open_text(text[start:end]).split() if not word.startswith(('<', '-', '#')))
        for name, record in records.items():
            with self.subTest(name):
                text = core.set_section(clean, 'Handoff', record); core.atomic_write(self.path, text); private = [word for word in words(text) if word.startswith('SECRET') or word in ('Ann', 'Bob', '12', '500')]; self.assertIn('SECRET1', private); size = 0
                for count in range(3):
                    read = core.section(core.strip_private(text), 'Handoff'); self.assertNotIn('SECRET', read)
                    code, out, err = self.run_ws('checkpoint', '--status', 'in_progress', '--next', 'Go on', '--note', f'Handoff={read if count else read + chr(10) + "Tests are next"}'); self.assertEqual(code, 0, err)
                    text = core.read_exact(self.path); seen = core.strip_private(text); self.assertNotIn('SECRET', seen + out + err); self.assertFalse(core._left_open(text))
                    self.assertEqual([word for word in words(text) if word.startswith('SECRET') or word in ('Ann', 'Bob', '12', '500')], private); self.assertIn('Tests are next', seen)
                    for line in ('Reason: Seen in the bank file', 'use cents', 'Never edit the lock file'):
                        if line in core.strip_private(record): self.assertEqual(core.section(seen, 'Handoff').count(line), 1, seen)
                    if count: self.assertEqual(len(text), size)  # nothing grows with each save
                    size = len(text)

    def test_a_saved_text_cannot_end_a_private_part(self):
        """`ws` asks for the end of an open part, and an assistant then writes that end into a step or a decision."""
        self.started(); clean = core.read_exact(self.path); ask = 'Ask the user to write </private> behind "in May"'
        for save in (('checkpoint', '--status', 'in_progress', '--next', ask), ('checkpoint', '--status', 'in_progress', '--next', 'Go on', '--note', f'Findings={ask}'), ('remember', ask), ('check', '--next', ask, '--', sys.executable, '-c', 'pass')):
            with self.subTest(save[:2]):
                text = core.set_section(core.set_section(clean, 'Objective', '<private>\nSECRET leaves in May'), 'Do not redo', '- SECRET2'); core.atomic_write(self.path, text)
                for _ in range(2):
                    code, _, err = self.run_ws(*save); self.assertEqual(code, 0, err); text = core.read_exact(self.path)
                    self.assertNotIn('SECRET', core.strip_private(text)); self.assertIn('SECRET2', text); self.assertTrue(core._left_open(text))

    def test_a_check_refuses_before_it_runs_and_keeps_a_command_with_the_word(self):
        self.started()
        self.run_ws('checkpoint', '--status', 'in_progress', '--next', 'Go on')
        ran = self.repo / 'ran.txt'
        touch = (sys.executable, '-c', f'open({str(ran)!r}, "w").close()')
        self.refused('check', '--note', 'Handoff=SECRET #private', '--', *touch)
        self.refused('check', '--next', 'SECRET #private', '--', *touch)
        self.assertFalse(ran.exists())
        for code_text, wanted in (('pass  #private', 0), ('raise SystemExit(3)  #private', 3)):
            code, _, err = self.run_ws('check', '--', sys.executable, '-c', code_text)
            self.assertEqual(code, wanted, err)
            self.assertNotIn(REFUSED, err)
        self.assertIn('Check failed with exit code 3', core.read_exact(self.path))

    def test_new_tasks_criteria_and_imports_refuse_it_too(self):
        self.started()
        task = self.path.stem
        self.refused('task', 'new', 'T-9', 'SECRET #private')
        self.refused('task', 'new', 'T-9', 'Plain', '--objective', 'SECRET #private')
        self.assertFalse(core.task_path(self.root, 'T-9').exists())
        self.refused('task', 'criteria', task, 'add', 'SECRET works #private')
        self.assertEqual(self.run_ws('task', 'criteria', task, 'add', 'The report has a totals row')[0], 0)
        self.refused('task', 'criteria', task, 'pass', '1', '--evidence', 'SECRET #private')
        plan = self.repo / 'tasks.json'
        plan.write_text(json.dumps({'tasks': [{'id': 1, 'title': 'Plain', 'status': 'pending'}, {'id': 2, 'title': 'SECRET #private', 'status': 'pending'}]}), encoding='utf-8')
        code, out, err = self.run_ws('task', 'import', str(plan), '--yes')
        self.assertNotEqual(code, 0, out)
        self.assertIn('Nothing imported', err)
        self.assertIn('SPEC-2 is marked private', err)
        self.assertFalse(core.task_path(self.root, 'SPEC-1').exists())
        core.atomic_write(core.task_path(self.root, 'SPEC-2'), core.read_exact(self.path).replace(task, 'SPEC-2'))  # an older version imported it
        code, _, err = self.run_ws('task', 'import', str(plan), '--yes')
        self.assertEqual(code, 0, err)
        self.assertTrue(core.task_path(self.root, 'SPEC-1').exists())

    def test_a_lesson_refuses_it_too(self):
        self.started()
        for more in ((), ('--always',)):
            with self.subTest(more): self.refused('lesson', 'add', 'Never call SECRET #private', *more)
        self.refused('lesson', 'add', 'Never call SECRET', '--tag', 'private')
        self.assertNotIn('SECRET', core.brief(self.root) + ''.join(p.read_text(encoding='utf-8') for p in (self.root / 'vault').rglob('Learnings.md')))
        self.assertEqual(self.run_ws('lesson', 'add', 'Never call them at night', '--always')[0], 0)

    def test_nothing_is_created_for_a_refused_checkpoint(self):
        self.started()
        subprocess.run(['git', '-C', str(self.repo), 'switch', '-q', '-c', 'second-task'], check=True, capture_output=True)
        before = {t['id'] for t in core.task_list(self.root)}
        code, _, err = self.run_ws('checkpoint', '--status', 'in_progress', '--next', 'SECRET #private')
        self.assertNotEqual(code, 0)
        self.assertIn(REFUSED, err)
        self.assertEqual({t['id'] for t in core.task_list(self.root)}, before)


if __name__ == '__main__':
    unittest.main()
