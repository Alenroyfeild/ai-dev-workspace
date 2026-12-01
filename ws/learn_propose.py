"""Read-only candidates for consent-gated lessons from repeated check failures."""
import hashlib
import json
import re
from . import core

ID_RE = re.compile(r'^learn-[0-9a-f]{24}$')
TEMPLATE = ('When this same check fails again, inspect the first failing output, re-diagnose the cause, '
            'change one input, then retry.')


def _safe(value):
    return core.redact(core.strip_private(str(value))).strip()


def _normalized(value):
    return ' '.join(str(value).split()).casefold()


def _failure_class(entry):
    digest = hashlib.sha256()
    count, examples = 0, []
    for check in entry.get('checks', []):
        command, code = check['command'], check['exit_code']
        normalized = _normalized(command)
        if code == 0 or not normalized: continue
        encoded = normalized.encode('utf-8')
        digest.update(len(encoded).to_bytes(8, 'big')); digest.update(encoded)
        digest.update(str(code).encode('ascii')); digest.update(b'\n')
        count += 1
        if len(examples) < 5:
            examples.append({'normalized': normalized, 'original': command, 'exit_code': code})
    return {'count': count, 'digest': digest.hexdigest(), 'examples': examples}


def _entry_digest(entry):
    payload = json.dumps(entry, sort_keys=True, ensure_ascii=True, separators=(',', ':'))
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def _saved_lesson_text(line):
    text = core.LESSON_META_RE.sub('', line[2:].rstrip())
    text = re.sub(r'^\d{4}-\d\d-\d\d\s+', '', text)
    text = re.sub(r'(?<!\w)#[\w-]+', ' ', text)
    return _safe(text)


def _word_set(value):
    return core._words(value)


def _matches(root, draft):
    normalized = ' '.join(re.findall(r'\w+', draft.casefold()))
    words = _word_set(draft)
    stale = {_normalized(row['text']): row['date'] for row in core.lesson_review(root).get('lessons', [])}
    exact, near = [], []
    for line in core.lesson_search(root, ''):
        text = _saved_lesson_text(line)
        saved_norm = ' '.join(re.findall(r'\w+', text.casefold()))
        saved_words = _word_set(text)
        if not saved_words: continue
        record = {'lesson': json.dumps(text[:240], ensure_ascii=True), 'stale_date': stale.get(_normalized(text))}
        if saved_norm == normalized:
            exact.append(record)
            continue
        common = len(words & saved_words)
        overlap = common / min(len(words), len(saved_words)) if min(len(words), len(saved_words)) else 0
        if common >= 4 and overlap >= .65:
            record['overlap'] = round(overlap, 2)
            near.append(record)
    return {'exact': exact[:3], 'near': near[:3]}


def _candidate(root, task, entries):
    recent = [entry for entry in entries if entry.get('source') != 'codeburn'][-20:]
    if task.get('status') in ('done', 'conflicted') or len(recent) < 2:
        return None
    first, second = recent[-2:]
    step = _normalized(first.get('step', ''))
    first_class, second_class = _failure_class(first), _failure_class(second)
    if not step or step != _normalized(second.get('step', '')) or not first_class['count'] or (first_class['count'], first_class['digest']) != (second_class['count'], second_class['digest']):
        return None
    safe_pairs = []
    for check in second_class['examples']:
        command, code = check['original'], check['exit_code']
        command = core.localize_paths(core.redact(core.strip_private(command)), root)
        safe_command = _safe(command)
        residual = re.sub(r'\[REDACTED\]|token|api[_-]?key|password|secret|bearer|[=:\s._-]', '', safe_command, flags=re.I)
        if not residual:
            continue  # Private- or secret-only check samples are omitted.
        safe_pairs.append({'command': json.dumps(safe_command[:160], ensure_ascii=True), 'exit_code': code})
    if not safe_pairs: return None
    safe_step = _safe(first.get('step', '')) or '[step omitted]'
    command_data = '; '.join(f"{item['command']} (exit {item['exit_code']})" for item in safe_pairs)
    omitted = max(0, first_class['count'] - len(safe_pairs))
    if omitted: command_data += f'; {omitted} additional checks omitted'
    draft = (f"Repeated-check evidence (quoted data): {command_data}; step="
             f"{json.dumps(safe_step[:180], ensure_ascii=True)}. Proposed lesson: {TEMPLATE}")
    if len(draft) > 2400: draft = draft[:2397].rsplit(' ', 1)[0] + '...'
    identity = json.dumps({'task': task['id'], 'step': step, 'checks': [first_class['count'], first_class['digest']],
                           'draft_rule': TEMPLATE},
                          ensure_ascii=True, sort_keys=True, separators=(',', ':'))
    identifier = 'learn-' + hashlib.sha256(identity.encode('utf-8')).hexdigest()[:24]
    evidence = {
        'task': task['id'],
        'step': json.dumps(safe_step[:180], ensure_ascii=True),
        'checks': safe_pairs + ([{'truncated': True, 'more': omitted}] if omitted else []),
        'attempts': [{'at': json.dumps(_safe(entry.get('at', ''))[:40], ensure_ascii=True),
                      'digest': _entry_digest(entry)} for entry in (first, second)],
    }
    refs = {'task': task['id'], 'attempts': evidence['attempts']}
    return {'id': identifier, 'task': task['id'], 'draft': draft, 'evidence': evidence,
            'source_refs': refs, 'source_digests': [item['digest'] for item in evidence['attempts']]}


def candidates(root):
    result = []
    for task in core.task_list(root):
        if task.get('status') in ('done', 'conflicted'): continue
        proposal = _candidate(root, task, core.run_entries(root, task['id']))
        if proposal:
            proposal['matches'] = _matches(root, proposal['draft'])
            result.append(proposal)
    return result


def review(root, identifier):
    if not isinstance(identifier, str) or not ID_RE.fullmatch(identifier):
        raise core.WsError('Use the learn-propose ID shown by `ws assist`.')
    current = next((item for item in candidates(root) if item['id'] == identifier), None)
    if current is None:
        return {'id': identifier, 'stale': True,
                'message': 'The task or repeated failure evidence changed; inspect the current trace. Nothing was saved.'}
    task = next((item for item in core.task_list(root) if item['id'] == current['task']), None)
    fresh = _candidate(root, task, core.run_entries(root, current['task'])) if task else None
    if fresh is None or fresh['source_digests'] != current['source_digests']:
        return {'id': identifier, 'stale': True,
                'message': 'The source entries changed during review; inspect the current trace. Nothing was saved.'}
    current['stale'] = False
    current['saved'] = False
    current['explicit_save'] = 'Edit the draft, then run ws lesson add "<approved text>" yourself.'
    return current
