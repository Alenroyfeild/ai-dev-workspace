"""The registry workflow can publish: started by hand only, for a checked tag, with one right and a pinned tool."""
import importlib.machinery
import importlib.util
import json
import re
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / '.github/workflows/mcp-registry.yml'
SCRIPT = ROOT / 'scripts/verify-registry-entry'


def load():
    loader = importlib.machinery.SourceFileLoader('verify_registry_entry', str(SCRIPT))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


class RegistryWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding='utf-8')
        self.check, self.publish = self.text.split('\n  check:\n', 1)[1].split('\n  publish:\n', 1)

    def test_only_by_hand_from_main_and_without_secrets(self):
        trigger = self.text.split('\npermissions:', 1)[0]
        self.assertRegex(trigger, r'(?m)^on:\n  workflow_dispatch:\n    inputs:\n      tag:$')
        self.assertEqual(re.findall(r'(?m)^  (\w+):$', trigger), ['workflow_dispatch'])
        self.assertIn("if: github.ref == 'refs/heads/main'", self.check)
        self.assertIn('needs: check', self.publish)
        self.assertRegex(self.publish, r'(?m)^    environment: pypi\b')  # the environment with a required reviewer
        self.assertNotRegex(self.text, r'(?i)\bsecrets\s*[.\[]|github\.token|GITHUB_TOKEN')

    def test_the_publishing_job_has_one_right_and_runs_no_code_of_the_tag(self):
        self.assertRegex(self.text, r'(?m)^permissions:\n  contents: read\njobs:$')
        self.assertNotIn('permissions:', self.check)
        self.assertEqual(re.findall(r'(?m)^      ([\w-]+): (?:write|read)\b', self.publish), ['id-token'])
        self.assertNotIn('actions/checkout', self.publish)
        self.assertNotRegex(self.publish, r'\bpython|scripts/')

    def test_actions_and_tool_are_pinned_and_the_tag_reaches_the_shell_as_a_variable(self):
        for action in re.findall(r'(?m)^\s*(?:-\s*)?uses:\s*([^\s#]+)', self.text): self.assertRegex(action, r'@[0-9a-f]{40}$')
        self.assertRegex(self.publish, r'releases/download/v\d+\.\d+\.\d+/mcp-publisher_linux_amd64\.tar\.gz\n')
        self.assertRegex(self.publish, r'PUBLISHER_SHA256: [0-9a-f]{64}\n')
        steps = ['curl --fail', 'sha256sum --check --strict', 'tar -xzf', 'validate entry', 'login github-oidc', 'publish entry']
        self.assertEqual(sorted(steps, key=self.publish.index), steps)
        for block in re.findall(r'(?m)^        run: \|\n((?:          .*\n?)+)', self.text):
            self.assertTrue(block.startswith('          set -euo pipefail\n'))
            self.assertNotIn('${{', block)

    def test_the_tag_is_checked_before_its_server_json_is_handed_over(self):
        order = ['[[ "$RELEASE_TAG" =~ ^v', 'git rev-parse --verify', 'git merge-base --is-ancestor "$commit" origin/main', 'git archive',
                 'scripts/verify-publish-tag', 'scripts/verify-registry-entry', 'actions/upload-artifact']
        self.assertEqual(sorted(order, key=self.check.index), order)


class RegistryEntryTests(unittest.TestCase):
    def setUp(self):
        self.module, self.temp = load(), tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'server.json'
        self.entry = json.loads((ROOT / 'server.json').read_text(encoding='utf-8'))
        self.version = self.entry['version']
        self.info = {'version': self.version, 'description': (ROOT / 'README.md').read_text(encoding='utf-8')}

    def verify(self, entry=None, tag=None, info=None, error=None):
        self.path.write_text(json.dumps(entry or self.entry), encoding='utf-8')
        def fetch(url):
            self.assertEqual(url, f'https://pypi.org/pypi/ai-dev-workspace/{self.version}/json')
            if error: raise error
            return {'info': info or self.info}
        return self.module.verify(tag or 'v' + self.version, self.path, fetch)

    def test_this_repository_is_accepted(self):
        self.assertEqual(self.verify(), self.version)

    def test_another_name_version_or_package_is_refused(self):
        package = self.entry['packages'][0]
        for change in ({'name': 'io.github.alenroyfeild/ai-dev-workspace'}, {'name': 'io.github.other/ai-dev-workspace'}, {'version': '9.9.9'}, {'packages': []},
                       {'packages': [package, package]}, {'packages': [dict(package, identifier='other')]}, {'packages': [dict(package, registryType='npm')]},
                       {'packages': [dict(package, version='9.9.9')]}, {'packages': None}):
            with self.subTest(change=change), self.assertRaises(ValueError): self.verify(dict(self.entry, **change))
        for tag in (self.version, 'v9.9.9', f'v{self.version}-beta.1', f'v{self.version}\n', f'v{self.version};x'):
            with self.subTest(tag=tag), self.assertRaises(ValueError): self.verify(tag=tag)

    def test_a_version_that_pypi_does_not_have_or_cannot_prove_is_refused(self):
        with self.assertRaisesRegex(ValueError, 'publish there first'): self.verify(error=HTTPError('u', 404, 'no', None, None))
        with self.assertRaisesRegex(ValueError, 'PyPI answered 503; try again'): self.verify(error=HTTPError('u', 503, 'no', None, None))
        with self.assertRaisesRegex(ValueError, 'try again'): self.verify(error=OSError('offline'))
        with self.assertRaisesRegex(ValueError, 'not ' + re.escape(self.version)): self.verify(info=dict(self.info, version='9.9.9'))
        for text in ('no name here', 'mcp-name: io.github.Alenroyfeild/ai-dev-workspace-2 ', 'mcp-name: io.github.alenroyfeild/ai-dev-workspace '):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, 'mcp-name'): self.verify(info=dict(self.info, description=text))


    def test_the_whole_entry_is_compared_because_it_can_never_be_changed(self):
        entry = json.loads((ROOT / 'server.json').read_text(encoding='utf-8')); version = entry['version']
        page = {'info': {'version': version, 'description': 'mcp-name: io.github.Alenroyfeild/ai-dev-workspace -->'}}
        def verify(change):
            other = json.loads(json.dumps(entry)); change(other)
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / 'server.json'; path.write_text(json.dumps(other), encoding='utf-8')
                return load().verify('v' + version, path, fetch=lambda url: page)
        self.assertEqual(verify(lambda e: e.update(title='Another title', description='Another sentence.')), version)  # free text
        package = lambda e: e['packages'][0]
        wrong = {
            'another package index': lambda e: package(e).update(registryBaseUrl='https://example.invalid'),
            'no package index': lambda e: package(e).pop('registryBaseUrl'),
            'arguments for the program': lambda e: package(e).update(packageArguments=[{'type': 'positional', 'value': 'x'}]),
            'another transport': lambda e: package(e).update(transport={'type': 'sse', 'url': 'https://example.invalid'}),
            'another runtime': lambda e: package(e).update(runtimeHint='npx'),
            'a remote server': lambda e: e.update(remotes=[{'type': 'sse', 'url': 'https://example.invalid'}]),
            'a field in other letters': lambda e: e.update(Packages=[]),
            'another repository': lambda e: e['repository'].update(url='https://example.invalid'),
            'another home page': lambda e: e.update(websiteUrl='https://example.invalid'),
            'a schema from elsewhere': lambda e: e.update({'$schema': 'https://example.invalid/server.schema.json'}),
            'a title that is no text': lambda e: e.update(title=['x']),
            'no description': lambda e: e.pop('description')}
        for name, change in wrong.items():
            with self.subTest(name), self.assertRaisesRegex(ValueError, r'^server\.json '): verify(change)

if __name__ == '__main__':
    unittest.main()
