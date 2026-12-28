"""Names the documents when nothing else changed since a passed `ws check`, so that a reader can tell a README edit from a code change.

Only words come from here: every file still counts, and a result that is out of date stays so. The states of the documents are saved
beside the pass. Later they are put back into the files of now, and the fingerprint in the Evidence line shows whether they were the only change."""
import hashlib
import json
import os
from pathlib import Path

from . import core

ENDINGS = (b'.md', b'.markdown', b'.rst', b'.adoc')  # not .txt: requirements.txt and CMakeLists.txt are no documents
NOTE_BYTES = 1 << 20  # with more documents than fit, the brief names none


def _file(root, task_id):
    return Path(root) / '.ws/check-docs' / f'{task_id}.json'


def _split(seen):
    """(documents, all other files), each name -> state, from what core.tree_fingerprint has seen."""
    docs, rest = {}, {}
    for name, (_, state) in seen.items(): (docs if name.lower().endswith(ENDINGS) else rest)[name] = state
    return docs, rest


def save(root, task_id, line, seen):
    """Keep the states of the documents for exactly this Evidence line."""
    docs = _split(seen)[0]
    text = json.dumps({'line': core.digest_text(line), 'files': {os.fsdecode(n): state.hex() for n, state in docs.items()}}) + '\n'
    if docs and len(text) <= NOTE_BYTES: core.atomic_write(_file(root, task_id), text)


def changed(root, task_id, record, seen):
    """'README.md' or 'README.md, docs/a.md and 3 more documents' when only these were edited, added or deleted since this recorded pass; '' otherwise."""
    try:
        file = _file(root, task_id)
        if file.stat().st_size > NOTE_BYTES: return ''
        saved = json.loads(core.read_text(file))
        if saved['line'] != core.digest_text(record.string): return ''
        (now, rest), then = _split(seen), {os.fsencode(n): bytes.fromhex(state) for n, state in saved['files'].items()}
    except (core.WsError, OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError): return ''
    digest = hashlib.sha256(b'ws raw files v1')  # as core.tree_fingerprint
    for name, state in sorted({**rest, **then}.items()): digest.update(len(name).to_bytes(8, 'big') + name + state)
    if digest.hexdigest() != record['tree'] or not all(n.lower().endswith(ENDINGS) for n in then): return ''
    names = sorted(core._short_name(core.printable(core.redact(os.fsdecode(n)))) for n in now.keys() | then.keys() if now.get(n) != then.get(n))
    if len(names) > 2: return f'{", ".join(names[:2])} and {len(names) - 2} more document{"s" * (len(names) > 3)}'
    return ' and '.join(names)
