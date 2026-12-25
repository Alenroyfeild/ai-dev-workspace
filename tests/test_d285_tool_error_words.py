from test_ws import Base
from testutil import run_ws
import importlib.util
from pathlib import Path

# Load this checkout's tool implementation even when the environment has
# an unrelated installed package also named mcp.
spec = importlib.util.spec_from_file_location('ws_tool_server_for_test', Path(__file__).resolve().parents[1] / 'mcp/server.py')
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)


class ToolErrorWordsTests(Base):
    def answer(self, name, **arguments):
        result = server.handle(self.root, {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                               'params': {'name': name, 'arguments': arguments}})['result']
        self.assertTrue(result['isError'])
        return result['content'][0]['text']

    def test_checkpoint_status_and_next_name_tool_arguments(self):
        self.assertIn('Choose a status (CLI: --status): backlog, ready, in_progress, review, blocked, or done.',
                      self.answer('checkpoint', id='T-1', status='bogus', next='A test'))
        self.assertIn('Save the next action: next (CLI: --next "<exact next step>"). Example: --next "Add the refund test". You can omit it for status done.',
                      self.answer('checkpoint', id='T-1', status='in_progress'))

    def test_missing_task_has_tool_lookup(self):
        text = self.answer('read_task', id='MISSING')
        self.assertIn('Task MISSING was not found.', text)
        self.assertIn('find_task', text)

    def test_no_selected_task_has_tool_lookup_and_arguments(self):
        text = self.answer('remember', text='Use cents.')
        self.assertIn('No task selected for this save.', text)
        self.assertIn('find_task', text)
        self.assertIn('task (remember)', text)

    def test_a_terminal_names_no_tools_of_the_assistant(self):
        for args in (('claim', 'MISSING'), ('remember', 'Use cents.')):
            said = run_ws('--workspace-root', str(self.root), *args); self.assertEqual(said.returncode, 2)
            self.assertNotIn('find_task', said.stderr); self.assertIn('ws task list', said.stderr)
