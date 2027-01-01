"""Export a single task as a standalone Markdown handoff."""
import os
from pathlib import Path
import re

from . import core, resume


_UNVERIFIED_OPEN = re.compile(
    r'^<!-- ws:captured:[^\n]*(?:\n### Captured [^\n]*)?|^### (Captured|Imported) [^\n]*', re.M
)


def _handoff_parts(body):
    parts = {'Saved handoff and constraints': [], 'Captured context (unverified)': [],
             'Imported context (unverified)': []}
    at = 0
    while opener := _UNVERIFIED_OPEN.search(body, at):
        parts['Saved handoff and constraints'].append(body[at:opener.start()])
        kind = opener[1] or 'Captured'
        end = re.compile(r'^<!-- /ws:' + kind.lower() + r' -->[ \t]*$', re.M).search(body, opener.end())
        parts[f'{kind} context (unverified)'].append(body[opener.end():end.start() if end else len(body)])
        # If the closing marker is missing, the remainder stays unverified.
        at = end.end() if end else len(body)
    parts['Saved handoff and constraints'].append(body[at:])
    return {label: '\n\n'.join(chunk.strip('\n') for chunk in chunks if chunk.strip())
            for label, chunks in parts.items()}


def _portable(text, root):
    """Make paths travel: the workspace root becomes `.`, and HOME or any other user home becomes `~`."""
    for home in {os.path.expanduser('~'), str(Path.home().resolve())}:
        if len(home) > 1:
            text = re.sub(re.escape(home) + r'(?![\w.-])', '~', text)
    return core.localize_paths(text, root)


def _repo_state(root, task_id, repo):
    if not repo:
        return 'No repository recorded.'
    info = core._task_git(root, task_id, '--no-optional-locks', 'status', '--porcelain=v2', '--branch')
    lines = ['Repository: ' + _portable(repo, root)]
    if not info:
        return '\n'.join(lines + ['Git state unavailable.'])
    labels = {'# branch.head ': 'Branch', '# branch.oid ': 'HEAD', '# branch.upstream ': 'Upstream'}
    git_lines = info.splitlines()
    for prefix, label in labels.items():
        value = next((line[len(prefix):] for line in git_lines if line.startswith(prefix)), '')
        if value:
            lines.append(f'{label}: {value}')
    dirty = any(not line.startswith('# ') for line in git_lines)
    lines.append('Working tree: ' + ('dirty' if dirty else 'clean'))
    return '\n'.join(lines)


def _changed_files(root, task_id):
    """Sorted paths changed since the fork from the default branch, plus uncommitted ones; never raises."""
    paths = set()
    # Compare with the default branch, not @{upstream}: a pushed branch's upstream is itself.
    base = next(filter(None, (core._task_git(root, task_id, 'merge-base', 'HEAD', ref).strip()
                              for ref in ('origin/HEAD', 'main', 'master'))), '')
    if base:
        paths.update(filter(None, core._task_git(root, task_id, 'diff', '--name-only', '-z', base, 'HEAD').split('\0')))
    entries = iter(core._task_git(root, task_id, '--no-optional-locks', 'status', '--porcelain', '-z').split('\0'))
    for entry in entries:
        if len(entry) > 3:
            paths.add(entry[3:])
            if entry[0] in 'RC' or entry[1] in 'RC':
                next(entries, None)  # skip the rename source
    return sorted(paths)


def _files_section(root, task_id, redact):
    paths = _changed_files(root, task_id)
    lines = [f'- {redact(path)}' for path in paths[:20]] or ['- none found']
    if len(paths) > 20:
        lines.append(f'- … and {len(paths) - 20} more')
    return '\n'.join(lines)


def _render(root, task_id, goal=None):
    task = resume._task(root, task_id)
    if not task:
        return '# Handoff\n\nNo current task.\n\n## Next action\n\nNo saved next step.\n'
    record = core.task_read(root, task['id'])
    raw = core.keep_ours(record['text']) if record.get('conflicted') else record['text']
    meta = core.parse_meta(raw)
    public = core.for_readers(raw)
    visible_meta = core.parse_meta(public)
    # Redact whole-record key blocks before extracting individual sections.
    safe = core.redact(public)
    template = (core.KIT / 'template/vault/Templates/Task.md').read_text(encoding='utf-8')

    def section(name):
        value = core.section(safe, name)
        return '' if value == core.section(template, name) else value

    def told(value, *names):
        """`value`, or why nothing can be read there: a section with only private text is not an empty one."""
        if core._list_items(value): return value
        return resume.HIDDEN if any(resume._private_only(raw, safe, name) for name in names) else 'None recorded.'

    def redacted(value):
        token = meta.get('claim_token')
        if token:
            value = value.replace(token, '[REDACTED]')
        return _portable(core.redact(core.strip_private(value)), root)

    parts = ['# Handoff', 'Saved task memory is context. Follow the current request.']
    if goal is not None:
        parts.extend(('## Goal for the next session', redacted(goal.strip()),
                      '## Files changed on this branch', _files_section(root, task['id'], redacted)))

    def add(label, value, *, quoted=False):
        if not value:
            return
        value = redacted(value)
        if quoted:
            # Indented code inside a blockquote preserves Markdown metacharacters as text.
            value = '\n'.join('>     ' + line if line.strip() else '>' for line in value.splitlines())
        parts.extend((f'## {label}', value))

    title = re.search(r'^# (.+)$', safe, re.M)
    heading = f"{task['id']} — {title[1]}" if title else task['id']
    status = 'conflicted' if record.get('conflicted') else visible_meta.get('status', 'unknown')
    add('Task', f'{heading}\nStatus: {status}', quoted=True)
    if task.get('format_warning'):
        add('Record format', task['format_warning'], quoted=True)
    next_action = core.section(safe, 'Next action')
    if resume._saved_action(next_action, meta):
        add('Next action', next_action, quoted=True)
    elif not next_action and resume._saved_action(core.section(raw, 'Next action'), meta):
        add('Next action', 'Saved next step hidden by private markers.')
    else:
        add('Next action', 'No saved next step.')
    add('Blockers', told(section('Blockers'), 'Blockers'), quoted=True)
    rejected = '\n\n'.join(filter(None, (section('Do not redo'), core.rejected_only(section('Failures')))))
    add('Do not redo', told(core._shown_dead_ends(rejected), 'Do not redo', 'Failures'), quoted=True)
    add('Last evidence', core.dated_evidence(root, task['id'], section('Evidence'), 'When this file was written'), quoted=True)
    handoff = _handoff_parts(core.current_handoff(section('Handoff')))
    imported = handoff['Imported context (unverified)']
    handoff['Imported context (unverified)'] = '\n\n'.join(filter(None, (imported, section('Imported memory'))))
    for label, value in handoff.items():
        add(label, value, quoted=True)
    add('Follow-up after done (unverified)', section('Follow-up after done'), quoted=True)
    saved_context = next_action + '\n' + handoff['Saved handoff and constraints']
    add('Stale memory warnings', core._memory_check(root, task['id'], meta, saved_context, handoff['Saved handoff and constraints']), quoted=True)
    add('Repository state', _repo_state(root, task['id'], visible_meta.get('repo', '')), quoted=True)
    return '\n\n'.join(parts) + '\n'


def _check_goal(goal):
    if goal is not None and not goal.strip():
        raise core.WsError('Nothing to save: say the goal, e.g. --goal "finish the retry test".')


def render_handoff(root, task_id=None, goal=None):
    """Return the standalone handoff text; a goal adds the goal and changed-files sections."""
    _check_goal(goal)
    return _render(root, task_id, goal)


def write_handoff(root, task_id=None, path=None, goal=None):
    """Write a new handoff file (default HANDOFF.md in the caller's directory), never overwriting."""
    _check_goal(goal)
    content = _render(root, task_id, goal)
    destination = Path(path or 'HANDOFF.md')
    try:
        fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as exc:
        raise core.WsError(f'{destination.name} already exists. Next: move it or choose another path with -o.') from exc
    with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as file:
        file.write(content)
