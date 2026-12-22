import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from ws import cli, core


class TaskWrongIdTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve() / 'w'
        core.init(self.root, 'demo')

    def run_ws(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(['--workspace-root', str(self.root), *args])
        return code or 0, out.getvalue() + err.getvalue()

    def test_new_task_gets_its_own_id_from_a_template_with_a_fixed_id(self):
        template = self.root / 'vault/Templates/Task.md'
        template.write_text(template.read_text(encoding='utf-8').replace('id: {{id}}', 'id: TASK-ID'), encoding='utf-8')
        core.task_new(self.root, 'DEMO-1', 'Synthetic task')
        self.assertEqual(core.task_read(self.root, 'DEMO-1', ['Next action'])['meta']['id'], 'DEMO-1')
        self.assertEqual(core.validate(self.root)['errors'], [])

    def test_one_record_with_a_wrong_id_does_not_break_the_brief(self):
        core.task_new(self.root, 'DEMO-1', 'Good task'); core.task_new(self.root, 'DEMO-2', 'Copied task')
        path = self.root / 'vault/Tasks/DEMO-2.md'
        path.write_text(path.read_text(encoding='utf-8').replace('id: DEMO-2', 'id: TASK-ID'), encoding='utf-8')
        self.assertEqual(self.run_ws('claim', 'DEMO-1')[0], 0)
        code, text = self.run_ws('brief')
        self.assertEqual(code, 0, text)
        self.assertIn('DEMO-1', text)
        self.assertIn('DEMO-2.md: id must equal the file name', core.validate(self.root)['errors'])


if __name__ == '__main__':
    unittest.main()
