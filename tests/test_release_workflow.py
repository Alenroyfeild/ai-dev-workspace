import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ReleaseWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='release-workflow-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        self.log = self.root / 'gh.log'
        self.notes = self.root / 'notes.md'
        self.notes.write_text('release notes')
        fake = self.bin / 'gh'
        fake.write_text('''#!/bin/sh
printf '%s\\n' "$*" >> "$GH_LOG"
if [ "$1 $2" = "release view" ]; then
  n=$(grep -c '^release view ' "$GH_LOG")
  status=$GH_VIEW_STATUS
  [ "$n" -eq 1 ] || status=$GH_VIEW_RECHECK_STATUS
  case "$status" in
    0) printf '%s\n' "${GH_DRAFT_STATUS:-true}"; exit 0 ;;
    1) echo 'HTTP 404: Not Found' >&2; exit 1 ;;
    2) echo 'HTTP 502: Bad Gateway' >&2; exit 1 ;;
  esac
fi
if [ "$1 $2" = "release edit" ]; then
  exit 0
fi
if [ "$1 $2" = "release create" ]; then
  [ "$GH_CREATE_STATUS" -eq 0 ] || { echo 'HTTP 422: Release.tag_name already exists' >&2; exit "$GH_CREATE_STATUS"; }
  exit 0
fi
exit 2
''')
        fake.chmod(0o755)

    def publish(self, view_status, recheck_status=1, create_status=0, draft_status='true'):
        env = {**os.environ, 'GH_LOG': str(self.log), 'GH_VIEW_STATUS': str(view_status),
               'GH_VIEW_RECHECK_STATUS': str(recheck_status), 'GH_CREATE_STATUS': str(create_status),
               'GH_DRAFT_STATUS': draft_status,
               'PATH': os.pathsep.join((str(self.bin), os.environ.get('PATH', '')))}
        bash = shutil.which('bash')
        if not bash:
            self.skipTest('bash is required to exercise the release publisher')
        return subprocess.run([bash, str(ROOT / 'scripts' / 'publish-release'), 'v0.1.0-beta.3', str(self.notes)],
                              env=env, text=True, capture_output=True)

    def test_existing_draft_updates_notes_without_publishing(self):
        result = self.publish(0)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('already exists; updated notes', result.stdout)
        self.assertEqual(self.log.read_text().splitlines(), [
            'release view v0.1.0-beta.3 --json isDraft --jq .isDraft',
            f'release edit v0.1.0-beta.3 --notes-file {self.notes}',
        ])

    def test_missing_release_is_created(self):
        result = self.publish(1, create_status=0)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.log.read_text().splitlines(), [
            'release view v0.1.0-beta.3 --json isDraft --jq .isDraft',
            f'release create v0.1.0-beta.3 --title v0.1.0-beta.3 --notes-file {self.notes} --draft',
        ])

    def test_view_api_error_does_not_attempt_create(self):
        result = self.publish(2)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('HTTP 502: Bad Gateway', result.stderr)
        self.assertEqual(self.log.read_text().splitlines(), ['release view v0.1.0-beta.3 --json isDraft --jq .isDraft'])

    def test_concurrent_release_creation_is_success(self):
        result = self.publish(1, recheck_status=0, create_status=1)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('appeared during creation', result.stdout)
        self.assertEqual(self.log.read_text().splitlines(), [
            'release view v0.1.0-beta.3 --json isDraft --jq .isDraft',
            f'release create v0.1.0-beta.3 --title v0.1.0-beta.3 --notes-file {self.notes} --draft',
            'release view v0.1.0-beta.3 --json isDraft --jq .isDraft',
            f'release edit v0.1.0-beta.3 --notes-file {self.notes}',
        ])

    def test_create_failure_without_concurrent_release_is_reported(self):
        result = self.publish(1, recheck_status=1, create_status=1)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('HTTP 422: Release.tag_name already exists', result.stderr)
        self.assertEqual(self.log.read_text().splitlines(), [
            'release view v0.1.0-beta.3 --json isDraft --jq .isDraft',
            f'release create v0.1.0-beta.3 --title v0.1.0-beta.3 --notes-file {self.notes} --draft',
            'release view v0.1.0-beta.3 --json isDraft --jq .isDraft',
        ])

    def test_release_pins_a_ci_tested_python_before_running_tests(self):
        workflow = (ROOT / '.github/workflows/release.yml').read_text()
        self.assertRegex(workflow, r'(?m)^\s*- uses: actions/setup-python@[0-9a-f]{40}(?:\s|$)')
        self.assertRegex(workflow, r'(?m)^\s*python-version:\s*["\']?3\.12["\']?\s*$')
        self.assertLess(workflow.index('actions/setup-python@'), workflow.index('python3 -m unittest'))

    def test_ci_adds_ubuntu_python314_without_expanding_other_platforms(self):
        workflow = (ROOT / '.github/workflows/test.yml').read_text()
        self.assertIn('Python 3.9+', (ROOT / 'README.md').read_text())
        self.assertRegex(workflow, r'(?m)^\s*include:\s*\n\s*- os: ubuntu-latest\s*\n\s*python: ["\']3\.14["\']\s*$')

    def test_workflow_uses_tested_publisher(self):
        workflow = (ROOT / '.github/workflows/release.yml').read_text()
        self.assertIn('scripts/publish-release "$RELEASE_TAG" notes.md', workflow)
        self.assertIn('### Upgrade', workflow)

    def test_new_release_is_draft_and_not_latest(self):
        result = self.publish(1)
        self.assertEqual(result.returncode, 0, result.stderr)
        create = self.log.read_text().splitlines()[-1]
        self.assertIn(' --draft', create)
        self.assertNotIn(' --latest', create)

    def test_published_release_is_not_edited_or_demoted(self):
        result = self.publish(0, draft_status='false')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('refusing to edit', result.stderr)
        self.assertNotIn('release edit ', self.log.read_text())

    def test_concurrent_published_release_is_not_edited_or_demoted(self):
        result = self.publish(1, recheck_status=0, create_status=1, draft_status='false')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('refusing to edit', result.stderr)
        self.assertNotIn('release edit ', self.log.read_text())

    def test_unknown_draft_state_does_not_modify_release(self):
        result = self.publish(0, draft_status='null')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('refusing to edit', result.stderr)
        self.assertNotIn('release edit ', self.log.read_text())

    def test_release_documentation_publishes_only_after_hash_comparison(self):
        doc = (ROOT / 'docs' / 'MAINTAINING.md').read_text()
        self.assertLess(doc.index('Compare the sha256 values in the PyPI JSON'),
                        doc.index('gh release edit v<version> --draft=false'))

    def test_workflow_does_not_mark_release_published(self):
        workflow = (ROOT / '.github/workflows/release.yml').read_text()
        self.assertNotIn('Published as Latest', workflow)


class StartedByHandTests(unittest.TestCase):
    """Without a computer the maintainer starts the same workflow on the Actions page: it tests main, sets the tag, makes the draft."""

    def test_a_tag_or_a_start_by_hand_on_main_and_nothing_else(self):
        workflow = (ROOT / '.github/workflows/release.yml').read_text(encoding='utf-8')
        trigger = workflow.split('\npermissions:', 1)[0]
        self.assertEqual(re.findall(r'(?m)^  (\w+):', trigger.split('\nenv:', 1)[0]), ['push', 'workflow_dispatch'])
        self.assertIn("if: github.event_name == 'push' || github.ref == 'refs/heads/main'", workflow)
        self.assertIn('RELEASE_TAG: ${{ inputs.tag || github.ref_name }}', workflow)
        self.assertNotIn('GITHUB_REF_NAME', workflow)  # on a start by hand it is "main", not the tag
        for line in workflow.splitlines():
            if 'inputs.' in line: self.assertRegex(line, r'^  (RELEASE_TAG|group): ')  # the typed text reaches the shell only as a variable; the group is a name for GitHub

    def test_the_tag_is_set_after_the_tests_and_before_the_draft_only_on_a_start_by_hand(self):
        workflow = (ROOT / '.github/workflows/release.yml').read_text(encoding='utf-8')
        order = ['Tag must match kit.json', 'python3 -m unittest discover', 'notes.md', 'scripts/verify-publish-tag "$RELEASE_TAG" .',
                 'scripts/set-release-tag "$RELEASE_TAG" "$GITHUB_SHA"', 'scripts/publish-release "$RELEASE_TAG" notes.md']
        self.assertEqual(sorted(order, key=workflow.index), order)
        step = workflow.split('- name: Set the tag', 1)[1].split('- name:', 1)[0]
        self.assertIn("if: github.event_name == 'workflow_dispatch'", step)


class SetReleaseTagTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='release-tag-'); self.addCleanup(self.temp.cleanup)
        self.origin, self.repo = Path(self.temp.name) / 'origin.git', Path(self.temp.name) / 'repo'
        self.bash = shutil.which('bash')
        if not self.bash: self.skipTest('bash is required to exercise the script')
        subprocess.run(['git', 'init', '-q', '--bare', str(self.origin)], check=True)
        subprocess.run(['git', 'init', '-q', str(self.repo)], check=True)
        self.git('remote', 'add', 'origin', str(self.origin))
        self.first, self.second = self.commit('one'), self.commit('two')

    def git(self, *args):
        return subprocess.run(['git', '-c', 'user.name=fixture', '-c', 'user.email=fixture@example.invalid', *args], cwd=self.repo,
                              check=True, text=True, capture_output=True).stdout.strip()

    def commit(self, text):
        (self.repo / 'file').write_text(text); self.git('add', 'file'); self.git('commit', '-q', '-m', text)
        return self.git('rev-parse', 'HEAD')

    def set_tag(self, commit):
        return subprocess.run([self.bash, str(ROOT / 'scripts/set-release-tag'), 'v1.2.3', commit], cwd=self.repo, text=True, capture_output=True)

    def on_origin(self):
        return dict(reversed(line.split('\t')) for line in self.git('ls-remote', '--tags', 'origin').splitlines())

    def test_an_annotated_tag_reaches_the_remote(self):
        result = self.set_tag(self.first)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.on_origin().get('refs/tags/v1.2.3^{}'), self.first)  # only an annotated tag has this second line

    def test_a_second_start_goes_on_with_the_same_tag(self):
        self.assertEqual(self.set_tag(self.first).returncode, 0)
        before = self.on_origin()
        self.git('tag', '-d', 'v1.2.3')  # a new run starts from a fresh checkout without tags
        result = self.set_tag(self.first)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.on_origin(), before)

    def test_a_tag_is_never_moved(self):
        for annotated in (True, False):
            with self.subTest(annotated=annotated):
                self.git('tag', '-f', *(['-a', '-m', 'v1.2.3'] if annotated else []), 'v1.2.3', self.first)
                self.git('push', '-q', '-f', 'origin', 'v1.2.3'); self.git('tag', '-d', 'v1.2.3')
                before = self.on_origin()
                result = self.set_tag(self.second)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('never moved', result.stderr)
                self.assertEqual(self.on_origin(), before)

    def test_an_unreadable_remote_sets_nothing(self):
        self.git('remote', 'set-url', 'origin', str(self.origin) + '-missing')
        self.assertNotEqual(self.set_tag(self.first).returncode, 0)
        self.assertEqual(self.git('tag'), '')


if __name__ == '__main__':
    unittest.main()
