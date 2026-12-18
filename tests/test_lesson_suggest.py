import json
import subprocess
from unittest import mock
from test_ws import Base
from ws import core, lesson_suggest


def L(text, paths=()):
    return {'text': text, 'paths': list(paths)}


def D(task, text):
    return {'task': task, 'text': text}


class PureTests(Base):
    def kinds(self, result):
        return [s['kind'] for s in result['suggestions']]

    def test_recurring_dead_end_across_tasks_proposes_a_lesson(self):
        ends = [D('A-1', 'Mocking the database hid a broken migration in tests'),
                D('B-2', 'Mocking the database hid a broken migration in the tests'),
                D('C-3', 'Unrelated retry budget problem with the queue worker')]
        result = lesson_suggest.suggest([], ends)
        self.assertEqual(self.kinds(result), ['recurring-dead-end'])
        s = result['suggestions'][0]
        self.assertEqual(s['evidence']['tasks'], ['A-1', 'B-2'])
        self.assertEqual(s['action'], 'add-lesson')
        self.assertIn('Mocking the database', s['proposal'])

    def test_same_task_twice_is_not_recurring_and_known_lesson_suppresses_it(self):
        text = 'Mocking the database hid a broken migration in tests'
        self.assertEqual(lesson_suggest.suggest([], [D('A-1', text), D('A-1', text + ' again')])['suggestions'], [])
        ends = [D('A-1', text), D('B-2', text)]
        self.assertEqual(lesson_suggest.suggest([L('Mocking the database hid a broken migration in tests; run real migrations')], ends)['suggestions'], [])

    def test_lines_differing_only_in_links_and_dates_are_tool_output(self):
        # Pointer lines a tool writes into each task differ only in the link and date; a verbatim copy is still a real repeat.
        ends = [D('A-1', 'Older history moved to the task log: [[Tasks/A-1/log|A-1 log]] on 2026-12-10.'),
                D('B-2', 'Older history moved to the task log: [[Tasks/B-2/log|B-2 log]] on 2026-12-11.')]
        self.assertEqual(lesson_suggest.suggest([], ends)['suggestions'], [])
        text = 'Mocking the database hid a broken migration in tests'
        self.assertEqual(self.kinds(lesson_suggest.suggest([], [D('A-1', text), D('B-2', text)])), ['recurring-dead-end'])

    def test_duplicate_lessons_propose_a_merge(self):
        lessons = [L('Always run migrations against a real database in tests'),
                   L('Always run the migrations against a real database in tests.'),
                   L('Keep the retry budget small for the queue worker')]
        result = lesson_suggest.suggest(lessons, [])
        self.assertEqual(self.kinds(result), ['duplicate-lessons'])
        self.assertEqual(result['suggestions'][0]['action'], 'merge')
        self.assertEqual(len(result['suggestions'][0]['evidence']['lessons']), 2)

    def test_lesson_paths_matching_nothing_and_missing_named_file(self):
        files = ['src/app.py', 'tests/test_app.py']
        lessons = [L('Keep the parser strict when reading input here', ['src/old/**/*.py']),
                   L('Do not call helper in src/gone.py from the new loader code', []),
                   L('Fine lesson about src/app.py handling of input errors', ['src/**/*.py'])]
        result = lesson_suggest.suggest(lessons, [], files)
        self.assertEqual(self.kinds(result), ['stale-path', 'stale-path'])
        self.assertEqual({s['action'] for s in result['suggestions']}, {'review-path'})
        self.assertEqual(sorted(s['evidence']['missing'][0] for s in result['suggestions']), ['src/gone.py', 'src/old/**/*.py'])

    def test_no_file_list_skips_path_check_and_says_so(self):
        result = lesson_suggest.suggest([L('Mention src/gone.py somewhere in this lesson text', ['x/*.py'])], [], None)
        self.assertEqual(result['suggestions'], [])
        self.assertFalse(result['paths_checked'])

    def test_output_is_redacted_and_capped(self):
        secret = 'sk-' + 'a' * 40
        ends = [D('A-1', f'token {secret} leaked while retrying the upload job ' + 'word ' * 200),
                D('B-2', f'token {secret} leaked while retrying the upload job ' + 'word ' * 200)]
        blob = json.dumps(lesson_suggest.suggest([], ends))
        self.assertNotIn(secret, blob)
        self.assertLess(len(blob), 2000)


class CollectTests(Base):
    def write(self, text):
        (core.vault(self.root) / 'Learnings.md').write_text(text, encoding='utf-8')

    def test_collect_reads_workspace_and_changes_nothing(self):
        core.task_new(self.root, 'T-2', 'Other', 'x')
        for task in ('T-1', 'T-2'):
            core.checkpoint(self.root, task, 'in_progress', 'next', notes={'Do not redo': 'Mocking the database hid a broken migration in tests'})
        self.write('- 2026-01-01 Old rule about src/gone.py loader never to call it <!-- ws:lesson {"paths": ["nothing/**"]} -->\n'
                   '- 2026-01-02 Secret plan stays out #private\n')
        before = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file() and '.git' not in p.parts}
        with mock.patch.object(core, 'git_read', return_value='src/app.py\0'):
            result = lesson_suggest.collect(self.root)
        after = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file() and '.git' not in p.parts}
        self.assertEqual(before, after)
        kinds = [s['kind'] for s in result['suggestions']]
        self.assertIn('recurring-dead-end', kinds)
        self.assertIn('stale-path', kinds)
        self.assertNotIn('Secret plan', json.dumps(result))
