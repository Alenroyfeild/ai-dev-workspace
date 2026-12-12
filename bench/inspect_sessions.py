#!/usr/bin/env python3
"""Inspect retained synthetic Codex logs without invoking a model.

Request totals are reported only when full request records exist in the files.
Ordinary rollout events are not a faithful reconstruction of model inputs.
"""
import argparse
import json
from pathlib import Path


def _render(value):
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def _records(path, previous=None):
    data = path.read_bytes()
    if previous and previous.is_file() and not previous.is_symlink():
        old = previous.read_bytes()
        if data.startswith(old): data = data[len(old):]
    text = data.decode('utf-8', errors='replace')
    try:
        value = json.loads(text)
        return value if isinstance(value, list) else [value]
    except ValueError:
        result = []
        for line in text.splitlines():
            try: result.append(json.loads(line))
            except ValueError: pass
        return result


def _request(event):
    if not isinstance(event, dict): return None
    payload = event.get('payload', event)
    if isinstance(event.get('request'), dict): return event['request']
    if isinstance(event.get('body'), dict) and event.get('type') in ('request', 'model_request', 'api_request', 'request_sent'): return event['body']
    if isinstance(payload, dict) and isinstance(payload.get('request'), dict): return payload['request']
    if event.get('type') in ('request', 'model_request', 'api_request', 'request_sent') and isinstance(payload, dict): return payload
    if 'input' in event and ('model' in event or 'tools' in event): return event
    return None


def _item_label(item):
    if not isinstance(item, dict): return 'unknown/item'
    role = item.get('role', 'unknown'); kind = item.get('type', 'item')
    metadata = _render(item.get('internal_chat_message_metadata_passthrough', {})).lower()
    content = _render(item.get('content', ''))
    if 'agents_md' in metadata: kind = 'AGENTS/instruction'
    elif 'hook' in metadata or 'hookSpecificOutput' in content: kind = 'hook/brief'
    elif kind in ('function_call_output', 'custom_tool_call_output'): kind = 'tool_result'
    return f'{role}/{kind}'


def inspect(directory):
    directory = Path(directory)
    if not directory.is_dir(): raise ValueError('Retained session directory does not exist')
    for arm in sorted(p for p in directory.iterdir() if p.is_dir() and not p.is_symlink()):
        for seed in sorted(p for p in arm.iterdir() if p.is_dir() and not p.is_symlink()):
            calls = sorted((p for p in seed.iterdir() if p.is_dir() and not p.is_symlink()), key=lambda p: (not p.name.isdigit(), int(p.name) if p.name.isdigit() else p.name))
            for call in calls:
                previous = seed / '0' if call.name == '1' else None  # call 1 resumes call 0; call 2 has a fresh home
                requests, calls_by_id, tools = [], {}, []
                request_ids, anonymous_sources = set(), set()
                def record_tool(payload):
                    if not isinstance(payload, dict): return
                    kind, ident = payload.get('type'), payload.get('call_id', '')
                    if kind in ('function_call', 'custom_tool_call'):
                        name = payload.get('name', 'unknown')
                        if ident and ident in calls_by_id: return
                        if ident: calls_by_id[ident] = name
                        tools.append([name, None, ident])
                    elif kind in ('function_call_output', 'custom_tool_call_output'):
                        length = len(_render(payload.get('output', '')))
                        match = next((item for item in reversed(tools) if item[2] == ident and item[1] is None), None)
                        if match: match[1] = length
                        elif not any(item[2] == ident and item[1] == length for item in tools):
                            tools.append([calls_by_id.get(ident, 'unknown'), length, ident])
                paths = sorted(call.rglob('*'), key=lambda path: (path.relative_to(call).parts[0] != 'sessions', str(path)))
                for path in paths:
                    if path.is_symlink() or not path.is_file() or path.suffix.lower() not in ('.json', '.jsonl', '.log'): continue
                    prior = previous / path.relative_to(call) if previous else None
                    for event in _records(path, prior):
                        req = _request(event)
                        if req is None and isinstance(event, dict) and path.relative_to(call).parts[0] != 'sessions':
                            req = event if 'input' in event or 'messages' in event else None
                        if req is not None and isinstance(req.get('input', req.get('messages')), (list, str)):
                            ident = req.get('request_id') or (event.get('request_id') if isinstance(event, dict) else None)
                            if isinstance(ident, str) and ident:
                                if ident in request_ids: continue
                                request_ids.add(ident)
                            else: anonymous_sources.add(str(path))
                            requests.append(req)
                            for item in req.get('input', req.get('messages', [])):
                                record_tool(item)
                        payload = event.get('payload', {}) if isinstance(event, dict) else {}
                        record_tool(payload)
                print(f'{arm.name}/{seed.name}/{call.name}')
                if len(anonymous_sources) > 1:
                    print(f'requests: unavailable ({len(requests)} records; possible duplicates across files without request IDs)')
                else:
                    print(f'requests: {len(requests)}' if requests else 'requests: unavailable (no complete request records)')
                if requests:
                    first = requests[0]
                    items = first.get('input', first.get('messages', []))
                    if isinstance(items, str): items = [{'role': 'user', 'type': 'input_text', 'content': items}]
                    if isinstance(items, list):
                        for item in items:
                            chars = len(_render(item)); print(f'  {_item_label(item)}: {chars} chars (~{chars / 4:.1f} tokens)')
                    for key in ('instructions', 'system', 'developer'):
                        if key in first:
                            chars = len(_render(first[key])); print(f'  {key}: {chars} chars (~{chars / 4:.1f} tokens)')
                    if isinstance(first.get('tools'), list):
                        for tool in first['tools']:
                            chars = len(_render(tool))
                            function = tool.get('function') if isinstance(tool, dict) else None
                            name = (tool.get('name') or (function.get('name') if isinstance(function, dict) else None) or 'unknown') if isinstance(tool, dict) else 'unknown'
                            print(f'  tool schema {name}: {chars} chars (~{chars / 4:.1f} tokens)')
                print('tool calls:')
                if not tools: print('  unavailable or none recorded')
                for name, length, _ in tools:
                    print(f'  {name}: {length} chars output (~{length / 4:.1f} tokens)' if length is not None else f'  {name}: output unavailable')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    try: inspect(args.directory)
    except (ValueError, OSError) as exc: parser.error(str(exc))


if __name__ == '__main__': main()
