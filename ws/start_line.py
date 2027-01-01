"""What the user reads at session start: whether the last recorded check still counts, and a loud line when saved notes were not loaded."""
import json
import os
import re
from pathlib import Path

from . import core
from .check_age import PASS_WORDS, CheckAge

NOT_LOADED = 'Memory NOT loaded: '
PARTLY = 'Memory only partly loaded: '
NEW_TASK = 'until then the next save starts a new task.'
UNREADABLE = 'cannot be read'
PARTS = ('Evidence', 'Blockers', 'Next action', 'Handoff', 'Do not redo')  # what the brief reads; ws itself never removes one
CHECK_WORDS = (('The last recorded check is older', 'last recorded check older than the code'), ('The last recorded check failed', 'last recorded check failed'),
               ('Cannot tell', 'cannot tell whether the last recorded check still counts'))

ONLY_DOCS = re.compile(r'The last recorded check is older than (?!the code: )(.+?), the only change: ')  # check_age's words when no code changed


def shown(path):
    """A path for the user's line, on one line and with `~` for the home folder."""
    return ' '.join(core.printable(core.HOME_PATH_RE.sub('~', str(path))).split())


def damage(path):
    """What keeps a task record from being read, in the user's words; '' when it is fine."""
    try: data = core.retry_file_access(Path(path).read_bytes)
    except FileNotFoundError: return 'is gone'
    except OSError: return UNREADABLE
    if not data.strip(): return 'is empty'
    if b'\0' in data: return 'is damaged (it holds zero bytes)'
    text = data.decode('utf-8', 'replace').removeprefix('\ufeff').replace('\r\n', '\n')
    return '' if text.startswith('---\n') and '\n---' in text[4:] else 'has lost its header (the lines between `---`)'


def refuse_second(root, place, own):
    """Stop before a second, empty task is made for a branch whose own record was there at the last start or is still there damaged."""
    from . import handover
    known = handover.last(root, place=place).get('task', '')
    for task in dict.fromkeys((known, *own)):
        if not task: continue
        path = core.task_path(root, task)
        wrong = damage(path)
        if wrong and (task == known or wrong != 'is gone'):
            way = 'check its permissions' if wrong == UNREADABLE else 'restore it from a backup'
            raise core.MemoryTrouble(f'{NOT_LOADED}{shown(path)} {wrong}. Next: {way}; {NEW_TASK}')


def _parts(root, task):
    """(the parts of the record that are there, a digest of its body); ([], '') when it cannot be read."""
    try: text = core.read_text(core.task_path(root, task), [root])
    except (core.WsError, OSError): return [], ''
    return [p for p in PARTS if re.search(rf'^## {p}[ \t]*$', text, re.M)], core.digest_text(text.split('\n---', 1)[-1])[:16]


def cut_off(root, task):
    """The line for a record that lost whole parts since the last start; it ends once the record is changed."""
    from . import handover
    row = handover.last(root, task=task)
    if not isinstance(row.get('parts'), list): return ''
    parts, body = _parts(root, task)
    lost = [p for p in PARTS if p in row['parts'] and p not in parts]
    if not lost or row.get('seen', body) != body: return ''
    return f'{PARTLY}{shown(core.task_path(root, task))} lost its part{"s" * (len(lost) > 1)} {", ".join(lost)} since the last start. Next: restore it from a backup.'


def receipt(root, task, place):
    """What the next start compares with. After a cut the old parts stay, with the body the user was told about."""
    from . import handover
    parts, body = _parts(root, task)
    if cut_off(root, task): return {'place': place, 'parts': handover.last(root, task=task)['parts'], 'seen': body}
    return {'place': place, 'parts': parts}


NOTHING_YET = 'No saved memory yet for '  # core._summary_line


def with_tries(root, task, summary):
    """The summary line plus the number of tries, when `ws check --try` saved some."""
    from . import tries
    if not (count := len(tries.rows(root, task))): return summary
    if summary.startswith(NOTHING_YET): summary = 'No decision or next step saved yet for ' + summary[len(NOTHING_YET):]
    before, found, after = summary.partition('next: ')
    said = f'{count} measured tr{"ies" if count > 1 else "y"}: ws task tries'
    return f'{before if before.endswith(("· ", "Remembered: ")) else before + " · "}{said}' + (f' · {found}{after}' if found else '')


def with_check(root, task, summary):
    """The summary line plus whether the last `ws check` of this task still counts; unchanged when there was none."""
    if not task or not summary.startswith(('Remembered: ', NOTHING_YET)): return summary
    try:
        record = core.task_read(root, task, ['Evidence'])
        evidence = core.for_readers(record['sections']['Evidence'])
        newest = next((l.strip() for l in reversed(evidence.splitlines()) if l.strip().startswith(('- Check passed', '- Check failed'))), '')
        summary = with_tries(root, task, summary)
        if not newest: return summary
        checked = getattr(core._BRIEF_GIT, 'checked', None)  # the brief just compared these files: one answer, and not twice the time
        said = (('' if checked[2] else CHECK_WORDS[0][0]) if checked and checked[:2] == (task, newest) else
                CheckAge(root)(task, evidence, record['meta'].get('branch', ''), known=checked[1:] if checked and checked[0] == task else None))
    except (core.WsError, OSError, ValueError): return summary
    words = next((short for start, short in CHECK_WORDS if said.startswith(start)), 'last recorded check still counts')
    if docs := checked[3] if checked and checked[:2] == (task, newest) else (found := ONLY_DOCS.match(said)) and found[1]: words = f'only {docs} changed since the last recorded check'
    words += next((f', {passed}' for passed in PASS_WORDS.values() if f'; {passed}: ' in said), '')
    if newest.startswith('- Check passed') and (open_ := len(core.failed_earlier(evidence, lambda: core._task_repo(root, task)))): words += f', {open_} earlier failed check{"s" * (open_ > 1)} not run again since'
    if summary.startswith(NOTHING_YET): summary = 'No decision or next step saved yet for ' + summary[len(NOTHING_YET):]  # the check is saved
    before, found, after = summary.partition('next: ')
    return f'{before if before.endswith(("· ", "Remembered: ")) else before + " · "}{words}' + (f' · {found}{after}' if found else '')


def reply(client, line):
    """Hook output that tells the user, where the client can show it, and the assistant."""
    if client == 'antigravity': return {'injectSteps': [{'systemMessage': {'systemMessage': line}}]}
    if client == 'cursor': return {'additional_context': line}
    context = {'hookSpecificOutput': {'hookEventName': 'SessionStart', 'additionalContext': line}}
    return {'systemMessage': line, **context} if client in ('claude', 'codex') else context


LONGEST = 600  # characters of a failure; `lost_main` keeps its command well below it


def failed(client, exc, root=None):
    """Hook output when the brief itself failed: the session goes on, but nobody takes silence for an empty memory.

    `root` is the private folder that the hook command names; when it is the trouble, the line says so."""
    text = str(exc)
    if root and (trouble := folder_trouble(root)): exc = core.WsError(trouble); text = trouble
    if isinstance(exc, core.WsError) and text.startswith(('No workspace found here', 'Hook input must be')): return {}
    if isinstance(exc, OSError): text = f'{shown(exc.filename or "a file")}: {exc.strerror or exc}. Next: check that path, then run `ws brief`.'
    elif not isinstance(exc, core.WsError): text = f'{type(exc).__name__}: {text}. Next: run `ws doctor`.'
    text = ' '.join(core.redact(core.printable(text)).split())
    return reply(client, NOT_LOADED + (text if len(text) <= LONGEST else text[:LONGEST - 1] + '…'))


def lost_main(folder):
    """For a worktree whose main folder was moved or renamed: the way back; '' for anything else."""
    try: main = core.read_text(Path(folder) / '.git').strip().removeprefix('gitdir: ')
    except (core.WsError, OSError): return ''
    if not main or Path(folder, main).exists(): return ''
    command = core.command_line(['git', 'worktree', 'repair', str(folder)])
    # `failed` joins spaces and hides controls: a command that would not survive that names another folder, so it is not printed.
    exact = command.isprintable() and len(command) <= 300 and ' '.join(core.redact(core.printable(command)).split()) == command
    step = f'`{command}`' if exact else '`git worktree repair` followed by the path of this worktree in quotes'
    return f'Git no longer finds the main folder of this worktree. Next: in that folder\'s new place run {step}, then `ws start` there.'


def gone(folder):
    """The private folder is not where the link says: the ways out, in the order in which they are likely."""
    return (f'the private folder {shown(folder)} is gone. Next: if you moved it, run `ws start --workspace "NEW-PLACE"` in this repository; '
            'if its disk is not connected, connect it; otherwise restore the folder from a backup.')


def link_trouble(repo):
    """Which end of the link between a repository and its private folder is broken, and the way out; '' when it is neither."""
    link = Path(repo) / '.ws-start.json'
    try: target = json.loads(core.retry_file_access(link.read_text, encoding='utf-8'))
    except OSError: return f'{shown(link)} cannot be read. Next: check its permissions.'
    except (ValueError, RecursionError):
        return f'{shown(link)} is damaged. Next: restore it from a backup; your notes are not in this file, they are in the private folder. Without a backup: move it away, remove the `ai-dev-workspace` entry from `.mcp.json`, then run `ws start` (with `--workspace <folder>` if you had chosen a folder for your notes).'
    target = target.get('workspace') if isinstance(target, dict) else None
    return folder_trouble(target) if isinstance(target, str) and Path(target).is_absolute() else ''


def require_link(folder):
    """Stop with the words of `ws brief` when the link of this folder, or of one above it, is broken; a hook that names the private folder never reads it."""
    if not isinstance(folder, (str, Path)): return
    folder = Path(folder).resolve()
    for candidate in (folder, *folder.parents):
        if os.path.lexists(candidate / '.ws-start.json'):
            core._linked_root(candidate); return


def folder_trouble(target):
    """What is wrong with the private folder itself, and the way out; '' when its workspace.json is fine."""
    file = Path(target) / 'workspace.json'
    try: value = core.json_loads(core.retry_file_access(file.read_text, encoding='utf-8'))
    except FileNotFoundError:
        return f'{shown(file)} is gone. Next: restore it from a backup.' if Path(target).is_dir() else gone(target)
    except OSError: return f'{shown(file)} cannot be read. Next: check the permissions of that folder.'
    except (ValueError, RecursionError): value = None
    return '' if isinstance(value, dict) else f'{shown(file)} is damaged. Next: restore it from a backup, or fix the JSON by hand.'
