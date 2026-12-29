"""When an assistant stops or shortens its chat, `ws` asks for a save of the task it works on: one of the branch that is open here and claimed on
this computer. Not of `main`, which `ws start` claimed on the first day, and not of a task that somebody else claimed."""
import datetime
import json
import os
import re
import subprocess
import sys
import unittest

from ws import core
import test_same_place

git = test_same_place.git


class NudgeOwnBranchTests(unittest.TestCase):
    same = test_same_place.SamePlaceTests
    setUp, ws_proc, ok, folders, repository, worktree, start, set_up = same.setUp, same.ws_proc, same.ok, same.folders, same.repository, same.worktree, same.start, same.set_up

    def project(self):
        """Set up on main two days ago; today a branch with a task of its own, saved just now."""
        self.folders(); place = self.repository('till'); self.set_up(place, 'amounts are decimals'); self.saved_long_ago('main')
        git(place, 'switch', '-q', '-c', 'receipts'); self.ok(place, 'remember', 'each line is rounded'); return place

    def file(self, task):
        return core.task_path(self.notes, task)

    def saved_long_ago(self, task, **more):
        stamp = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=2)).isoformat(timespec='seconds')
        text = self.file(task).read_text(encoding='utf-8')
        for key in ('claimed_at', 'checkpoint_at', 'remembered_at'): text = re.sub(f'(?m)^{key}: .+$', f'{key}: {stamp}', text)
        for key, value in more.items(): text = re.sub(f'(?m)^{key}: .*$', f'{key}: {value}', text)
        self.file(task).write_text(text, encoding='utf-8')

    def branch_task(self):
        return next(path.stem for path in (self.notes / 'vault/Tasks').glob('*.md') if path.stem != 'main')

    def hook(self, folder, event):
        said = folder / 'chat.jsonl'; said.write_text(json.dumps({'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'name': 'Read', 'input': {'file_path': 'a.py'}}]}}) + '\n', encoding='utf-8')
        env = {k: v for k, v in os.environ.items() if k != 'WS_ROOT'}
        payload = json.dumps({'hook_event_name': event, 'cwd': str(folder), 'session_id': 's', 'transcript_path': str(said)})
        return subprocess.run([sys.executable, str(core.KIT / 'bin/ws'), '--workspace-root', str(self.notes), 'nudge', '--hook'],
                              cwd=folder, env=env, input=payload, capture_output=True, encoding='utf-8').stdout

    def test_the_task_of_main_is_not_asked_for_on_another_branch(self):
        place = self.project()
        for event in ('Stop', 'PreCompact'): self.assertNotIn('main', self.hook(place, event), event)

    def test_the_task_of_the_open_branch_is_asked_for(self):
        place = self.project(); mine = self.branch_task(); self.saved_long_ago(mine)
        for event in ('Stop', 'PreCompact'):
            said = self.hook(place, event); self.assertIn(f'Please checkpoint {mine} ', said, event); self.assertNotIn('main', said, event)
        git(place, 'switch', '-q', 'main'); self.assertIn('Please checkpoint main ', self.hook(place, 'Stop'))

    def test_a_task_without_a_branch_is_asked_for_beside_the_one_that_setup_made(self):
        place = self.project(); git(place, 'switch', '-q', 'main')
        self.ok(place, 'task', 'new', 'JIRA-1', 'Ticket'); self.ok(place, 'claim', 'JIRA-1'); self.assertNotIn('Please checkpoint', self.hook(place, 'Stop'))
        self.saved_long_ago('JIRA-1')
        for event in ('Stop', 'PreCompact'): said = self.hook(place, event); self.assertIn('Please checkpoint JIRA-1 ', said); self.assertNotIn('checkpoint main', said)
        self.ok(place, 'checkpoint', 'main', '--status', 'in_progress', '--next', 'Count the coins'); self.assertNotIn('Please checkpoint', self.hook(place, 'Stop'))  # the work of today is saved

    def test_after_the_branch_was_renamed_its_task_is_still_asked_for(self):
        place = self.project(); mine = self.branch_task(); self.saved_long_ago(mine); git(place, 'branch', '-m', 'bills')
        for event in ('Stop', 'PreCompact'): self.assertIn(f'Please checkpoint {mine} ', self.hook(place, event), event)
        git(place, 'switch', '-q', '-c', 'other'); self.assertNotIn('Please checkpoint', self.hook(place, 'Stop'))

    def test_after_a_rename_the_task_saved_last_counts_also_beside_one_without_a_branch(self):
        place = self.project(); mine = self.branch_task()
        self.ok(place, 'task', 'new', 'JIRA-1', 'Ticket'); self.ok(place, 'claim', 'JIRA-1'); self.saved_long_ago('JIRA-1'); self.saved_long_ago(mine)
        text = self.file(mine).read_text(encoding='utf-8'); stamp = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=1)).isoformat(timespec='seconds')
        self.file(mine).write_text(re.sub('(?m)^claimed_at: .+$', f'claimed_at: {stamp}', text), encoding='utf-8')
        git(place, 'branch', '-m', 'bills'); self.assertIn(f'Please checkpoint {mine} ', self.hook(place, 'Stop'))

    def test_in_a_worktree_its_own_branch_counts(self):
        place = self.project(); git(place, 'switch', '-q', 'main'); tree = self.worktree(place, self.base / 'tree', 'receipts', new=False)
        self.assertNotIn('Please checkpoint', self.hook(tree, 'Stop')); self.assertIn('Please checkpoint main ', self.hook(place, 'Stop'))

    def test_a_task_claimed_by_somebody_else_is_not_asked_for(self):
        place = self.project(); self.saved_long_ago(self.branch_task(), claimed_by='ana', claim_token='0' * 32)
        self.assertNotIn('Please checkpoint', self.hook(place, 'Stop'))

    def test_two_failed_tries_on_another_branch_stop_nobody_here(self):
        place = self.project()
        for said in ('one', 'two'): core.run_log(self.notes, 'main', said, 'codex', result='failed')
        self.assertNotIn('two failed attempts', self.hook(place, 'Stop')); self.assertNotIn('two failed attempts', self.ok(place, 'brief'))
        git(place, 'switch', '-q', 'main'); self.assertIn('two failed attempts', self.hook(place, 'Stop'))


if __name__ == '__main__':
    unittest.main()
