import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ws import core, resume

LINE = 'aB3' * 16
KEY = f'-----BEGIN RSA PRIVATE KEY-----\n{LINE}\n{LINE}\nxY12==\n-----END RSA PRIVATE KEY-----'
PIECES = (LINE[:12], 'xY12==', 'q7Zk2Vw9Xr4T')
SECRETS = {'a key': KEY, 'a key without its end': KEY.rpartition('\n')[0], 'a key on one line': KEY.replace('\n', '\\n'), 'a key without its end and a comma': '\n'.join(KEY.split('\n')[:3]) + ', and so on', 'a value below its name': 'token:\n  q7Zk2Vw9Xr4T', 'an empty line between': 'api_key =\n\nq7Zk2Vw9Xr4T', 'a header': 'Bearer\nq7Zk2Vw9Xr4T'}


class SecretOverLinesTests(unittest.TestCase):
    """Somebody wrote it into the record by hand; what ws saves is hidden before. The pages take a record apart line by line."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup); self.root = Path(folder.name).resolve() / 'w'; core.init(self.root, [])
        core.task_new(self.root, 'T-1', 'Orders', branch='main', repo=str(self.root)); self.path = core.task_path(self.root, 'T-1')

    def test_no_page_shows_a_piece_of_it(self):
        start = self.path.read_text(encoding='utf-8') + '\n## Failures\n'
        for name, secret in SECRETS.items():
            for heading in ('Handoff', 'Next action', 'Blockers', 'Failures', 'Do not redo', 'Findings'):
                self.path.write_text(start.replace(f'\n## {heading}\n', f'\n## {heading}\nfirst weekly words\n{secret}\nlast weekly words\n'), encoding='utf-8')
                pages = {'brief': core.brief(self.root, 'T-1'), 'resume': resume.build(self.root, 'T-1'), 'pr-notes': core.pr_notes(self.root, 'T-1'), 'list': str(core.task_list(self.root)),
                         'show': core.task_read(self.root, 'T-1', shown=True)['text'], 'section': str(core.task_read(self.root, 'T-1', [heading], shown=True)), 'search': str(core.search(self.root, 'weekly words q7Zk2Vw9Xr4T'))}
                for page, text in pages.items():
                    for piece in PIECES: self.assertNotIn(piece, text, f'{name}, {heading}, {page}')
                self.assertIn('last weekly words', pages['show'], name)

    def test_the_lines_keep_their_numbers_and_the_rest_stays(self):
        for text, expected in ((f'a\n{KEY}\nb', 'a\n[REDACTED]\n\n\n\n\nb'), ('token:\n  q7Zk2Vw9Xr4T c', '[REDACTED]\n c'), (f'-----BEGIN PRIVATE KEY-----\n{LINE}\nxY12==\nthen prose', '[REDACTED]\n\n\nthen prose'),
                               (f'-----BEGIN PRIVATE KEY-----\nProc-Type: 4,ENCRYPTED\n\n{LINE}\n## Handoff\nb', '[REDACTED]\n\n\n\n## Handoff\nb'),
                               (f'-----BEGIN PRIVATE KEY-----\n{LINE}\n## Handoff\nb\n-----END PRIVATE KEY-----', '[REDACTED]\n\n## Handoff\nb\n-----END PRIVATE KEY-----')):
            self.assertEqual(core.without_marked(text), expected)

    def test_ordinary_lines_stay(self):
        for text in ('API_KEY=\n\n## Handoff\nDecision: use port8080', 'We need a token:\n  implementation of it follows', 'Look for -----BEGIN PRIVATE KEY----- in it\nDecision: a', 'token: q7Zk2Vw9Xr4T', '---\nid: T-1\nclaim_token:\nremembered_at: 2026-12-28T10:00:00\n---\n'):
            self.assertEqual(core.without_marked(text), text)

    def test_a_save_leaves_the_lines_of_the_file_alone(self):
        text = self.path.read_text(encoding='utf-8').replace('\n## Blockers\n', f'\n## Blockers\n{KEY}\n'); self.path.write_text(text, encoding='utf-8')
        core.remember(self.root, 'use a queue', 'T-1'); self.assertIn(KEY, self.path.read_text(encoding='utf-8'))

    def test_a_section_sent_back_leaves_each_decision_there_once(self):
        decisions = (f'Decision: the runner uses ghp_{"a1B2" * 9} for now', 'Decision: set password=q7Zk2Vw9Xr4T on staging', 'Decision: use a queue')
        self.path.write_text(self.path.read_text(encoding='utf-8').replace('\n## Handoff\n', '\n## Handoff\n' + '\n'.join(decisions) + '\n'), encoding='utf-8')
        count = lambda: core.section(self.path.read_text(encoding='utf-8'), 'Handoff').count('Decision:')
        self.assertEqual(count(), 3)
        sent = core.task_read(self.root, 'T-1', ['Handoff'], shown=True)['sections']['Handoff']; self.assertEqual(sent.count('[REDACTED]'), 2)
        core.claim(self.root, 'T-1', 'fixture'); core.checkpoint(self.root, 'T-1', 'in_progress', 'Go on', notes={'Handoff': sent})
        self.assertEqual(count(), 3)

    def test_many_keys_stay_fast(self):
        import time
        start = time.process_time(); core.without_marked((KEY + '\n') * 4000); core.without_marked('-----BEGIN PRIVATE KEY-----\n' * 20000); core.without_marked('token:\n' * 60000); core.without_marked(('x' * 500 + ' ') * 40000)
        self.assertLess(time.process_time() - start, 8)

    def test_many_decisions_are_each_checked_for_secrets_once(self):
        saved = '\n'.join(f'Decision: step {n} uses table {n}\n  detail {n}\nReason: smaller {n}' for n in range(60))
        with mock.patch.object(core, 'redact', wraps=core.redact) as hide:
            self.assertEqual(core._handoff_note(saved, saved + '\nNew line').count('Decision:'), 60)
        self.assertLess(hide.call_count, 600)  # lines, not lines times decisions

    def test_a_hidden_value_does_not_take_the_private_mark_with_it(self):
        for text in ('db password: Aa1234567', 'db password: "Aa1234567', 'Cookie: a=b1c2d3e4f5', 'run it --password Aa1234567', 'use gsk_' + 'a1B2' * 9):
            self.assertEqual(core.for_readers(f'Ravi is leaving in May, {text}#private<private>x</private>'), '', text)

    def test_decisions_that_differ_only_in_the_hidden_value_all_stay(self):
        a, b = 'Decision: rotate token: q7Zk2Vw9Xr4T\nReason: leak one', 'Decision: rotate token: Hd6Jf1Gs0Cy7\nReason: leak two'
        for name, note in (('only A', a), ('A as read', core.redact(a)), ('both as read', core.redact(a + '\n' + b)), ('none', 'new line')):
            out = core._handoff_note(a + '\n' + b, note)
            self.assertIn('leak one', out, name); self.assertIn('leak two', out, name)
            if name in ('both as read', 'none'): self.assertEqual(out.count('Decision:'), 2, name)


if __name__ == '__main__':
    unittest.main()
