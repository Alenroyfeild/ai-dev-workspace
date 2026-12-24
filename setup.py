"""Build the CLI with its checkout resources inside the installed ws package."""
import json
import re
import shutil
import sys
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py

ROOT = Path(__file__).resolve().parent
REPO = 'https://github.com/Alenroyfeild/ai-dev-workspace'
sys.path.insert(0, str(ROOT))  # PEP 517 builds (pip, pipx, python -m build) do not put the source folder on sys.path
from ws.packaging import package_version  # noqa: E402


def kit_files():
    for name in ('template', 'packs', 'skills', 'mcp', 'bin', 'docs', 'kit.json', 'tools.json', 'LICENSE'):
        source = ROOT / name
        for path in source.rglob('*') if source.is_dir() else (source,):
            if path.is_file() and not ({'runtime', '__pycache__', '.git'} & set(path.relative_to(ROOT).parts)):
                if path.suffix not in ('.pyc', '.gif', '.mp4') and path.name != '.DS_Store':  # demo media is GitHub-only
                    yield path.relative_to(ROOT)


class BuildKit(build_py):
    def run(self):
        super().run()
        for relative in kit_files():
            target = Path(self.build_lib) / 'ws' / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / relative, target)

    def get_outputs(self, include_bytecode=1):
        return super().get_outputs(include_bytecode) + [str(Path(self.build_lib) / 'ws' / p) for p in kit_files()]

    def get_source_files(self):
        return super().get_source_files() + [str(p) for p in kit_files()]


setup(name='ai-dev-workspace', version=package_version(json.loads((ROOT / 'kit.json').read_text())['version']),
      description='Local Markdown handoffs for Claude Code and Codex: resume the right Git task with decisions, the next step, and what not to retry.',
      # PyPI cannot resolve repo-relative links, so README links point at the release branch on GitHub.
      long_description=re.sub(r'\]\((?!https?:|#|mailto:)([^)\s]+)\)', lambda m: '](' + REPO + '/blob/main/' + m[1] + ')',
                              (ROOT / 'README.md').read_text(encoding='utf-8')), long_description_content_type='text/markdown',
      url=REPO, license='MIT',
      project_urls={'Documentation': REPO + '/blob/main/docs/OVERVIEW.md', 'Changelog': REPO + '/blob/main/CHANGELOG.md',
                    'Issues': REPO + '/issues', 'Source': REPO, 'Tutorial': REPO + '/blob/main/docs/TUTORIAL.md',
                    'Client verification': REPO + '/blob/main/docs/CLIENT-VERIFICATION.md'},
      keywords='ai coding assistant memory claude-code codex cursor copilot gemini-cli mcp agents context handoff ai-memory agent-skills antigravity session-memory decisions dead-ends markdown guards session-handoff context-loss',
      classifiers=['Development Status :: 4 - Beta', 'Environment :: Console', 'Intended Audience :: Developers',
                   'Operating System :: OS Independent',
                   'Programming Language :: Python :: 3', 'Programming Language :: Python :: 3.9', 'Programming Language :: Python :: 3.12',
                   'Topic :: Software Development'],
      packages=['ws'], python_requires='>=3.9',
      entry_points={'console_scripts': ['ws=ws.cli:main', 'ai-dev-workspace=ws.cli:mcp_main']}, cmdclass={'build_py': BuildKit})
