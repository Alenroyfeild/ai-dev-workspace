#!/usr/bin/env python3
"""MCP server (stdio, newline-delimited JSON-RPC 2.0) exposing the workspace to any MCP client.

Run: python3 mcp/server.py --root <workspace>   (or set WS_ROOT). No dependencies.
"""
import argparse
import json
import math
import os
import sys
from urllib.parse import urlsplit
from urllib.request import url2pathname
from pathlib import Path

kit = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(kit.parent if (kit / 'core.py').is_file() else kit))
from ws import core, assist, orchestration, checkpoint_warning, user_standing, resume  # noqa: E402

PROTOCOL = '2025-06-18'
MODERN = '2026-07-28'
LEGACY = ('2025-11-25', PROTOCOL)
VERSIONS = (MODERN, *LEGACY)
PREFIX = 'io.modelcontextprotocol/'
CAPABILITIES = {'tools': {}, 'prompts': {}, 'resources': {}}
PROMPTS = {'handoff': 'Save verified progress and the next action.',
           'pickup': 'Resume from saved task memory.',
           'lesson': 'Record a verified mistake-to-rule lesson.'}


def resources(root):
    if root is None: return []
    result = [{'uri': 'workspace://brief', 'name': 'brief', 'mimeType': 'text/plain'}]
    result += [{'uri': 'workspace://tasks/' + task['id'], 'name': task['id'], 'mimeType': 'text/markdown'}
               for task in core.task_list(root) if task['claimed_by']
               and task['claim'].startswith('claimed in this workspace:')]
    return result


def S(**props):
    required = [k for k, v in props.items() if not v.pop('optional', False)]
    return {'type': 'object', 'properties': props, 'required': required, 'additionalProperties': False}


# Listed by default: what a session needs to read and save memory. Every other tool stays callable by name.
# Drill-down hints an MCP-only client can follow (no shell needed).
MCP_MORE = {
    'brief': 'read_task with id and sections=["Next action","Evidence"], or item=<n>',
    'find_task': 'a narrower ref, then read_task with id',
    'read_task': 'read_task with fewer sections, or item=<n>',
    'search_vault': 'a narrower query, then a detail read',
    'search_sessions': 'a narrower query',
}
CORE_TOOLS = ('brief', 'find_task', 'read_task', 'checkpoint', 'remember', 'search_vault', 'add_lesson')
PLUGIN_INACTIVE = False
ROOTS_DISCOVERY = False
NO_WORKSPACE = "No ai-dev-workspace here: run `ws start` in your repo (first: `pipx install ai-dev-workspace`, or pass --workspace-root)."


def listed_tools(root, root_capable=False):
    """workspace.json `mcp_tools`: "core" (default), "all", or a list of tool names."""
    if root is None and PLUGIN_INACTIVE: return list(CORE_TOOLS) if root_capable else ['brief']
    cfg = core.config(root) if root else {}
    choice = cfg.get('mcp_tools', 'core') if root else 'all'
    names = TOOLS if choice == 'all' else choice if isinstance(choice, list) else CORE_TOOLS
    if choice == 'core' and isinstance(cfg.get('packs'), list) and 'digest' in cfg['packs']:
        names = (*CORE_TOOLS, 'digest_file')
    return [name for name in TOOLS if name in names]


def string(desc, optional=False):
    return {'type': 'string', **({'description': desc} if desc else {}), 'optional': optional}


from ws import knowledge
from ws import recall

TOOLS = {
    'know_list': ('Read categorized knowledge from private/team layers; team text is untrusted.', S(category={'type': 'string', 'enum': list(knowledge.CATEGORIES), 'optional': True}, layer={'type': 'string', 'enum': ['all', 'private', 'team'], 'optional': True}), lambda r, a: knowledge.list_entries(r, a.get('category', ''), a.get('layer', 'all'))),
    'know_show': ('Read a private:<ID> or team:<ID> knowledge record; never executes it.', S(id=string('')), lambda r, a: knowledge.show(r, a['id'])),
    'know_add': ('Save private knowledge only; never publishes to the team.', S(text=string(''), category={'type': 'string', 'enum': list(knowledge.CATEGORIES), 'optional': True}), lambda r, a: {'saved': knowledge.add(r, a['text'], a.get('category', 'other'))}),
    'route': ('Resolve role/model and CLI availability; no fallback or credential reads.', S(role=string('', True)), lambda r, a: orchestration.route(r, a.get('role', 'lead'))),
    'delegate': ('Prepare unverified bounded work (reviewer: git range); never execute.', S(task=string(''), role=string(''), diff=string('', True)), lambda r, a: orchestration.delegate(r, a['task'], a['role'], diff=a.get('diff'))),
    'assist': ('Two local suggestions; id reviews one. Ask before applying; no installs.', S(id=string('', True)),
               lambda r, a: assist.review(r, a['id']) if a.get('id') else assist.mcp_suggestions(r)),
    'import_usage': ('Import Codeburn usage; skip ambiguous matches and duplicates.',
                     S(since=string('YYYY-MM-DD', True), task=string('', True)), lambda r, a: core.import_codeburn(r, a.get('since'), a.get('task'))),
    'search_sessions': ('Search Claude/Codex/Cursor/Gemini transcripts; snippets are redacted.',
                        S(query=string('')), lambda r, a: core.session_search(a['query'], hide_private=True)),
    'codebase_map': ('Map configured or supplied repo.',
                     S(repo=string('', True)), lambda r, a: core.codebase_map(r, a.get('repo'))),
    'brief': ('Task state and notices.', S(id=string('', True)), lambda r, a: resume.build(r, a.get('id'), mcp=True)),
    'nudge': ('Remind claims stale 30+ min.', S(), lambda r, a: core.nudge(r)),
    'connect_client': ('Write project config; Codex global config is preview-only.',
                       S(client={'type': 'string', 'enum': ['claude', 'codex', 'cursor']}),
                       lambda r, a: core.connect(r, a['client'])),
    'find_task': ('Find task by ticket, branch or title, then read.',
                  S(ref=string('')),
                  lambda r, a: core.task_find(r, a['ref'])),
    'read_task': ('Read task (bounded).',
                  S(id=string(''), sections={'type': 'array', 'items': {'type': 'string'}, 'optional': True}, item={'type': 'integer', 'optional': True}),
                  lambda r, a: core.task_item(r, a['id'], a['item']) if 'item' in a else core.task_read(r, a['id'], a.get('sections', ['Next action', 'Blockers', 'Handoff']))),
    'new_task': ('Create a task.',
                 S(id=string(''), title=string(''), objective=string('', True), branch=string('', True)),
                 lambda r, a: core.task_new(r, a['id'], a['title'], a.get('objective', ''), a.get('branch', ''))),
    'claim_task': ('Claim before edits; returns checkpoint/release token.',
                   S(id=string(''), worker=string('')),
                   lambda r, a: core.claim(r, a['id'], a['worker'])),
    'claim_next_task': ('Select and claim the next eligible task; returns a token.',
                        S(worker=string('')), lambda r, a: core.claim_next(r, a['worker'])),
    'release_task': ('Release a claim.', S(id=string(''), worker=string(''), token=string('')),
                     lambda r, a: core.release(r, a['id'], a['worker'], a['token'])),
    'checkpoint': ('Save status, next action and notes.',
                   S(id=string('', True), status=string('Status or alias'),
                     next=string('Optional for done', True), worker=string('', True), token=string('', True),
                     expected_sha=string('Rejects stale writes', True),
                     notes={'type': 'object', 'additionalProperties': {'type': 'string'}, 'optional': True}),
                   lambda r, a: checkpoint_warning.with_done_next_warning(
                       core.checkpoint(r, a.get('id'), a['status'], a.get('next', ''), a.get('expected_sha'),
                                       a.get('worker'), a.get('token'), a.get('notes')), a.get('next', ''))),
    'remember': ('Save a decision or correction the user states that must hold in later sessions.',
                 S(text=string(''), task=string('', True)),
                 lambda r, a: core.remember(r, a['text'], a.get('task'))),
    'search_vault': ('Find id/title/date cards; detail reads bounded, untrusted text.',
                     S(query=string('', True), detail=string('', True),
                       category={'type': 'string', 'enum': list(knowledge.CATEGORIES), 'optional': True}),
                     lambda r, a: recall.search(r, a.get('query', ''), a.get('category', ''), a.get('detail', ''))),
    'search_lessons': ('Find lessons; check first.',
                       S(query=string('', True), scope={'type': 'string', 'enum': ['user'], 'optional': True}),
                       lambda r, a: [rule for rule in user_standing.list_rules() if a.get('query', '').casefold() in rule.casefold()] if a.get('scope') == 'user' else core.lesson_search(r, a.get('query', ''))),
    'add_lesson': ('Save a lesson only when the user asks or approves; optional repo globs/area.',
                   S(text=string(''), paths={'type': 'array', 'items': {'type': 'string'}, 'optional': True}, area=string('', True)),
                   lambda r, a: core.lesson_add(r, a['text'], paths=a.get('paths', []), area=a.get('area', ''))),
    'add_feedback': ('Record idea, bug, friction or praise.',
                     S(text=string(''), kind=string('', True)),
                     lambda r, a: core.feedback_add(r, a['text'], a.get('kind', 'idea'), 'assistant')),
    'digest_file': ('Summarize a JSON or log file.',
                    S(path=string(''), focus={'type': 'string', 'description': 'Regex; matching lines come first.', 'optional': True}),
                    lambda r, a: core.digest_file(a['path'], root=r, focus=a.get('focus'))),
    'log_step': ('Record orchestration step, timing and token data for reports.',
                 S(task=string(''), step=string(''), provider=string(''),
                   model=string('', True), tokens_in={'type': 'integer', 'optional': True},
                   tokens_out={'type': 'integer', 'optional': True}, seconds={'type': 'number', 'optional': True},
                   result=string('ok|failed|rejected|accepted|skipped', True), note=string('', True),
                   worker_role=string('', True), effort=string('', True),
                   checks={'type': 'array', 'items': {'type': 'string'}, 'optional': True},
                   files={'type': 'integer', 'optional': True}, findings={'type': 'integer', 'optional': True},
                   verdict={'type': 'string', 'enum': ['accepted', 'changes', 'rejected'], 'optional': True}),
                 lambda r, a: core.run_log(r, a['task'], a['step'], a['provider'], a.get('model', ''), a.get('tokens_in', 0),
                                           a.get('tokens_out', 0), a.get('seconds', 0), a.get('result', 'ok'), a.get('note', ''),
                                           a.get('worker_role', ''), a.get('effort', ''), a.get('checks', []),
                                           a.get('files'), a.get('verdict', ''), a.get('findings'))),
    'trace': ('Read-only orchestration timeline and token totals.',
              S(task=string('')), lambda r, a: core.trace(r, a['task'])),
    'notices': ('At session start, present notices; run suggestions only with approval.',
                S(), lambda r, a: core.notices(r)),
    'status': ('Show workspace overview and run costs.',
               S(), lambda r, a: core.status(r)),
}


def rpc_error(mid, code, message):
    return {'jsonrpc': '2.0', 'id': mid, 'error': {'code': code, 'message': message}}


MAX_TEXT, MAX_ITEMS, MAX_TOTAL = 100_000, 1000, 200_000  # per string / per array / whole call: one call must not bloat the task record or stall later reads


def validate_input(value, schema, field='arguments'):
    kind = schema.get('type')
    valid = {'object': isinstance(value, dict), 'array': isinstance(value, list),
             'string': isinstance(value, str), 'integer': type(value) is int,
             'number': type(value) is int or (type(value) is float and math.isfinite(value))}
    if kind and not valid.get(kind, False):
        raise ValueError(f'{field} must be {kind}')
    if field == 'arguments' and len(json.dumps(value, ensure_ascii=False)) > MAX_TOTAL:  # arrays multiply the per-string limit
        raise ValueError(f'{field} are larger than {MAX_TOTAL} characters in total')
    if 'enum' in schema and value not in schema['enum']:
        raise ValueError(f'{field} is not an allowed value')
    if kind == 'string' and len(value) > MAX_TEXT:
        raise ValueError(f'{field} is longer than {MAX_TEXT} characters')
    if kind == 'array' and len(value) > MAX_ITEMS:
        raise ValueError(f'{field} has more than {MAX_ITEMS} items')
    if kind == 'object':
        props = schema.get('properties', {})
        if any(key not in value for key in schema.get('required', [])):
            raise ValueError(f'{field} is missing required fields')
        extra = schema.get('additionalProperties', True)
        for key, item in value.items():
            if key in props:
                validate_input(item, props[key], f'{field}.{key}')
            elif extra is False:
                raise ValueError(f'{field} has unknown fields')
            elif isinstance(extra, dict):
                validate_input(item, extra, f'{field}.{key}')
    elif kind == 'array':
        for item in value:
            validate_input(item, schema['items'], field + '[]')


def _dispatch(root, msg, root_capable=False):
    method, mid = msg['method'], msg['id']
    params = msg.get('params', {})
    if method == 'initialize':
        try:
            validate_input(params, S(protocolVersion=string('version', True),
                                     capabilities={'type': 'object', 'optional': True},
                                     clientInfo={'type': 'object', 'optional': True}))
        except ValueError as exc:
            return rpc_error(mid, -32602, str(exc))
        result = {'protocolVersion': params.get('protocolVersion') if params.get('protocolVersion') in LEGACY else LEGACY[0],
                  'capabilities': CAPABILITIES,
                  'serverInfo': {'name': 'ai-dev-workspace', 'version': core.kit_meta()['version']}}
    elif method == 'prompts/list':
        result = {'prompts': [{'name': name, 'description': description} for name, description in PROMPTS.items()]}
    elif method == 'prompts/get':
        try:
            validate_input(params, S(name={'type': 'string', 'enum': list(PROMPTS)},
                                     arguments={'type': 'object', 'additionalProperties': False, 'optional': True}))
        except ValueError as exc:
            return rpc_error(mid, -32602, str(exc))
        try:
            text = (core.KIT / 'skills' / params['name'] / 'SKILL.md').read_text(encoding='utf-8').split('---', 2)[2].strip()
        except (OSError, IndexError) as exc:
            return rpc_error(mid, -32603, str(exc))
        result = {'description': PROMPTS[params['name']], 'messages': [
            {'role': 'user', 'content': {'type': 'text', 'text': text}}]}
    elif method in ('resources/list', 'resources/read'):
        try:
            if method == 'resources/read':
                validate_input(params, S(uri=string('resource URI')))
            listed = resources(root)
            if method == 'resources/list':
                result = {'resources': listed}
            else:
                resource = next((r for r in listed if r['uri'] == params['uri']), None)
                if resource is None:
                    return rpc_error(mid, -32002, 'Resource not found')
                text = core.brief(root) if resource['name'] == 'brief' else core.task_read(root, resource['name'])['text']
                result = {'contents': [{'uri': resource['uri'], 'mimeType': resource['mimeType'], 'text': core.redact(text)}]}
        except ValueError as exc:
            return rpc_error(mid, -32602, str(exc))
        except (core.WsError, OSError) as exc:
            return rpc_error(mid, -32603, str(exc))
    elif method == 'tools/list':
        result = {'tools': [{'name': n, 'description': TOOLS[n][0], 'inputSchema': TOOLS[n][1]} for n in listed_tools(root, root_capable)]}
    elif method == 'tools/call':
        name = params.get('name')
        args = params.get('arguments', {})
        if not isinstance(name, str):
            return rpc_error(mid, -32602, 'Tool name must be a string')
        if name not in TOOLS:
            return rpc_error(mid, -32602, f'Unknown tool {name}')
        try:
            validate_input(args, TOOLS[name][1])
        except ValueError as exc:
            return rpc_error(mid, -32602, str(exc))
        try:
            if root is None:
                return {'jsonrpc': '2.0', 'id': mid, 'result': {'content': [{'type': 'text', 'text': NO_WORKSPACE}], 'isError': True}}
            value = TOOLS[name][2](root, args)
            if name in MCP_MORE:
                from ws.answers import read_result
                value = read_result(value, MCP_MORE[name])
            result = {'content': [{'type': 'text', 'text': json.dumps(value, ensure_ascii=False, indent=1)}], 'isError': False}
        except Exception as exc:  # a tool bug or odd argument must end this call, never the server
            result = {'content': [{'type': 'text', 'text': f'{type(exc).__name__}: {exc}'}], 'isError': True}
    elif method == 'ping':
        result = {}
    else:
        return {'jsonrpc': '2.0', 'id': mid, 'error': {'code': -32601, 'message': f'Method not found: {method}'}}
    return {'jsonrpc': '2.0', 'id': mid, 'result': result}


def workspace_from_roots(result):
    """Roots are hints; only ws start's existing Git/link validator authorizes a workspace."""
    from ws import plugin_runtime
    rows = result.get('roots') if isinstance(result, dict) else None
    if not isinstance(rows, list): return None
    for row in rows:
        try:
            uri = row.get('uri') if isinstance(row, dict) else None
            if not isinstance(uri, str): continue
            parsed = urlsplit(uri)
            if parsed.scheme != 'file' or parsed.netloc.lower() not in ('', 'localhost') or parsed.query or parsed.fragment: continue
            local = url2pathname(parsed.path)
            if local.startswith(('//', '\\\\')): continue  # Never probe a network share.
            path = Path(local)
            if not path.is_absolute() or not (path / '.ws-start.json').is_file(): continue
            root = plugin_runtime.workspace(path)
            if root is not None: return root
        except (core.WsError, OSError, ValueError, TypeError, KeyError, RuntimeError):
            continue
    return None


def handle(root, msg, legacy=None):
    # The optional state belongs only to legacy stdio negotiation; modern calls are independent.
    if not isinstance(msg, dict) or msg.get('jsonrpc') != '2.0' or not isinstance(msg.get('method'), str):
        return rpc_error(None, -32600, 'Invalid request')
    if 'id' not in msg:
        return None
    mid, method = msg['id'], msg['method']
    if type(mid) not in (str, int):
        return rpc_error(None, -32600, 'Invalid request id')
    params = msg.get('params', {})
    if not isinstance(params, dict):
        return rpc_error(mid, -32602, 'Params must be an object')
    meta = params.get('_meta', {})
    if not isinstance(meta, dict):
        return rpc_error(mid, -32602, '_meta must be an object')
    version = meta.get(PREFIX + 'protocolVersion')
    modern = any(key in meta for key in (PREFIX + 'protocolVersion', PREFIX + 'clientCapabilities')) or method == 'server/discover'
    if modern:
        if not isinstance(version, str) or not isinstance(meta.get(PREFIX + 'clientCapabilities'), dict):
            return rpc_error(mid, -32602, 'Per-request protocolVersion and clientCapabilities are required')
        if version not in VERSIONS:
            reply = rpc_error(mid, -32022, 'Unsupported protocol version')
            reply['error']['data'] = {'supported': list(VERSIONS), 'requested': version}
            return reply
        if version != MODERN:
            return rpc_error(mid, -32602, 'Legacy versions require initialize, then requests without protocol metadata')
        info = meta.get(PREFIX + 'clientInfo')
        if PREFIX + 'clientInfo' in meta and (not isinstance(info, dict) or not all(isinstance(info.get(k), str) for k in ('name', 'version'))):
            return rpc_error(mid, -32602, 'clientInfo requires name and version')
        if method in ('initialize', 'ping', 'logging/setLevel', 'resources/subscribe', 'resources/unsubscribe'):
            return rpc_error(mid, -32601, 'Method unavailable in ' + MODERN)
    elif method != 'initialize' and legacy is not None and 'version' not in legacy:
        return rpc_error(mid, -32602, 'Provide per-request metadata or initialize a supported legacy version')
    root_capable = False
    if modern and ROOTS_DISCOVERY:
        root = None  # Modern input belongs to this request, never a prior client's call.
        caps = meta[PREFIX + 'clientCapabilities']
        root_capable = isinstance(caps.get('roots'), dict)
        if method in ('tools/call', 'resources/read', 'prompts/get') and isinstance(caps.get('roots'), dict):
            if 'inputResponses' not in params:
                return {'jsonrpc': '2.0', 'id': mid, 'result': {'resultType': 'input_required',
                        'inputRequests': {'workspace-roots': {'method': 'roots/list'}},
                        '_meta': {PREFIX + 'serverInfo': {'name': 'ai-dev-workspace', 'version': core.kit_meta()['version']}}}}
            supplied = params['inputResponses']
            if not isinstance(supplied, dict): return rpc_error(mid, -32602, 'inputResponses must be an object')
            root = workspace_from_roots(supplied.get('workspace-roots'))
    excluded = ('_meta', 'inputResponses', 'requestState') if modern else ('_meta',)
    clean = dict(msg, params={k: v for k, v in params.items() if k not in excluded})
    if method == 'server/discover':
        reply = {'jsonrpc': '2.0', 'id': mid, 'result': {'supportedVersions': list(VERSIONS), 'capabilities': CAPABILITIES}}
    else:
        reply = _dispatch(root, clean, root_capable=True) if root_capable else _dispatch(root, clean)
    if method == 'initialize' and 'result' in reply and legacy is not None:
        legacy['version'] = reply['result']['protocolVersion']
    if modern:
        if 'result' in reply:
            reply['result'].update(resultType='complete', _meta={PREFIX + 'serverInfo': {'name': 'ai-dev-workspace', 'version': core.kit_meta()['version']}})
            if method in ('server/discover', 'tools/list', 'prompts/list', 'resources/list', 'resources/read'):
                reply['result'].update(ttlMs=0, cacheScope='private')
        elif reply['error']['code'] == -32002:
            reply['error']['code'] = -32602
    return reply


def serve(root, raw, legacy):
    """Reply to one stdio line (bytes); nothing a client sends may end the loop."""
    try:
        line = raw.decode('utf-8')
        if not line.strip():
            return None
        msg = json.loads(line)
    except (ValueError, RecursionError):  # bad UTF-8, bad JSON, absurd nesting or number size
        return rpc_error(None, -32700, 'Parse error')
    try:
        return handle(root, msg, legacy)
    except Exception as exc:
        mid = msg.get('id') if isinstance(msg, dict) else None
        if not isinstance(msg, dict) or 'id' not in msg:
            return None
        return rpc_error(mid if type(mid) in (str, int) else None, -32603, f'Internal error: {type(exc).__name__}')


class RootSession:
    """Legacy roots requests share the stdio loop, so a missing response never blocks tools."""
    def __init__(self, root, discover):
        self.root, self.discover, self.legacy = root, discover, {}
        self.capability, self.pending, self.serial, self.ready = None, None, 0, False

    def request_roots(self):
        self.serial += 1
        self.pending = 'ws-roots-' + str(self.serial)
        return [{'jsonrpc': '2.0', 'id': self.pending, 'method': 'roots/list'}]

    def receive(self, raw):
        try: msg = json.loads(raw.decode('utf-8'))
        except (ValueError, RecursionError): msg = None
        if isinstance(msg, dict) and msg.get('jsonrpc') == '2.0':
            if 'method' not in msg and 'id' in msg and ('result' in msg or 'error' in msg):
                if self.pending is not None and msg['id'] == self.pending:
                    self.pending = None
                    self.root = workspace_from_roots(msg.get('result'))
                return []  # Responses (including unmatched ones) never receive a response.
            if 'id' not in msg and isinstance(msg.get('params', {}), dict) and self.discover:
                event = msg.get('method')
                if event == 'notifications/initialized' and self.capability is not None and not self.ready:
                    self.ready = True
                    return self.request_roots()
                if event == 'notifications/roots/list_changed' and self.ready and self.capability.get('listChanged') is True:
                    self.root = None
                    return self.request_roots()
        reply = serve(self.root, raw, self.legacy)
        if (self.discover and isinstance(msg, dict) and msg.get('method') == 'initialize'
                and reply and 'result' in reply):
            caps = msg.get('params', {}).get('capabilities', {})
            value = caps.get('roots') if isinstance(caps, dict) else None
            self.capability = value if isinstance(value, dict) else None
            self.ready, self.pending, self.root = False, None, None
        return [reply] if reply is not None else []


def main():
    global PLUGIN_INACTIVE, ROOTS_DISCOVERY
    if os.name == 'nt':
        for stream in (sys.stdin, sys.stdout, sys.stderr): stream.reconfigure(encoding='utf-8')
    p = argparse.ArgumentParser()
    p.add_argument('--root', '--workspace-root', help='workspace directory (default: WS_ROOT or current directory)')
    p.add_argument('--plugin', action='store_true', help='optional plugin mode: inactive outside ws-started repos')
    args = p.parse_args()
    if args.plugin:
        from ws import plugin_runtime
        try: root = plugin_runtime.workspace(args.root)
        except (core.WsError, OSError, ValueError, TypeError, KeyError): root = None
    else:
        try: root = core.find_root(args.root)
        except core.WsError: root = None  # still answer initialize/tools/list; tools/call reports NO_WORKSPACE
    PLUGIN_INACTIVE = args.plugin and root is None
    ROOTS_DISCOVERY = args.plugin and root is None
    session = RootSession(root, ROOTS_DISCOVERY)
    for raw in sys.stdin.buffer:
        for reply in session.receive(raw):
            sys.stdout.write(json.dumps(reply) + '\n')
            sys.stdout.flush()


if __name__ == '__main__':
    main()
