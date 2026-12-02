"""Client transcript adapters; only conversational text and tool-use presence."""
import json
import datetime
import os
import re
import stat
from pathlib import Path


def unsafe(path):
    try: info = Path(path).lstat()
    except FileNotFoundError: return False
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, 'st_file_attributes', 0) & 1024)


def codex_session(session_id):
    """One regular transcript under this client's sessions directory; never accept a cached path."""
    if not isinstance(session_id, str) or not re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', session_id): return None
    home = Path(os.environ.get('CODEX_HOME') or Path.home() / '.codex').absolute()
    base = home / 'sessions'
    if unsafe(home) or unsafe(base): return None
    matches = []
    for directory, dirs, files in os.walk(base, followlinks=False):
        dirs[:] = [name for name in dirs if not unsafe(Path(directory) / name)]
        for name in files:
            if name.endswith(session_id + '.jsonl'):
                path = Path(directory) / name
                if unsafe(path) or not path.resolve().is_relative_to(base.resolve()): return None
                matches.append(path)
                if len(matches) > 1: return None
    if len(matches) != 1: return None
    path = matches[0]; before = path.stat(); limit = 50 * 1024 * 1024
    if not stat.S_ISREG(before.st_mode) or before.st_size > limit: return None
    with os.fdopen(os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)), 'rb') as stream:
        opened = os.fstat(stream.fileno()); data = stream.read(limit + 1)
    after = path.stat()
    identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns)
    if identity(before) != identity(opened) or identity(before) != identity(after) or len(data) > limit: return None
    if any(unsafe(p) for p in (path, *path.parents) if p == home or home in p.parents): return None
    entries = [json.loads(line) for line in data.decode('utf-8').splitlines() if line.strip()]
    if not entries or not all(isinstance(e, dict) for e in entries): return None
    header = entries[0]
    if header.get('type') != 'session_meta' or header.get('payload', {}).get('id') != session_id: return None
    stamp = datetime.datetime.fromisoformat(header['payload']['timestamp'].replace('Z', '+00:00'))
    if stamp.tzinfo is None: return None
    return path, data, stamp


def records(stream, client):
    if client == 'gemini':
        text = stream.read()
        try: entries = json.loads(text)['messages']
        except (ValueError, TypeError, KeyError):
            entries = []
            for line in text.splitlines():
                try: entries.append(json.loads(line))
                except ValueError: continue
        messages = {}
        for entry in entries:
            if not isinstance(entry, dict): continue
            if isinstance(entry.get('$set'), dict) and 'messages' in entry['$set']:
                messages = {m['id']: m for m in entry['$set']['messages'] if m.get('type') in ('user', 'gemini')}
            elif '$rewindTo' in entry:
                keys = list(messages); key = entry['$rewindTo']
                for key in keys[keys.index(key) if key in keys else 0:]: messages.pop(key)
            elif '$patch' in entry:
                patch = entry['$patch']
                for change in patch.get('updates', [patch]):
                    if change.get('id') in messages and 'content' in change: messages[change['id']]['content'] = change['content']
                for key in patch.get('removeIds', []): messages.pop(key, None)
                if 'orderIds' in patch:
                    order = [k for k in messages if k not in patch['orderIds']] + patch['orderIds']
                    messages = {k: messages[k] for k in order if k in messages}
            elif entry.get('type') in ('user', 'gemini'):
                messages[entry.get('id', str(len(messages)))] = entry
        entries = list(messages.values())
    else:
        entries = []
        for line in stream:
            try: entries.append(json.loads(line))
            except ValueError: continue
    vscode_known = False
    for entry in entries:
        if not isinstance(entry, dict): continue
        if client == 'vscode':
            data = entry.get('data')
            if not isinstance(data, dict): continue
            if entry.get('type') == 'session.start':
                vscode_known = type(data.get('version')) is int and data['version'] == 1 and data.get('producer') == 'copilot-agent'
                continue
            if not vscode_known: continue  # The upstream transcript format is not a stable hook API.
            if entry.get('type') == 'tool.execution_start' and isinstance(data.get('toolName'), str) and data['toolName']:
                yield {'type': 'assistant', 'message': {'content': [{'type': 'tool_use'}]}}
            elif entry.get('type') in ('user.message', 'assistant.message'):
                blocks = [{'type': 'text', 'text': data['content']}] if isinstance(data.get('content'), str) else []
                requests = data.get('toolRequests')
                if entry['type'] == 'assistant.message' and isinstance(requests, list) and any(isinstance(r, dict) and isinstance(r.get('name'), str) and r['name'] for r in requests):
                    blocks.append({'type': 'tool_use'})
                yield {'type': 'user' if entry['type'] == 'user.message' else 'assistant', 'message': {'content': blocks}}
        elif client == 'codex' and entry.get('type') == 'response_item':
            item = entry.get('payload', {})
            if item.get('type') in ('function_call', 'custom_tool_call') and isinstance(item.get('name'), str):
                yield {'type': 'assistant', 'message': {'content': [{'type': 'tool_use'}]}}
            elif item.get('type') == 'message' and item.get('role') in ('user', 'assistant') and item.get('channel') != 'analysis':
                kinds = item.get('internal_chat_message_metadata_passthrough', {}).get('content_item_kinds')
                content = [{'type': 'text', 'text': part['text']} for i, part in enumerate(item.get('content', []))
                           if isinstance(part, dict) and part.get('type') in ('input_text', 'output_text') and isinstance(part.get('text'), str)
                           and (item['role'] != 'user' or not kinds or i < len(kinds) and kinds[i] == 'user.text')]
                yield {'type': item['role'], 'message': {'content': content}}
        elif client == 'gemini':
            content = entry.get('content', '')
            # Only plain text parts: tool calls/results (functionCall, functionResponse) and typed non-text blocks stay out.
            text = content if isinstance(content, str) else ' '.join(
                p if isinstance(p, str) else p.get('text', '') for p in content
                if isinstance(p, str) or isinstance(p, dict) and isinstance(p.get('text'), str)
                and not ({'functionCall', 'functionResponse'} & set(p)) and p.get('type', 'text') == 'text')
            blocks = [{'type': 'text', 'text': text}]
            calls = entry.get('toolCalls')
            if isinstance(calls, list) and any(isinstance(c, dict) and isinstance(c.get('name'), str) for c in calls): blocks.append({'type': 'tool_use'})
            yield {'type': 'assistant' if entry.get('type') == 'gemini' else 'user', 'timestamp': entry.get('timestamp'), 'message': {'content': blocks}}
        else:
            yield dict(entry, type=entry.get('type', entry.get('role')))  # Cursor and Codex chat transcripts are Claude-shaped.


def claude_session(session_id, transcript_path):
    """Read exactly the hook session's regular Claude project transcript."""
    try:
        if not isinstance(session_id, str) or not re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', session_id): return None
        home = Path(os.environ.get('CLAUDE_CONFIG_DIR') or Path.home() / '.claude').absolute()
        base = home / 'projects'
        path = Path(transcript_path)
        if not path.is_absolute() or path.name != session_id + '.jsonl': return None
        if not path.is_relative_to(base) or any(unsafe(p) for p in (path, *path.parents) if p == home or home in p.parents): return None
        before = path.stat()
        limit = 50 * 1024 * 1024
        if not stat.S_ISREG(before.st_mode) or before.st_size > limit: return None
        with os.fdopen(os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)), 'rb') as stream:
            opened = os.fstat(stream.fileno()); data = stream.read(limit + 1)
        after = path.stat()
        identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns)
        if identity(before) != identity(opened) or identity(before) != identity(after) or len(data) > limit: return None
        if any(unsafe(p) for p in (path, *path.parents) if p == home or home in p.parents): return None
        return path, data
    except (OSError, ValueError, TypeError, AttributeError, RecursionError):
        return None


def claude_checkpoint_proof(data, sid, task, nonce, checkpoint_at):
    """Find one successful checkpoint tool result, and return its byte boundary."""
    import shlex
    try:
        if not re.fullmatch(r'[0-9a-f]{32}', nonce): return None
        at = datetime.datetime.fromisoformat(checkpoint_at.replace('Z', '+00:00'))
        if at.tzinfo is None: return None
        calls, matches, offset = {}, [], 0
        for line in data.splitlines(keepends=True):
            offset += len(line)
            entry = json.loads(line)
            if not isinstance(entry, dict): return None
            if entry.get('type') not in ('assistant', 'user'): continue
            if entry.get('sessionId') != sid: return None
            message = entry.get('message', {})
            blocks = message.get('content', []) if isinstance(message, dict) else []
            if not isinstance(blocks, list): continue
            for block in blocks:
                if not isinstance(block, dict): continue
                if entry.get('type') == 'assistant' and block.get('type') == 'tool_use' and block.get('name') == 'mcp__ai-dev-workspace__checkpoint':
                    arguments = block.get('input')
                    if not isinstance(arguments, dict) or arguments.get('status') != 'done' or arguments.get('id') not in (None, task): continue
                    call_id = block.get('id')
                    if not isinstance(call_id, str) or not call_id or call_id in calls: return None
                    calls[call_id] = True
                elif entry.get('type') == 'assistant' and block.get('type') == 'tool_use' and block.get('name') == 'Bash':
                    cmd = block.get('input', {}).get('command', '')
                    if not isinstance(cmd, str): continue
                    lexer = shlex.shlex(cmd, posix=True, punctuation_chars=True); lexer.whitespace_split = True; lexer.commenters = ''
                    words = list(lexer)
                    if any(w in (';', '||', '|', '&', '>', '>>', '<', '(', ')') or '$(' in w or chr(96) in w for w in words): continue
                    # Only a direct checkpoint or the final command after successful && checks.
                    if '&&' in words:
                        segments = ' '.join('x' if word != '&&' else '&&' for word in words).split('&&')
                        if any(not segment.strip() for segment in segments): continue
                        last_and = len(words) - 1 - words[::-1].index('&&')
                        words = words[last_and + 1:]
                    if len(words) < 4 or Path(words[0]).name != 'ws' or words[1] != 'checkpoint': continue
                    args = words[2:]
                    positional, statuses, i = [], [], 0
                    options = {'--status', '--next', '--note', '--expected-sha', '--worker', '--token'}
                    while i < len(args):
                        arg = args[i]
                        if arg.startswith('--'):
                            option, equal, value = arg.partition('=')
                            if option not in options: break
                            if not equal:
                                i += 1
                                if i >= len(args): break
                                value = args[i]
                            if option == '--status': statuses.append(value)
                        else: positional.append(arg)
                        i += 1
                    if i != len(args) or statuses != ['done'] or len(positional) > 1 or (positional and positional[0] != task): continue
                    call_id = block.get('id')
                    if not isinstance(call_id, str) or not call_id or call_id in calls: return None
                    calls[call_id] = True
                elif entry.get('type') == 'user' and block.get('type') == 'tool_result' and block.get('tool_use_id') in calls and not block.get('is_error'):
                    stamp = datetime.datetime.fromisoformat(entry['timestamp'].replace('Z', '+00:00'))
                    if stamp.tzinfo is None or stamp < at: continue
                    content = block.get('content', '')
                    if isinstance(content, list) and len(content) == 1 and isinstance(content[0], dict) and content[0].get('type') == 'text': content = content[0].get('text', '')
                    if not isinstance(content, str) or len(content) > 65536 or content.count('{') > 256: continue
                    decoder = json.JSONDecoder()
                    results = []
                    for index, char in enumerate(content):
                        if char != '{': continue
                        try: value, end = decoder.raw_decode(content[index:])
                        except ValueError: continue
                        if not content[index + end:].strip() and isinstance(value, dict): results.append(value)
                    if len(results) != 1: continue
                    result = results[0]
                    if 'content' in result:
                        wrapped = result['content']
                        if result.get('isError') is not False or not isinstance(wrapped, list) or len(wrapped) != 1 or not isinstance(wrapped[0], dict) or wrapped[0].get('type') != 'text': continue
                        result = json.loads(wrapped[0].get('text', ''))
                    if isinstance(result, dict) and result.get('task') == task and result.get('status') == 'done' and result.get('closing_nonce') == nonce:
                        matches.append(offset)
        return matches[0] if len(matches) == 1 else None
    except (ValueError, TypeError, KeyError, AttributeError, UnicodeError, RecursionError):
        return None


def _claude_file_contains_nonce(path, needle):
    """Stream unrelated files in 64 KiB chunks; unreadable files cannot claim a session."""
    try:
        if unsafe(path) or not stat.S_ISREG(path.stat().st_mode): return False
        flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
        with os.fdopen(os.open(path, flags), 'rb') as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode): return False
            overlap = b''
            while True:
                chunk = stream.read(64 * 1024)
                if not chunk: return False
                window = overlap + chunk
                if needle in window: return True
                overlap = window[-(len(needle) - 1):]
    except OSError:
        return False


def claude_unique_checkpoint_proof(source, sid, task, nonce, checkpoint_at):
    """Refuse ambiguous proofs; stream a nonce prefilter before verifying other transcripts."""
    try:
        path, data = source
        size = claude_checkpoint_proof(data, sid, task, nonce, checkpoint_at)
        if not size: return None
        home = Path(os.environ.get('CLAUDE_CONFIG_DIR') or Path.home() / '.claude').absolute()
        base = home / 'projects'
        if unsafe(home) or unsafe(base): return None
        needle = nonce.encode()
        def onerror(exc): raise exc
        for directory, dirs, files in os.walk(base, followlinks=False, onerror=onerror):
            dirs[:] = [name for name in dirs if not unsafe(Path(directory) / name)]
            for name in files:
                other = Path(directory) / name
                if other == path or other.suffix != '.jsonl': continue
                other_sid = other.stem
                if not re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', other_sid): continue
                if not _claude_file_contains_nonce(other, needle): continue
                snapshot = claude_session(other_sid, other)
                # A nonce match must remain readable, stable and fully parseable.
                if snapshot is None or needle not in snapshot[1]: return None
                if any(not isinstance(json.loads(line), dict) for line in snapshot[1].splitlines() if line.strip()): return None
                if claude_checkpoint_proof(snapshot[1], other_sid, task, nonce, checkpoint_at):
                    return None
        return size
    except (OSError, ValueError, TypeError, AttributeError, RecursionError):
        return None
