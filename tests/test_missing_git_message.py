"""An ordinary setup error explains how to find Git."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class MissingGitMessageTests(unittest.TestCase):
    @unittest.skipIf(os.name == "nt", "Windows executable search is not confined to PATH")
    def test_git_missing_from_path_names_the_next_action(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo, home, path = (base / name for name in ("repo", "home", "empty-path"))
            for folder in (repo, home, path):
                folder.mkdir()
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "WS_ROOT"}
            env.update(HOME=str(home), USERPROFILE=str(home), PATH=str(path), WS_OFFLINE="1")
            result = subprocess.run([sys.executable, str(root / "bin" / "ws"), "start", "--dry-run"],
                                    cwd=repo, env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 2)
            self.assertIn("git --version", result.stderr)
            self.assertIn("installed and available on PATH", result.stderr)
            self.assertIn("retry ws start", result.stderr)


if __name__ == "__main__":
    unittest.main()
