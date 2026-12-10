import importlib.util
import hashlib
import json
import unittest
from pathlib import Path
from ws import core
from test_ws import Base


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('workspace_mcp', ROOT / 'mcp' / 'server.py')
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)


class McpDescriptionTests(Base):
    def setUp(self):
        super().setUp()
        cfg = core.config(self.root); cfg['mcp_tools'] = 'all'
        (self.root / 'workspace.json').write_text(json.dumps(cfg))

    def test_every_tool_and_parameter_has_a_description(self):
        for name, (description, schema, _) in server.TOOLS.items():
            with self.subTest(tool=name):
                self.assertTrue(description.strip())
                for parameter, definition in schema['properties'].items():
                    with self.subTest(parameter=parameter):
                        self.assertTrue(definition.get('description', '').strip())

    def test_non_description_schema_is_unchanged(self):
        def strip(value):
            if isinstance(value, dict): return {k: strip(v) for k, v in value.items() if k != 'description'}
            if isinstance(value, list): return [strip(v) for v in value]
            return value
        schemas = {name: strip(entry[1]) for name, entry in server.TOOLS.items()}
        encoded = json.dumps(schemas, sort_keys=True, separators=(',', ':')).encode()
        self.assertEqual(hashlib.sha256(encoded).hexdigest(), '1106aa45fcac689eec9078e9013e5f233c1210702881ab7e3c1b8658a00e8c9a')

    def test_routing_descriptions_state_read_only_and_claim_token_origin(self):
        for name in ('brief', 'nudge', 'find_task', 'read_task', 'search_vault', 'search_lessons', 'search_sessions', 'digest_file'):
            with self.subTest(tool=name): self.assertIn('read-only', server.TOOLS[name][0].lower())
        self.assertIn('repeated failures', server.TOOLS['nudge'][0])
        self.assertIn('ws resume', server.TOOLS['brief'][0])
        self.assertIn('returns a token', server.TOOLS['claim_task'][0])
        self.assertIn('returned by claim', server.TOOLS['release_task'][1]['properties']['token']['description'])
        self.assertIn('network', server.TOOLS['notices'][0])

    def test_lesson_tool_description_requires_user_request_or_approval(self):
        description = server.TOOLS['add_lesson'][0].lower()
        self.assertIn('only when the user asks or approves', description)

    def test_cost_counts_full_tool_descriptors(self):
        result = server.handle(self.root, {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})['result']['tools']
        expected = sum(len(json.dumps({key: item[key] for key in ('name', 'description', 'inputSchema')},
                                      separators=(',', ':')).encode()) for item in result)
        costs = core.tool_costs(self.root, usage={})
        self.assertEqual({item['name'] for item in costs['mcp_tools']}, set(server.TOOLS))
        self.assertEqual(costs['mcp_schema_bytes'], expected)
        self.assertIn('description', costs['mcp_schema_scope'])

    def test_cost_outside_workspace_keeps_the_normal_full_catalog(self):
        costs = core.tool_costs(usage={})
        self.assertEqual({item['name'] for item in costs['mcp_tools']}, set(server.TOOLS))

    def test_tools_list_keeps_all_tools_and_safety_meaning_with_smaller_payload(self):
        result = server.handle(self.root, {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})['result']['tools']
        names = {item['name'] for item in result}
        self.assertEqual(names, set(server.TOOLS))
        self.assertEqual(len(names), 29)
        self.assertIn('claim_next_task', names)
        sizes = {item['name']: len(json.dumps({key: item[key] for key in ('name', 'description', 'inputSchema')},
                                             separators=(',', ':')).encode()) for item in result}
        self.assertLessEqual(sum(sizes.values()) - sizes['claim_next_task'], 10800)  # Includes descriptions for every parameter.
        self.assertLessEqual(sizes['claim_next_task'], 270)  # Includes the worker description.
        descriptions = ' '.join(item['description'] for item in result).lower()
        for intent in ('never execute', 'ask before', 'redacted', 'preview-only', 'skip ambiguous'):
            self.assertIn(intent, descriptions)


if __name__ == '__main__':
    unittest.main()
