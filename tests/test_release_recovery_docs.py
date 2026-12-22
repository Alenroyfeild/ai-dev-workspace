"""Publication recovery should cover every documentation surface that asserts a release."""
import re
import tempfile
import unittest
from pathlib import Path

from test_published_docs import PUBLISHED_VERSION
from ws import packaging


ROOT = Path(__file__).resolve().parents[1]


def claim_paths(root, version):
    canonical = packaging.package_version(version)
    number = rf'(?:{re.escape(version)}|{re.escape(canonical)})(?![\w.-])'
    claims = re.compile(
        rf'\b(?:published|released(?: in)?|latest(?: stable)?(?: release)?)[ :—-]+v?{number}'
        rf'|\bv?{number}\s+(?:on PyPI|is published|release coverage)'
        rf'|^##\s+v?{number}\s+\((?:released|\d{{4}}-\d{{2}}-\d{{2}})'
        rf'|pypi\.org/project/ai-dev-workspace/{number}/',
        re.IGNORECASE | re.MULTILINE,
    )
    paths = [*root.glob('*.md'), *root.glob('llms*.txt'), *(root / 'docs').rglob('*.md')]
    found = {p.relative_to(root).as_posix() for p in paths if claims.search(p.read_text(encoding='utf-8'))}
    marker = root / 'tests/test_published_docs.py'
    if marker.is_file() and re.search(r'^PUBLISHED_VERSION\s*=', marker.read_text(encoding='utf-8'), re.MULTILINE):
        found.add(marker.relative_to(root).as_posix())
    return found


def recovery_section(text):
    return text.split('**If PyPI failed or was delayed:**', 1)[1].split('\n**Landing:', 1)[0]


def uncovered_claims(root, version):
    recovery = recovery_section((root / 'docs/MAINTAINING.md').read_text(encoding='utf-8'))
    covered = set(re.findall(r'\x60([^\x60\n]+)\x60', recovery))
    return sorted(claim_paths(root, version) - covered)


class FailedUploadRecoveryTests(unittest.TestCase):
    def test_recovery_covers_every_surface_with_a_published_claim(self):
        self.assertEqual(uncovered_claims(ROOT, PUBLISHED_VERSION), [])
        recovery = recovery_section((ROOT / 'docs/MAINTAINING.md').read_text(encoding='utf-8'))
        for marker in ('Released in', 'Unreleased', 'in release candidate'):
            self.assertIn(marker, recovery)

    def test_discovers_claim_in_a_new_doc_but_not_an_rc_heading(self):
        with tempfile.TemporaryDirectory() as location:
            root = Path(location)
            docs = root / 'docs'
            docs.mkdir()
            (docs / 'MAINTAINING.md').write_text('12. **If PyPI failed or was delayed:** check the docs.\n',
                                                  encoding='utf-8')
            (docs / 'new-surface.md').write_text('## Released in 9.1.0\n', encoding='utf-8')
            (docs / 'only-candidate.md').write_text('## 9.1.0 (in release candidate)\n', encoding='utf-8')
            self.assertEqual(uncovered_claims(root, '9.1.0'), ['docs/new-surface.md'])
