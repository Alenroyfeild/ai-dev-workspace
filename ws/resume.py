"""Bounded, privacy-filtered task context for one-call resumption."""
import re
import shlex
import subprocess
from . import core

MAX_CHARS = 3000


def _clean(value, limit):
    text = ' '.join(core.redact(core.strip_private(str(value))).split())
    if len(text) <= limit: return text
    return (text[:limit].rsplit(' ', 1)[0] or '') + '…'


def _latest(value, limit):
    lines = [' '.join(line.split()) for line in core.redact(core.strip_private(str(value))).splitlines() if line.strip()]
    all_text = '; '.join(lines)
    if len(all_text) <= limit: return all_text
    selected, used = [], 0
    for line in reversed(lines):
        size = len(line) + (2 if selected else 0)
        if used + size > limit - 2:
            if not selected:  # Never replace an oversized newest item with older lines.
                words, tail, tail_size = line.split(), [], 0
                for word in reversed(words):
                    added = len(word) + (1 if tail else 0)
                    if tail_size + added > limit - 2: break
                    tail.insert(0, word); tail_size += added
                return '… ' + ' '.join(tail)
            continue
        selected.insert(0, line); used += size
    if selected: return '… ' + '; '.join(selected)
    words = all_text.split(); selected, used = [], 0
    for word in reversed(words):
        size = len(word) + (1 if selected else 0)
        if used + size > limit - 2: break
        selected.insert(0, word); used += size
    return '… ' + ' '.join(selected)


def checkpoint_commands(task_id, action):
    """Render executable commands only when the complete action fits safely."""
    ident = shlex.quote(task_id)
    done = f'ws checkpoint {ident} --status done'
    if not isinstance(action, str) or not action.strip() or len(action) > 200 or core.LINE_BREAK_RE.search(action) or any(ord(c) < 32 or ord(c) == 127 for c in action):
        return [done]
    if core.strip_private(action) != action or core.redact(action) != action:
        return [done]
    if core.WINDOWS:
        # Avoid shell expansion in cmd/PowerShell; ambiguous actions remain read-only.
        if re.search(r'[\"\'`$%&|<>^!]', action): return [done]
        rendered = subprocess.list2cmdline([action])
    else:
        rendered = shlex.quote(action)
    return [f'ws checkpoint {ident} --status in_progress --next {rendered}', done]


def _task(root, task_id):
    tasks = core.task_list(root)
    if task_id:
        found = next((task for task in tasks if task['id'] == task_id), None)
        if not found: raise core.WsError(f'No task {task_id}. See `ws task list`.')
        return found
    task, _ = core.current_task(root)
    open_tasks = core._default_branch_open(root)
    if open_tasks and core.sole_local_claim(root) not in {entry['id'] for entry in open_tasks}:
        return None
    return task


def _visible_lessons(root, task):
    path = core.vault(root) / 'Learnings.md'
    if not path.is_file() or core.is_link(path): return []
    try: text = core.strip_private(core.read_text(path, [root]))
    except (core.WsError, OSError): return []
    visible = {core.LESSON_META_RE.sub('', line.rstrip()).rstrip() for line in text.splitlines()
               if line.startswith('- ') and not re.search(r'#private\b', line, re.I)}
    return [lesson for lesson in core.relevant_lessons(root, task)
            if lesson.removeprefix('(paths gone) ') in visible][:3]


def _notice_text(notices):
    result = []
    for notice in notices[:3]:
        if not isinstance(notice, dict): continue
        message = _clean(notice.get('message', ''), 120)
        suggestion = _clean(notice.get('suggest', ''), 80)
        if message: result.append(message + (f' (suggested: {suggestion}; ask first)' if suggestion else ''))
    return '; '.join(result) or 'None'


def build(root, task_id=None, *, notices=()):
    """Return a fixed-size result; callers supply notices and own their side effects."""
    task = _task(root, task_id)
    if not task:
        output = ['Task: No task selected. Run ws task list and claim the intended task.',
                  'Notices: ' + _notice_text(notices)]
        return '\n'.join(output)
    record = core.task_read(root, task['id'])
    raw = core.keep_ours(record['text']) if record.get('conflicted') else record['text']
    safe = core.strip_private(raw)
    meta = core.parse_meta(safe)
    title_match = re.search(r'^# (.+)$', safe, re.M)
    safe_title = title_match.group(1) if title_match else 'Title hidden or unavailable'
    safe_task = dict(task, title=safe_title)
    status = 'conflicted' if record.get('conflicted') else meta.get('status', 'unknown')
    claim = '' if record.get('conflicted') else core.claim_note(root, task['id'], meta)
    action = core.section(safe, 'Next action')
    original_action = core.section(raw, 'Next action')
    checkpoint = _clean(meta.get('checkpoint_at', ''), 70) or 'Not recorded'
    count = _clean(meta.get('checkpoint_count', '0'), 12)
    handoff = core.section(safe, 'Handoff')
    evidence = core.section(safe, 'Evidence')
    lessons = _visible_lessons(root, safe_task)
    notice_text = _notice_text(notices)
    lines = [f'Task: {_clean(task["id"], 100)} — {_clean(safe_title, 120)}',
             f'State: {_clean(status, 30)}; {_clean(claim, 120) or "unclaimed"}',
             f'Next action: {_clean(action, 240) or "Not saved"}',
             f'Blockers: {_clean(core.section(safe, "Blockers"), 240) or "None"}',
             f'Last checkpoint: {checkpoint} (count {count})',
             f'Handoff: {_latest(handoff, 400) or "None"}',
             f'Evidence: {_clean(evidence, 200) or "None"}',
             'Matching lessons: ' + ('; '.join(_clean(lesson, 120) for lesson in lessons) or 'None'),
             f'Notices: {notice_text}']
    eligible = not record.get('conflicted') and (not meta.get('claimed_by') or core._local_claim_matches(root, task['id'], meta))
    commands = checkpoint_commands(task['id'], original_action if action == original_action else '') if eligible else []
    lines += ['Checkpoint: ' + command for command in commands]
    if not eligible:
        lines.append('Checkpoint: unavailable until the task conflict or claim is resolved.')
    elif len(commands) < 2:
        lines.append('Checkpoint: exact command unavailable; review the saved next action first.')
    output = '\n'.join(lines)
    if len(output) > MAX_CHARS: raise core.WsError('Resume result exceeds its safety limit.')
    return output
