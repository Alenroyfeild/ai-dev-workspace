"""Read-only lesson suggestions from recurring dead ends, duplicate lessons and stale paths; saving stays with `ws lesson add`."""
import fnmatch
import json
import re
import subprocess
from pathlib import Path
from . import core

THRESHOLD = .6          # same word-set overlap as lesson_rules.candidates
MAX_ENTRIES = 200       # same scan bound as lesson_rules.candidates
MAX_SUGGESTIONS = 30
SNIPPET = 160
PATH_RE = re.compile(r'(?<![\w./-])((?:[\w.-]+/)+[\w.-]*\w\.[A-Za-z]\w{0,7})(?![\w/])')


def _clean(text):
    return core.redact(' '.join(core.plain_text(str(text)).split()))


def _snip(text):
    text = _clean(text)
    return text if len(text) <= SNIPPET else text[:SNIPPET - 3].rsplit(' ', 1)[0] + '...'


def _sim(a, b):
    return len(a & b) / len(a | b) if a and b else 0.0


def _entries(rows, limit=MAX_ENTRIES):
    out = []
    for row in rows[:limit]:
        words = core._words(str(row.get('text', ''))) - {'redacted'}
        if len(words) >= 3: out.append((row, words))
    return out


def _groups(entries):
    """Single-link clusters of entries whose word sets overlap at THRESHOLD or more."""
    parent = list(range(len(entries)))
    def find(i):
        while parent[i] != i: parent[i] = parent[parent[i]]; i = parent[i]
        return i
    for i in range(len(entries)):
        for j in range(i + 1, len(entries)):
            if _sim(entries[i][1], entries[j][1]) >= THRESHOLD: parent[find(j)] = find(i)
    clusters = {}
    for i in range(len(entries)): clusters.setdefault(find(i), []).append(i)
    return [c for c in clusters.values() if len(c) > 1]


def _boilerplate_key(text):
    """Text without links and dates: lines that differ only there were generated per task (pointers to each task's log)."""
    text = re.sub(r'\[\[[^\]]*\]\]|\[[^\]]*\]\([^)]*\)|\d{4}-\d\d-\d\d', ' ', str(text))
    return ' '.join(text.lower().split())


def _match(name, glob):
    """fnmatch, plus `**/` standing for zero or more directories (src/**/*.py matches src/a.py)."""
    return fnmatch.fnmatchcase(name, glob) or ('**/' in glob and fnmatch.fnmatchcase(name, glob.replace('**/', '')))


def _item(kind, action, evidence, proposal, basis):
    ident = 'S-' + core.digest_text(json.dumps([kind, evidence], sort_keys=True))[:10]
    return {'id': ident, 'kind': kind, 'action': action, 'evidence': evidence, 'proposal': proposal, 'basis': basis}


def suggest(lessons, dead_ends, files=None):
    """lessons: [{'text', 'paths'}]; dead_ends: [{'task', 'text'}]; files: repo-relative paths or None (path check skipped).
    Pure: no reads, no writes."""
    found = []
    lesson_entries = _entries(lessons)
    # (a) dead ends repeated in 2+ tasks and not already covered by a saved lesson
    entries = _entries(dead_ends)
    for group in _groups(entries):
        tasks = sorted({entries[i][0]['task'] for i in group})
        texts = {entries[i][0]['text'] for i in group}
        if len(tasks) < 2 or len(texts) > 1 and len({_boilerplate_key(t) for t in texts}) == 1: continue  # differ only in links/dates: per-task tool output
        if any(_sim(entries[i][1], lw) >= THRESHOLD for i in group for _, lw in lesson_entries): continue
        text = _snip(entries[group[0]][0]['text'])
        found.append(_item('recurring-dead-end', 'add-lesson', {'tasks': tasks, 'lines': [_snip(entries[i][0]['text']) for i in group[:4]]},
                           text, f'{len(tasks)} tasks record a dead end with at least 60% word overlap; no saved lesson covers it.'))
    # (b) lessons that look like duplicates of each other
    for group in _groups(lesson_entries):
        found.append(_item('duplicate-lessons', 'merge', {'lessons': [_snip(lesson_entries[i][0]['text']) for i in group[:4]]},
                           _snip(lesson_entries[group[0]][0]['text']), 'Lessons overlap by at least 60% of their words; keep one and delete the others from Learnings.md.'))
    # (c) lessons whose path globs match nothing, or that name a file that is gone
    if files is not None:
        have = set(files)
        for row in lessons[:MAX_ENTRIES]:
            globs = [p for p in row.get('paths', []) if isinstance(p, str) and p]
            missing = globs if globs and not any(_match(f, g) for f in have for g in globs) else []
            named = [p for p in dict.fromkeys(PATH_RE.findall(str(row.get('text', '')))) if p not in have and not any(c in p for c in '*?[')]
            gone = (missing + named)[:4]
            if gone:
                found.append(_item('stale-path', 'review-path', {'lesson': _snip(row.get('text', '')), 'missing': [_clean(g)[:120] for g in gone]},
                                   '', 'The path no longer exists in the workspace or linked repo; update the paths or retire the lesson.'))
    return {'suggestions': found[:MAX_SUGGESTIONS], 'total': len(found), 'paths_checked': files is not None,
            'note': 'Read-only. Nothing was saved; after review, save a lesson with `ws lesson add`.'}


def _lessons(root):
    out = []
    for line in core.lesson_search(root, ''):
        if re.search(r'#private\b', line, re.I): continue
        match = core.LESSON_META_RE.search(line.rstrip()); meta = {}
        if match:
            try: meta = json.loads(match[1])
            except ValueError: pass
            line = line[:match.start()]
        if not isinstance(meta, dict): meta = {}
        text = re.sub(r'^-\s*(?:\d{4}-\d\d-\d\d\s+)?', '', core.strip_private(line).rstrip())
        text = re.sub(r'(?<!\w)#[\w-]+', ' ', text)
        paths = meta.get('paths', []); paths = paths if isinstance(paths, list) else []
        if text.strip(): out.append({'text': text, 'paths': paths})
    return out


def _dead_ends(root):
    skip = set()
    for template in (core.KIT / 'template/vault/Templates/Task.md', Path(root) / 'vault/Templates/Task.md'):  # kit and workspace placeholders
        try: text = template.read_text(encoding='utf-8')
        except OSError: continue
        skip |= {i for n in ('Do not redo', 'Failures') for i in core._list_items(core.section(text, n))}
    out = []
    for task in core.task_list(root):
        try: sections = core.task_read(root, task['id'], ['Do not redo', 'Failures'])['sections']
        except (core.WsError, OSError): continue
        for name in ('Do not redo', 'Failures'):
            body = core.strip_private(re.sub(r'<!-- ws:captured:.*?<!-- /ws:captured -->', '', sections[name], flags=re.S))
            for item in core._list_items(core.rejected_only(body, name)):
                if item in skip or item.lower().rstrip('.') in ('none', 'none yet') or re.search(r'#private\b', item, re.I): continue
                out.append({'task': task['id'], 'text': item})
    return out


def _files(root):
    """Tracked and untracked-unignored files of the workspace and its linked repos; None when no git listing worked."""
    paths = [Path(root)]
    try:
        paths += [core.repo_path(root, p) for p in core.config(root).get('repos', []) if isinstance(p, str) and p]
        for task in core.task_list(root):
            repo = core.task_read(root, task['id'], ['Objective'])['meta'].get('repo')
            if repo: paths.append(core.repo_path(root, repo))
        roots = core.read_roots(root)
    except (core.WsError, OSError, ValueError): return None
    files, seen = set(), set()
    for path in paths:
        if path in seen or not path.is_dir(): continue
        seen.add(path)
        try: core.inside(path, roots)
        except core.WsError: continue
        try: out = core.git_read(path, 'ls-files', '-z', '--cached', '--others', '--exclude-standard')
        except (OSError, subprocess.SubprocessError, ValueError): continue
        files.update(f for f in out.split('\0') if f)
    return sorted(files) or None


def collect(root):
    """Read the workspace (Learnings.md, task dead ends, git file lists) and return suggest()'s result."""
    root = Path(root).resolve()
    return suggest(_lessons(root), _dead_ends(root), _files(root))


def render(result):
    lines = [f"{result['total']} suggestion(s)" + ('' if result['paths_checked'] else '; path check skipped (no git file list)')]
    for s in result['suggestions']:
        ev = s['evidence']
        detail = ('tasks ' + ', '.join(ev['tasks']) if 'tasks' in ev else '; '.join(ev.get('lessons', [ev.get('lesson', '')])))
        lines.append(f"- {s['id']} {s['kind']} -> {s['action']}: {detail}" + (f" | missing: {', '.join(ev['missing'])}" if 'missing' in ev else ''))
        if s['proposal']: lines.append(f'    proposed lesson: {s["proposal"]}')
    lines.append(result['note'])
    return '\n'.join(lines)
