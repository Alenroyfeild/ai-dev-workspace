import json
import os
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ws import core
from testutil import isolate_home, rmtree_owned


class SplitLogTests(unittest.TestCase):
    """Task records over a size budget warn in validate; split-log moves old material to Tasks/logs/<ID>.log.md."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(rmtree_owned, self.tmp.name, self.tmp.name)
        isolate_home(self, self.tmp.name)
        self.root = Path(self.tmp.name) / 'workspace'
        core.init(self.root, 'fixture')
        core.task_new(self.root, 'BIG', 'Big task')
        self.path = core.task_path(self.root, 'BIG')

    def fill(self, checkpoints=5, filler=600):
        text = self.path.read_text(encoding='utf-8')
        text = core.set_section(text, 'Objective', 'Keep this objective')
        text = core.set_section(text, 'Handoff', 'Keep this handoff')
        text = core.set_section(text, 'Evidence', '\n'.join(f'evidence line {i} ' + 'x' * 40 for i in range(filler)))
        text = core.set_section(text, 'Findings', 'finding one\nfinding two')
        text = text.rstrip('\n') + '\n\n## Scratch notes\nodd section\n'
        extra = ''.join(f'\n### Checkpoint {n}\nbody of checkpoint {n}\nmore {n}\n' for n in range(1, checkpoints + 1))
        text = text.replace('## Handoff\nKeep this handoff\n', '## Handoff\nKeep this handoff\n' + extra, 1)
        self.path.write_text(text, encoding='utf-8')
        return text

    def warnings(self):
        return [w for w in core.validate(self.root)['warnings'] if 'budget' in w]

    def test_over_budget_warns_and_under_does_not(self):
        self.assertEqual(self.warnings(), [])
        self.fill()
        found = self.warnings()
        self.assertEqual(len(found), 1)
        self.assertIn('BIG.md', found[0]); self.assertIn('20 KB budget', found[0]); self.assertIn('Run `ws task split-log BIG --dry-run` to preview, then `ws task split-log BIG`.', found[0])
        self.assertTrue(core.validate(self.root)['valid'])  # a warning, not an error

    def test_still_over_budget_after_split_says_so(self):
        text = self.fill(filler=30)
        self.path.write_text(core.set_section(text, 'Handoff', '\n'.join('handoff line ' + 'h' * 60 for _ in range(400))), encoding='utf-8')
        for dry in (True, False):
            result = core.task_split_log(self.root, 'BIG', dry_run=dry)
            self.assertIn('Still over the 20 KB budget', result['still_over_budget'])
            self.assertIn('shorten them by hand', result['still_over_budget'])

    def test_under_budget_after_split_has_no_still_over_line(self):
        self.fill()
        for dry in (True, False):
            self.assertNotIn('still_over_budget', core.task_split_log(self.root, 'BIG', dry_run=dry))

    def test_cli_prints_still_over_line_plain_and_json(self):
        text = self.fill(filler=30)
        self.path.write_text(core.set_section(text, 'Handoff', '\n'.join('handoff line ' + 'h' * 60 for _ in range(400))), encoding='utf-8')
        env = {**os.environ, 'HOME': self.tmp.name, 'WS_OFFLINE': '1', 'WS_ROOT': str(self.root)}
        cmd = [sys.executable, str(ROOT / 'bin' / 'ws'), 'task', 'split-log', 'BIG', '--dry-run']
        plain = subprocess.run(cmd, capture_output=True, text=True, env={**env, 'WS_JSON': '0'}, cwd=ROOT)
        self.assertIn('Still over the 20 KB budget', plain.stdout + plain.stderr)
        data = subprocess.run(cmd, capture_output=True, text=True, env={**env, 'WS_JSON': '1'}, cwd=ROOT)
        self.assertIn('Still over the 20 KB budget', json.loads(data.stdout)['still_over_budget'])

    def test_budget_is_configurable(self):
        self.fill(filler=30)  # about 2 KB
        self.assertEqual(self.warnings(), [])
        cfg = self.root / 'workspace.json'
        data = json.loads(cfg.read_text()); data['task_record_max_kb'] = 1; cfg.write_text(json.dumps(data))
        self.assertIn('1 KB budget', self.warnings()[0])
        data['task_record_max_kb'] = 'junk'; cfg.write_text(json.dumps(data))
        self.assertEqual(self.warnings(), [])  # unreadable value falls back to 20

    def test_split_keeps_required_parts_and_two_newest_checkpoints(self):
        original = self.fill()
        result = core.task_split_log(self.root, 'BIG')
        self.assertTrue(result['written']); self.assertLess(result['record_bytes_after'], result['record_bytes_before'])
        record = self.path.read_text(encoding='utf-8')
        for keep in ('Keep this objective', 'Keep this handoff', '### Checkpoint 4', '### Checkpoint 5', 'Tasks/logs/BIG.log'):
            self.assertIn(keep, record)
        for gone in ('### Checkpoint 1', '### Checkpoint 3', 'evidence line 7', 'finding one', 'odd section'):
            self.assertNotIn(gone, record)
        self.assertNotIn('evidence line 594', record); self.assertIn('evidence line 595', record)
        for name in core.REQUIRED: self.assertIn(f'## {name}', record)  # validate stays green
        self.assertTrue(core.validate(self.root)['valid'])
        self.assertEqual(core.parse_meta(record)['id'], 'BIG')
        log = core.task_log_path(self.root, 'BIG').read_text(encoding='utf-8')
        # moved text is byte-identical, in original order
        evidence = core.section(original, 'Evidence').split('\n')
        self.assertIn('\n'.join(evidence[:-5]), log)
        self.assertEqual(core.section(record, 'Evidence').split('\n')[1:], evidence[-5:])  # newest 5 stay, under the stub
        self.assertEqual(sum(1 for l in log.split('\n') if l.startswith('evidence line ')), 595)
        self.assertIn('### Checkpoint 1\nbody of checkpoint 1\nmore 1\n', log)
        self.assertLess(log.index('### Checkpoint 1'), log.index('### Checkpoint 3'))
        self.assertLess(log.index('## Evidence'), log.index('## Findings'))
        self.assertLess(log.index('## Findings'), log.index('### Checkpoint 1'))
        self.assertLess(log.index('### Checkpoint 3'), log.index('## Scratch notes'))
        lost = Counter(original.split('\n')) - Counter(record.split('\n')) - Counter(log.split('\n'))
        self.assertEqual([l for l in lost if not l.startswith('updated:')], [])  # only the bumped timestamp differs

    def test_second_split_appends_and_is_stable(self):
        self.fill()
        core.task_split_log(self.root, 'BIG')
        log_path = core.task_log_path(self.root, 'BIG')
        first = log_path.read_text(encoding='utf-8')
        again = core.task_split_log(self.root, 'BIG')
        self.assertFalse(again['written']); self.assertEqual(log_path.read_text(encoding='utf-8'), first)
        text = self.path.read_text(encoding='utf-8').replace('## Do not redo', '### Checkpoint 6\nsix\n\n### Checkpoint 7\nseven\n\n## Do not redo', 1)
        text = core.set_section(text, 'Findings', 'new finding')
        self.path.write_text(text, encoding='utf-8')
        core.task_split_log(self.root, 'BIG')
        second = log_path.read_text(encoding='utf-8')
        self.assertTrue(second.startswith(first.rstrip('\n')))
        self.assertIn('new finding', second); self.assertIn('### Checkpoint 4', second)
        self.assertEqual(self.path.read_text(encoding='utf-8').count('Tasks/logs/BIG.log]]'), 2)  # link line plus Evidence stub
        self.assertNotIn('Checkpoint 4', self.path.read_text(encoding='utf-8'))

    def test_lost_line_guard_refuses_and_writes_nothing(self):
        self.fill()
        before = self.path.read_text(encoding='utf-8')
        real = core._split_plan
        def lossy(*args):
            record, chunk, names = real(*args)
            return record, chunk.replace('evidence line 3 ', 'changed '), names
        with mock.patch.object(core, '_split_plan', lossy):
            with self.assertRaisesRegex(core.WsError, 'would be lost'):
                core.task_split_log(self.root, 'BIG')
        self.assertEqual(self.path.read_text(encoding='utf-8'), before)
        self.assertFalse(core.task_log_path(self.root, 'BIG').exists())

    def test_dry_run_writes_nothing(self):
        self.fill()
        before = self.path.read_text(encoding='utf-8')
        result = core.task_split_log(self.root, 'BIG', dry_run=True)
        self.assertFalse(result['written']); self.assertTrue(result['dry_run'])
        self.assertIn('Evidence', result['moved_sections']); self.assertGreater(result['bytes_moved'], 0)
        self.assertLess(result['record_bytes_after'], result['record_bytes_before'])
        self.assertEqual(self.path.read_text(encoding='utf-8'), before)
        self.assertFalse(core.task_log_path(self.root, 'BIG').exists())

    def test_claimed_by_someone_else_refuses(self):
        self.fill()
        self.path.write_text(core.set_meta(self.path.read_text(encoding='utf-8'), {'claimed_by': 'other', 'claim_token': 't'}), encoding='utf-8')
        with self.assertRaises(core.WsError): core.task_split_log(self.root, 'BIG', worker='me', token='x')
        self.assertFalse(core.task_log_path(self.root, 'BIG').exists())

    def test_evidence_keeps_newest_five_and_resume_shows_them(self):
        self.fill(filler=400)
        core.task_split_log(self.root, 'BIG')
        record = self.path.read_text(encoding='utf-8')
        kept = [l for l in core.section(record, 'Evidence').split('\n') if l.startswith('evidence line ')]
        self.assertEqual([l.split()[2] for l in kept], ['395', '396', '397', '398', '399'])
        log = core.task_log_path(self.root, 'BIG').read_text(encoding='utf-8')
        self.assertEqual(sum(1 for l in log.split('\n') if l.startswith('evidence line ')), 395)

    # ---- checks: what the brief says about them is the same after a split
    def checks(self, *runs):
        """Write `+command` (passed) and `-command` (failed) as `ws check` does, one line each; any other text stays as it is."""
        lines = [{'+': f'- Check passed (exit 0): {r[1:]} at 1234567 on 2026-12-24', '-': f'- Check failed (exit 1): {r[1:]} at 1234567 on 2026-12-24'}.get(r[0], r) for r in runs]
        self.path.write_text(core.set_section(self.path.read_text(encoding='utf-8'), 'Evidence', '\n'.join(lines)), encoding='utf-8')

    def evidence(self): return core.section(self.path.read_text(encoding='utf-8'), 'Evidence')

    def said(self):
        """The three things that the brief takes from the lines: open failures, the newest run, the newest pass."""
        lines = [l for l in self.evidence().splitlines() if l.startswith('- Check ')]
        return core.failed_earlier(self.evidence()), lines[-1:], [l for l in lines if 'passed' in l][-1:]

    def test_an_open_failure_stays_and_a_settled_one_moves(self):
        self.checks('-bad', '-mended', '+mended', '-pytest tests/a.py', '+pytest', *(f'+ok{n}' for n in range(6)))
        before = self.evidence().splitlines(); self.assertEqual(self.said()[0], ['bad'])
        core.task_split_log(self.root, 'BIG')
        after = self.evidence().splitlines(); log = core.task_log_path(self.root, 'BIG').read_text(encoding='utf-8').splitlines()
        self.assertEqual(self.said()[0], ['bad'])
        self.assertEqual(after[1:], [before[0], *before[-5:]])  # after the line that names the log
        self.assertEqual([l for l in before[1:-5] if l not in log], [])
        self.assertNotIn(before[0], log)

    def test_a_failed_file_outside_the_testpaths_of_the_project_stays(self):
        """A plain `pytest` never ran it, so the brief still names it; without `testpaths` the plain run settles it, and it moves."""
        app = self.root / 'app'; app.mkdir(); self.path.write_text(core.set_meta(self.path.read_text(encoding='utf-8'), {'repo': str(app)}), encoding='utf-8')
        for settings, stays in (('[pytest]\ntestpaths = tests/unit\n', True), ('[pytest]\n', False)):
            with self.subTest(settings=settings):
                (app / 'pytest.ini').write_text(settings, encoding='utf-8'); self.checks('-pytest tests/integration/test_a.py', *['+pytest'] * 7)
                core.task_split_log(self.root, 'BIG'); self.assertEqual('test_a.py' in self.evidence(), stays)

    def test_the_project_folder_is_looked_up_once(self):
        self.checks(*(f'-pytest tests/integration/test_{n}.py' for n in range(3)), *['+pytest'] * 7)
        with mock.patch.object(core, '_task_repo', wraps=core._task_repo) as asked: core.task_split_log(self.root, 'BIG', dry_run=True)
        self.assertEqual(asked.call_count, 1)

    def test_the_newest_pass_stays_before_more_than_five_failures(self):
        self.checks('+old', '+good', *(f'-bad{n}' for n in range(7)))
        before = self.said(); core.task_split_log(self.root, 'BIG')
        self.assertEqual(self.said(), before); self.assertIn(': good at', self.evidence()); self.assertNotIn(': old at', self.evidence())

    def test_the_newest_check_stays_before_more_than_five_other_lines(self):
        self.checks('+first', '+good', '-bad', *(f'* a line of mine {n}' for n in range(8)))
        before = self.said(); core.task_split_log(self.root, 'BIG')
        self.assertEqual(self.said(), before); self.assertNotIn(': first at', self.evidence())

    def test_a_check_below_an_older_checkpoint_heading_stays_when_it_still_counts(self):
        self.checks('### Checkpoint 20 December', '+good', '-bad', '+mended', '* a line of mine')
        text = self.path.read_text(encoding='utf-8'); self.path.write_text(core.set_section(text, 'Handoff', '### Captured 2026-12-21\nfirst\n### Captured 2026-12-22\nsecond'), encoding='utf-8')
        before = self.said(); self.assertEqual(before[0], ['bad']); lines = Counter(self.path.read_text(encoding='utf-8').splitlines()); core.task_split_log(self.root, 'BIG')
        self.assertEqual(self.said(), before); log = core.task_log_path(self.root, 'BIG').read_text(encoding='utf-8').splitlines(); self.assertIn('### Checkpoint 20 December', log); self.assertIn('* a line of mine', log)
        self.assertEqual([l for l in lines - Counter(self.path.read_text(encoding='utf-8').splitlines()) - Counter(log) if not l.startswith('updated:')], [])

    def test_a_check_that_a_person_made_private_stays_out_of_sight(self):
        self.checks('<private>', '-customer Rosa', '</private>', *(f'+ok{n}' for n in range(6))); self.assertNotIn('Rosa', core.brief(self.root, 'BIG'))
        core.task_split_log(self.root, 'BIG'); self.assertNotIn('Rosa', core.brief(self.root, 'BIG')); self.assertNotIn('Rosa', core.strip_private(self.path.read_text(encoding='utf-8')))
        self.assertIn('Rosa', core.task_log_path(self.root, 'BIG').read_text(encoding='utf-8'))

    def test_a_private_part_is_not_cut_in_two(self):
        self.checks('+good', 'a line of mine', '<private>', *(f'Rosa {n}' for n in range(4)), ' ', *(f'Rosa {n}' for n in range(4, 8)), '</private>', 'the last line')
        core.task_split_log(self.root, 'BIG'); text = self.path.read_text(encoding='utf-8'); self.assertIn('the last line', text)
        for shown in (core.strip_private(text), core.brief(self.root, 'BIG')): self.assertNotIn('Rosa', shown)
        self.assertIn('a line of mine', core.task_log_path(self.root, 'BIG').read_text(encoding='utf-8'))

    def test_a_checkpoint_heading_in_a_private_part_moves_nothing_of_it(self):
        late = '### Checkpoint 21 December\nform done\n### Checkpoint 22 December\nmail done'
        early = '### Checkpoint 20 December\n<private>\nRosa called\n### Checkpoint 20 December, later\nRosa wants a refund\n### Checkpoint 20 December, evening\nRosa paid\n</private>\nform done'
        for name, body in (('Evidence', '+good\n<private>\ntalk with Rosa\n### Checkpoint 20 December\nRosa wants a refund\n</private>\nline a\nline b\nline c\n-make'),
                           ('Handoff', early), ('Handoff', early + '\n' + late)):  # the last one moves the whole first checkpoint
            with self.subTest(name, moved=late in body):
                core.task_log_path(self.root, 'BIG').unlink(missing_ok=True); self.checks(*(body.split('\n') if name == 'Evidence' else ('+good', '-make'))); text = core.set_section(self.path.read_text(encoding='utf-8'), 'Next action', 'send the mail')
                self.path.write_text(core.set_section(text, 'Handoff', late if name == 'Evidence' else body), encoding='utf-8')
                before = self.path.read_text(encoding='utf-8'); core.task_split_log(self.root, 'BIG'); text = self.path.read_text(encoding='utf-8'); brief = core.brief(self.root, 'BIG')
                for part in ('send the mail', 'make'): self.assertIn(part, brief)
                for shown in (brief, core.strip_private(text)): self.assertNotIn('Rosa', shown)
                log = core.task_log_path(self.root, 'BIG'); log = log.read_text(encoding='utf-8') if log.exists() else ''; self.assertNotIn('Rosa', core.strip_private(log))
                for word in ('Rosa', '<private>', '</private>'): self.assertEqual((text + log).count(word), before.count(word))

    def test_many_short_private_parts_stop_no_split(self):
        self.checks(*(f'{n}. it ran for <private>customer {n}</private>, all rows are there' for n in range(60))); core.task_split_log(self.root, 'BIG')
        self.assertEqual([l.split('.')[0] for l in self.evidence().splitlines() if '<private>' in l], ['55', '56', '57', '58', '59'])

    def test_a_private_part_over_a_section_heading_is_refused(self):
        self.checks('+good', '<private>', *(f'Rosa {n}' for n in range(9))); before = self.path.read_bytes()
        with self.assertRaisesRegex(core.WsError, 'split-log refused: a <private> part goes over the heading "## .*Nothing was written'): core.task_split_log(self.root, 'BIG')
        self.assertEqual(self.path.read_bytes(), before)

    def test_a_line_mark_from_the_chat_stops_no_split(self):
        self.checks('from the chat:\u2028- Check failed (exit 1): make at 1234567 on 2026-12-24', '-bad', *(f'* a line of mine {n}' for n in range(7)), '+good')
        core.task_split_log(self.root, 'BIG'); self.assertIn(': bad at', self.evidence()); self.assertIn(': good at', self.evidence())

    def test_a_split_changes_nothing_of_what_the_checks_say(self):
        import random
        pick = random.Random(5); commands = ('pytest', 'pytest tests/a.py', 'mypy', 'mypy --strict', 'make', 'make lint', 'npm test')
        for round_ in range(60):
            runs = [pick.choice('+-') + pick.choice(commands) if pick.random() < .8 else f'* a line of mine {n}' for n in range(pick.randint(3, 14))]
            with self.subTest(runs=runs):
                core.task_log_path(self.root, 'BIG').unlink(missing_ok=True); self.checks(*runs)
                said, lines = self.said(), Counter(self.evidence().splitlines())
                core.task_split_log(self.root, 'BIG')
                self.assertEqual(self.said(), said)
                log = core.task_log_path(self.root, 'BIG'); moved = log.read_text(encoding='utf-8').splitlines() if log.exists() else []
                self.assertEqual(lines - Counter(self.evidence().splitlines()) - Counter(moved), Counter())
                again = self.path.read_bytes(); core.task_split_log(self.root, 'BIG')
                self.assertEqual(self.path.read_bytes(), again)  # nothing is left to move

    def test_short_evidence_and_failures_stay(self):
        text = core.set_section(self.path.read_text(encoding='utf-8'), 'Evidence', 'a\nb\nc')
        text = core.set_section(text, 'Failures', 'tried X, failed') + '\n' + 'pad\n' * 10
        text = core.set_section(text, 'Findings', 'f\n' * 3)
        self.path.write_text(text, encoding='utf-8')
        core.task_split_log(self.root, 'BIG')
        record = self.path.read_text(encoding='utf-8')
        self.assertIn('a\nb\nc', record); self.assertIn('tried X, failed', record)

    def test_fenced_heading_lines_do_not_split_sections(self):
        text = self.path.read_text(encoding='utf-8')  # set_section would escape the fenced heading, so edit the file directly
        text = text.replace('## Objective\n', '## Objective\nGoal\n```\n## inside kept fence\nkept?\n```\nend goal\n', 1)
        text = text.replace('## Findings\n', '## Findings\nf1\n~~~\n## inside moved fence\nx\n~~~\nf2\n', 1)
        self.path.write_text(text, encoding='utf-8')
        core.task_split_log(self.root, 'BIG')
        record = self.path.read_text(encoding='utf-8')
        self.assertIn('## Objective\nGoal\n```\n## inside kept fence\nkept?\n```\nend goal\n', record)
        self.assertEqual(record.count('```'), 2)
        log = core.task_log_path(self.root, 'BIG').read_text(encoding='utf-8')
        self.assertIn('f1\n~~~\n## inside moved fence\nx\n~~~\nf2', log)
        self.assertNotIn('from section inside', log)

    def test_relative_links_in_log_still_validate(self):
        (self.root / 'vault' / 'Notes').mkdir(exist_ok=True)
        (self.root / 'vault' / 'Notes' / 'N.md').write_text('note\n', encoding='utf-8')
        text = core.set_section(self.path.read_text(encoding='utf-8'), 'Findings', 'see [[../Notes/N]]\n' + 'pad line\n' * 3000)
        self.path.write_text(text, encoding='utf-8')
        self.assertTrue(core.validate(self.root)['valid'], core.validate(self.root)['errors'])
        core.task_split_log(self.root, 'BIG')
        self.assertIn('[[../Notes/N]]', core.task_log_path(self.root, 'BIG').read_text(encoding='utf-8'))
        self.assertEqual(core.validate(self.root)['errors'], [])

    def test_inline_code_span_line_is_not_a_fence(self):
        self.assertEqual(core._fence_mask(['```x``` here', '## H', 'a']), [False, False, False])
        self.assertEqual(core._fence_mask(['```py', '## H', '```', 'b']), [True, True, True, False])
        text = self.fill()
        text = text.replace('## Handoff\n', '## Handoff\n```x``` here\n', 1)
        self.path.write_text(text, encoding='utf-8')
        core.task_split_log(self.root, 'BIG')
        record = self.path.read_text(encoding='utf-8')
        self.assertIn('## Handoff\n```x``` here\nKeep this handoff', record)
        self.assertNotIn('evidence line 7 ', record); self.assertIn('evidence line 599', record)


if __name__ == '__main__':
    unittest.main()
