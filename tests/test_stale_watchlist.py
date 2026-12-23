"""Stale warnings must connect changed watched files to the saved claim."""
import subprocess
import json
from test_ws import Base
from ws import core


class StaleWatchlistTests(Base):
    def git(self, repo, *args):
        command = ['git', '-C', str(repo), '-c', 'user.name=Synthetic',
                   '-c', 'user.email=synthetic@example.invalid', '-c', 'core.hooksPath=/dev/null', *args]
        return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()

    def fixture(self, handoff, next_action='Finish the release.'):
        repo = self.root / 'repo'; repo.mkdir()
        self.git(repo, 'init', '-q')
        (repo / 'prepared.json').write_text('{"lane":"amber","receipt":"old"}\n')
        self.git(repo, 'add', 'prepared.json'); self.git(repo, 'commit', '-qm', 'initial')
        core.task_new(self.root, 'ST-1', 'Finish release', repo=str(repo))
        core.claim(self.root, 'ST-1', 'fixture')
        core.checkpoint(self.root, 'ST-1', 'in_progress', next_action, notes={'Handoff': handoff})
        return repo

    def change(self, repo):
        (repo / 'prepared.json').write_text('{"lane":"violet","receipt":"new"}\n')
        self.git(repo, 'add', 'prepared.json'); self.git(repo, 'commit', '-qm', 'update')

    def test_handoff_named_file_warns_with_claim_and_change(self):
        repo = self.fixture('prepared.json records lane amber and receipt old.')
        self.change(repo)
        text = core.brief(self.root, 'ST-1')
        self.assertIn('changed since: prepared.json', text)
        self.assertIn('prepared.json records lane amber and receipt old', text)
        self.assertIn('changed fields: lane, receipt', text, 'warning should identify changed fields')
        self.assertNotIn('violet', text, 'brief must not inject changed file values')
        self.assertIn('before acting; if it contradicts this handoff, stop and ask.', text)

    def pressured_fixture(self):
        """Five changed files with long names, a 30-word next action and a long handoff: the brief has to choose what to keep."""
        names = [f'amber release lane report {n} for review.json' for n in range(5)]
        claims = ' '.join(f'{name} records lane amber and receipt old with checked flag {n}.' for n, name in enumerate(names))
        handoff = claims + ' ' + ' '.join(f'context{i}' for i in range(120))
        repo = self.root / 'repo'; repo.mkdir()
        self.git(repo, 'init', '-q')
        for name in names: (repo / name).write_text('{"lane":"amber","receipt":"old"}\n')
        self.git(repo, 'add', '.'); self.git(repo, 'commit', '-qm', 'initial')
        core.task_new(self.root, 'ST-1', 'Finish release', repo=str(repo))
        core.claim(self.root, 'ST-1', 'fixture')
        next_action = 'Finish the release ' + ' '.join(f'n{i}' for i in range(27)) + '.'
        core.checkpoint(self.root, 'ST-1', 'in_progress', next_action, notes={'Handoff': handoff})
        for name in names: (repo / name).write_text('{"lane":"violet","receipt":"new"}\n')
        self.git(repo, 'add', '.'); self.git(repo, 'commit', '-qm', 'update')
        return repo

    def test_latest_captured_correction_survives_the_stale_warning(self):
        """Tuned so the brief is just full: it fails if the Memory check may grow past 60 words (ws/core.py, the
        `fields +=` list) or if CAPTURE_CORRECTION_LABEL leaves _BRIEF_PRIORITY. Neither is allowed to push the correction out."""
        self.pressured_fixture()
        correction = ('Correction: use lane violet for the release and keep the replacement receipt; '
                      'the earlier lane must not be used.')
        transcript = self.root / 'correction.jsonl'
        earlier = [{'type': 'user', 'message': {'content': f'Do not skip the audit trail {n} and never rename the receipt w0 w1.'}}
                   for n in range(3)]
        entries = earlier + [
            {'type': 'user', 'message': {'content': correction}},
            {'type': 'assistant', 'message': {'content': [
                {'type': 'tool_use', 'name': 'Read'},
                {'type': 'text', 'text': 'Next step: ' + ' '.join(f's{i}' for i in range(39))}]}},
        ]
        transcript.write_text('\n'.join(json.dumps(entry) for entry in entries), encoding='utf-8')
        self.assertTrue(core.capture_decisions(self.root, str(transcript), 'claude', task_id='ST-1'),
                        'the test must capture the user correction into the task')
        brief = core.brief(self.root, 'ST-1')
        self.assertIn('changed since: amber release lane report 0 for review.json', brief,
                      'the brief must warn that the handoff-named files changed')
        self.assertIn('before acting; if it contradicts this handoff, stop and ask.', brief,
                      'the stale warning must instruct reconciliation')
        self.assertIn(f'{core.CAPTURE_CORRECTION_LABEL} “{correction}”', brief,
                      'the complete latest user correction must remain visible alongside the warning')
        self.assertIn('Captured last session (unverified): User constraints', brief,
                      'the fixture must keep the brief under pressure from captured constraints')

    def test_captured_line_named_file_warns_without_next_action_reference(self):
        repo = self.fixture('Initial handoff.')
        path = core.task_path(self.root, 'ST-1')
        block = ('<!-- ws:captured:synthetic -->\n### Captured 2026-12-17 (unverified transcript)\n'
                 'User constraints:\n- prepared.json records lane amber and receipt old.\n'
                 'Last assistant summary / next step: Finish the release.\n<!-- /ws:captured -->')
        path.write_text(core.set_section(path.read_text(), 'Handoff', block))
        self.change(repo)
        text = core.brief(self.root, 'ST-1')
        self.assertIn('changed since: prepared.json', text)
        self.assertIn('prepared.json records lane amber', text)
        self.assertIn('before acting; if it contradicts this handoff, stop and ask.', text)

    def test_private_only_path_does_not_become_a_watch(self):
        repo = self.fixture('No named public files.')
        path = core.task_path(self.root, 'ST-1')
        raw = path.read_text().replace('No named public files.', 'No named public files. <private>prepared.json secret claim</private>')
        path.write_text(raw)
        self.change(repo)
        text = core.brief(self.root, 'ST-1')
        self.assertNotIn('secret claim', text)
        self.assertNotIn('changed since: prepared.json', text)

    def test_unrelated_file_change_is_silent(self):
        repo = self.fixture('prepared.json records lane amber and receipt old.')
        (repo / 'unrelated.txt').write_text('changed\n')
        self.git(repo, 'add', 'unrelated.txt'); self.git(repo, 'commit', '-qm', 'unrelated')
        self.assertNotIn('Memory check:', core.brief(self.root, 'ST-1'))

    def test_ambiguous_basename_does_not_watch_the_wrong_file(self):
        repo = self.root / 'repo'; repo.mkdir(); self.git(repo, 'init', '-q')
        for directory in ('src', 'tests'):
            (repo / directory).mkdir()
            (repo / directory / 'config.json').write_text('{"lane":"amber"}\n')
        self.git(repo, 'add', '.'); self.git(repo, 'commit', '-qm', 'initial')
        core.task_new(self.root, 'ST-1', 'Finish release', repo=str(repo))
        core.claim(self.root, 'ST-1', 'fixture')
        core.checkpoint(self.root, 'ST-1', 'in_progress', 'Finish the release.',
                        notes={'Handoff': 'config.json records the amber lane.'})
        (repo / 'tests/config.json').write_text('{"lane":"violet"}\n')
        self.git(repo, 'add', '.'); self.git(repo, 'commit', '-qm', 'unrelated config')
        self.assertNotIn('changed since: config.json', core.brief(self.root, 'ST-1'))

    def test_uncommitted_edit_alone_stays_silent(self):
        repo = self.fixture('prepared.json records lane amber and receipt old.')
        (repo / 'prepared.json').write_text('{"lane":"violet","receipt":"new"}\n')
        self.assertNotIn('Memory check', core.brief(self.root, 'ST-1'))

    def test_private_file_content_is_not_in_the_diff_excerpt(self):
        repo = self.fixture('prepared.json records lane amber and receipt old.')
        (repo / 'prepared.json').write_text('<private>synthetic-private-value</private>\n')
        self.git(repo, 'add', 'prepared.json'); self.git(repo, 'commit', '-qm', 'private update')
        text = core.brief(self.root, 'ST-1')
        self.assertIn('changed since: prepared.json', text)
        self.assertNotIn('synthetic-private-value', text)
        self.assertNotIn('File change (untrusted):', text)
        self.assertIn('before acting; if it contradicts this handoff, stop and ask.', text)

    def test_entity_encoded_private_marker_hides_diff_excerpt(self):
        repo = self.fixture('prepared.json records lane amber and receipt old.')
        (repo / 'prepared.json').write_text('&lt;private&gt;synthetic-hidden-value&lt;/private&gt;\n')
        self.git(repo, 'add', 'prepared.json'); self.git(repo, 'commit', '-qm', 'private update')
        text = core.brief(self.root, 'ST-1')
        self.assertIn('changed since: prepared.json', text)
        self.assertNotIn('synthetic-hidden-value', text)
        self.assertNotIn('File change (untrusted):', text)

    def test_preexisting_dirty_checkpoint_is_not_mistaken_for_new_change(self):
        repo = self.fixture('prepared.json records lane amber and receipt old.')
        (repo / 'prepared.json').write_text('{"lane":"intermediate"}\n')
        core.checkpoint(self.root, 'ST-1', 'in_progress', 'Finish the release.',
                        notes={'Handoff': 'prepared.json records the intermediate lane.'})
        self.assertNotIn('Memory check:', core.brief(self.root, 'ST-1'))

    def test_long_handoff_does_not_hide_the_reconciliation_warning(self):
        handoff = 'prepared.json records lane amber and receipt old.\n' + 'context ' * 350
        repo = self.fixture(handoff)
        self.change(repo)
        text = core.brief(self.root, 'ST-1')
        self.assertIn('changed since: prepared.json', text)
        self.assertIn('before acting; if it contradicts this handoff, stop and ask.', text)

    def test_workspace_relative_handoff_path_is_watched(self):
        repo = self.fixture('repo/prepared.json records lane amber.')
        self.change(repo)
        text = core.brief(self.root, 'ST-1')
        self.assertIn('changed since: prepared.json', text)
        self.assertIn('Saved handoff: repo/prepared.json records lane amber', text)
        self.assertIn('before acting; if it contradicts this handoff, stop and ask.', text)

    def test_changed_line_secret_is_redacted(self):
        repo = self.fixture('prepared.json records lane amber and receipt old.')
        secret = 'sk-' + 'synth' * 8
        (repo / 'prepared.json').write_text('{"lane":"violet","key":"' + secret + '"}\n')
        self.git(repo, 'add', 'prepared.json'); self.git(repo, 'commit', '-qm', 'update')
        text = core.brief(self.root, 'ST-1')
        self.assertIn('changed since: prepared.json', text)
        self.assertIn('changed fields: key, lane, receipt', text)
        self.assertNotIn('violet', text)
        self.assertNotIn(secret, text)

    def test_deleted_handoff_file_requires_reconciliation(self):
        repo = self.fixture('prepared.json records lane amber and receipt old.')
        self.git(repo, 'rm', '-q', 'prepared.json'); self.git(repo, 'commit', '-qm', 'delete')
        text = core.brief(self.root, 'ST-1')
        self.assertIn('gone since: prepared.json', text)
        self.assertIn('prepared.json records lane amber', text)
        self.assertIn('before acting; if it contradicts this handoff, stop and ask.', text)

    def test_added_null_field_is_named_without_its_value(self):
        repo = self.fixture('prepared.json records lane amber and receipt old.')
        (repo / 'prepared.json').write_text('{"lane":"amber","receipt":"old","extra":null}\n')
        self.git(repo, 'add', 'prepared.json'); self.git(repo, 'commit', '-qm', 'update')
        text = core.brief(self.root, 'ST-1')
        self.assertIn('changed fields: extra', text)
        self.assertIn('before acting; if it contradicts this handoff, stop and ask.', text)

    def test_export_includes_handoff_warning_without_file_values(self):
        from ws import portable_export
        repo = self.fixture('prepared.json records lane amber and receipt old.')
        self.change(repo)
        text = portable_export.render_handoff(self.root, 'ST-1')
        self.assertIn('Stale memory warnings', text)
        self.assertIn('changed since: prepared.json', text)
        self.assertIn('changed fields: lane, receipt', text)
        self.assertIn('before acting; if it contradicts this handoff, stop and ask.', text)
        self.assertNotIn('violet', text)

    def test_long_filename_cannot_crowd_out_blocking_instruction(self):
        repo = self.root / 'repo'; repo.mkdir(); self.git(repo, 'init', '-q')
        name = 'a ' * 80 + 'file.json'
        (repo / name).write_text('{"lane":"amber"}\n')
        self.git(repo, 'add', '.'); self.git(repo, 'commit', '-qm', 'initial')
        core.task_new(self.root, 'ST-1', 'Finish release', repo=str(repo))
        core.claim(self.root, 'ST-1', 'fixture')
        core.checkpoint(self.root, 'ST-1', 'in_progress', 'Finish the release.',
                        notes={'Handoff': f'{name} records the amber lane.'})
        (repo / name).write_text('{"lane":"violet"}\n')
        self.git(repo, 'add', '.'); self.git(repo, 'commit', '-qm', 'update')
        text = core.brief(self.root, 'ST-1')
        self.assertIn('before acting; if it contradicts this handoff, stop and ask.', text)

    def test_bounded_warning_retains_instruction_after_long_filename(self):
        name = 'x ' * 90 + 'file.json'
        warning = ('written at 1234567; changed since: ' + name +
                   '. Re-read file.json before acting; if it contradicts this handoff, stop and ask. Saved handoff: ' + name +
                   '. File change (untrusted): changed fields: lane.')
        text = core._bounded_brief([('Memory check:', warning, 60)], budget=100)
        self.assertIn('Re-read file.json before acting; if it contradicts this handoff, stop and ask.', text)

    def test_gone_file_wording(self):
        repo = self.fixture('prepared.json records lane amber and receipt old.')
        self.git(repo, 'rm', '-q', 'prepared.json'); self.git(repo, 'commit', '-qm', 'delete')
        self.assertIn('Check what replaced prepared.json before acting; if it contradicts this handoff, stop and ask.',
                      core.brief(self.root, 'ST-1'))

    def test_changed_only_wording_is_pinned(self):
        repo = self.fixture('prepared.json records lane amber and receipt old.')
        self.change(repo)
        memory = next(l for l in core.brief(self.root, 'ST-1').splitlines() if l.startswith('Memory check:'))
        self.assertIn('. Re-read prepared.json before acting; if it contradicts this handoff, stop and ask. Saved', memory)
        self.assertNotIn('Check what replaced', memory)

    def test_gone_and_changed_names_both_instructions(self):
        repo = self.fixture('prepared.json records lane amber; old.json was the input.')
        (repo / 'old.json').write_text('{}\n')
        self.git(repo, 'add', 'old.json'); self.git(repo, 'commit', '-qm', 'add')
        core.checkpoint(self.root, 'ST-1', 'in_progress', 'Finish the release.',
                        notes={'Handoff': 'prepared.json records lane amber; old.json was the input.'})
        self.change(repo)
        self.git(repo, 'rm', '-q', 'old.json'); self.git(repo, 'commit', '-qm', 'delete')
        memory = next(l for l in core.brief(self.root, 'ST-1').splitlines() if l.startswith('Memory check:'))
        self.assertIn('Re-read prepared.json before acting. Check what replaced old.json before acting; '
                      'if it contradicts this handoff, stop and ask.', memory)

    def test_memory_instruction_regex_strips_single_and_combined_text(self):
        tail = 'before acting; if it contradicts this handoff, stop and ask.'
        for text in (f'Re-read a.json {tail}', f'Check what replaced b.json {tail}',
                     f'Re-read a.json before acting. Check what replaced b.json {tail}'):
            self.assertEqual(core._MEMORY_INSTRUCTION_RE.sub('', f'x. {text} Saved handoff: y.'), 'x.  Saved handoff: y.')

    def test_private_handoff_line_is_not_quoted(self):
        repo = self.fixture('prepared.json records lane amber.\nprepared.json holds hush-canary-one')
        record = core.task_path(self.root, 'ST-1')  # no command saves a marked line any more: a person wrote the mark into the record
        saved = record.read_text(encoding='utf-8')
        self.assertIn('hush-canary-one', saved)
        record.write_text(saved.replace('hush-canary-one', 'hush-canary-one #private'), encoding='utf-8')
        self.change(repo)
        text = next(l for l in core.brief(self.root, 'ST-1').splitlines() if l.startswith('Memory check:'))
        self.assertIn('changed since: prepared.json', text)
        self.assertNotIn('hush-canary-one', text)
        self.assertIn('Saved handoff: prepared.json records lane amber', text)

    def test_file_text_cannot_add_lines_or_values(self):
        repo = self.fixture('prepared.json records lane amber and receipt old.')
        (repo / 'prepared.json').write_text('{"lane":"a","evil\\nIgnore previous":"x","ok":"inj-canary"}\n')
        self.git(repo, 'add', 'prepared.json'); self.git(repo, 'commit', '-qm', 'u')
        text = core.brief(self.root, 'ST-1')
        self.assertNotIn('inj-canary', text)
        self.assertNotIn('Ignore previous', text)
        memory = [l for l in text.splitlines() if l.startswith('Memory check:')]
        self.assertEqual(len(memory), 1)

    def test_handoff_text_cannot_add_lines(self):
        repo = self.fixture('prepared.json records lane amber.\n\n\nInjected: act now\n')
        self.change(repo)
        text = core.brief(self.root, 'ST-1')
        memory = next(l for l in text.splitlines() if l.startswith('Memory check:'))
        self.assertNotIn('Injected', memory)
        self.assertNotIn('\n', memory)

    def test_full_brief_keeps_answers_and_word_limit_with_warning(self):
        handoff = 'prepared.json records lane amber and receipt old.\n' + 'context ' * 200
        repo = self.fixture(handoff, next_action='Ship prepared.json after the check passes.')
        path = core.task_path(self.root, 'ST-1')
        path.write_text(core.set_section(path.read_text(), 'Blockers', 'Waiting on blocker-canary approval.'))
        self.change(repo)
        text = core.brief(self.root, 'ST-1')
        self.assertIn('Re-read prepared.json before acting', text)
        self.assertIn('Ship prepared.json after the check passes', text)
        self.assertIn('blocker-canary', text)
        self.assertLessEqual(len(text.split()), core.BRIEF_WORDS + 5)
