import ast
import unittest
from pathlib import Path

from tests.test_published_docs import PUBLISHED_CANONICAL

ROOT = Path(__file__).resolve().parents[1]
GUIDES = ('share-memory-claude-code-codex.md', 'keep-decisions-without-background-ai.md',
          'stop-retrying-failed-approaches.md', 'keep-the-next-step-through-compaction.md',
          'claude-code-forgot-after-compact.md')


class DiscoverabilityTests(unittest.TestCase):
    def metadata(self):
        tree = ast.parse((ROOT / 'setup.py').read_text(encoding='utf-8'))
        call = next(n for n in ast.walk(tree) if isinstance(n, ast.Call)
                    and isinstance(n.func, ast.Name) and n.func.id == 'setup')
        return {kw.arg: kw.value for kw in call.keywords}

    def test_search_metadata_names_memory_skills_and_secondary_client(self):
        words = set(ast.literal_eval(self.metadata()['keywords']).split())
        self.assertTrue({'ai-memory', 'agent-skills', 'antigravity', 'session-handoff', 'context-loss'} <= words)
        urls = self.metadata()['project_urls']
        labels = {ast.literal_eval(key) for key in urls.keys}
        self.assertTrue({'Tutorial', 'Client verification'} <= labels)

    def test_restart_guide_title_names_saved_decisions(self):
        title = (ROOT / 'docs/guides/keep-decisions-without-background-ai.md').read_text(encoding='utf-8').splitlines()[0]
        self.assertEqual(title, '# Claude Code lost context after a restart: how to keep saved decisions between sessions without a background AI')

    def test_quick_start_explains_missing_cli_passing_check_and_manual_recovery(self):
        quick = (ROOT / 'README.md').read_text(encoding='utf-8').split('## Quick start', 1)[1].split('\n## ', 1)[0]
        setup = (ROOT / 'docs/SETUP.md').read_text(encoding='utf-8')
        tutorial = (ROOT / 'docs/TUTORIAL.md').read_text(encoding='utf-8')
        self.assertIn('**configured (CLI not found)** means that this assistant is not installed here yet; until then, type the `ws` commands yourself.', quick)
        self.assertIn('**configured (CLI not found)** means that this assistant is not installed here yet; your notes work without it.', setup)
        self.assertIn('A pass means `review`, not done.', quick)
        self.assertIn('A passing check marks the task ready for review (`review`), not finished. Continue the saved next step; mark done only when finished.', tutorial)
        self.assertIn('Without an assistant, run `ws brief` in a terminal in the project.', quick)
        self.assertIn('To see it work without an assistant, open a new terminal in the project and run `ws brief`.', tutorial)

    def test_both_summaries_state_release_channels_and_runtime_limits(self):
        for name in ('llms.txt', 'llms-full.txt'):
            with self.subTest(file=name):
                text = (ROOT / name).read_text(encoding='utf-8')
                for value in (PUBLISHED_CANONICAL, '## Stable', '## Preview', '## Coming next',
                              'pipx install ai-dev-workspace', 'ws start', 'fixture-tested',
                              'best-effort', 'not a security boundary'):
                    self.assertIn(value, text)
                self.assertNotIn('5/5 runs', text)

    def test_released_guides_use_main_links_instead_of_dev_paths(self):
        for name in ('llms.txt', 'llms-full.txt'):
            text = (ROOT / name).read_text(encoding='utf-8')
            for guide in GUIDES:
                self.assertTrue((ROOT / 'docs/guides' / guide).is_file())
                self.assertIn('/blob/main/docs/guides/' + guide, text)
                self.assertNotIn('/blob/dev/docs/guides/' + guide, text)
