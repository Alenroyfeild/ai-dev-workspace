import json
from pathlib import Path
from unittest import mock
from test_ws import Base
from testutil import run_ws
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


class SkipAndRootTests(Base):
    def test_workspace_template_placeholder_lines_are_skipped(self):
        # The workspace's own Task template may carry placeholder lines the kit's does not.
        tpl = core.vault(self.root) / 'Templates' / 'Task.md'
        tpl.write_text(tpl.read_text(encoding='utf-8').rstrip() + '\n\n## Failures\n- Placeholder failure to describe here\n', encoding='utf-8')
        for task in ('T-2', 'T-3'):
            core.task_new(self.root, task, 'Other ' + task, 'x')
            self.assertIn('Placeholder failure', core.task_read(self.root, task, ['Failures'])['sections']['Failures'])
        with mock.patch.object(core, 'git_read', return_value='src/app.py\0'):
            self.assertEqual(lesson_suggest.collect(self.root)['suggestions'], [])

    def test_linked_repo_outside_declared_roots_is_not_read(self):
        outside = Path(self.tmp.name) / 'elsewhere'; outside.mkdir()
        core.task_new(self.root, 'T-2', 'Other', 'x', repo=str(outside))
        (core.vault(self.root) / 'Learnings.md').write_text('- 2026-01-01 Never call the helper in lib/outside.py from the loader\n', encoding='utf-8')
        seen = []
        def fake(path, *args, **kwargs):
            seen.append(Path(path).resolve())
            return 'lib/outside.py\0' if Path(path).resolve() == outside.resolve() else 'src/app.py\0'
        with mock.patch.object(core, 'git_read', side_effect=fake):
            result = lesson_suggest.collect(self.root)
        self.assertNotIn(outside.resolve(), seen)
        self.assertEqual([s['kind'] for s in result['suggestions']], ['stale-path'])


NOISE_ENDS = {
    'U-1': 'Switching the build to parallel jobs broke the artifact upload ordering',
    'U-2': 'The vendor SDK returns stale tokens after a clock change on the device',
    'U-3': 'Gradient banner assets were exported at the wrong colour profile',
}
POINTER = 'Older history moved to the task log: [[Tasks/{0}/log|{0} log]] on 2026-12-1{1}.'


class RecallTests(Base):
    """Synthetic workspace with planted repeats and noise; suggest must find every planted item and nothing else."""

    def build(self):
        tpl = core.vault(self.root) / 'Templates' / 'Task.md'
        tpl.write_text(tpl.read_text(encoding='utf-8').rstrip() + '\n\n## Failures\n- Placeholder failure to describe here\n', encoding='utf-8')
        planted_a = ['Mocking the database hid a broken migration in tests', 'Mocking the database hid a broken migration in the tests',
                     'Mocking the database hid broken migrations in tests']
        planted_b = ['Retrying the webhook without an idempotency key double charged the customer'] * 2
        plan = [('A-1', 'Do not redo', planted_a[0]), ('A-2', 'Failures', planted_a[1]), ('A-3', 'Do not redo', planted_a[2]),
                ('B-1', 'Do not redo', planted_b[0]), ('B-2', 'Failures', planted_b[1])]
        plan += [(t, 'Do not redo', text) for t, text in NOISE_ENDS.items()]
        plan += [('P-1', 'Do not redo', POINTER.format('P-1', 0)), ('P-2', 'Do not redo', POINTER.format('P-2', 1))]
        for task, section, text in plan:
            if task != 'T-1': core.task_new(self.root, task, 'Task ' + task, 'x')
            core.checkpoint(self.root, task, 'in_progress', 'next', notes={section: text})
        core.task_new(self.root, 'E-1', 'Empty template task', 'x')  # keeps the template placeholder line in Failures
        (core.vault(self.root) / 'Learnings.md').write_text(
            '- 2026-01-01 Always pin the compiler version in the CI image before a release\n'
            '- 2026-01-02 Always pin the compiler version in the CI image before the release.\n'
            '- 2026-01-03 Do not call the legacy helper in src/gone.py from the loader\n'
            '- 2026-01-04 Keep the parser in src/app.py strict about empty input fields\n', encoding='utf-8')

    def test_finds_every_planted_item_and_no_noise(self):
        self.build()
        with mock.patch.object(core, 'git_read', return_value='src/app.py\0'):
            result = lesson_suggest.collect(self.root)
        found = {(s['kind'], tuple(sorted(s['evidence'].get('tasks', [])))) for s in result['suggestions']}
        stale = [s for s in result['suggestions'] if s['kind'] == 'stale-path']
        dups = [s for s in result['suggestions'] if s['kind'] == 'duplicate-lessons']
        planted = {('recurring-dead-end', ('A-1', 'A-2', 'A-3')), ('recurring-dead-end', ('B-1', 'B-2'))}
        self.assertEqual({f for f in found if f[0] == 'recurring-dead-end'}, planted)
        self.assertEqual(len(dups), 1)
        self.assertIn('compiler version', dups[0]['evidence']['lessons'][0])
        self.assertEqual(len(stale), 1)
        self.assertEqual(stale[0]['evidence']['missing'], ['src/gone.py'])
        self.assertEqual(result['total'], 4)  # recall 4/4, precision 4/4: nothing else reported


class CliTests(Base):
    build = RecallTests.build

    def snapshot(self):
        return {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file() and '.git' not in p.parts}

    def test_lesson_suggest_text_and_json_save_nothing(self):
        self.build()
        before = self.snapshot()
        with mock.patch.dict('os.environ', {'WS_JSON': ''}), mock.patch.object(core, 'git_read', return_value='src/app.py\0'):
            text = run_ws('lesson', 'suggest', cwd=self.root)
            data = run_ws('lesson', 'suggest', '--json', cwd=self.root)
        for result in (text, data): self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('recurring-dead-end', text.stdout)
        parsed = json.loads(data.stdout)
        self.assertEqual({s['kind'] for s in parsed['suggestions']}, {'recurring-dead-end', 'duplicate-lessons', 'stale-path'})
        self.assertEqual(self.snapshot(), before)
