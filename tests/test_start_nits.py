import unittest
import test_start
from ws import setup


class StartNitsTests(unittest.TestCase):
    setUp = test_start.StartTests.setUp
    start = test_start.StartTests.start

    def test_workspace_root_flag_refusal_names_the_flag(self):
        from ws import cli
        import contextlib, io
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = cli.main(['--workspace-root', '.', 'start', '--dry-run'])
        self.assertNotEqual(code, 0)
        self.assertIn('ws start does not take --workspace-root; run it again without the flag', err.getvalue())
        self.assertNotIn('Run ws start inside the code repo', err.getvalue())

    def test_add_assistants_hint_only_for_implicit_narrow_selection(self):
        self.assertEqual(self.start('--yes','--assistants','claude')[0],0)
        code,out,err=self.start('--yes')
        self.assertEqual(code,0,err)
        self.assertIn('To add assistants',out)
        for args in (('--assistants','claude'),('--assistants','claude,codex'),()):
            code,out,err=self.start('--yes',*args)
            self.assertEqual(code,0,err)
            self.assertNotIn('To add assistants',out)

    def test_empty_selection_lists_only_repo_wiring_assistants(self):
        code,_,err=self.start('--yes','--assistants','')
        self.assertEqual(code,2)
        self.assertIn('valid: '+', '.join(n for n in setup.assistant_names() if n != 'ollama'),err)
        self.assertNotIn('ollama',err.lower())
