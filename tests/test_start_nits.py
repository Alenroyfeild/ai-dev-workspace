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


class SetupHonestStatusTests(unittest.TestCase):
    setUp = test_start.StartTests.setUp
    start = test_start.StartTests.start

    def no_cli(self):
        from unittest import mock
        real = __import__('shutil').which
        patch = mock.patch('ws.core.shutil.which', side_effect=lambda name, *a, **k: None if name in ('claude', 'codex') else real(name, *a, **k))
        patch.start(); self.addCleanup(patch.stop)

    def test_config_without_executable_is_configured_never_connected(self):
        from ws import cli, core
        self.no_cli()
        code, out, err = self.start('--yes')
        self.assertEqual(code, 0, err)
        self.assertIn('Codex: configured', out); self.assertIn('Claude: configured (CLI not found)', out)
        self.assertNotIn('connected', out.replace('not connected', ''))
        first = cli.text_doctor(core.doctor(core.find_root())).splitlines()[0]
        self.assertTrue(first.startswith('OK: workspace valid'), first)
        self.assertNotIn('connected', first); self.assertIn('Claude configured (CLI not found)', first)
        self.assertIn('Codex configured (CLI not found)', first)

    def test_claude_only_output_never_mentions_codex(self):
        code, out, err = self.start('--yes', '--assistants', 'claude')
        self.assertEqual(code, 0, err)
        self.assertNotIn('Codex', out); self.assertIn('Open this repo in Claude as usual', out)
        from ws import cli, core
        self.assertNotIn('Codex', cli.text_doctor(core.doctor(core.find_root())).splitlines()[0])

    def test_codex_only_output_never_asks_to_open_claude(self):
        code, out, err = self.start('--yes', '--assistants', 'codex')
        self.assertEqual(code, 0, err)
        self.assertNotIn('Claude', out); self.assertIn('Open this repo in Codex, trust the folder, type /hooks once, look at the entries and approve only the ones that start ws', out)

    def test_doctor_json_keeps_every_existing_key_and_adds_cli_found(self):
        from ws import core
        self.no_cli()
        self.assertEqual(self.start('--yes')[0], 0)
        report = core.doctor(core.find_root())
        for key in ('core', 'workspace', 'valid', 'configured_clients', 'codex_manual_pending', 'routes', 'protocol_checks', 'stale_hooks'):
            self.assertIn(key, report)
        self.assertIs(report['configured_clients']['codex'], True)
        self.assertEqual(report['cli_found'], {'claude': False, 'codex': False})
