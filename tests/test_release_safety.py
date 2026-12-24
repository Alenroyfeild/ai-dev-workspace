"""One release run per version at a time, no unexamined second upload, and a receipt that the owner can compare."""
import contextlib
import hashlib
import importlib.machinery
import importlib.util
import io
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError, URLError

ROOT = Path(__file__).resolve().parents[1]
FILES = ROOT / 'scripts/verify-pypi-files'
WHEEL, SDIST = 'ai_dev_workspace-1.2.3-py3-none-any.whl', 'ai_dev_workspace-1.2.3.tar.gz'


def workflow(name):
    return (ROOT / '.github/workflows' / name).read_text(encoding='utf-8')


def load():
    loader = importlib.machinery.SourceFileLoader('verify_pypi_files', str(FILES))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


def not_there():
    return HTTPError('u', 404, 'Not Found', {}, io.BytesIO())


class OneRunAtATime(unittest.TestCase):
    def group(self, name):
        block = re.search(r'(?m)^concurrency:.*\n((?:  .*\n)+)', workflow(name))
        self.assertIsNotNone(block, name + ' has no concurrency for the whole workflow')
        return dict(re.findall(r'(?m)^  ([\w-]+): (.+?)(?:\s+#.*)?$', block.group(1)))

    def test_two_starts_for_one_version_wait_for_each_other(self):
        self.assertEqual(self.group('release.yml')['group'], 'release-${{ inputs.tag || github.ref_name }}')  # by hand or by a tag: one group
        self.assertEqual(self.group('pypi-publish.yml')['group'], 'pypi-${{ inputs.tag }}')

    def test_nothing_that_runs_or_waits_is_cancelled(self):
        for name in ('release.yml', 'pypi-publish.yml'):
            with self.subTest(workflow=name):
                said = self.group(name)
                self.assertEqual(said.get('queue'), 'max')  # the default cancels the run that waits when a third one is started
                self.assertNotEqual(said.get('cancel-in-progress'), 'true')


class UploadWorkflow(unittest.TestCase):
    def jobs(self):
        text = workflow('pypi-publish.yml')
        publish, _, verify = text.partition('\n  publish:')[2].partition('\n  verify:')
        return {'build': text.partition('\n  build:')[2].partition('\n  publish:')[0], 'publish': publish, 'verify': verify}

    def test_pypi_is_looked_at_before_the_approval(self):
        build = self.jobs()['build']
        self.assertIn('scripts/verify-pypi-files', build)
        self.assertLess(build.index('scripts/normalize-sdist'), build.index('scripts/verify-pypi-files'))
        self.assertIn('missing: ${{ steps.pypi.outputs.missing }}', build)

    def test_only_missing_files_are_uploaded_and_a_complete_version_not_at_all(self):
        publish = self.jobs()['publish']
        self.assertIn("if: needs.build.outputs.missing != '0'", publish)
        self.assertRegex(publish, r'name: pypi-missing\n\s+path: dist/')
        self.assertNotIn('run:', publish)  # the job that may upload runs no script of ours
        self.assertNotIn('skip-existing', workflow('pypi-publish.yml'))  # a duplicate stays an error

    def test_both_files_are_compared_after_the_upload_also_when_nothing_was_missing(self):
        verify = self.jobs()['verify']
        self.assertIn('needs: [build, publish]', verify)
        self.assertIn("needs.build.result == 'success'", verify)
        self.assertIn("(needs.publish.result == 'success' || needs.publish.result == 'skipped')", verify)
        self.assertIn('--published', verify)
        self.assertNotIn('id-token', verify)


class PyPIFiles(unittest.TestCase):
    def setUp(self):
        self.assertTrue(FILES.is_file(), 'scripts/verify-pypi-files is missing')
        temp = tempfile.TemporaryDirectory(prefix='pypi-files-'); self.addCleanup(temp.cleanup)
        self.dist, self.todo = Path(temp.name) / 'dist', Path(temp.name) / 'missing'
        self.dist.mkdir()
        self.sums = {}
        for name in (WHEEL, SDIST):
            (self.dist / name).write_bytes(name.encode()); self.sums[name] = hashlib.sha256(name.encode()).hexdigest()
        self.module = load()

    def there(self, wheel=None, sdist=None, **more):
        """What PyPI answers when it holds these files; '' leaves one out."""
        files = {WHEEL: self.sums[WHEEL] if wheel is None else wheel, SDIST: self.sums[SDIST] if sdist is None else sdist, **more}
        return {'urls': [{'filename': n, 'digests': {'sha256': s}} for n, s in files.items() if s]}

    def missing(self, answer):
        def fetch(url):
            self.assertEqual(url, 'https://pypi.org/pypi/ai-dev-workspace/1.2.3/json')
            if isinstance(answer, Exception): raise answer
            return answer
        return self.module.missing('v1.2.3', self.dist, fetch)

    def test_a_new_version_misses_both_files(self):
        self.assertEqual(self.missing(not_there()), [WHEEL, SDIST])

    def test_a_complete_version_misses_none(self):
        self.assertEqual(self.missing(self.there()), [])

    def test_half_an_upload_misses_the_other_half(self):  # PyPI shows the version from the first file on
        self.assertEqual(self.missing(self.there(sdist='')), [SDIST])
        self.assertEqual(self.missing(self.there(wheel='')), [WHEEL])

    def test_other_content_under_our_name_stops(self):
        for changed in ({'wheel': 'a' * 64}, {'sdist': 'a' * 64}, {'wheel': 'a' * 64, 'sdist': ''}):
            with self.subTest(changed=changed), self.assertRaisesRegex(ValueError, 'other content'):
                self.missing(self.there(**changed))

    def test_a_file_that_is_not_ours_stops(self):
        with self.assertRaisesRegex(ValueError, 'not from this build'):
            self.missing(self.there(**{'ai_dev_workspace-1.2.3-cp312-cp312-linux_x86_64.whl': 'a' * 64}))

    def test_no_answer_is_never_taken_for_an_empty_version(self):
        busy = HTTPError('u', 503, 'Unavailable', {}, io.BytesIO())
        for answer in (busy, URLError('no network'), {}, {'urls': None}, {'urls': [{'filename': WHEEL}]}, []):
            with self.subTest(answer=answer), self.assertRaisesRegex(ValueError, 'try again'):
                self.missing(answer)

    def test_the_folder_must_hold_one_wheel_and_one_source_archive_of_this_version(self):
        other = self.dist / 'ai_dev_workspace-1.2.4-py3-none-any.whl'
        (self.dist / WHEEL).rename(other)
        with self.assertRaisesRegex(ValueError, 'exactly'): self.missing(self.there())
        other.unlink()
        with self.assertRaisesRegex(ValueError, 'exactly'): self.missing(self.there())

    def test_a_beta_uses_the_spelling_of_pypi(self):
        self.assertEqual(self.module.canonical('v0.1.0-beta.7'), '0.1.0b7')
        self.assertEqual(self.module.canonical('v0.5.0'), '0.5.0')
        for name in ('0.5.0', 'v0.5', 'v0.5.0 ', 'v0.5.0/../x'):
            with self.subTest(name=name), self.assertRaises(ValueError): self.module.canonical(name)

    def run_main(self, answers, *args):
        """The command with these answers of PyPI in turn: (exit code, output, step summary, step outputs)."""
        answers = iter(answers)
        def fetch(url):
            answer = next(answers)
            if isinstance(answer, Exception): raise answer
            return answer
        summary, output, said = self.dist.parent / 'summary', self.dist.parent / 'output', io.StringIO()
        env = {'GITHUB_STEP_SUMMARY': str(summary), 'GITHUB_OUTPUT': str(output), 'GITHUB_RUN_ID': '77', 'GITHUB_REPOSITORY': 'o/r',
               'GITHUB_SERVER_URL': 'https://github.com', 'RELEASE_COMMIT': 'c' * 40}
        with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
            code = self.module.main(['v1.2.3', str(self.dist), *args], fetch=fetch, sleep=lambda seconds: None, env=env)
        read = lambda path: path.read_text(encoding='utf-8') if path.exists() else ''
        return code, said.getvalue(), read(summary), read(output)

    def test_before_the_upload_only_the_missing_files_are_put_aside(self):
        code, said, summary, output = self.run_main([self.there(sdist='')], '--missing', str(self.todo))
        self.assertEqual(code, 0, said)
        self.assertEqual([p.name for p in self.todo.iterdir()], [SDIST])
        self.assertEqual(output, 'missing=1\n')
        self.assertIn('upload of 1 file', summary)
        self.assertIn(self.sums[SDIST], summary)  # what the owner approves

    def test_a_refusal_puts_nothing_aside(self):
        code, said, _, output = self.run_main([self.there(wheel='a' * 64)], '--missing', str(self.todo))
        self.assertEqual((code, output, self.todo.exists()), (1, '', False), said)

    def test_after_the_upload_it_waits_until_both_files_are_there(self):
        code, said, summary, _ = self.run_main([not_there(), self.there(sdist=''), URLError('x'), self.there()], '--published')
        self.assertEqual(code, 0, said)
        for part in ('v1.2.3', 'c' * 40, 'https://github.com/o/r/actions/runs/77', 'complete', WHEEL, SDIST, *self.sums.values()):
            with self.subTest(part=part): self.assertIn(part, summary)

    def test_after_the_upload_a_missing_half_is_an_error_with_the_next_step(self):
        code, said, summary, _ = self.run_main([self.there(sdist='')] * 100, '--published')
        self.assertEqual(code, 1)
        self.assertIn(SDIST, said)
        self.assertIn('Run workflow', said)
        self.assertNotIn('complete', summary)

    def test_other_content_after_the_upload_is_an_error_at_once(self):
        code, said, _, _ = self.run_main([self.there(wheel='a' * 64)], '--published')  # a second question would find no answer here
        self.assertEqual(code, 1)
        self.assertIn('other content', said)


@unittest.skipUnless(shutil.which('git') and shutil.which('bash') and os.name == 'posix', 'git, bash and a stand-in program are needed')
class Receipt(unittest.TestCase):
    """After the preparation: the release mark on the remote, the draft and the commit of this run agree, or the run is red."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='release-receipt-'); self.addCleanup(temp.cleanup)
        self.root = Path(temp.name); self.repo = self.root / 'repo'
        self.git('init', '-q', '--bare', str(self.root / 'origin.git'), cwd=self.root); self.git('init', '-q', str(self.repo), cwd=self.root)
        self.git('remote', 'add', 'origin', str(self.root / 'origin.git'))
        self.first, self.second = self.commit('one'), self.commit('two')
        (self.root / 'bin').mkdir()
        gh = self.root / 'bin/gh'
        gh.write_text('#!/bin/sh\n[ -n "$DRAFT" ] || { echo "release not found" >&2; exit 1; }\necho "$DRAFT"\n'); gh.chmod(0o755)

    def git(self, *args, cwd=None):
        return subprocess.run(['git', '-c', 'user.name=fixture', '-c', 'user.email=fixture@example.invalid', *args], cwd=cwd or self.repo,
                              check=True, text=True, capture_output=True).stdout.strip()

    def commit(self, text):
        self.git('commit', '-q', '--allow-empty', '-m', text)
        return self.git('rev-parse', 'HEAD')

    def receipt(self, on, draft='true'):
        if on:
            self.git('tag', '-f', '-a', '-m', 'v1.2.3', 'v1.2.3', on)
            self.git('push', '-q', '-f', 'origin', 'v1.2.3')
        env = {**os.environ, 'DRAFT': draft, 'GITHUB_STEP_SUMMARY': str(self.root / 'summary'), 'GITHUB_RUN_ID': '77', 'GITHUB_REPOSITORY': 'o/r',
               'GITHUB_SERVER_URL': 'https://github.com', 'PATH': f'{self.root / "bin"}{os.pathsep}{os.environ["PATH"]}'}
        result = subprocess.run([shutil.which('bash'), str(ROOT / 'scripts/release-receipt'), 'v1.2.3', self.second],
                                cwd=self.repo, env=env, text=True, capture_output=True)
        summary = self.root / 'summary'
        return result, summary.read_text(encoding='utf-8') if summary.exists() else ''

    def test_it_names_commit_version_draft_and_run(self):
        result, summary = self.receipt(self.second)
        self.assertEqual(result.returncode, 0, result.stderr)
        for part in ('v1.2.3', self.second, 'draft, not public', 'https://github.com/o/r/actions/runs/77'): self.assertIn(part, summary)

    def test_a_mark_elsewhere_none_at_all_or_no_draft_is_red(self):
        for on, draft, why in ((None, 'true', 'not on the remote'), (self.first, 'true', self.first), (self.second, 'false', 'public'), (self.second, '', 'no draft')):
            with self.subTest(why=why):
                result, summary = self.receipt(on, draft)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(why, result.stderr)
                self.assertEqual(summary, '')

    def test_the_workflow_ends_with_it(self):
        text = workflow('release.yml')
        self.assertIn('scripts/release-receipt "$RELEASE_TAG" "$(git rev-parse HEAD)"', text)
        self.assertLess(text.index('scripts/publish-release'), text.index('scripts/release-receipt'))


class Runbook(unittest.TestCase):
    def test_it_says_what_to_do_when_a_run_stopped_halfway(self):
        text = (ROOT / 'docs/MAINTAINING.md').read_text(encoding='utf-8')
        part = text.partition('### When a release run stopped halfway')[2].partition('\n### ')[0]
        for case in ('second start', 'cancelled', 'one of the two files', 'other content', 'skipped', 'Re-run'):
            with self.subTest(case=case): self.assertIn(case, part)


if __name__ == '__main__':
    unittest.main()
