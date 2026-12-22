import argparse
import contextlib
import importlib.machinery
import importlib.util
import io
import re
import unittest
from unittest import mock

ROOT = __import__('pathlib').Path(__file__).resolve().parents[1]
LOADER = importlib.machinery.SourceFileLoader('release_verify', str(ROOT / 'scripts/release-verify'))
SPEC = importlib.util.spec_from_loader(LOADER.name, LOADER)
verify_script = importlib.util.module_from_spec(SPEC)
LOADER.exec_module(verify_script)
VLOADER = importlib.machinery.SourceFileLoader('make_video', str(ROOT / 'scripts/make-video'))
VSPEC = importlib.util.spec_from_loader(VLOADER.name, VLOADER)
make_video = importlib.util.module_from_spec(VSPEC)
VLOADER.exec_module(make_video)


def badge(version):
    return '[![PyPI version](https://img.shields.io/badge/pypi-v%s-blue)](https://pypi.org/project/ai-dev-workspace/)' % version


class ReleaseVerifyTests(unittest.TestCase):
    def setUp(self):
        self.version = '0.1.0b7'
        self.pypi = {'info': {'version': self.version}}
        self.release = {'tag_name': 'v0.1.0-beta.7', 'draft': False}
        self.registry = {'server': {'name': 'io.github.Alenroyfeild/ai-dev-workspace',
                                    'version': self.version}}
        self.files = {
            'README.md': 'ai-dev-workspace (v0.1.0-beta.7 on PyPI)\nLive-checked on beta.5 (2026-10-22)',
            'llms.txt': 'published 0.1.0b7\nLive-checked on beta.5 (2026-10-22)',
            'llms-full.txt': 'published 0.1.0b7',
        }
        for path in verify_script.PRE_RELEASE_DOCS[len(verify_script.DOCS):]:  # clean docs for the final-version wording check
            self.files[path] = self.files[path.rsplit('/', 1)[-1]] = 'pipx install ai-dev-workspace'
        self.files['README.md'] += '\n' + badge(self.version)
        self.manifests = {
            'kit.json': {'version': '0.1.0-beta.7'},
            'server.json': {'name': 'io.github.Alenroyfeild/ai-dev-workspace', 'version': self.version,
                            'packages': [{'version': self.version}]},
            '.claude-plugin/plugin.json': {'version': '0.1.0-beta.7'},
            '.claude-plugin/marketplace.json': {'plugins': [{'version': '0.1.0-beta.7'}]},
            '.codex-plugin/plugin.json': {'version': '0.1.0-beta.7'},
            '.cursor-plugin/plugin.json': {'version': '0.1.0-beta.7'},
            '.cursor-plugin/marketplace.json': {'plugins': [{'version': '0.1.0-beta.7'}]},
        }

    def verify(self):
        json_by_url = {
            verify_script.PYPI_URL: self.pypi,
            verify_script.RELEASE_URL: self.release,
            verify_script.REGISTRY_URL: self.registry,
        }
        def fetch_json(url):
            return json_by_url[url]
        def fetch_text(url):
            path = url.rsplit('/', 1)[-1]
            return self.files[path]
        def fetch_manifest(path):
            return self.manifests[path]
        return verify_script.verify(self.version, fetch_json=fetch_json, fetch_text=fetch_text,
                                    fetch_manifest=fetch_manifest, video_check=lambda _: (0, 'videos ready'))

    def test_all_release_surfaces_current_and_plugin_labels_informational(self):
        problems, notices = self.verify()
        self.assertEqual(problems, [])
        self.assertTrue(any('plugin live-check label' in item for item in notices))

    def test_each_external_and_repository_surface_reports_stale(self):
        cases = (
            ('PyPI', lambda: self.pypi['info'].update(version='0.1.0b6')),
            ('GitHub Release', lambda: self.release.update(tag_name='v0.1.0-beta.6')),
            ('MCP Registry', lambda: self.registry['server'].update(version='0.1.0b6')),
            ('README.md', lambda: self.files.update({'README.md': 'old version'})),
            ('llms.txt', lambda: self.files.update({'llms.txt': 'old version'})),
            ('llms-full.txt', lambda: self.files.update({'llms-full.txt': 'old version'})),
        )
        for label, mutate in cases:
            with self.subTest(label=label):
                self.setUp()
                mutate()
                problems, _ = self.verify()
                self.assertTrue(any(label in item for item in problems), problems)

    def test_manifest_and_video_failures_are_named(self):
        self.manifests['.cursor-plugin/plugin.json']['version'] = '0.1.0-beta.6'
        self.files['llms-full.txt'] = 'old version'
        json_by_url = {verify_script.PYPI_URL: self.pypi, verify_script.RELEASE_URL: self.release,
                       verify_script.REGISTRY_URL: self.registry}
        problems, _ = verify_script.verify(
            self.version, fetch_json=lambda url: json_by_url[url],
            fetch_text=lambda url: self.files[url.rsplit('/', 1)[-1]],
            fetch_manifest=lambda path: self.manifests[path],
            video_check=lambda _: (1, 'videos.json latest is old'),
        )
        self.assertTrue(any('.cursor-plugin/plugin.json' in item for item in problems), problems)
        self.assertTrue(any('llms-full.txt' in item for item in problems), problems)
        self.assertTrue(any('videos.json' in item for item in problems), problems)

    def test_every_manifest_path_is_checked(self):
        for path in verify_script.MANIFESTS:
            with self.subTest(path=path):
                self.setUp()
                def stale_version(data):
                    if isinstance(data, dict):
                        for key, value in data.items():
                            if key == 'version':
                                data[key] = 'old-version'
                                return True
                            if stale_version(value):
                                return True
                    elif isinstance(data, list):
                        for value in data:
                            if stale_version(value):
                                return True
                    return False
                self.assertTrue(stale_version(self.manifests[path]))
                problems, _ = self.verify()
                self.assertTrue(any(path in item for item in problems), problems)

    def test_unavailable_surface_is_reported_without_stopping_other_checks(self):
        def fetch_json(url):
            if url == verify_script.RELEASE_URL:
                raise OSError('offline')
            return {verify_script.PYPI_URL: self.pypi,
                    verify_script.REGISTRY_URL: self.registry}[url]
        problems, _ = verify_script.verify(
            self.version, fetch_json=fetch_json,
            fetch_text=lambda url: self.files[url.rsplit('/', 1)[-1]],
            fetch_manifest=lambda path: self.manifests[path],
            video_check=lambda _: (0, 'videos ready'),
        )
        self.assertEqual(len(problems), 1)
        self.assertIn('GitHub Release: unable to verify (offline)', problems[0])

    def test_server_json_name_must_match_registry_name_case_sensitively(self):
        self.manifests['server.json']['name'] = 'io.github.alenroyfeild/ai-dev-workspace'
        problems, _ = self.verify()
        self.assertIn('server.json: name is io.github.alenroyfeild/ai-dev-workspace, expected '
                      'io.github.Alenroyfeild/ai-dev-workspace', problems)
        del self.manifests['server.json']['name']
        problems, _ = self.verify()
        self.assertTrue(any(item.startswith('server.json: name is None') for item in problems), problems)

    def run_main_videos(self, data, linked_block=None):
        block = make_video.links_block(data) if linked_block is None else linked_block
        page = make_video.START + '\n' + block + make_video.END
        fetched = []
        def fetch_manifest(path):
            fetched.append(path)
            return data if path == 'docs/video/videos.json' else self.manifests[path]
        def fetch_text(url):
            self.assertTrue(url.startswith(verify_script.RAW), url)
            name = url[len(verify_script.RAW):]
            return (page + self.files[name] if name in make_video.LINKED and name in self.files
                    else page if name in make_video.LINKED else self.files[name])
        json_by_url = {verify_script.PYPI_URL: self.pypi, verify_script.RELEASE_URL: self.release,
                       verify_script.REGISTRY_URL: self.registry}
        problems, _ = verify_script.verify(self.version, fetch_json=lambda url: json_by_url[url],
                                           fetch_text=fetch_text, fetch_manifest=fetch_manifest)
        return problems, fetched

    def test_videos_are_checked_from_mains_file_not_the_local_checkout(self):
        data = {'latest': self.version, 'releases': {self.version: {'explainer': 'https://youtu.be/AAAAAAAAAAA'}}}
        problems, fetched = self.run_main_videos(data)
        self.assertEqual(problems, [])
        self.assertIn('docs/video/videos.json', fetched)

    def test_videos_older_than_the_release_are_information_only(self):
        data = {'latest': '0.1.0b6', 'releases': {'0.1.0b6': {'explainer': 'https://youtu.be/AAAAAAAAAAA'}}}
        json_by_url = {verify_script.PYPI_URL: self.pypi, verify_script.RELEASE_URL: self.release,
                       verify_script.REGISTRY_URL: self.registry}
        block = make_video.START + '\n' + make_video.links_block(data) + make_video.END
        def fetch_text(url):
            name = url.rsplit('/', 1)[-1]
            if url.startswith(verify_script.RAW) and url[len(verify_script.RAW):] in make_video.LINKED:
                return block + self.files.get(name, '')
            return self.files[name]
        problems, notices = verify_script.verify(
            self.version, fetch_json=lambda url: json_by_url[url], fetch_text=fetch_text,
            fetch_manifest=lambda path: data if path == 'docs/video/videos.json' else self.manifests[path])
        self.assertEqual(problems, [])
        self.assertIn('newest videos: 0.1.0b6', notices)

    def test_stale_main_videos_are_reported(self):
        data = {'latest': self.version, 'releases': {self.version: {'explainer': 'https://youtu.be/AAAAAAAAAAA'}}}
        problems, _ = self.run_main_videos(data, linked_block='old block\n')
        self.assertTrue(any('video links are stale' in item for item in problems), problems)


class BadgeTests(ReleaseVerifyTests):
    """0.4.1 was out while the dynamic PyPI badge still showed v0.4.0 from a six-hour cache."""

    def test_readme_badge_must_name_the_release(self):
        current = self.files['README.md']
        dynamic = '[![PyPI version](https://img.shields.io/pypi/v/ai-dev-workspace)](https://pypi.org/)'
        for wrong in (badge('0.1.0b6'), dynamic, ''):
            with self.subTest(badge=wrong):
                self.files['README.md'] = current.replace(badge(self.version), wrong)
                problems, _ = self.verify()
                self.assertEqual(problems, ['README.md: version badge does not name ' + self.version +
                                            ' (expected https://img.shields.io/badge/pypi-v' + self.version + '-blue)'])


class CommandTests(unittest.TestCase):
    def main(self, argv, results, release=None):
        """Run main() with a fake clock; results is one stale list per check."""
        calls, sleeps, out = [], [], io.StringIO()
        def check(version):
            calls.append(version)
            return results[min(len(calls), len(results)) - 1], []
        def fetch_json(url):
            self.assertEqual(url, verify_script.RELEASE_URL)
            if isinstance(release, Exception):
                raise release
            return {'tag_name': release}
        with contextlib.redirect_stdout(out):
            code = verify_script.main(argv, check=check, fetch_json=fetch_json, sleep=sleeps.append,
                                      clock=lambda: sum(sleeps))
        return code, calls, sleeps, out.getvalue()

    def test_without_a_version_the_latest_github_release_is_used_and_named(self):
        for tag, version in (('v0.4.1', '0.4.1'), ('v0.1.0-beta.7', '0.1.0b7')):
            code, calls, _, out = self.main([], [[]], release=tag)
            self.assertEqual((code, calls), (0, [version]))
            self.assertIn('latest GitHub release ' + tag, out)

    def test_an_unreadable_latest_release_is_not_current(self):
        for release in (OSError('offline'), None):
            code, calls, _, out = self.main([], [[]], release=release)
            self.assertEqual((code, calls), (1, []))
            self.assertIn('could not check', out)

    def test_wait_repeats_until_current(self):
        code, calls, sleeps, out = self.main(['0.4.1', '--wait', '30m'], [['old'], ['old'], []])
        self.assertEqual((code, len(calls), sleeps), (0, 3, [300, 300]))
        self.assertIn('current for 0.4.1', out)

    def test_wait_gives_up_when_the_time_is_over(self):
        code, calls, sleeps, out = self.main(['0.4.1', '--wait', '12m'], [['old']])
        self.assertEqual((code, len(calls), sleeps), (1, 4, [300, 300, 120]))
        self.assertIn('stale: old', out)

    def test_wait_takes_seconds_minutes_or_hours(self):
        self.assertEqual([verify_script.parse_wait(t) for t in ('45s', '30m', '1h')], [45, 1800, 3600])
        for bad in ('30', 'm', '-1m', '1d'):
            with self.subTest(bad=bad), self.assertRaises(argparse.ArgumentTypeError):
                verify_script.parse_wait(bad)


class ApiTokenTests(unittest.TestCase):
    def sent(self, url, token):
        seen = []

        def opened(request, timeout):
            seen.append(request)
            return io.BytesIO(b'{}')
        with mock.patch.object(verify_script, 'urlopen', opened), mock.patch.dict('os.environ', GH_TOKEN=token):
            verify_script.fetch_json(url)
        return seen[0]

    def test_the_token_goes_to_the_github_api_only(self):
        request = self.sent(verify_script.RELEASE_URL, 'synthetic')
        self.assertEqual(request.unredirected_hdrs.get('Authorization'), 'Bearer synthetic')
        self.assertNotIn('Authorization', request.headers)  # a redirect does not carry it on
        for url in (verify_script.PYPI_URL, verify_script.REGISTRY_URL, verify_script.RAW + 'kit.json',
                    'https://api.github.com.example.org/x', verify_script.RELEASE_URL.replace('https:', 'http:')):
            with self.subTest(url=url):
                self.assertFalse(self.sent(url, 'synthetic').has_header('Authorization'))

    def test_no_token_means_an_anonymous_call(self):
        self.assertFalse(self.sent(verify_script.RELEASE_URL, '').has_header('Authorization'))


class WatchWorkflowTests(unittest.TestCase):
    def test_watch_workflow_only_reads(self):
        text = (ROOT / '.github/workflows/release-watch.yml').read_text(encoding='utf-8')
        self.assertIn('permissions:\n  contents: read\n', text)
        self.assertEqual(text.count('permissions:'), 1)
        self.assertNotIn('write', text)
        self.assertNotIn('secrets.', text)
        self.assertEqual(text.count('github.token'), 1)  # the job's own token; the permissions above keep it read-only
        self.assertIn("if: github.repository == 'Alenroyfeild/ai-dev-workspace'", text)
        for needed in ('release:', 'published', 'schedule:', 'workflow_dispatch', 'concurrency:',
                       'timeout-minutes:', 'scripts/release-verify', '--wait', 'persist-credentials: false'):
            self.assertIn(needed, text)
        uses = re.findall(r'uses: (\S+)', text)
        self.assertTrue(uses)
        for action in uses:
            self.assertRegex(action, r'@[0-9a-f]{40}$')


class FinalReleaseVerifyTests(ReleaseVerifyTests):
    """The same surface checks hold for a non-beta version such as 0.2.0 (tag v0.2.0, PyPI 0.2.0)."""

    def setUp(self):
        super().setUp()
        import json
        old_tag, old_pypi, new = '0.1.0-beta.7', '0.1.0b7', '0.2.0'
        swap = lambda value: json.loads(json.dumps(value).replace(old_tag, new).replace(old_pypi, new))
        self.version = new
        self.pypi, self.release, self.registry = swap(self.pypi), swap(self.release), swap(self.registry)
        self.manifests = swap(self.manifests)
        self.files = {name: text.replace(old_tag, new).replace(old_pypi, new) for name, text in self.files.items()}
        self.assertEqual(self.release['tag_name'], 'v0.2.0')

    def test_tag_versions_for_final_and_beta_forms(self):
        convert = verify_script.pypi_to_tag_version
        self.assertEqual(convert('0.2.0'), '0.2.0')
        self.assertEqual(convert('1.10.3'), '1.10.3')
        self.assertEqual(convert('0.1.0b7'), '0.1.0-beta.7')
        self.assertEqual(convert('0.2.0b1'), '0.2.0-beta.1')
        for bad in ('0.2', '0.2.0rc1', '0.2.0.dev1', 'v0.2.0', '0.2.0-beta.1', '0.2.0.post1', '', 'latest'):
            with self.subTest(version=bad), self.assertRaises(ValueError):
                convert(bad)

    def test_final_version_live_check_labels_are_informational(self):
        self.files['README.md'] += '\nLive-checked on 0.2.0 (2026-11-20)'
        problems, notices = self.verify()
        self.assertEqual(problems, [])
        self.assertTrue(any('0.2.0 (2026-11-20)' in item for item in notices), notices)

    def test_beta_tag_does_not_satisfy_a_final_release(self):
        self.release.update(tag_name='v0.1.0-beta.7')
        problems, _ = self.verify()
        self.assertTrue(any('GitHub Release' in item for item in problems), problems)
        self.setUp()
        self.files['README.md'] = 'ai-dev-workspace (v0.1.0-beta.7 on PyPI)'
        problems, _ = self.verify()
        self.assertTrue(any('README.md' in item for item in problems), problems)



class FinalReleaseWordingTests(ReleaseVerifyTests):
    """After 0.2.0, main still said 'public beta' and '--pre'; a final version must fail on that."""

    def setUp(self):
        super().setUp()
        self.version = '0.2.0'
        self.pypi = {'info': {'version': '0.2.0'}}
        self.release = {'tag_name': 'v0.2.0', 'draft': False}
        self.registry['server']['version'] = '0.2.0'
        self.files = {
            'README.md': badge('0.2.0') + '\nai-dev-workspace (v0.2.0 on PyPI)\npipx install ai-dev-workspace',
            'llms.txt': 'published 0.2.0', 'llms-full.txt': 'published 0.2.0',
            'ROADMAP.md': 'The pre-1.0 tool is usable.', 'SETUP.md': 'pipx install ai-dev-workspace',
            'TUTORIAL.md': 'pipx install ai-dev-workspace', 'share-memory-claude-code-codex.md': 'pipx install ai-dev-workspace',
        }
        for path in verify_script.PRE_RELEASE_DOCS[len(verify_script.DOCS):]:
            self.files[path] = 'pipx install ai-dev-workspace'
        for path, data in self.manifests.items():
            if 'plugins' in data: data['plugins'][0]['version'] = '0.2.0'
            else: data['version'] = '0.2.0'
        self.manifests['server.json']['packages'][0]['version'] = '0.2.0'

    def test_all_release_surfaces_current_and_plugin_labels_informational(self):
        problems, _ = self.verify()
        self.assertEqual(problems, [])

    def test_each_external_and_repository_surface_reports_stale(self):
        pass  # covered for beta versions by the parent class

    def test_pre_release_wording_on_main_is_stale_for_a_final_version(self):
        self.files['ROADMAP.md'] = 'The beta is usable.\n## Available in the beta'
        self.files['SETUP.md'] = "pipx install ai-dev-workspace --pip-args='--pre'"
        self.files['TUTORIAL.md'] = 'pipx install ai-dev-workspace --pip-args="--pre"'
        problems, _ = self.verify()
        self.assertTrue(any(p.startswith('docs/TUTORIAL.md: still says') for p in problems), problems)
        self.assertTrue(any(p.startswith('docs/ROADMAP.md: still says "in the beta"') for p in problems), problems)
        self.assertTrue(any(p.startswith('docs/SETUP.md: still says "--pip-args=\'--pre') for p in problems), problems)

    def test_beta_versions_skip_the_wording_check(self):
        self.version = '0.3.0b1'
        self.files['ROADMAP.md'] = 'public beta'
        problems, _ = self.verify()
        self.assertFalse(any('pre-release' in p or 'public beta' in p for p in problems))


if __name__ == '__main__':
    unittest.main()
