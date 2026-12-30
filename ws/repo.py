"""Private repo wiring; workspace memory stays outside the code checkout."""
import base64
import contextlib
import datetime
import difflib
import errno
import hashlib
import io
import json
import os
import re
import shlex
import stat
import shutil
import subprocess
import sys
import time
from pathlib import Path
from . import closed_followup, core, setup, upgrade, memory_import, safe_delete, codex_rules, start_line

LINK = '.ws-start.json'
TEMPORARY = '**/' + core.TEMPORARY + '*'  # its line in the exclude file
CLAUDE_RULE = '.claude/rules/ai-dev-workspace.md'
RULES_MARK = b'Private task memory: '  # first line of the instruction text ws writes
# Written up to 0.4.1 and now removed on refresh: either one stops its client from reading the project's AGENTS.md.
RETIRED = {'CLAUDE.local.md': 'claude', 'AGENTS.override.md': 'codex'}
FILES = (CLAUDE_RULE, 'CLAUDE.local.md', 'AGENTS.override.md', '.claude/settings.local.json', '.codex/hooks.json', '.mcp.json', '.codex/config.toml', '.codex/config.toml.ws-backup', '.cursor/hooks.json', '.cursor/mcp.json', '.cursor/rules/ws-current-task.mdc', '.github/hooks/ws.json', '.github/copilot-instructions.md', '.vscode/mcp.json', '.gemini/settings.json', 'GEMINI.md', '.agents/mcp_config.json', '.agents/hooks.json', codex_rules.NAME)


def path(repo, name):
    target = repo / name
    core.inside(target, [repo])
    if any(core.is_link(p) for p in (target, *target.parents) if p == repo or repo in p.parents):
        raise core.WsError('Start refuses symlinked local files: ' + name)
    return target


def load(repo):
    data = json.loads(core.retry_file_access(path(repo, LINK).read_text, encoding='utf-8'))
    if not isinstance(data, dict) or not isinstance(data.get('files'), dict) or any(n not in FILES for n in data['files']):
        raise core.WsError('Invalid start record; restore .ws-start.json before ws start --undo.')
    _settle(repo, data)
    return data


CODEX_CONFIG = '.codex/config.toml'
CHECKSUMS = ('sha', 'owned', 'block_sha')


def _settle(repo, state):
    """A stop can leave the record ahead of a file: while the file still has its earlier content, the earlier checksums apply."""
    for name, entry in list(state['files'].items()):
        was = entry.get('was') if isinstance(entry, dict) else None
        if was is None: continue
        old = base64.b64decode(entry['before']) if entry.get('before') is not None else None
        try:
            target = path(repo, name)
            current = target.read_bytes() if target.is_file() else None
        except OSError: continue
        except core.WsError:  # a link, which ws never writes
            if not was and old is None: del state['files'][name]
            continue
        # A new entry ({}) was never written when the file is as before, or changed and holds nothing of ws.
        if not was and (current == old or current is not None and hashlib.sha256(current).hexdigest() != entry.get('sha') and not _ws_left(repo, name)):
            del state['files'][name]
            continue
        if current is None: continue
        sha = hashlib.sha256(current).hexdigest()
        if sha != entry.get('sha'):
            ours = (sha == was.get('sha') or name in JSON_FILES and 'owned' in was and _owned_digest(name, current) == was['owned']
                    or name == '.codex/config.toml' and 'block_sha' in was and codex_refresh(current, {**entry, **was}, None, remove=True) is not None)
            if not ours: continue  # edited: keep both
            entry.update(was)
        del entry['was']


def record_file(repo, state, name, data):
    target = path(repo, name)
    previous = target.read_bytes() if target.exists() else None
    entry = state['files'].get(name)
    if entry and name not in JSON_FILES and hashlib.sha256(previous or b'').hexdigest() != entry['sha']:  # JSON files are merged from their current bytes
        raise core.WsError('Local file changed; review it before ws start: ' + name)
    if entry is None:
        entry = dict(before=base64.b64encode(previous).decode() if previous is not None else None)
        state['files'][name] = entry
    entry.setdefault('was', {k: entry[k] for k in CHECKSUMS if k in entry})  # the record is written first; see _settle
    entry['sha'] = hashlib.sha256(data).hexdigest()
    if name in JSON_FILES: entry['owned'] = _owned_digest(name, data)
    core.atomic_write(path(repo, LINK), json.dumps(state, indent=2) + '\n')
    core.atomic_write(target, data)
    del entry['was']


def moved(repo, state):
    """The listed repo path this record was written for when the folder moved or copied; '' otherwise."""
    try: repos = core.config(Path(state['workspace'])).get('repos', [])
    except (OSError, ValueError, TypeError, KeyError): return ''
    old = os.path.abspath(state['exclude'])
    if str(repo) in repos: return ''
    main = next((r for r in repos if isinstance(r, str) and old == os.path.join(os.path.abspath(r), '.git', 'info', 'exclude')), '')
    return main or _moved_worktree(repo, state, repos)


def _moved_worktree(repo, state, repos):
    """The listed path a linked worktree had before `git worktree move`; '' when that is not certain.

    Its exclude file is the main folder's, so only the path in its own record tells. Never the branch: a workspace can
    hold several projects, and two of them can use the same branch name. A record of 0.4.2 or older has no path;
    then a workspace that lists one folder only is certain."""
    if not (repo / '.git').is_file() or Path(state['exclude']).resolve() != own_exclude(repo).resolve(): return ''
    old = state['repo'] if 'repo' in state else repos[0] if len(repos) == 1 else ''
    if not isinstance(old, str) or old not in repos: return ''
    # A link at the old place that leads here (projects moved to another disk) is this same folder.
    if not os.path.lexists(old) or core._same_folder(Path(old), repo): return old
    # Something else is there now. Git itself must list this folder as a worktree, and nothing there may use the same notes: else the
    # record here can be a copy of the one there.
    record = Path(old) / LINK
    free = not os.path.lexists(record) or _named_workspace(record.parent) not in (None, Path(state['workspace']).resolve())
    return old if 'repo' in state and core._worktree_home(repo) and free else ''


def _uses(folder, root):
    """Whether this folder has a setup record that names this workspace, or one that cannot be read."""
    return os.path.lexists(Path(folder) / LINK) and _named_workspace(folder) in (None, root.resolve())


def _vacated(old, repo, root):
    """Whether nothing of the repository in `repo` is left at the path it was moved from: no folder, no repository, another project than the
    one that the notes name, a worktree added there since, or a repository that was made (`git clone`, or `git init` and `git pull`) after
    this one and after the last note was saved there. Else `repo` was copied, and what is there keeps its records, also while it has no
    setup (`ws start --undo`, `git clean`)."""
    if not os.path.lexists(Path(old) / '.git'): return True
    theirs, mine = core._files_common(Path(old)), core._files_common(repo)
    if theirs and core._same_folder(theirs, mine):
        return (Path(old) / '.git').is_file() and not _uses(old, root) and core._git_at(old, 'rev-parse', '--absolute-git-dir') != core._git_at(repo, 'rev-parse', '--absolute-git-dir')
    there, here, first = _git_log(old), _git_log(repo), core._git_at(repo, 'rev-list', '--max-parents=0', 'HEAD')
    if set(there) & set(here): return False  # a copy brings the lines of its original along
    times, commits = _saved_there(root, old)
    if theirs and first and all(core._holds(theirs, one) is False for one in first): return any(core._holds(mine, one) for one in commits)  # else either of the two may have saved them
    if _uses(old, root): return False
    made = re.match(r'0+ .*> (\d+) [+-]\d{4}\t', there[0]) if there else None  # its first line of all: `git gc` drops old ones
    began = re.search(r'> (\d+) [+-]\d{4}\t', here[0]) if here else None
    return bool(made and began and times) and int(began[1]) <= int(made[1]) and max(times) <= int(made[1])


def _saved_there(root, folder):
    """(when notes were saved for this folder, in seconds; the commits they name). A task names its last claim and its last change."""
    metas = {}; core.task_list(root, metas); metas = {name: meta for name, meta in metas.items() if meta.get('repo') and core.repo_path(root, meta['repo']) == Path(folder).resolve()}
    texts, commits = [meta.get(name) or '' for meta in metas.values() for name in ('claimed_at', 'updated')], [_saved_at(root, name, meta)[1] for name, meta in metas.items()]
    return [datetime.datetime.fromisoformat(text).timestamp() for text in texts if re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d', text)], set().union(*commits)


def _git_log(folder):
    """The lines of the file in which Git notes every move of HEAD here."""
    try: return (Path(folder) / core._git_at(folder, 'rev-parse', '--git-path', 'logs/HEAD')[0]).read_text(encoding='utf-8', errors='replace').splitlines()
    except (OSError, IndexError): return []


def _saved_by_original(repo, root, task, common, assistants, memory_dir, no_import, *kept):
    """Why `ws start` does not give a copy or clone the notes that the original saved in this folder, and both ways on."""
    original = common.parent if common.name == '.git' else common
    return (f'Nothing was changed. Task {task} was saved in {repo} by the repository {original}, and this folder now belongs to a copy or clone of it. '
            f'Next: to go on with its notes here, run\n  {setup_command(["ws", "--workspace-root", str(root), "release", task])}\n  {_rerun(assistants, root, memory_dir, no_import, *kept)}\n'
            f'or, to begin with new notes here,\n  {_rerun(assistants, _free_workspace(root, repo), memory_dir, no_import, *kept)}')


def _belongs_elsewhere(repo, root, state):
    """Why `ws start` does not connect this folder to the workspace in its record, and for a linked worktree the way out."""
    first = 'Linked workspace belongs elsewhere; '
    if not (repo / '.git').is_file(): return first + 'review .ws-start.json or undo this repo setup.'
    fresh = f'To begin with new notes here: `ws start --undo`, then `ws start`. The old notes stay in {root}.'
    old = state.get('repo')
    if isinstance(old, str) and old and os.path.lexists(old):
        return first + f'nothing was changed. This worktree was set up at {old}, and something else is there now. {fresh}'
    return first + (f'nothing was changed. This worktree was set up in another place, and ws cannot tell which folder of {root} it was. '
                    'To keep its notes, move it back with `git worktree move`, run `ws start` there, then move it again and run `ws start` here. ' + fresh)


def own_exclude(repo):
    """This repo's Git exclude path; a symlinked .git, git dir, info dir or exclude file is refused before any resolve."""
    expected = Path(subprocess.check_output(['git', '-C', str(repo), 'rev-parse', '--git-path', 'info/exclude'], encoding='utf-8', errors='replace').strip())
    if not expected.is_absolute(): expected = repo / expected
    # .git may be a gitdir-pointer file (worktree/submodule): git's own answer is checked instead of .git/info/exclude.
    parts = [repo / '.git', expected.parent.parent, expected.parent, expected]
    if any(p.is_symlink() for p in parts): raise core.WsError('This repo\'s Git exclude file is a symlink (or under one); restore a plain file before ws start or undo.')
    return expected


def exclusions(repo, state, gone_ok=False):
    exclude = Path(state['exclude'])
    expected = own_exclude(repo)
    if exclude.resolve() != expected.resolve():
        if not moved(repo, state) and not (gone_ok and _block_gone(repo, state)): raise core.WsError('Start record points at another Git exclude file; restore it before undo.')
        exclude = expected  # moved or copied, or Git keeps its data elsewhere now: only this repo's own exclude file is used
    if exclude.is_symlink(): raise core.WsError('Local Git exclude changed to a symlink; restore it before undo.')
    block = base64.b64decode(state['exclude_block'])
    if 'exclude_was' in state and exclude.is_file():  # stopped between the record and the exclude file
        data = exclude.read_bytes()
        if block not in data and block.replace(b'\n', b'\r\n') not in data: block = base64.b64decode(state['exclude_was'])
    if state.get('complete') is False and 'exclude_before' in state:
        current = exclude.read_bytes() if exclude.is_file() else b''
        before = base64.b64decode(state['exclude_before'])
        intended = before + block
        if current != intended and intended.startswith(current) and current.startswith(before):
            core.atomic_write(exclude, before)
            return exclude, b''
    if state.get('complete') is False and 'exclude_previous' in state and (not exclude.is_file() or exclude.read_bytes().count(block) != 1):
        previous = base64.b64decode(state['exclude_previous'])
        if not previous and (not exclude.exists() or block.splitlines()[1] not in exclude.read_bytes()): return exclude, b''
        block = previous
    if exclude.is_file() and exclude.read_bytes().count(block) != 1 and exclude.read_bytes().count(block.replace(b'\n', b'\r\n')) == 1: block = block.replace(b'\n', b'\r\n')  # a Windows editor rewrote the line endings
    if gone_ok and _block_gone(repo, state): return exclude, b''
    if not exclude.is_file() or exclude.read_bytes().count(block) != 1: raise core.WsError('Git exclude block changed; restore the recorded block before ws start --undo.')
    return exclude, block


def _block_gone(repo, state=None):
    """Whether the exclude file that Git reads here has not even the first line of the block that hides the setup files: `.git` was
    deleted or replaced, or its data lies at another place now."""
    try:
        exclude, record = own_exclude(repo), state or load(repo)
        first = base64.b64decode(record['exclude_block']).split()[1]
        return first not in (exclude.read_bytes().split() if exclude.is_file() else [])
    except (OSError, ValueError, TypeError, LookupError, core.WsError, subprocess.SubprocessError): return False  # reported where the block is needed


def _lines_missing(repo, state=None):
    """Whether the setup files are no longer listed in the exclude file: the block is gone, and not only its marks. The lines of
    another checkout, which shares this file, do not count: they go when that one is undone."""
    if not _block_gone(repo, state): return False
    exclude, record = own_exclude(repo), state or load(repo)
    paths = {line for line in base64.b64decode(record['exclude_block']).splitlines() if line.startswith(b'/')}
    others = rb'# ws:start:[0-9a-f]+\r?\n(?:/[^\r\n]*\r?\n)*# /ws:start\r?\n'
    return not paths <= set(re.sub(others, b'', exclude.read_bytes()).splitlines() if exclude.is_file() else [])


def open_to_git(root):
    """Started repos where the next `git add -A` would take the setup files."""
    return [str(p) for p in core.read_roots(root)[1:] if (p / LINK).is_file() and core._git_at(p, 'rev-parse', '--show-prefix') == [''] and _lines_missing(p)]  # [''] = the top of a repository


def hide_again(repo, root, state, yes, dry_run, same=False):
    """Put the block back when `.git` was replaced or lies elsewhere; one that somebody changed stays as it is. False: the answer was no.
    `same`: a person has just said that the notes belong here."""
    if state.get('complete') is False: return True
    if not _lines_missing(repo, state):
        if core._git_at(repo, 'ls-files', '--', LINK): _take_out(repo, state)  # nobody tracks the record on purpose
        return True
    exclude = own_exclude(repo)
    print(f'The lines that hide the setup files of ws are missing from {exclude}. They go back in.', file=sys.stderr)
    if not same and _earlier_notes(root, repo)[1] is False and core._git_at(repo, 'rev-parse', '--is-shallow-repository') == ['false']:  # a fresh history of the same project looks alike
        print('This repository has none of the commits that your notes name. If it is another project, run `ws start --undo`, then `ws start`: it shows the command for notes of its own.', file=sys.stderr)
    agreed = confirm(yes, dry_run); state['exclude'] = str(exclude)
    if not agreed: return dry_run
    with core.lock(Path(state['workspace'])):
        if _lines_missing(repo, state):  # another `ws start` may have written them since the question
            core.atomic_write(exclude, (exclude.read_bytes() if exclude.is_file() else b'') + base64.b64decode(state['exclude_block']))
        record = load(repo)  # after the lines: a run that stops here is finished by the next one
        if record['exclude'] != str(exclude): core.atomic_write(path(repo, LINK), json.dumps(dict(record, exclude=str(exclude)), indent=2) + '\n')
    _take_out(repo, state)
    return True


def _take_out(repo, state):
    """Print the command for the setup files that Git tracks; ws itself changes nothing in the index."""
    tracked = subprocess.check_output(['git', '-C', str(repo), 'ls-files', '-z', '--', LINK, *state['files']], encoding='utf-8', errors='replace').split('\0')[:-1]
    if tracked: print('Git tracks setup files of ws here. This takes them out of the next commit; commits that have them keep them:\n  '
                      + setup_command(['git', '-C', str(repo), 'rm', '--cached', '-f', '--', *tracked]), file=sys.stderr)  # -f: also when they are staged and changed since; the files stay


def restore_file(repo, state, name, outside=False, tracked=False, redo=False):
    """Put one recorded file back as it was before ws wrote it and drop it from the record; False if it was edited since.
    A file the user deleted stays deleted; its earlier text is backed up (`outside` the workspace when that is being deleted).
    A `tracked` file is never deleted: where restoring would delete it, it is emptied if it is a JSON or TOML file holding
    only what ws wrote, unchanged; otherwise it is left as it is and False is returned.
    An edited Codex file loses only the table ws wrote; not in a `redo`, whose fresh setup never writes into a user's file."""
    entry = state['files'][name]
    if name in (CLAUDE_RULE, *RETIRED) and off_limits(repo, name).startswith('it is a symlink'):  # never write through a link
        if entry['before'] is not None: return False
        del state['files'][name]
        return True
    target = path(repo, name)
    old = base64.b64decode(entry['before']) if entry['before'] is not None else None
    current = target.read_bytes() if target.exists() else None
    if current is None:  # the user deleted it; their earlier text is never dropped
        if old: print(f'{name}: you deleted it, so it stays deleted. Your text from before `ws start` is saved in {_backup(Path(state["workspace"]), name, old, outside)}', file=sys.stderr)
        del state['files'][name]
        return True
    if name in JSON_FILES:  # the sha cannot tell: refresh records merged bytes, so always take out only ws's entries
        rest = stripped(name, current, old)
        if rest is not None and target.read_bytes() != current: current = target.read_bytes(); rest = stripped(name, current, old)  # an edit just landed: strip ws's entries from the new bytes
        if rest is None: return False
        base = stripped(name, old) if old else {}  # a zero-byte original is no JSON, and restores as zero bytes
        # ws added the version; a different value is the user's, and the version stays once the user's own hooks need it.
        if name == '.cursor/hooks.json' and rest.get('version') == WS_CURSOR_VERSION and 'version' not in (base or {}) and rest.get('hooks') == (base or {}).get('hooks'): del rest['version']
        if old is None and not rest:
            if not tracked: target.unlink(missing_ok=True)
            elif entry.get('owned') != _owned_digest(name, current) and hashlib.sha256(current).hexdigest() != entry['sha']: return False  # the user changed ws's entries
            else: core.atomic_write(target, _dump_json(rest, current))
        elif old is not None and rest == base: core.atomic_write(target, old)  # no user additions: byte-exact restore
        else: core.atomic_write(target, _dump_json(rest, current))
        del state['files'][name]
        return True
    if current != old and hashlib.sha256(current).hexdigest() != entry['sha']:
        rest = codex_refresh(current, entry, None, remove=True) if name == CODEX_CONFIG and not redo else None
        if rest is None: return False
        old = rest if rest.strip() else None  # the user's own lines, or nothing but blank ones
    if old is None:
        if not tracked: target.unlink(missing_ok=True)
        elif name == '.codex/config.toml': core.atomic_write(target, b'')  # unchanged since ws created it, so all of it is ws's
        else: return False
    else: core.atomic_write(target, old)
    del state['files'][name]
    return True


def setup_command(arguments):
    """Shell-copyable recovery commands; Windows examples are for PowerShell, which also reads curly single quotes as quotes."""
    if not core.WINDOWS:
        return core.command_line(arguments)
    return ' '.join(arg if i == 0 or (i == 1 and arguments[0] == 'ws') or re.fullmatch('--[a-z-]+', arg) else "'" + re.sub("(['\u2018\u2019\u201a\u201b])", r'\1\1', arg) + "'"
                    for i, arg in enumerate(arguments))


def reconnect_commands(project, state=None):
    """Keep the original checkout, private workspace and selected clients in the undo/reconnect plan."""
    try:
        project = Path(project).resolve()
        state = load(project) if state is None else state
        root = state.get('workspace')
        clients = state.get('assistants', ['claude', 'codex'])
        if (not isinstance(root, str) or not Path(root).is_absolute()
                or core.LINE_BREAK_RE.search(root) or core.LINE_BREAK_RE.search(str(project))
                or not isinstance(clients, list) or not clients
                or any(not isinstance(c, str) or c not in setup.assistant_names() or c == 'ollama' for c in clients)
                or not (Path(root) / 'workspace.json').is_file()):
            return []
        cfg = core.config(Path(root))
        if not isinstance(cfg, dict) or str(project) not in cfg.get('repos', []):
            return []
        return [setup_command(['cd', str(project)]), 'ws start --undo',
                setup_command(['ws', 'start', '--workspace', root, '--assistants', ','.join(clients), '--no-import'])]
    except (OSError, ValueError, TypeError, RuntimeError, RecursionError):
        return []


def reconnect_text(project, state=None):
    commands = reconnect_commands(project, state)
    if not commands:
        return 'Review the recorded workspace and assistant selection first; do not reconnect to a different workspace.'
    return '\n'.join('  ' + command for command in commands)


def undo(repo, state, outside=False, redo=False):
    reconnect = reconnect_commands(repo, state)
    gone = not os.path.exists(state['workspace'])  # before any backup below recreates the folder
    for name in state['files']:  # a file too deeply nested to read stops the undo before anything is removed
        if name in JSON_FILES and path(repo, name).is_file(): stripped(name, path(repo, name).read_bytes())
    exclude, block = exclusions(repo, state, gone_ok=True)  # with a new `.git` there is nothing to take out
    listed = subprocess.check_output(['git', '-C', str(repo), 'ls-files', '-z', '--', LINK, *state['files']], encoding='utf-8', errors='replace')
    tracked = set(listed.split('\0'))
    if LINK in tracked: raise core.WsError(f'Git tracks {LINK}, so ws removed nothing. Next: run `{setup_command(["git", "-C", str(repo), "rm", "--cached", "-f", "--", LINK])}`, then `ws start --undo` again.')
    kept, left = [], {}
    for name in state.get('left', []):  # tracked files an earlier, unfinished undo could not clear
        if name in FILES and (what := _ws_left(repo, name)): left[name] = what
    config = state['files'].get(CODEX_CONFIG)
    backup = CODEX_CONFIG + '.ws-backup'
    if config and backup in state['files']:
        target = path(repo, CODEX_CONFIG)
        old = base64.b64decode(config['before']) if config['before'] is not None else None
        current = target.read_bytes() if target.exists() else None
        if (current is not None and current != old and hashlib.sha256(current).hexdigest() != config['sha']
                and (redo or codex_refresh(current, config, None, remove=True) is None)):
            if CODEX_CONFIG in tracked: del state['files'][backup]  # the config stays, so its backup does too
            else: kept.append(backup)
    for name in list(state['files']):
        if name in tracked:
            if what := _release_tracked(repo, state, name, outside, redo): left[name] = what
        elif name not in kept and not restore_file(repo, state, name, outside, redo=redo): kept.append(name)
    if kept:
        state['left'] = sorted(left)
        state['complete'] = False  # the files undo removed are gone: a later ws start must not say "Already set up"
        if _lines_missing(repo, state):  # a new `.git` since: what stays here must not go into the next commit
            core.atomic_write(exclude, (exclude.read_bytes() if exclude.is_file() else b'') + base64.b64decode(state['exclude_block'])); state['exclude'] = str(exclude)
        core.atomic_write(path(repo, LINK), json.dumps(state, indent=2) + '\n')
        print('Kept edited local files: ' + ', '.join(kept) + '; restore or delete them, then run ws start --undo again.', file=sys.stderr)
    else:
        if exclude.exists(): core.atomic_write(exclude, exclude.read_bytes().replace(block, b'', 1))
        path(repo, LINK).unlink(); clear_temporary(repo, FILES)
        for name in state.get('directories', []):
            if core.is_link(repo / name): continue  # the user linked a folder here since setup; leave it
            directory = path(repo, name)
            if directory.exists() and not any(directory.iterdir()): directory.rmdir()
    return dict(root=state['workspace'], already=True, assistants=[], task='', branch=setup.branch(repo), partial=bool(kept), undone=True, memory_gone=gone, reconnect=reconnect if kept else reconnect[::2],
                left=[f'{name} ({what})' for name, what in left.items()])


def _ws_left(repo, name):
    """What of ws a tracked file that undo could not clear still holds, as words for the user; '' when nothing."""
    target = repo / name
    if core.is_link(target) or any(core.is_link(p) for p in target.parents if repo in p.parents): return 'a symlink, so not read; check it for ws entries'
    if not target.is_file() or name == '.codex/config.toml.ws-backup': return ''
    raw = target.read_bytes()
    if name in JSON_FILES:
        if owned := _ws_owned(name, raw): return 'the ' + ', the '.join(owned)
        unread = stripped(name, raw) is None and (b'ai-dev-workspace' in raw or b'--workspace-root' in raw)
        return 'the ws hooks and the ai-dev-workspace MCP entry' if unread else ''
    if name == '.codex/config.toml':
        return 'the [mcp_servers.ai-dev-workspace] table' if core._toml_has_workspace_entry(raw.decode('utf-8', 'replace')) else ''
    if name == codex_rules.NAME: return 'the rules under the "Written by `ws start`" comment' if b'Written by `ws start`' in raw else ''
    return f'the instructions from the line "{RULES_MARK.decode().strip()}"' if RULES_MARK in raw else ''


def _release_tracked(repo, state, name, outside, redo=False):
    """Undo for a file Git tracks: take out ws's own part when that is safe, else leave it, and stop recording it either way.
    Returns what of ws is still in the file."""
    if core.is_link(repo / name) or any(core.is_link(p) for p in (repo / name).parents if repo in p.parents):  # never read or write through a link
        del state['files'][name]
        print(f'Kept {name} because Git tracks it, so ws left it unchanged.', file=sys.stderr); return _ws_left(repo, name)
    target = path(repo, name)
    before = target.read_bytes() if target.exists() else None
    cleared = restore_file(repo, state, name, outside, tracked=True, redo=redo)
    if not cleared: del state['files'][name]
    if before is None: return ''  # the user deleted it; there is nothing to keep
    how = 'so ws left it unchanged.' if target.read_bytes() == before else 'and took only the ws part out of it. Commit that change.'
    print(f'Kept {name} because Git tracks it, {how}', file=sys.stderr)
    return '' if cleared else _ws_left(repo, name)


def _memory_deletion_details(repo, state):
    """Validate the recorded workspace and count its task files without following links."""
    value = state.get('workspace')
    if not isinstance(value, str) or not value or not Path(value).is_absolute():
        raise core.WsError('The repo setup record has no absolute workspace path; restore the record before deleting memory.')
    root = Path(value)
    if '..' in root.parts:
        raise core.WsError('The recorded workspace path is not canonical; restore it before deleting memory.')
    home = Path.home().resolve()
    kit = core.KIT.resolve()
    if (root == home or root in home.parents or root == Path(root.anchor) or root == repo
            or root in repo.parents or repo in root.parents or root == kit or root in kit.parents):
        raise core.WsError('Recorded workspace is not a dedicated memory directory. Fix `workspace` in `.ws-start.json`, or run `ws start --undo` to keep memory.')
    contents, identity, entries = safe_delete.inspect(root)
    try:
        config = core.json_loads(contents.decode('utf-8'))
    except (ValueError, UnicodeError, RecursionError):
        raise core.WsError('The workspace manifest is unreadable; restore it before deleting memory.') from None
    repos = config.get('repos') if isinstance(config, dict) else None
    if not isinstance(repos, list) or any(not isinstance(item, str) or not item for item in repos):
        raise core.WsError('The workspace repo list is invalid; restore it before deleting memory.')
    roots = [core.repo_path(root, item) for item in repos]
    if repo not in roots:
        raise core.WsError('Repo is not listed in the recorded workspace; memory was kept. Add it to workspace.json, then retry `ws start --undo --delete-memory`.')
    blocker = None
    for other in roots:
        if other == repo:
            continue
        if other == root or root in other.parents:
            blocker = 'Another listed repo is inside this workspace; memory was kept.'
            break
        if not other.is_dir():
            blocker = (f'Another listed repo cannot be inspected; memory was kept. The folder {other} is missing or unreadable. '
                       f'If you removed it (git worktree remove), delete its entry from "repos" in {root / "workspace.json"}, '
                       'then run ws start --undo --delete-memory again.')
            break
        link = other / LINK
        if core.is_link(link):
            blocker = 'Another repo has a symlinked setup record; memory was kept.'
            break
        if link.exists():
            try:
                other_state = load(other)
                other_root = other_state.get('workspace')
                if not isinstance(other_root, str) or not Path(other_root).is_absolute():
                    raise ValueError('Invalid workspace')
                other_root = Path(other_root).resolve()
            except (OSError, ValueError, KeyError, RecursionError):
                blocker = 'Another repo setup cannot be verified; memory was kept.'
                break
            if other_root == root:
                blocker = 'Another repo is still wired to this workspace; memory was kept.'
                break
    vault = config.get('vault', 'vault')
    if not isinstance(vault, str) or Path(vault).is_absolute() or '..' in Path(vault).parts:
        raise core.WsError('Workspace vault path is invalid; memory was kept. Fix `workspace.json`, then retry `ws start --undo --delete-memory`.')
    tasks = (Path(vault) / 'Tasks').as_posix()
    task_directory = next((item for item in entries if item[0] == tasks), None)
    if task_directory and not stat.S_ISDIR(task_directory[3]):
        raise core.WsError('Task directory cannot be inspected; memory was kept. Restore `vault/Tasks`, then retry `ws start --undo --delete-memory`.')
    count = sum(1 for item in entries
                if Path(item[0]).parent.as_posix() == tasks and item[0].endswith('.md') and stat.S_ISREG(item[3]))
    return root, count, contents, identity, entries, blocker


def _undo_and_delete_memory(repo, state, yes):
    record_path = path(repo, LINK)
    recorded = core.retry_file_access(record_path.read_bytes)
    preview = _memory_deletion_details(repo, state)
    root, count, _, identity, entries, blocker = preview
    print(f'Private workspace to delete: {root} ({count} task(s)).', file=sys.stderr)
    if blocker:
        raise core.WsError(blocker)
    if not yes:
        print('Undo repo wiring and permanently delete this workspace? [y/N] ', end='', file=sys.stderr)
        try:
            answer = _answer('nothing was changed')
        except EOFError:
            print(file=sys.stderr)
            answer = ''
        if answer not in ('y', 'yes'):
            raise core.WsError('Nothing was changed; rerun `ws start --undo --delete-memory --yes` to confirm.')

    def checked_undo():
        if _memory_deletion_details(repo, state) != preview or core.retry_file_access(record_path.read_bytes) != recorded:
            raise core.WsError('Repo wiring or workspace changed; nothing was undone. Review both, then retry `ws start --undo --delete-memory`.')
        return undo(repo, state, outside=True)

    with safe_delete.guard(root, protect_lock=True) as pinned:
        if os.name == 'nt':
            with core.lock(root):
                result = checked_undo()
        else:
            result = checked_undo()
        if result.get('partial'):
            return result
        try:
            if os.name == 'nt':
                if _memory_deletion_details(repo, state) != preview:
                    raise core.WsError(f'Repo wiring was removed; workspace changed and was kept at {root}. Review it, then delete that directory yourself.')
                pinned.close()  # The mutex remains held while deletion reopens and pins the path.
            safe_delete.remove(root, identity, entries)
        except OSError as exc:
            reason = exc.strerror or str(exc) or type(exc).__name__
            raise core.WsError(f'Repo wiring was removed; workspace deletion incomplete at {root} ({reason}). Review and delete that directory yourself.') from None
    result['memory_deleted'] = True
    return result


def repair_plan(repo, root, state, clients, hint):
    """Show, reading only, what redoing an interrupted setup would write: the files it would undo, then set up afresh."""
    def current(name):
        target = path(repo, name)
        return target.read_bytes() if target.exists() else None
    stops = []
    def restored(name):
        entry, data = state['files'].get(name), current(name)
        if entry is None or data is None: return data
        old = base64.b64decode(entry['before']) if entry['before'] is not None else None
        if name in JSON_FILES:
            rest = stripped(name, data, old)
            if rest is not None: return None if old is None and not rest else _dump_json(rest, data)
        elif data == old or hashlib.sha256(data).hexdigest() == entry['sha']: return old
        if name not in stops: stops.append(name)
        return data
    desired = render(repo, root, clients, restored, claude_plugin_enabled(repo), state['files'])
    if 'codex' in clients and not core.client_connected(root, 'codex', global_only=True) and restored('.codex/config.toml') is None:
        desired['.codex/config.toml'] = core.codex_mcp_config(root).encode()
    print('Plan:', file=sys.stderr)
    for name in sorted({*state['files'], *desired}):
        old, new = current(name), desired.get(name, restored(name))
        note = ' (new)' if old is None and new is not None else ' (removed)' if new is None else ' (unchanged)' if new == old else ''
        print('  ' + str(repo / name) + note, file=sys.stderr)
        if name in desired and new != old: show_wiring(name, old or b'', new, bool(hint), root=root)
    if stops: print('Edited since ws wrote them, so the repair stops and keeps them: ' + ', '.join(stops), file=sys.stderr)
    if hint: print(hint, file=sys.stderr)


def _answer(outcome):
    """One line typed at a [y/N] prompt. Ctrl-C ends the run with one line saying what `outcome` holds, not a traceback."""
    try: return input().strip().lower()
    except KeyboardInterrupt:
        print(f'\nws: Stopped; {outcome}.', file=sys.stderr)
        raise SystemExit(130) from None


def _about_chats(root, no_capture):
    """The lines of a preview about chats: the choice of this run, else the one that the private folder has."""
    file = root / 'workspace.json'; known = file.is_file()
    if known and core.chats_off(root) or no_capture and not known: return [core.NO_CHATS]
    if no_capture:
        return [core.NO_CHATS, f'  Preview: this changes {file}, for every folder that uses it. What was picked up before stays in your notes: `ws task show <ID> --section Handoff` shows it.']
    if known and core.config(root).get('capture') is False: return [f'Decisions you say in a chat are not picked up: `"capture": false` in {file}.']
    return ['Decisions you say in a chat are picked up as unverified; `--no-capture` turns that off.']


def _save_no_capture(root):
    with core.lock(root):
        if not core.chats_off(root): core.atomic_write(root / 'workspace.json', json.dumps({**core.config(root), **core.NO_CAPTURE}, indent=2) + '\n')


def confirm(yes, dry_run, imports=False, outcome='this step was not applied'):
    """`outcome` is what Ctrl-C leaves behind; only a caller with no earlier write may say nothing was changed."""
    if dry_run: return False
    if yes: return True
    print('Apply this setup' + (' and previewed private memory imports' if imports else '') + '? [y/N] ', end='', file=sys.stderr)
    try: return _answer(outcome) in ('y', 'yes')
    except EOFError: print(file=sys.stderr); raise core.WsError('No confirmation; use ws start --yes or --dry-run.')  # newline: end the prompt line


def _codex_pasted(repo, root):
    """Whether the project's own `.codex/config.toml` holds the printed block, word for word, and no second table of that name (Codex cannot read such a file)."""
    try:
        text = path(repo, CODEX_CONFIG).read_bytes().decode('utf-8-sig').replace('\r\n', '\n'); before, block, after = ('\n' + core.toml_mask_multiline_strings(text) + '\n').partition('\n' + core.codex_mcp_config(root))
        if not block or re.search(r'^[ \t]*\[[ \t]*(["\']?)mcp_servers\1[ \t]*\.[ \t]*(["\']?)ai-dev-workspace\2[ \t]*\]', before + '\n' + after, re.M): return False
        try: import tomllib
        except ImportError: return True
        tomllib.loads(text); return True
    except (OSError, ValueError, core.WsError): return False


def codex_files(repo, root):
    """{the project's Codex config: its text} when ws writes it: it is absent, or an earlier setup without its record left exactly this text."""
    if core.client_connected(root, 'codex', global_only=True): return {}
    target = path(repo, '.codex/config.toml')
    block = core.codex_mcp_config(root)
    if target.exists():
        if target.read_bytes() == block.encode() and not core._git_at(repo, 'ls-files', '--', CODEX_CONFIG): return {CODEX_CONFIG: block.encode()}
        if _codex_pasted(repo, root): return {}
        older = core._toml_has_workspace_entry(target.read_bytes().decode('utf-8', 'replace'))
        print('Codex: manual step pending. Review and paste this block into ' + str(target) + (', in place of the one for ai-dev-workspace that is there' if older else '') + ':\n' + block, file=sys.stderr)
        return {}
    return {'.codex/config.toml': block.encode()}


PLUGIN = 'ai-dev-workspace@ai-dev-workspace'


def claude_dir():
    """The Claude config dir named by CLAUDE_CONFIG_DIR now, or '' (the default ~/.claude)."""
    return str(Path(os.environ['CLAUDE_CONFIG_DIR']).expanduser()) if os.environ.get('CLAUDE_CONFIG_DIR') else ''


def claude_plugin_enabled(repo, recorded=''):
    """enabledPlugins for this kit's Claude Code plugin; local beats project beats user, like Claude Code.
    `recorded` is the config dir saved at ws start; it stands in when CLAUDE_CONFIG_DIR is unset in this shell."""
    value = None
    user = Path(os.environ.get('CLAUDE_CONFIG_DIR') or recorded or Path.home() / '.claude')  # Claude Code honours CLAUDE_CONFIG_DIR
    for settings in (user / 'settings.json', repo / '.claude/settings.json', repo / '.claude/settings.local.json'):
        try: plugins = core.json_loads(settings.read_text(encoding='utf-8-sig')).get('enabledPlugins')  # -sig: PowerShell 5 writes a BOM
        except (OSError, ValueError, AttributeError, RecursionError): continue
        if isinstance(plugins, dict) and isinstance(plugins.get(PLUGIN), bool): value = plugins[PLUGIN]
    return value is True


def plugin_state(p):
    try: return load(p).get('plugin', False)
    except (OSError, ValueError, core.WsError): return False


def plugin_on(p):
    """claude_plugin_enabled for a started repo, using the config dir its record saved."""
    try: recorded = load(p).get('claude_config_dir', '')
    except (OSError, ValueError, core.WsError): recorded = ''
    return claude_plugin_enabled(p, recorded)


def _same(p, only):
    return only is None or Path(only).resolve() == p.resolve()


def plugin_duplicates(root, only=None):
    """Started repos (just `only`, if given) where the Claude Code plugin and ws start's own Claude hooks would both run."""
    def files(p):  # a corrupt start record must not crash doctor; ws start reports it
        try: return load(p).get('files', {})
        except (OSError, ValueError, core.WsError): return {}
    return [str(p) for p in core.read_roots(root)[1:] if (p / LINK).is_file() and _same(p, only)
            and '.claude/settings.local.json' in files(p) and not plugin_state(p) and plugin_on(p)]


def plugin_missing(root):
    """Started repos whose record says the plugin brings Claude's hooks, but the plugin is no longer enabled."""
    return [str(p) for p in core.read_roots(root)[1:] if (p / LINK).is_file() and plugin_state(p) and not plugin_on(p)]


def wiring_status(root, observed=False, projects=None):
    """Inspect recorded repo versions and edited refresh blockers without writes."""
    result = []
    current_version = core.kit_meta()['version']
    if projects is None:
        try: projects = core.read_roots(root)[1:]
        except (OSError, ValueError): return result
    for project in projects:
        version, blockers, missing, started = None, [], [], True
        record_state = 'unreadable'
        try:
            if not path(project, LINK).exists():
                if observed: record_state = 'not_started' if project.is_dir() else 'missing_checkout'
                started = False  # declared but never wired: nothing is blocking it, ws start there wires it
                raise FileNotFoundError(LINK)
            state = load(project)
            if observed:
                stopped = state.get('complete')
                record_state = 'complete' if stopped is True else 'unknown' if stopped is not False else 'undo_unfinished' if 'left' in state else 'interrupted'  # only undo writes `left`
                linked = state.get('workspace')
                try:
                    linked_ok = isinstance(linked, str) and Path(linked).is_absolute() and Path(linked).resolve() == root.resolve()
                except (OSError, RuntimeError):
                    linked_ok = False
                if not linked_ok:
                    record_state = 'mismatched_link'
                elif stopped is True and not state['files']:
                    record_state = 'unknown'
            version = state.get('kit_version')
            if not isinstance(version, str):
                version = None
            for name, entry in state['files'].items():
                if not isinstance(entry, dict):
                    raise ValueError('Invalid file entry')
                target = path(project, name)
                if not target.is_file():
                    missing.append(name)  # undo then start covers missing generated files that a refresh alone cannot restore
                    continue
                raw = target.read_bytes()
                if hashlib.sha256(raw).hexdigest() == entry.get('sha'):
                    continue
                if name in JSON_FILES and stripped(name, raw) is not None:
                    continue
                if name == '.codex/config.toml' and codex_block_current(root, raw):
                    continue
                blockers.append(name)
        except (OSError, ValueError, TypeError, KeyError):
            if started:
                blockers.append(LINK)
        row = dict(repo=str(project), kit_version=version, current=version == current_version,
                   blocked_by=sorted(set(blockers)), missing=sorted(set(missing)), started=started)
        if observed:
            row['record_state'] = record_state
        result.append(row)
    return result


def wiring_hints(states):
    """Actionable, shell-quoted hints only for known older wiring."""
    lines = []
    for state in states:
        version = state['kit_version']
        if not version or core._vtuple(version) >= core._vtuple(core.kit_meta()['version']):
            continue
        project = state['repo']
        line = f'Repo wiring for {project}: {version}'
        missing = state.get('missing', [])
        for name in state['blocked_by']:
            fix = ': ws connect codex prints the expected block' if name == '.codex/config.toml' else ''
            line += f' (first fix {name}{fix})'
        if missing:
            line += f" ({len(missing)} recorded file(s) missing; review the local changes, then restore wiring with these commands):"
            line += '\n' + reconnect_text(project)
        else:
            line += '\n  ' + setup_command(['cd', project]) + '\n  ws start'
        lines.append(line)
    return lines


def codex_pending(root, check_global=True):
    global_connected = core.client_connected(root, 'codex', global_only=True)
    if check_global and global_connected: return []
    def status(p):  # a corrupt start record must not crash doctor; ws start reports it
        try:
            record = load(p)
            return record.get('codex_status') if 'codex' in record.get('assistants', ['claude', 'codex']) and not _codex_pasted(p, root) else None  # an unselected client has no pending step
        except (OSError, ValueError, core.WsError): return None
    return [str(p / '.codex/config.toml') for p in core.read_roots(root)[1:]
            if (p / LINK).is_file() and status(p) in (('manual step pending', 'connected via global config') if global_connected else ('manual step pending',))]


HOOK_FILES = ('.claude/settings.local.json', '.codex/hooks.json', '.cursor/hooks.json', '.github/hooks/ws.json', '.gemini/settings.json', '.agents/hooks.json')


def _strings(node):
    if isinstance(node, str): yield node
    elif isinstance(node, dict): yield from (s for v in node.values() for s in _strings(v))
    elif isinstance(node, list): yield from (s for v in node for s in _strings(v))


HOOK_COMMANDS = {'brief', 'nudge', 'paste', 'guard', 'discipline', 'digest-hint'}


def _ws_hook_parts(command, *, diagnose=False):
    """Parse ws launch argv; diagnose permits missing custom launchers for read-only reports, never ownership."""
    if 'bin/ws' not in command and '--workspace-root' not in command and 'EncodedCommand' not in command: return None
    try:
        parts = shlex.split(command, posix=not core.WINDOWS)  # posix splitting eats the backslashes of Windows paths
        if core.WINDOWS: parts = [p[1:-1] if len(p) > 1 and p[0] == p[-1] == '"' else p for p in parts]
        if parts[:1] == [core._HOOK_PREFIX[0]]: parts = core.encoded_hook_args(parts)
        parts = core.with_python(parts)
        if '--workspace-root' not in parts: return None
        idx = parts.index('--workspace-root')
        if not diagnose and idx + 1 >= len(parts): return None
        interpreter = re.split(r'[\\/]', parts[0])[-1]
        ours = core.python_command()  # Claude's Windows hooks spell it with forward slashes
        if (parts[0].replace('\\', '/') != ours.replace('\\', '/') if core.WINDOWS else parts[0] != ours) and not re.fullmatch(r'(?:python(?:w|[0-9.]+)?|pypy[0-9.]*|py)(?:\.exe)?', interpreter, re.I):
            # A missing custom launcher is diagnostic evidence, never removal authority.
            launcher = Path(parts[0])
            if not diagnose or not launcher.is_absolute() or launcher.exists() or shutil.which(parts[0]): return None
        kit = parts[1]
        if Path(kit).name not in ('ws', 'ws-plugin') or Path(kit).parent.name != 'bin' or not set(parts) & HOOK_COMMANDS: return None
    except (ValueError, IndexError, OSError): return None
    return parts


def _missing_in_hook(command, root):
    """First dead path in a ws-written hook command, else ''. Commands we cannot parse are skipped, never reported."""
    parts = _ws_hook_parts(command, diagnose=True)
    if not parts: return ''
    interpreter, kit = parts[0], parts[1]
    for item in (interpreter, kit):
        if not Path(item).exists() and not shutil.which(item): return item
    idx = parts.index('--workspace-root')
    if idx + 1 >= len(parts): return parts[idx]
    workspace = parts[idx + 1]
    return '' if Path(workspace).resolve() == Path(root).resolve() else workspace  # resolve: /private symlinks on macOS


JSON_FILES = HOOK_FILES + ('.mcp.json', '.cursor/mcp.json', '.vscode/mcp.json', '.agents/mcp_config.json')  # merged into, so ws owns only its entries
WS_CURSOR_VERSION = 1  # the `version` key core.memory_hooks writes into cursor's hooks.json
MCP_KEYS = {n: k for n, k in core.MCP_LOCATIONS.values()}


def _is_ws_hook(hook):
    return isinstance(hook, dict) and isinstance(hook.get('command'), str) and _ws_hook_parts(hook['command']) is not None


def _user_entries(entries):
    """Hook entries without ws's own hooks; an entry that mixed ws and user hooks keeps the user's."""
    out = []
    for entry in entries:
        if isinstance(entry, dict) and isinstance(entry.get('hooks'), list):
            inner = [h for h in entry['hooks'] if not _is_ws_hook(h)]
            if len(inner) != len(entry['hooks']):
                if inner: out.append({**entry, 'hooks': inner})
                continue
        elif _is_ws_hook(entry): continue
        out.append(entry)
    return out


def _too_deep(name):
    return f'Repo setup stopped; nothing was changed. {name} is nested too deeply to read. Fix or move that file, then run ws start (or ws start --undo) again.'


def hook_shape_problem(data):
    """Why a hook file's `hooks` cannot be merged into (text, or an event that is not a list), else ''. ws leaves such a file alone."""
    if not isinstance(data, dict) or 'hooks' not in data: return ''
    if not isinstance(data['hooks'], dict): return '"hooks" is not an object'
    return next((f'"{event}" is not a list' for event, groups in data['hooks'].items() if not isinstance(groups, list)), '')


def stripped(name, raw, before=None):
    """The JSON file's data without the hooks and MCP server ws wrote (user keys stay); None if it is not a JSON object.
    `before` is the file as it was before ws: an event or container the user already had stays even when ws's removal empties it."""
    try: data = core.json_loads(raw.decode('utf-8-sig') if isinstance(raw, bytes) else raw)
    except core.JsonTooDeep: raise core.WsError(_too_deep(name)) from None
    except (ValueError, UnicodeError): return None
    if not isinstance(data, dict): return None
    if name in HOOK_FILES and hook_shape_problem(data): return None  # not wired, and not ours to rewrite: treated like a file that is not JSON
    try: had = core.json_loads(before.decode('utf-8-sig') if isinstance(before, bytes) else before) if before else {}
    except (ValueError, UnicodeError): had = {}
    had = had if isinstance(had, dict) else {}
    had_hooks = had.get('hooks') if isinstance(had.get('hooks'), dict) else {}
    hooks = data.get('hooks')
    if isinstance(hooks, dict):
        touched = False  # only what ws's removal emptied goes; a list or container the user left empty stays
        for event in list(hooks):
            if not isinstance(hooks[event], list): continue
            user = _user_entries(hooks[event])
            if user == hooks[event]: continue
            touched = True; hooks[event] = user
            if not user and event not in had_hooks: del hooks[event]
        if touched and not hooks and 'hooks' not in had: del data['hooks']
    servers = data.get(MCP_KEYS.get(name))
    if isinstance(servers, dict) and servers.pop('ai-dev-workspace', None) is not None and not servers and MCP_KEYS[name] not in had: del data[MCP_KEYS[name]]
    return data


def _ws_owned(name, raw):
    """The MCP entry and hooks ws wrote in a merged file, keyed by the label a person would look for."""
    try: data = core.json_loads(raw.decode('utf-8-sig'))
    except (ValueError, UnicodeError, RecursionError, core.JsonTooDeep): return {}
    if not isinstance(data, dict): return {}
    owned = {}
    servers = data.get(MCP_KEYS.get(name))
    if isinstance(servers, dict) and isinstance(servers.get('ai-dev-workspace'), dict):
        owned['ai-dev-workspace MCP entry'] = servers['ai-dev-workspace']
    hooks = data.get('hooks') if isinstance(data.get('hooks'), dict) else {}
    for event, entries in hooks.items():
        for entry in entries if isinstance(entries, list) else []:
            grouped = isinstance(entry, dict) and isinstance(entry.get('hooks'), list)
            for hook in entry['hooks'] if grouped else [entry]:
                if not _is_ws_hook(hook): continue
                extra = {k: v for k, v in entry.items() if k != 'hooks'} if grouped else {}  # ws writes none; a matcher here is the user's
                owned[f'ai-dev-workspace {event} {_hook_subcommand(hook["command"]) or "ws"} hook'] = {**extra, **hook}
    return owned


def _owned_digest(name, raw):
    return hashlib.sha256(json.dumps(_ws_owned(name, raw), sort_keys=True).encode()).hexdigest()


def replaced_edits(name, entry, old, new):
    """What a refresh would overwrite that ws did not write: fields of its own entries in a merged file.
    Other recorded files are kept when edited, and everything else in a merged file is carried over."""
    if not entry or name not in JSON_FILES or hashlib.sha256(old).hexdigest() == entry.get('sha'): return []
    if entry.get('owned') == _owned_digest(name, old): return []  # only the user's own keys changed
    fresh, lost = _ws_owned(name, new), []
    for label, value in _ws_owned(name, old).items():
        want = fresh.get(label)
        # With no replacement (the plugin takes over), only fields ws never writes count as the user's.
        fields = [k for k, v in value.items() if (want.get(k) != v if want is not None else k not in _SAFE_KEYS | {'command', 'args'})]
        if fields: lost.append(f'the {label} ({", ".join(sorted(fields))})')
    return lost


def _stale_here(root, repo):
    """This repo's ws-written hooks point to a moved kit, so a plain rerun should refresh them."""
    return any(Path(item['repo']).resolve() == repo.resolve() for item in stale_hooks(root)) or _outdated_here(repo)


def _outdated_here(repo):
    """This repo's ws-written hooks run another installed copy (for example pipx, then uv tool), or are a Claude hook
    as an older ws wrote it (no missing-ws guard; on Windows a quoted program, which PowerShell cannot start), or a notes hook of
    another client that names the Python where the script starts itself, or a line with the versioned name of this Python: ws start rewrites them."""
    try: names = [n for n in load(repo)['files'] if n in HOOK_FILES]
    except (OSError, ValueError, core.WsError): return False
    mine, python = Path(core.program('ws')).resolve(), core.python_command()
    for name in names:
        try: data = core.json_loads(core.retry_file_access((repo / name).read_text, encoding='utf-8-sig'))
        except (OSError, ValueError, RecursionError): continue
        for command in _strings(data.get('hooks') if isinstance(data, dict) else None):
            parts = _ws_hook_parts(command)
            if parts and Path(parts[1]).name == 'ws' and Path(parts[1]).exists() and Path(parts[1]).resolve() != mine: return True
            old = command.startswith('"') if core.WINDOWS else command.endswith(('--hook', '--client claude', '--client "claude"'))
            if parts and name == '.claude/settings.local.json' and old: return True
            if parts and core.DATED_PYTHON.search(parts[0]) and not core.DATED_PYTHON.search(python) and Path(parts[0]).parent == Path(python).parent: return True
            by_python = name != '.claude/settings.local.json' and not core.WINDOWS and core.starts_itself(python, core.program('ws')) and parts and Path(shlex.split(command)[0]).name != 'ws'
            if by_python and {'brief', 'nudge', 'paste'} & set(parts): return True
    return False


def stale_hooks(root):
    """Hook commands that ws start wrote which point to a moved kit or another workspace."""
    found = []
    for repo in core.read_roots(root)[1:]:
        if not (repo / LINK).is_file(): continue
        try: names = [n for n in load(repo)['files'] if n in HOOK_FILES]
        except (OSError, ValueError, core.WsError): continue
        for name in names:
            try: data = core.json_loads(core.retry_file_access((repo / name).read_text, encoding='utf-8-sig'))
            except (OSError, ValueError, RecursionError): continue
            missing = next(filter(None, (_missing_in_hook(c, root) for c in _strings(data.get('hooks') if isinstance(data, dict) else None))), '')
            if missing: found.append({'repo': str(repo), 'file': name, 'missing': missing})
    return found


def hooks_without_program(root):
    """One line when the hooks of the repository one stands in name a program that is gone, as after a new Python version; else ''."""
    try:
        here = core.checkout_top(Path.cwd())
        gone = [i['missing'] for i in stale_hooks(root) if here and core._same_folder(here, Path(i['repo'])) and re.search(r'(?:^|[\\/])(?:bin[\\/]ws|python[^\\/]*)$', i['missing'])]
    except (core.WsError, OSError, ValueError): return ''
    return (f'The hooks of this project name a program that is gone ({start_line.shown(gone[0])}), for example after an update of Python, so no notes are loaded at the '
            'start of a session. Run `ws start` here to repair them; your notes stay as they are.') if gone else ''


def unwired_hooks(root):
    """Hook files ws start recorded whose `hooks` has the wrong type, so no hook runs; ws start and ws start --undo leave them untouched."""
    found = []
    for repo in core.read_roots(root)[1:]:
        if not (repo / LINK).is_file(): continue
        try: names = [n for n in load(repo)['files'] if n in HOOK_FILES]
        except (OSError, ValueError, core.WsError): continue
        for name in names:
            try: problem = hook_shape_problem(core.json_loads(core.retry_file_access((repo / name).read_text, encoding='utf-8-sig')))
            except (OSError, ValueError, RecursionError): continue
            if problem: found.append({'repo': str(repo), 'file': name, 'problem': problem})
    return found


def upgrade_codex(repo, root, state, yes, dry_run):
    desired = codex_files(repo, root)
    if not desired:
        if core.client_connected(root, 'codex', global_only=True):
            state['codex_status'] = 'connected via global config'; return True
        if _codex_pasted(repo, root): state['codex_status'] = 'connected'; return True
        if state.get('codex_status') == 'manual step pending': return True
        record_before = core.retry_file_access(path(repo, LINK).read_bytes)
        if not confirm(yes, dry_run): return False
        if core.retry_file_access(path(repo, LINK).read_bytes) != record_before: raise core.WsError('Setup record changed during confirmation; review it before retrying ws start.')
        if not path(repo, '.codex/config.toml').is_file(): raise core.WsError('Codex config disappeared during confirmation; retry ws start.')
        state['codex_status'] = 'manual step pending'
        if not dry_run:
            if subprocess.check_output(['git', '-C', str(repo), 'ls-files', '--', LINK], encoding='utf-8', errors='replace').strip(): raise core.WsError('Start will not change tracked `.ws-start.json`; untrack it, then rerun `ws start`.')
            core.atomic_write(path(repo, LINK), json.dumps(state, indent=2) + '\n')
        return True
    exclude, block = exclusions(repo, state)
    record = path(repo, LINK); record_before = core.retry_file_access(record.read_bytes)
    if subprocess.check_output(['git', '-C', str(repo), 'ls-files', '--', LINK, *desired], encoding='utf-8', errors='replace').strip(): raise core.WsError('Start will not change tracked files; untrack them, then rerun `ws start`.')
    before = {n: path(repo, n).read_bytes() if path(repo, n).exists() else None for n in desired}
    print('Create Codex MCP locally; no global config writes:', file=sys.stderr)
    for name in (LINK, *desired): print('  ' + str(repo / name), file=sys.stderr)
    print('  ' + str(exclude) + ' (local exclusions)', file=sys.stderr)
    if not confirm(yes, dry_run): return False
    if not record.is_file() or core.retry_file_access(record.read_bytes) != record_before: raise core.WsError('Setup record changed during confirmation; review it before retrying ws start.')
    if any((path(repo, n).read_bytes() if path(repo, n).exists() else None) != data for n, data in before.items()): raise core.WsError('Local config changed during confirmation; review it before retrying.')
    if subprocess.check_output(['git', '-C', str(repo), 'ls-files', '--', LINK, *desired], encoding='utf-8', errors='replace').strip(): raise core.WsError('Start will not change tracked files; untrack them, then rerun `ws start`.')
    exclude, block = exclusions(repo, state)
    updated = block.replace(b'# /ws:start', ('\n'.join('/' + n for n in desired) + '\n# /ws:start').encode())
    state['files'].update({n: dict(before=None, sha=hashlib.sha256(data or b'').hexdigest()) for n, data in before.items()})
    state.update(complete=False, exclude_previous=state['exclude_block'], exclude_block=base64.b64encode(updated).decode())
    core.atomic_write(path(repo, LINK), json.dumps(state, indent=2) + '\n')
    core.atomic_write(exclude, exclude.read_bytes().replace(block, updated, 1))
    for name, data in desired.items(): record_file(repo, state, name, data)
    state['complete'] = True; state['codex_status'] = 'connected'; state.pop('exclude_previous', None)
    core.atomic_write(path(repo, LINK), json.dumps(state, indent=2) + '\n')
    return True


def relink_tasks(root, old, new):
    """Point task records whose `repo:` is the moved-from path at the new one; other records, also those another project
    saved at that path, before or since, are untouched. A task of a removed worktree is known only by the Git folder in its claim."""
    theirs, was, now = _uses(old, root) and core._files_common(Path(old)), str(Path(old) / '.git'), Path(new) / '.git'
    for task in core.task_list(root):
        if core._another_project(root, task['id'], Path(new)): continue
        path = core.task_path(root, task['id'])
        try: text = path.read_text(encoding='utf-8')
        except UnicodeDecodeError: print(f'Left {path.name} as is: it is not valid UTF-8, so its repo path was not updated.', file=sys.stderr); continue
        meta = core.parse_meta(text)
        if theirs and any(core._holds(theirs, c) for c in _saved_at(root, task['id'], meta)[1]): continue
        claim = core._local_claim_path(root, task['id'])
        try: local = json.loads(core.read_text(claim, [root]))
        except (OSError, ValueError, core.WsError): local = None
        if isinstance(local, dict) and local.get('common') == was and now.is_dir(): core.atomic_write(claim, json.dumps({**local, 'common': str(now)}) + '\n')
        if meta.get('repo') != old: continue
        core.atomic_write(path, core.set_meta(text, {'repo': new}))


def _named_workspace(folder):
    """The workspace that the setup record in this folder names; None without a record that can be read."""
    try: return Path(load(Path(folder))['workspace']).resolve()
    except (core.WsError, OSError, ValueError, KeyError, TypeError, RuntimeError): return None


def _notes_of_its_own(repo, assistants, memory_dir, no_import, *kept):
    """The `ws start` that works at once after an undo here: in the usual place, or beside it when that is taken."""
    usual = Path.home().resolve() / '.ai-dev-workspace' / repo.name
    free = not os.path.lexists(usual) or empty_folder(usual) or bool(core.repository_setups(repo)[0])
    return _rerun(assistants, None if free else _free_workspace(usual, repo), memory_dir, no_import, *kept)


def rehome(repo, root, state, yes, dry_run, options=(None, None, False), same=False):
    """The repo folder was moved or copied: link this path to its workspace (memory and hooks stay as they are).
    `same`: a person said that it is the same project with a new `.git`."""
    if not (root / 'workspace.json').is_file(): raise core.WsError('Linked workspace is missing; restore the recorded workspace before retrying ws start.')
    old = moved(repo, state)  # '' when a retry finds the repo already listed
    if old and not same and state.get('complete') is not False and _block_gone(repo, state):
        raise core.WsError(f'Nothing was changed. This folder was moved or copied, and the lines that hide the setup files of ws are missing from {own_exclude(repo)}; it may be another project. The old notes stay in {root}. '
                           'Next: for notes of its own, run\n  ws start --undo\n  ' + _notes_of_its_own(repo, *options)
                           + (f'\nor, if it is the same project, go on with the old notes:\n  {setup_command(["ws", "start", "--workspace", str(root)])}' if _place_gone(old) and (repo / '.git').is_dir() else ''))
    exclude, _ = exclusions(repo, dict(state, exclude=str(own_exclude(repo))), gone_ok=same)
    print(f'This repo was moved or copied. Link {repo} to private workspace {root}:', file=sys.stderr)
    print('  ' + str(root / 'workspace.json') + ' (repo list)', file=sys.stderr)
    print('  ' + str(repo / LINK) + ' (exclude path)', file=sys.stderr)
    if not confirm(yes, dry_run): return False
    with core.lock(root):
        cfg = core.config(root)
        left = bool(old) and _vacated(old, repo, root)
        # Only the path this repo moved from is dropped, and only when nothing there uses this workspace; other entries (unmounted drives) stay.
        cfg['repos'] = [r for r in cfg.get('repos', []) if r != old or not left or _named_workspace(r) == root.resolve()] + [str(repo)] * (str(repo) not in cfg.get('repos', []))
        core.atomic_write(root / 'workspace.json', json.dumps(cfg, indent=2) + '\n')
        if left: relink_tasks(root, old, str(repo))  # a surviving copy keeps its own records
    state['exclude'], state['repo'] = str(exclude), str(repo)
    core.atomic_write(path(repo, LINK), json.dumps(state, indent=2) + '\n')
    return True


def branch_file(branch):
    """The record name setup gives a branch."""
    name = (re.sub(r'[^A-Za-z0-9._-]+', '-', branch).strip('._-') or 'branch')[:80].rstrip('._-')
    return 'branch-' + name[:73] if re.fullmatch(r'(?i)(con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\..*)?', name) else name


def branch_task(root, repo, branch):
    from . import branch_start
    matches, has_memory = [], not empty_folder(root) and root.exists()
    if has_memory: matches = [task['id'] for task in core.branch_matches(root, repo, branch, core.task_list(root))]
    if len(matches) > 1: matches = [task['id'] for task in core._holding_work(root, [task for task in core.task_list(root) if task['id'] in matches])] or matches  # as a brief and a save choose
    if len(matches) > 1: raise core.WsError('Several tasks match this repo and branch; resolve them before ws start.')
    if matches: return matches[0]
    name = branch_file(branch)
    if has_memory and core.task_path(root, name).exists():
        base, mark = name[:71] + '-', core.digest_text(str(repo) + '\0' + branch)[:8]
        while core.task_path(root, base + mark).exists() and (core._another_project(root, base + mark, repo) or branch_start.taken(root, base + mark, repo, branch)): mark = core.digest_text(mark + str(repo))[:8]
        name = base + mark
        if core.task_path(root, name).exists(): raise core.WsError('Branch task name collision; resolve existing records before ws start.')
    return name


BOM = b'\xef\xbb\xbf'


def _dump_json(data, like):
    """Merged JSON bytes; a user file that began with a UTF-8 BOM (`like` = its bytes) keeps it."""
    return _bom_run(like) + (json.dumps(data, indent=2) + '\n').encode()


def _bom_run(like):
    """The exact run of leading BOMs of `like` (empty for none), so a doubled BOM survives too."""
    run, data = b'', like or b''
    while data.startswith(BOM): run, data = run + BOM, data[len(BOM):]
    return run


def _json(text, name):
    try: return core.json_loads(text)
    except core.JsonTooDeep: raise core.WsError(_too_deep(name)) from None
    except ValueError as exc: raise core.WsError(f'Repo setup stopped; nothing was changed. {name} is not valid JSON ({exc}); JSON comments are not supported. Fix or move that file, then run `ws start` again.') from None


def memory_instructions(where, command, at_start=True):
    """The instruction text ws start writes into each client's rules file; `where` names the memory, `command` runs ws."""
    first = f'At session start, run `{command} brief` unless saved task memory is already in context. ' if at_start else ''
    return (f'{RULES_MARK.decode()}{where}\n{first}Follow the current request. Save verified decisions and next actions with `{command} checkpoint`.\n'
            'When the user states a decision or corrects an earlier one, call the MCP `remember` tool with it; for a correction, say what it replaces.\n'
            'Asked to "save this with ws": same command, `remember` instead of `checkpoint` for each confirmed decision, `checkpoint` for the next step and what failed and why '
            '(--note "Do not redo=..."); show the saved lines or say what could not be saved.\n'
            'Asked to run tests through ws check: `check -- <test command>`; report only the recorded result.\n')


def repo_instructions(root, at_start=True):
    """memory_instructions with this kit's own launch command."""
    return memory_instructions(root, core.command_line([core.python_command(), core.program('ws'), '--workspace-root', str(root)]), at_start)


def rules_owners(path, root):
    """(the file carries this workspace's rules, the first other workspace its rules name or '')."""
    try: lines = path.read_bytes().splitlines()
    except OSError: return False, ''
    named = [line[len(RULES_MARK):].decode('utf-8', 'replace').strip() for line in lines if line.startswith(RULES_MARK)]
    mine = os.path.normcase(os.path.realpath(root))
    ours = [n for n in named if os.path.normcase(os.path.realpath(n)) == mine]
    return bool(ours), '' if ours or not named else named[0]


def claude_hook_rules(root, cwd):
    """The rules text for Claude's SessionStart hook when a wired repo has no file that loads it: skipped, or a linked worktree."""
    try:
        here = Path(cwd or os.getcwd()).resolve()
        top = core.git_read(here, 'rev-parse', '--show-toplevel').strip()
        if not top: return ''
        shared = core._common_dir(Path(top))
        if not any((r / LINK).is_file() and core._common_dir(r) == shared and 'claude' in load(r).get('assistants', ['claude', 'codex'])
                   for r in core.read_roots(root)[1:]): return ''
        for folder in (here, *here.parents):  # Claude also loads these files from above the start folder
            for name in (CLAUDE_RULE, 'CLAUDE.local.md'):  # never both: an older setup still has the second
                if rules_owners(folder / name, root)[0]: return ''
        return repo_instructions(root, at_start=False)
    except (OSError, ValueError, TypeError, subprocess.SubprocessError): return ''


def off_limits(repo, name):
    """Why ws must not write or remove this instruction file, or ''. Such a file is skipped and the rest of setup goes on."""
    target = repo / name
    if any(core.is_link(p) for p in (target, *target.parents) if repo in p.parents): return 'it is a symlink, or sits under one'
    if subprocess.check_output(['git', '-C', str(repo), 'ls-files', '--', name], encoding='utf-8', errors='replace').strip(): return 'it is tracked in Git'
    folder = next(p for p in target.parents if p.exists())
    if not folder.is_dir() or not os.access(folder, os.W_OK | os.X_OK): return 'it cannot be written'
    return ''


def report_skipped(repo, name, why, root):
    if name in RETIRED:
        print(f'Left {name} as it is ({why}); it stops {RETIRED[name].title()} from reading AGENTS.md, so move your own lines elsewhere and remove it.', file=sys.stderr); return
    ours, other = rules_owners(repo / name, root)
    if other: print(f"Left {name} as it is ({why}), but it names another workspace ({other}) and Claude still reads it here beside this repo's own rules from the session-start hook; remove or unshare that file.", file=sys.stderr)
    elif ours: print(f'Left {name} as it is ({why}).', file=sys.stderr)
    else: print(f'Skipped {name} ({why}); Claude gets the task-memory rules from the session-start hook instead.', file=sys.stderr)


def plugin_where():
    return 'linked to this repo only after `ws start` has run here (a `.ws-start.json` file exists). If there is no such file, ignore this rule.'


def plugin_cursor_rule():
    """rules/ai-dev-workspace.mdc for the Cursor plugin: ws start's rule text, with no machine-specific path."""
    return ('---\ndescription: ai-dev-workspace task memory; applies only in repos where ws start has run\nalwaysApply: true\n---\n'
            + memory_instructions(plugin_where(), 'ws'))


HOOK_TABLE = (('claude', '.claude/settings.local.json'), ('codex', '.codex/hooks.json'), ('cursor', '.cursor/hooks.json'), ('copilot', '.github/hooks/ws.json'), ('gemini', '.gemini/settings.json'), ('antigravity', '.agents/hooks.json'))  # client -> the repo-local file ws start wires its hooks through
CLIENT_OF = {name: client for client, name in HOOK_TABLE}


def _generated_hooks(root, client, plugin):
    """The hooks ws start would write for a client ({'hooks': {}} when none: the plugin carries Claude's memory hooks)."""
    generated = {'hooks': {}} if plugin and client == 'claude' else core.memory_hooks(root, 'vscode' if client == 'copilot' else client)
    generated['hooks'].update(core.pack_hooks(root, client))
    return generated


def _merge_hooks(data, generated, name, repo):
    """Add the generated hook entries to a parsed hook file in place, keeping the user's own. Returns True when anything was added."""
    hooks = data.setdefault('hooks', {})
    added = False
    if 'version' in generated: data.setdefault('version', generated['version'])
    for event, entries in generated['hooks'].items():
        if not isinstance(hooks.get(event, []), list): raise core.WsError('Invalid local hook event: ' + name)
        have = [h.get('command', '') for g in hooks.get(event, []) if isinstance(g, dict) for h in (g.get('hooks') if isinstance(g.get('hooks'), list) else [g]) if isinstance(h, dict)]
        # A user's own wrapper that already runs this ws hook stays the only one; adding ours would remind twice.
        entries = [e for e in entries if not any(upgrade._wraps_hook(c, h.get('command', ''), repo) for c in have if isinstance(c, str) for h in (e.get('hooks') if isinstance(e.get('hooks'), list) else [e]) if isinstance(h, dict))]
        if entries: hooks[event] = hooks.get(event, []) + entries; added = True
    return added


def _hook_subcommand(command):
    parts = _ws_hook_parts(command, diagnose=True) if isinstance(command, str) else None
    if not parts: return None
    at = parts.index('--workspace-root') + 2
    if at >= len(parts): return None
    # A plain brief prints text. SessionStart needs the hook response, even if the launcher is valid.
    if parts[at] == 'brief' and '--hook' not in parts[at + 1:]: return None
    return parts[at]


def _has_every_ws_hook(data, generated, repo):
    """True when each generated (event, ws hook) is in the file, or a user wrapper of the user's own already runs it."""
    hooks = data.get('hooks') if isinstance(data.get('hooks'), dict) else {}
    inner = lambda entry: [h for h in (entry.get('hooks') if isinstance(entry.get('hooks'), list) else [entry]) if isinstance(h, dict)] if isinstance(entry, dict) else []
    for event, entries in generated['hooks'].items():
        have = [h.get('command', '') for g in hooks.get(event, []) for h in inner(g)]
        present = {_hook_subcommand(c) for c in have}
        for entry in entries:
            for hook in inner(entry):
                if _hook_subcommand(hook.get('command')) in present: continue
                if any(upgrade._wraps_hook(c, hook.get('command', ''), repo) for c in have if isinstance(c, str)): continue
                return False
    return True


def hook_file_state(repo, root, client, plugin):
    """(state, detail) of the repo-local hook file ws start wires for a client: ok, missing, unreadable (cannot be parsed, or a symlink; left alone),
    unwired (parses, but a ws hook is absent) or None when this client has no such file here (the plugin brings it)."""
    name = dict(HOOK_TABLE).get(client)
    generated = _generated_hooks(root, client, plugin)
    if not name or not generated['hooks']: return None, ''
    target = repo / name
    if any(core.is_link(p) for p in (target, *target.parents) if p == repo or repo in p.parents): return 'unreadable', 'symlink'
    try:
        target = path(repo, name)
        if not target.exists(): return 'missing', ''
        data = core.json_loads(target.read_bytes().decode('utf-8-sig'))
    except (OSError, ValueError, RecursionError, core.WsError) as exc: return 'unreadable', str(exc)
    if not isinstance(data, dict): return 'unreadable', 'not a JSON object'
    problem = hook_shape_problem(data)
    if problem: return 'unwired', problem
    return ('ok', '') if _has_every_ws_hook(data, generated, repo) else ('unwired', '')


def other_version(root):
    """Started repos that an earlier version of ws set up and that one `ws start` renews. It keeps files with own lines and the older version in the
    record with them, so these count only while the hooks are old. It refuses the setup of a newer ws."""
    this = core._vtuple(core.kit_meta()['version']); older = [row for row in wiring_status(root) if row['started'] and row['kit_version'] and core._vtuple(row['kit_version']) < this]
    return [row['repo'] for row in older if not row['blocked_by'] and not row['missing'] or _outdated_here(Path(row['repo']))]


def claude_selected(root):
    """Whether Claude reads this workspace from a started repo: it was chosen, or the plugin feeds it there."""
    for repo in core.read_roots(root)[1:]:
        try:
            if 'claude' in load(repo).get('assistants', ['claude', 'codex']) or plugin_on(repo): return True
        except (OSError, ValueError, TypeError): continue
    return False


def hook_file_report(root, only=None):
    """Per started repo and selected client: the state of the hook file ws start wrote. Doctor reads it; ws start repairs from it."""
    found = []
    for repo in core.read_roots(root)[1:]:
        if not (repo / LINK).is_file() or not _same(repo, only): continue
        try: state = load(repo)
        except (OSError, ValueError, core.WsError): continue
        clients = state.get('assistants', ['claude', 'codex'])
        plugin = claude_plugin_enabled(repo, state.get('claude_config_dir', ''))
        for client, name in HOOK_TABLE:
            if client not in clients: continue
            try: where, detail = hook_file_state(repo, root, client, plugin)
            except (OSError, ValueError, core.WsError): continue
            if where: found.append(dict(repo=str(repo), client=client, file=name, state=where, detail=detail, assistants=list(clients)))
    return found


TOOL_FILES = tuple(name for name, _ in core.MCP_LOCATIONS.values() if name not in HOOK_FILES)  # hold the tool server and nothing else of ws


def _in_git(repo, names):
    """Those of the names that Git tracks."""
    if not names: return set()
    return set(subprocess.check_output(['git', '-C', str(repo), 'ls-files', '-z', '--', *names], encoding='utf-8', errors='replace').split('\0')) & set(names)


def left_out(repo, clients, plugin, recorded=()):
    """{file: client} of the tool server files that a team keeps in Git. ws never wrote them, does not edit them, and sets up the rest."""
    names = {core.MCP_LOCATIONS['vscode' if c == 'copilot' else c][0]: c for c in clients if c != 'codex' and not (plugin and c == 'claude')}
    tracked = _in_git(repo, [n for n in names if n in TOOL_FILES and n not in recorded])
    return {name: client for name, client in names.items() if name in tracked}


def _say_left_out(left):
    if left: print(f'Left out, because ws does not edit files that are in Git: {", ".join(left)}. {" and ".join(c.title() for c in left.values())} '
                   f'{"gets" if len(left) == 1 else "get"} no ws tools (MCP) from this setup; the saved notes, the hooks and the `ws` commands work without them.', file=sys.stderr)


def render(repo, root, clients, prior, plugin=False, recorded=()):
    """Repo wiring for this kit, built on each file's bytes from before ws (prior(name) -> bytes or None); `recorded`: files ws wrote before."""
    instructions = repo_instructions(root); left = left_out(repo, clients, plugin, recorded)
    desired = {}
    # A rules file leaves AGENTS.md loading alone; Codex has no such file, so its SessionStart hook carries the instructions.
    if 'claude' in clients and not off_limits(repo, CLAUDE_RULE):
        previous = prior(CLAUDE_RULE) or b''
        desired[CLAUDE_RULE] = previous + (('\n' if previous else '') + instructions).encode()
    for client, name in (('cursor', '.cursor/rules/ws-current-task.mdc'), ('copilot', '.github/copilot-instructions.md'), ('gemini', 'GEMINI.md'), ('antigravity', 'GEMINI.md')):
        if client not in clients: continue
        if subprocess.check_output(['git', '-C', str(repo), 'ls-files', '--', name], encoding='utf-8', errors='replace').strip():
            print('Keeping tracked instructions: ' + name, file=sys.stderr); continue
        prefix = '---\nalwaysApply: true\n---\n' if client == 'cursor' else ''
        previous = prior(name) or b''
        desired[name] = previous + (('\n' if previous else prefix) + instructions).encode()
    for client, name in HOOK_TABLE:
        if client not in clients: continue
        data = _json(prior(name) or b'{}', name)
        if not isinstance(data, dict) or not isinstance(data.get('hooks', {}), dict): raise core.WsError('Invalid local hook settings: ' + name)
        generated = _generated_hooks(root, client, plugin)
        if not generated['hooks']: continue
        _merge_hooks(data, generated, name, repo)
        desired[name] = _dump_json(data, prior(name))
    for client in clients:
        if client == 'codex' or plugin and client == 'claude': continue  # the plugin brings the MCP server
        name, key = core.MCP_LOCATIONS['vscode' if client == 'copilot' else client]
        if name in left: continue
        data = _json(desired[name] if name in desired else prior(name) or b'{}', name)
        if not isinstance(data, dict) or not isinstance(data.get(key, {}), dict): raise core.WsError('Invalid MCP settings: ' + name)
        servers = data.setdefault(key, {})
        if 'ai-dev-workspace' in servers: raise core.WsError(f'{name} already has an `ai-dev-workspace` entry that this setup did not write; nothing was changed. Next: if it is from an earlier setup, remove that entry, then run `ws start` again.')
        servers['ai-dev-workspace'] = core.mcp_command(root); desired[name] = _dump_json(data, desired[name] if name in desired else prior(name))
    if (Path(root) / 'workspace.json').is_file() and codex_rules.wanted(hook_packs(root), clients):  # Codex enforces these itself; the guard hook stays the full check
        previous = prior(codex_rules.NAME) or b''
        desired[codex_rules.NAME] = previous + (b'\n' if previous and not previous.endswith(b'\n') else b'') + codex_rules.render()
    return desired


def hook_packs(root):
    """Packs that add repo hooks (guards, discipline); turning one on or off is a reason to refresh the repo setup."""
    return [p for p in core.HOOK_PACKS if p in core.config(root).get('packs', [])]


STARTERS = {'ios': 'an iOS project', 'ml': 'an ML or data project', 'web': 'a web app', 'library': 'a Python package'}


def starter(repo, root):
    """Starter pack that fits this repo's type, for a one-line hint at first setup; '' if none fits or it is on."""
    names = {p.name for p in repo.iterdir()}
    def read(name):
        try: return (repo / name).read_text(encoding='utf-8', errors='replace')[:20000] if name in names else ''
        except OSError: return ''  # a broken symlink or unreadable file is just no hint
    deps = ' '.join(read(n) for n in ('requirements.txt', 'pyproject.toml'))
    kind = ('ios' if re.search(r'\.iOS\b', read('Package.swift')) or any(n.endswith(('.xcodeproj', '.xcworkspace')) for n in names)
            else 'ml' if any(n.endswith('.ipynb') for n in names) or re.search(r'\b(torch|tensorflow|jax|scikit-learn|keras)\b', deps)
            else 'web' if 'package.json' in names else 'library' if names & {'pyproject.toml', 'setup.py'} else '')
    return kind if kind and kind not in core.config(root).get('packs', []) else ''


def taken_back(repo, names):
    """The setup files that a `.gitignore` in the project takes back in: its `!` lines count more than the local exclude file."""
    run = subprocess.run(['git', '-C', str(repo), 'check-ignore', '-v', '-z', '--no-index', '--stdin'], input='\0'.join(names) + '\0', capture_output=True, encoding='utf-8', errors='replace')
    rows = run.stdout.split('\0')  # source, line, pattern, name; and again
    return sorted(rows[n + 3] for n in range(0, len(rows) - 3, 4) if rows[n].endswith('.gitignore') and not os.path.isabs(rows[n]) and rows[n + 2].startswith('!'))


def say_taken_back(repo, names):
    """Name the setup files that Git will see although they stand in the exclude file; returns them."""
    seen = taken_back(repo, names); them = 'them' if len(seen) > 1 else 'it'
    if seen: print(f"Git will see {', '.join(seen)}: your .gitignore takes {them} back in. Keep {them} out of your commits.", file=sys.stderr)
    return seen


def _without_stale_block(data, digest, exclude):
    """Drop this repo's leftover exclude block (git clean -fdx deleted the record, not the block); refuse a malformed one."""
    begin = rb'\r?\n# ws:start:' + digest.encode() + rb'\r?\n'
    cleaned = re.sub(begin + rb'(?:/[^\r\n]*\r?\n)*# /ws:start\r?\n', b'', data)  # only path lines may sit between the markers
    if re.search(begin, cleaned): raise core.WsError(f'{exclude} has a ws start block that is damaged (missing end marker or extra lines inside). Remove it by hand, then rerun ws start; nothing was changed.')
    return cleaned


def _write_exclude(repo, state, exclude, block, updated):
    """Record first, then the exclude file: after a stop in between, the record still knows the block on disk."""
    state.update(exclude_was=base64.b64encode(block).decode(), exclude_block=base64.b64encode(updated).decode())
    core.atomic_write(path(repo, LINK), json.dumps(state, indent=2) + '\n')
    core.atomic_write(exclude, exclude.read_bytes().replace(block, updated, 1))
    del state['exclude_was']


def finish_exclude(repo, state):
    """Write the recorded exclude block when an earlier run stopped before it reached the file."""
    if 'exclude_was' not in state: return
    exclude, block = exclusions(repo, state)
    if block.replace(b'\r\n', b'\n') == base64.b64decode(state['exclude_was']).replace(b'\r\n', b'\n'):
        core.atomic_write(exclude, exclude.read_bytes().replace(block, base64.b64decode(state['exclude_block']), 1))
    del state['exclude_was']


def extend_exclude(repo, state, names):
    """Add files ws newly writes to its Git-exclude block and the start record (also its directories, for undo)."""
    exclude, block = exclusions(repo, state)
    nl = b'\r\n' if b'\r\n' in block else b'\n'
    end = b'# /ws:start' + nl
    lines = block.decode().splitlines()
    extra = b''.join(('/' + n).encode() + nl for n in names if '/' + n not in lines)
    grown = block[:-len(end)] + extra + end
    new_dirs = {p.relative_to(repo).as_posix() for n in names if n != TEMPORARY for p in (repo / n).parents if repo in p.parents and not p.exists()}
    state['directories'] = sorted(set(state.get('directories', [])) | new_dirs, key=lambda n: n.count('/'), reverse=True)
    _write_exclude(repo, state, exclude, block, grown)


def clear_temporary(repo, names, age=0):
    """Remove the unfinished files that a stopped run left beside the files of this setup; one of the last `age` seconds may be in use.
    Only names as `core.atomic_write` makes them: a person can have files that begin like that."""
    for target in {repo / name for name in (LINK, *names)}:
        if any(core.is_link(p) for p in target.parents if repo in p.parents): continue
        for left in target.parent.glob(core.TEMPORARY + '*'):
            with contextlib.suppress(OSError):
                if re.fullmatch(re.escape(core.TEMPORARY + target.name[:40]) + r'\.[a-z0-9_]{8}', left.name) and not core.is_link(left) and left.is_file() and time.time() - left.stat().st_mtime >= age: left.unlink()


def shrink_exclude(repo, state, names):
    """Inverse of extend_exclude: files ws no longer owns leave the exclude block, so a user's own file there shows in git status."""
    exclude, block = exclusions(repo, state)
    drop = {'/' + n for n in names}
    shrunk = b''.join(line for line in block.splitlines(keepends=True) if line.rstrip(b'\r\n').decode() not in drop)
    _write_exclude(repo, state, exclude, block, shrunk)


WITHOUT_PLUGIN = ('.claude/settings.local.json', '.mcp.json')  # Claude files the plugin replaces; render() stops producing them in plugin mode


def codex_block_current(root, raw):
    """True when the Codex config bytes hold, byte for byte, the one ai-dev-workspace server table this version writes, with no other ws entry."""
    try: text = raw.decode('utf-8').replace('\r\n', '\n')  # only the comparison normalizes; the file is never rewritten
    except UnicodeDecodeError: return False
    block = core.codex_mcp_config(root)
    at = text.find(block)
    if at < 0 or text.count(block) != 1 or (at and text[at - 1] != '\n') or core.toml_mask_multiline_strings(text)[at:at + len(block)] != block: return False
    rest = text[at + len(block):]
    follow = next((l.lstrip() for l in rest.splitlines() if l.strip() and not l.lstrip().startswith('#')), '[')
    if not follow.startswith('['): return False  # more keys after the block mean the table is not this block
    if core._toml_has_workspace_entry(text[:at] + rest): return False  # a second or extended ws entry is not this block
    try: import tomllib
    except ImportError: return True
    try: tomllib.loads(text)
    except ValueError: return False
    return True


def codex_refresh(raw, entry, root, remove=False):
    """Patch only an exact recorded, ws-created server block; ambiguous edits stay pending."""
    if entry.get('before') is not None and 'block_sha' not in entry: return None
    try: text = raw.decode('utf-8')
    except UnicodeDecodeError: return None
    match = re.search(r'^\[mcp_servers\.ai-dev-workspace\]\r?\n.*?(?=^\[|\Z)', text, re.M | re.S)
    if not match: return None
    block = match[0].rstrip('\r\n') + '\n'
    if hashlib.sha256(block.replace('\r\n', '\n').encode()).hexdigest() != entry.get('block_sha', entry['sha']): return None
    if core.toml_mask_multiline_strings(text)[match.start():match.end()] != match[0]: return None
    end = match.start() + len(match[0].rstrip('\r\n'))
    rest = text[:match.start()] + re.sub(r'\A\r?\n', '', text[end:])  # our table and its own line end, nothing else
    if core._toml_has_workspace_entry(rest): return None
    if remove: return rest.encode()
    fresh = core.codex_mcp_config(root).rstrip('\n')
    if '\r\n' in match[0]: fresh = fresh.replace('\n', '\r\n')
    return (text[:match.start()] + fresh + text[end:]).encode()


def wiring_summary(name, old, new):
    """One line per file for a summary-first preview: the same masked diff, counted instead of printed."""
    lines = wiring_diff(name, old, new).splitlines()
    added = sum(1 for l in lines if l.startswith('+') and not l.startswith('+++'))
    removed = sum(1 for l in lines if l.startswith('-') and not l.startswith('---'))
    return f'  {name}: +{added} -{removed}'




def show_wiring(name, old, new, quiet, replaced=(), root=None):
    if replaced:
        print(f'Local edits will be replaced in {name}: {"; ".join(replaced)}. Compare with ws start --diff before approving.', file=sys.stderr)
    print(wiring_summary(name, old, new) if quiet else wiring_diff(name, old, new, root), file=sys.stderr)


def _own_commands(name, root):
    """Each hook command ws itself writes into `name` for this root (today's and 0.4.1's form), with the text the preview shows."""
    client, shown = CLIENT_OF.get(name), {}
    if not client or root is None: return shown
    for command in _strings(_generated_hooks(root, client, False)):
        bare = core.MISSING_WS_GUARD.sub('', command)
        parts = _ws_hook_parts(bare)
        if not parts: continue
        for line in (command, bare, core.command_line(parts), ' '.join([core.command_line(parts[:4]), *parts[4:]])):
            shown[line] = line
        if command.startswith(core._HOOK_PREFIX[0] + ' '):  # base64 cannot be reviewed: show what it runs
            shown[command] = ' '.join(core._HOOK_PREFIX) + ' <runs: ' + core.command_line(parts) + '>'
    return shown


def wiring_diff(name, old, new, root=None):
    """A text preview, with path spelling changes labeled only when the whole file agrees."""
    old, new = old.decode('utf-8', errors='replace'), new.decode('utf-8', errors='replace')
    def canonical(text):
        # JSON/TOML double-quoted absolute paths, including Windows escaping.
        def resolve(match):
            try:
                value = json.loads(match[0])
                return json.dumps(str(Path(value).resolve())) if Path(value).is_absolute() else match[0]
            except (OSError, ValueError): return match[0]  # a command line, not a path: Python 3.9 on Windows refuses it
        return re.sub(r'"(?:[^"\\]|\\.)*"', resolve, text)
    label = '  (symlink-only path resolution)\n' if old != new and canonical(old) == canonical(new) else ''
    own = _own_commands(name, root)
    if root is not None: own.update((arg, arg) for arg in core.mcp_command(root)['args'])  # a path with a space is one argument
    return label + _mask_preview(''.join(difflib.unified_diff(_mask_lines(old, name, own), _mask_lines(new, name, own), fromfile=name, tofile=name, n=8)))


_SECRET_KEY = re.compile(r'(?i)(key|token|secret|pass|auth|cred|cookie|session|bearer|header)')
_WS_CMD = re.compile(r'(?:^|[\s/\\"])ws(?:\.exe|\.cmd)?(?:\s|$)|mcp[/\\]server\.py|ai-dev-workspace')
_SAFE_KEYS = {'type', 'matcher', 'timeout', 'enabled', 'startup_timeout_sec', 'tool_timeout_sec'}
_OWNED_KEYS = _SAFE_KEYS | {'command', 'args'}  # the only fields ws writes; anything a user added to a ws entry is masked
_SECRET_FLAG = re.compile(r'(?i)^--?[\w-]*(key|token|secret|pass|auth|cred)[\w-]*$')
_SECRET_SUBTREE = re.compile(r'(?i)(^env$|headers)')
_ASSIGN = re.compile(r'^(\s*(?:"(?:[^"\\]|\\.)*"|[A-Za-z0-9_.-]+)\s*=\s*)(.+?)(\s*)$')
_R = '[REDACTED]'


_WS_WORDS = {'python', 'python3', 'py', '-3', '-m', 'ws', 'ws-plugin', 'brief', 'nudge', 'paste', 'guard', 'mcp', 'capture',
             'discipline', 'digest', 'digest-hint',
             '--hook', '--client', '--workspace-root', '--root', 'claude', 'codex', 'gemini', 'copilot', 'cursor', 'antigravity', 'vscode'}
_EDITED = '[user-edited]'


def _ws_token(token):
    """True for a token ws itself writes in a hook or MCP command: a known word or flag, or a plain path."""
    if token in _WS_WORDS or token == '__ROOT__':
        return True
    return bool(re.fullmatch(r'(?:[A-Za-z]:)?[\w .~/\\-]*[/\\][\w .~/\\-]*', token)) and not _SECRET_KEY.search(token)


def _owned_value(value, mine=()):
    """A ws-entry command/args value: each token shows only if ws writes such tokens."""
    if isinstance(value, list):
        return [v if isinstance(v, str) and v in mine else _owned_value(v) for v in value]
    if not isinstance(value, str):
        return value
    tail = ''
    try:
        if guard := core.MISSING_WS_GUARD.search(value):  # shown only as core.hook_command writes it: whole, last, with the ws path of this command
            if guard.group() in (core.NOT_STARTED, ' || exit 1'): value, tail = value[:guard.start()], guard.group()
            path, ending = shlex.split(value[:guard.start()])[1:2], ' || { r=$?; [ -f %s ] || exit 1; exit $r; }'
            if path and guard.group() == ending % core.command_line(path):
                value, tail = value[:guard.start()], ending % (path[0] if _ws_token(path[0]) else _EDITED)
        parts = shlex.split(value)
    except ValueError:
        return _EDITED
    return ' '.join(p if _ws_token(p) else _EDITED for p in parts) + tail if parts else value


def _mask_json(value, owned=False, key='', mine=None):
    """Deny by default: keys, numbers and booleans show; strings show only inside an entry ws wrote, never env/headers."""
    if isinstance(value, dict):
        own = owned or key == 'ai-dev-workspace' or bool(_WS_CMD.search(str(value.get('command', ''))))
        return {k: (_R if _SECRET_SUBTREE.search(k) and not isinstance(v, (dict, list)) else
                    _mask_json(v, own and not _SECRET_SUBTREE.search(k), k, mine) if isinstance(v, (dict, list)) else
                    _mask_json(v, own and k in _OWNED_KEYS, k, mine)) for k, v in value.items()}
    if isinstance(value, list):
        out = [_mask_json(v, owned, key, mine) for v in value]
        for i in range(1, len(value)):  # ["--token", "X"]: the value after a secret flag
            if isinstance(value[i - 1], str) and _SECRET_FLAG.match(value[i - 1]): out[i] = _R
        return out
    if mine and key == 'command' and isinstance(value, str) and value in mine:  # equal to the whole line ws writes, nothing added
        return mine[value]
    if isinstance(value, str) and owned and key in ('command', 'args'):
        return value if mine and key == 'args' and value in mine else _owned_value(value)
    if isinstance(value, str) and not (owned or key in _SAFE_KEYS):
        return _R
    return value


def _mask_lines(text, name='x.toml', mine=None):
    """Preview lines, deny by default; the files on disk are untouched.

    JSON (even minified) is parsed and masked by structure. TOML lines show values only in the
    ai-dev-workspace table; user tables, root keys, env and headers show key names only."""
    suffix = Path(str(name)).suffix.lower()
    if suffix == '.json':
        try:
            parsed = json.loads(text) if text.strip() else None
        except ValueError:
            parsed = None
        if isinstance(parsed, (dict, list)):
            return (json.dumps(_mask_json(parsed, mine=mine), indent=2) + '\n').splitlines(True)
        return [_R + '\n'] if text.strip() else []  # unparseable JSON: show nothing of it
    if suffix != '.toml':
        return text.splitlines(True)  # instruction files ws writes: core.redact runs over the diff
    out, owned, in_string, in_array = [], False, False, False
    for line in text.splitlines(True):
        body = line.rstrip('\r\n'); end = line[len(body):]
        if in_array:
            if body.rstrip().endswith(']'): in_array = False
            continue
        if in_string:  # inside a multi-line string value of a masked key
            if body.count("\"\"\"") % 2 or body.count("\'\'\'") % 2: in_string = False
            continue
        header = re.match(r'^\s*\[+([^\]]*)\]+\s*(#.*)?$', body)
        if header:
            name = header.group(1)
            owned = 'ai-dev-workspace' in name and not _SECRET_SUBTREE.search(name.rsplit('.', 1)[-1].strip('" '))
            out.append(line); continue
        m = _ASSIGN.match(body)
        if not m:
            out.append(line if owned or not body.strip() or body.lstrip().startswith('#') else _R + end); continue
        key = m.group(1).split('=')[0].strip().strip('"')
        if owned and key in _OWNED_KEYS:
            try:
                parsed = json.loads(m.group(2))  # TOML basic strings and arrays of them read as JSON
            except ValueError:
                parsed = None
                if m.group(2).lstrip().startswith('['): in_array = True  # multi-line array: hide it whole
            if parsed is None:
                out.append(m.group(1) + '"' + _EDITED + '"' + m.group(3) + end); continue
            shown = _owned_value(parsed, mine or ()) if key in ('command', 'args') else parsed if not isinstance(parsed, str) else _EDITED
            out.append(m.group(1) + json.dumps(shown) + m.group(3) + end); continue
        value = m.group(2)
        if value.startswith(('"""', "\'\'\'")) and value.count(value[:3]) == 1: in_string = True
        out.append(m.group(1) + ('"' + _R + '"') + m.group(3) + end)
    return out


_USER_PASS = re.compile(r'(\s-u\s+[^\s:"]+:)[^\s"]+')
_FLAG_EQ = re.compile(r'(?i)(--?[\w-]*(?:key|token|secret|pass|auth|cred)[\w-]*[= ])[^\s"\',\]]+')
_URL_PASS = re.compile(r'(://[^/:@\s"]+:)[^@\s/"]+@')


def _mask_preview(text):
    from . import core
    text = _FLAG_EQ.sub(r'\1' + _R, text)
    text = _URL_PASS.sub(r'\1' + _R + '@', text)
    text = _USER_PASS.sub(r'\1' + _R, text)
    return core.redact(text)


def _claude_skips_agents(repo, local):
    """True when the user's own Claude files (`local`: CLAUDE.local.md without ws) hide AGENTS.md and do not import it."""
    if not (repo / 'AGENTS.md').is_file(): return False
    texts = [local] if local else []
    for name in ('CLAUDE.md', '.claude/CLAUDE.md'):
        try: texts.append((repo / name).read_bytes())
        except OSError: pass
    return bool(texts) and not any(re.search(rb'(?m)^\s*(?:[-*]\s+)?@(?:\.{1,2}/)?AGENTS\.md[ \t\r]*$', text.removeprefix(BOM)) for text in texts)


def _backup(root, name, data, outside=False):
    """Keep bytes ws can no longer restore in a private backup, beside the workspace when `outside`; returns the file."""
    folder = root.parent / (root.name + '-kept-files') if outside else root / '.ws/backups'
    if any(core.is_link(p) for p in ((folder,) if outside else (folder.parent, folder))): raise core.WsError('Start refuses symlinked backups; replace the link, then run `ws start` again.')
    target = folder / (core.now().replace(':', '').replace('+', '-') + '-' + core.uuid.uuid4().hex[:6]) / name
    core.atomic_write(core.long_path(target), data)
    return target


def refresh(repo, root, state, yes, dry_run, keep=(), current=(), selected=None, lines='', still=None):
    """Bring ws-written files in line with this kit version, packs and Claude plugin: rewrite those still unchanged since ws wrote them, create ones now needed, restore ones no longer needed."""
    plugin = claude_plugin_enabled(repo, state.get('claude_config_dir', ''))
    basis = {}  # the exact bytes (None: no file) each merged JSON file was built from
    def before(name):
        if name in JSON_FILES: basis.setdefault(name, path(repo, name).read_bytes() if path(repo, name).is_file() else None)
        entry = state['files'].get(name)
        if entry is None: return path(repo, name).read_bytes() if path(repo, name).exists() else None  # not written by ws yet: start from what is there, like start()
        if name in JSON_FILES and basis[name] is not None:  # rebuild from the current file minus ws's entries, so user keys survive
            data = stripped(name, basis[name], base64.b64decode(entry['before']) if entry.get('before') else None)
            if data is not None: return _bom_run(basis[name]) + json.dumps(data).encode()
        return base64.b64decode(entry['before']) if entry.get('before') else None
    off = bool(state.get('plugin')) and not plugin  # the plugin was switched off since ws start: its Claude files must come back
    hint = ' The Claude plugin is no longer enabled, so ws must restore its Claude hooks and MCP entry: enable the plugin again, or move your file aside and rerun ws start. If you need to undo and reconnect, use these commands:\n' + reconnect_text(repo, state)
    clients = selected if selected is not None else state.get('assistants', ['claude', 'codex'])
    try: desired = render(repo, root, clients, before, plugin, state['files'])
    except core.WsError as exc: raise core.WsError(str(exc) + (hint if off else ''))
    def merged(name):
        """The merge for a JSON file, rebuilt from its bytes now if it changed while the preview was open (a user edit is kept)."""
        for _ in range(3):
            raw = path(repo, name).read_bytes() if path(repo, name).exists() else None
            if raw == basis.get(name): return desired[name]
            if raw is not None and stripped(name, raw) is None: break
            basis.clear(); desired.update(render(repo, root, clients, before, plugin, state['files']))
        raise core.WsError('Local file changed during confirmation; rerun ws start: ' + name)
    codex = state['files'].get('.codex/config.toml')
    if codex and 'codex' in clients:
        raw = path(repo, '.codex/config.toml').read_bytes()
        patched = codex_refresh(raw, codex, root)
        if patched is not None:
            desired['.codex/config.toml'] = patched
            keep = [n for n in keep if n != '.codex/config.toml']
    new = {n: before(n) for n in desired if n not in state['files']}  # what render() saw, to catch an edit while confirming
    changes = {n: data for n, data in desired.items() if n not in keep and (n in new or not path(repo, n).is_file() or path(repo, n).read_bytes() != data)}  # a recorded file that is gone is rewritten
    gone = [n for n in WITHOUT_PLUGIN if 'claude' in clients and n in state['files'] and n not in desired and n not in keep]
    gone += [n for n in (codex_rules.NAME,) if 'codex' in clients and n in state['files'] and n not in desired and n not in keep]  # guards pack removed
    gone += [n for n, client in RETIRED.items() if client in clients and n in state['files'] and n not in keep and not off_limits(repo, n)]
    told = state.get('left_out') or []  # what the first setup or an earlier refresh said already
    _say_left_out({name: client for name, client in left_out(repo, clients, plugin, state['files']).items() if name not in told})
    for name in sorted(_in_git(repo, [n for n in (*changes, *gone) if n in TOOL_FILES])):  # committed since ws wrote it: the rest goes on
        gone = [n for n in gone if n != name]
        print(f'Left out, because ws does not edit files that are in Git: {name}. ' + ('Its ai-dev-workspace entry is out of date; it should be: ' + json.dumps(core.mcp_command(root))
              if changes.pop(name, None) is not None else 'Its ai-dev-workspace entry is no longer needed; take it out by hand.'), file=sys.stderr)
    for name in keep:
        if name not in current: print('Kept your edits, not refreshed: ' + str(repo / name), file=sys.stderr)
        if name in RETIRED and path(repo, name).is_file():
            print(f'{name} stops {RETIRED[name].title()} from reading your AGENTS.md, and ws no longer needs it: move your own lines elsewhere, delete the file, then run `ws start` again.', file=sys.stderr)
    quiet = bool(lines)
    if changes or gone:
        print('Refresh repo setup for this ai-dev-workspace version (saved memory is kept):', file=sys.stderr)
        for name, data in changes.items():
            target = path(repo, name)
            old = target.read_bytes() if target.exists() else b''
            print('  ' + str(target) + (' (new)' if name in new or not target.exists() else ''), file=sys.stderr)
            if name in HOOK_FILES and name in state['files'] and target.exists() and hashlib.sha256(old).hexdigest() != state['files'][name]['sha']:
                print('User-edited hooks will be refreshed: ' + name, file=sys.stderr)
            show_wiring(name, old, data, quiet, replaced_edits(name, state['files'].get(name), old, data), root)
        for name in gone:
            if name in RETIRED and not path(repo, name).is_file() and not state['files'][name].get('before'): continue  # nothing to say or keep
            note = ('(ws entries removed)' if name not in RETIRED else '(you deleted it; it stays deleted)' if not path(repo, name).is_file()
                    else '(your own content restored)' if state['files'][name].get('before') else '(removed, no longer needed)')
            print('  ' + str(repo / name) + ' ' + note, file=sys.stderr)
            if not path(repo, name).is_file(): continue
            old = path(repo, name).read_bytes()
            entry = state['files'][name]
            original = base64.b64decode(entry['before']) if entry.get('before') else b''
            rest = stripped(name, old, original) if name in JSON_FILES else None
            data = _dump_json(rest, old) if rest is not None else original
            show_wiring(name, old, data, quiet, replaced_edits(name, entry, old, data), root)
            if name == 'CLAUDE.local.md' and b'@AGENTS.md' in old and _claude_skips_agents(repo, original):
                print('Claude got AGENTS.md through this file, and your own CLAUDE.md or CLAUDE.local.md makes it skip AGENTS.md. To keep those rules, add the line @AGENTS.md to that file.', file=sys.stderr)
        if lines: print(lines, file=sys.stderr)
        tracked = subprocess.run(['git', '-C', str(repo), 'ls-files', '--', LINK, *changes, *gone], capture_output=True, encoding='utf-8', errors='replace', check=True).stdout.strip()
        if tracked: raise core.WsError('Start will not change tracked local files: ' + tracked.replace('\n', ', ') + (hint if off and set(WITHOUT_PLUGIN) & set(tracked.splitlines()) else ''))  # same rule as first setup
        if dry_run: return sorted({*changes, *gone})
        if not confirm(yes, dry_run): return None
        if still: still()
        if any(before(n) != data for n, data in new.items() if n not in JSON_FILES): raise core.WsError('Local config changed during confirmation; review it before retrying.')
        if new: extend_exclude(repo, state, list(new))
        for name, data in changes.items():
            if name == '.codex/config.toml':
                raw = path(repo, name).read_bytes()
                if codex_refresh(raw, codex, root) != data: raise core.WsError('Local config changed during confirmation; rerun ws start.')
                user = codex_refresh(raw, codex, root, remove=True)
                state['files'][name]['was'] = dict(sha=hashlib.sha256(raw).hexdigest(), block_sha=codex.get('block_sha', codex['sha']))
                state['files'][name]['before'] = base64.b64encode(user).decode() if user.strip() else None
                state['files'][name]['block_sha'] = hashlib.sha256(core.codex_mcp_config(root).encode()).hexdigest()
                state['files'][name]['sha'] = hashlib.sha256(raw).hexdigest()
            record_file(repo, state, name, merged(name) if name in JSON_FILES else data)
        for name in gone:
            if not restore_file(repo, state, name): raise core.WsError('Local file changed; review it before ws start: ' + name)
            core.atomic_write(path(repo, LINK), json.dumps(state, indent=2) + '\n')
        if gone: shrink_exclude(repo, state, gone)
    covered = selected is None or set(state.get('assistants', ['claude', 'codex'])) <= set(selected)  # a narrower run leaves other clients' hook files untouched
    was, now = state.get('kit_version'), core.kit_meta()['version']
    # Nothing to preview, but `ws status --versions` stops saying "behind": say why.
    record_only = not (changes or gone or still) and covered and not set(keep) - set(current) and was and core._vtuple(was) < core._vtuple(now)
    if record_only and dry_run: print(f"No setup file needs a change for this version; ws start only writes {now} instead of {was} into ws's own record, {LINK}.", file=sys.stderr)
    if dry_run: return sorted({*changes, *gone})
    if still and not (changes or gone):  # only the record changes: that needs the same answer
        if not confirm(yes, dry_run): return None
        still()
    finish_exclude(repo, state)
    listed = base64.b64decode(state['exclude_block']).decode().splitlines()
    stale = [n for n in FILES if n not in state['files'] and '/' + n in listed]  # not ws's (stopped run): the block must not hide them
    if stale: shrink_exclude(repo, state, stale)
    if '/' + TEMPORARY not in listed:  # a setup of 0.4.2 or older
        known = dict(state)
        try: extend_exclude(repo, state, [TEMPORARY])
        except (core.WsError, OSError): state.clear(); state.update(known)  # lines changed by hand, or a file that cannot be written, stay as they are
    # Kept (user-edited) files stay pending unless customized-but-current: the version moves only once every recorded file is current. Packs and plugin describe the hook/MCP files only,
    # so they move as soon as none of those is kept; otherwise a stale value would hide a later flip back (the rest was already rewritten).
    if covered and not set(keep) - set(current): state['kit_version'] = now
    if covered and not {*HOOK_FILES, '.mcp.json'} & set(keep): state['hook_packs'] = hook_packs(root); state['plugin'] = plugin
    if claude_dir(): state['claude_config_dir'] = claude_dir()  # kept when a later shell lacks CLAUDE_CONFIG_DIR
    if covered: state['left_out'] = sorted(left_out(repo, clients, plugin, state['files']))
    core.atomic_write(path(repo, LINK), json.dumps(state, indent=2) + '\n')
    if record_only: print(f"No setup file needed a change for this version; ws's own record, {LINK}, now says {now} instead of {was}.", file=sys.stderr)
    return sorted({*changes, *gone})


def _option(name, value):
    """One option for a printed command; a value that begins with a dash needs the `=` form."""
    return [] if not value else [f'{name}={value}'] if str(value).startswith('-') else [name, str(value)]


def _rerun(assistants, workspace, memory_dir, no_import, *flags):
    """A ready `ws start` command that keeps the options of this run."""
    options = (['--assistants', ','.join(assistants)] if assistants else []) + _option('--workspace', workspace)
    options += _option('--memory-dir', memory_dir) + (['--no-import'] if no_import else [])
    return setup_command(['ws', 'start', *flags, *options])


def _diff_hint(*options):
    """How to see the changed lines of exactly this setup."""
    return f"Changed lines: {_rerun(*options, '--diff')} (asks before applying), or {_rerun(*options, '--dry-run', '--diff')} (no writes)."


def _free_workspace(root, repo):
    """An unused folder beside `root` (or beside the default location when `root` is the home folder or above)."""
    home = Path.home().resolve()
    base = home / '.ai-dev-workspace' / repo.name if not root.name or root == home or root in home.parents else root
    number = 2
    while True:
        free = base.with_name(f'{base.name}-{number}')
        if not os.path.lexists(free) and free != repo and repo not in free.parents: return free
        number += 1


def _tracked_refusal(tracked, clients, workspace, memory_dir, no_import, *kept):
    """Why first setup stops on files in Git, naming who needs each and, when one exists, a selection that avoids them all."""
    def writers(name):
        found = [c for c in clients if (c, name) in HOOK_TABLE or (c != 'codex' and core.MCP_LOCATIONS['vscode' if c == 'copilot' else c][0] == name)]
        return found + (['codex'] if 'codex' in clients and name in ('.codex/config.toml', codex_rules.NAME) and 'codex' not in found else [])
    needs = {name: writers(name) for name in tracked}
    blocked = {c for found in needs.values() for c in found}
    message = 'Start will not change tracked local files: ' + ', '.join(
        name + (f' (written for {" and ".join(c.title() for c in found)})' if found else '') for name, found in needs.items()) + '.'
    rest = [c for c in clients if c not in blocked]
    if rest and all(needs.values()):
        return (message + f' Next: to set up without {" and ".join(c.title() for c in clients if c in blocked)}, run:\n  '
                + _rerun(rest, workspace, memory_dir, no_import, *kept))
    return message + ' Next: ws does not edit files that are in Git; untrack them (only if your team agrees), then run `ws start` again.'


def workspace_path(candidate):
    """The resolved workspace folder; refuses a link that leads nowhere, above the folder too (an unmounted disk)."""
    try:
        candidate = Path(candidate).expanduser()
        for part in (*reversed(candidate.parents), candidate):
            if core.is_link(part) and not part.exists():
                raise core.WsError(f'Workspace path has a broken link: {part}. Restore or create the folder it links to and retry, or use '
                                   '`ws start --workspace "NEW-WORKSPACE-PATH"` outside this repo.')
        return candidate.resolve()
    except (OSError, RuntimeError) as exc:  # unknown ~user, link loop, name too long, no permission
        raise core.WsError(f'Cannot use the workspace path {candidate}. Retry with '
                           '`ws start --workspace "NEW-WORKSPACE-PATH"` outside this repo.') from exc


EMPTY_CHECK = 'If you expected saved work there, stop and check that its disk is connected.'


def empty_folder(folder):
    try: return folder.is_dir() and not any(folder.iterdir())
    except OSError: return False


def _lists(root, repo):
    """True when the workspace at root already names this checkout."""
    try: return str(repo) in core.config(root).get('repos', [])
    except (OSError, ValueError, AttributeError, TypeError, RecursionError): return False


def _named_elsewhere(root, repo):
    """The workspace that WS_ROOT names, when it lists this checkout and is not the one that `ws start` would use. Without a word about it,
    the hooks would save in the new folder and a terminal with WS_ROOT in the old one."""
    if not (named := os.environ.get('WS_ROOT')): return None
    named = Path(os.path.realpath(named))
    return named if named != root and (named / 'workspace.json').is_file() and _lists(named, repo) else None


def _saved_at(root, task_id, meta):
    """(common Git folder in the claim, every commit that the claim, the checkpoint and the check lines of this task name)."""
    try: claim = json.loads(core._local_claim_path(root, task_id).read_text(encoding='utf-8'))
    except (OSError, ValueError): claim = {}
    if not isinstance(claim, dict): claim = {}
    checked = re.findall(r'(?m)^- Check (?:passed|failed) \(.* at ([0-9a-f]{7,64}) on \d{4}-', core.task_read(root, task_id, ['Evidence'])['sections']['Evidence'])
    named = (claim.get('git_head'), meta.get('checkpoint_commit'), *checked)
    return claim.get('common') or '', {c for c in named if isinstance(c, str) and re.fullmatch(r'[0-9a-f]{7,64}', c)}


def _earlier_notes(root, repo, place=None):
    """(what the notes for this place, or for `place`, are, in words; whether this repository has a commit they name) before a first setup takes them over.

    '' when nothing was saved. True: at least one commit is here. False: they name commits, and none is here, so another project
    may have been at this place. None: they name no commit, or Git gives no answer."""
    metas, saved, commits = {}, [], set()
    for task in core.task_list(root, metas):
        meta = metas.get(task['id'], {})
        saved_for, (common, named) = meta.get('repo'), _saved_at(root, task['id'], meta)
        if saved_for and core.repo_path(root, saved_for).resolve() != (place or repo) and not core._same_dir(common, core._common_dir(repo)): continue
        commits |= named
        if not closed_followup.empty_branch(root, task, include_start=True): saved.append((meta.get('updated', '')[:10], task['id']))
    more = len(core.lesson_search(root, '')) + sum(p.name != 'INDEX.md' for p in (core.vault(root) / 'Knowledge').glob('*.md'))
    words = [f'{len(saved)} task{"s" * (len(saved) != 1)}, the newest {max(saved)[1]} of {max(saved)[0]}'] if saved else []
    if saved and place:  # a person has to recognise the project
        read = core.task_read(root, max(saved)[1], ['Next action']); step = core.printable(core.redact(' '.join(core.for_readers(core.saved_next_action(read['sections']['Next action'], read['meta'])).split())))
        if step: words[0] += f', next step "{step if len(step) <= 100 else step[:99] + "…"}"'
    if more: words.append(f'{more} other note{"s" * (more != 1)}')
    if not words: return '', None
    try:  # one call for all; a short commit that several objects begin with counts as here
        run = subprocess.run(['git', '-C', str(repo), 'cat-file', '--batch-check'], input='\n'.join(sorted(commits)) + '\n', capture_output=True,
                             encoding='utf-8', errors='replace', timeout=core.git_timeout(), env={**os.environ, 'GIT_NO_LAZY_FETCH': '1'}) if commits else None
        lines = run.stdout.splitlines() if run and run.returncode == 0 else []
    except (OSError, subprocess.SubprocessError): lines = []
    return '; '.join(words), None if not commits or len(lines) != len(commits) else not all(line.endswith(' missing') for line in lines)


def _place_gone(old):
    """Whether a listed folder was renamed or deleted: nothing is there, and the folder above it is. Without that one a disk may be missing."""
    return not os.path.lexists(old) and os.path.isdir(Path(old).parent)


def _renamed_from(root, repo, repos):
    """(the one listed folder that is gone, so that this one may be it; else what the refusal says about the listed one)."""
    away = [name for name in repos if not os.path.lexists(core.repo_path(root, name))]
    if len(away) == 1 and _place_gone(core.repo_path(root, away[0])) and os.path.isabs(away[0]) and (repo / '.git').is_dir(): return away[0], ''
    if len(repos) != 1: return '', ''
    place = start_line.shown(core.repo_path(root, repos[0]))
    if not away: return '', f'These notes belong to {place}, which is still there. '
    return '', f'These notes were saved for {place}, and {start_line.shown(core.repo_path(root, repos[0]).parent)} is not there; is its disk connected? ' if (repo / '.git').is_dir() else ''


def _same_project(repo, root, old, yes, dry_run):
    """Ask whether the project that was at `old` is the one in `repo` now: with a new `.git` nothing proves it, so a person answers. False: no, or a dry run."""
    words, known = _earlier_notes(root, repo, Path(old))
    said = (f'These notes were saved for {start_line.shown(old)}, which is no longer there: {words or "no task yet"}. '
            + {True: 'This repository has a commit that they name.', False: 'This repository has none of the commits they name.', None: 'They name no commit that ws could look for here.'}[known])
    if yes and not dry_run:
        raise core.WsError(f'{said} Nothing was changed. If it is the same project, run `{setup_command(["ws", "start", "--workspace", str(root)])}` in a terminal and answer the question. --yes does not answer it.')
    print(f'{said} Use them for {start_line.shown(repo)}? Answer yes only if it is the same project.', file=sys.stderr)
    if dry_run: return False
    still = _unmoved(old, root); print('Use these notes? [y/N] ', end='', file=sys.stderr)
    try: agreed = _answer('nothing was changed') in ('y', 'yes')
    except EOFError: print(file=sys.stderr); raise core.WsError('No answer; nothing was changed. Run the command in a terminal and answer the question.') from None
    if agreed: still()
    else: print('Nothing was changed.', file=sys.stderr)
    return agreed


def _one_move_at_a_time(why, found, old):
    return (f'{why}, and only one step can be connected at a time. Nothing was changed. Next: move {start_line.shown(found)} back to {start_line.shown(old)}, '
            'run `ws start` here, then move it again and repeat this command.')


def _unmoved(old, found):
    """A check for the moment after the question: it stops when the folder shown is no longer the same one, or the old one is back."""
    def look():
        info = os.stat(found)
        return info.st_dev, info.st_ino, (found / 'workspace.json').read_bytes(), os.path.lexists(old)
    shown = look()
    def still():
        try: same = look() == shown
        except OSError: same = False
        if not same: raise core.WsError(f'{start_line.shown(found)} changed while ws was asking. Nothing was changed; check that folder and retry.')
    return still


def own_workspace_note(repo, own):
    """Says so, with the commands to switch, when this linked worktree keeps a workspace other than the one its repository shares."""
    if not (repo / '.git').is_file(): return
    found, _ = core.repository_setups(repo)
    if not found or any(root == own for root, _ in found): return
    shared, other = found[0]
    undo_first = ['ws start --undo'] if (repo / LINK).exists() else []  # nothing to undo until a setup is recorded here
    commands = [setup_command(['cd', str(repo)]), *undo_first, setup_command(['ws', 'start', '--workspace', str(shared)])]
    print(f'This worktree keeps its own memory in {own}; {other} uses {shared}. Nothing was merged. To switch:\n'
          + '\n'.join('  ' + command for command in commands), file=sys.stderr)


def _linked_here():
    """(checkout, workspace of its finished setup) for the folder we are in, or (None, None)."""
    try: top = core.checkout_top(Path.cwd())
    except OSError: return None, None
    try:
        state = load(top)
        return top, Path(state['workspace']) if state.get('complete') else None
    except (core.WsError, OSError, ValueError, KeyError, TypeError, AttributeError): return top, None


def start(*args, **kwargs):
    """`ws start`, then note on this computer that the checkout holds a link: a later clone there has none."""
    repo, before = _linked_here()
    result = _start(*args, **kwargs)
    if repo and result:  # None: a dry run or a refused confirmation
        if result.get('undone'):
            if before and not path(repo, LINK).exists(): core.note_link(before, repo, False)
        else:
            after = _linked_here()[1]
            if after: core.note_link(after, repo)
    return result


def _start(yes=False, dry_run=False, workspace=None, remove=False, memory_dir=None, no_import=False, delete_memory=False, assistants=None, diff=False, approved=None, no_capture=False):
    kept = ('--no-capture',) if no_capture else ()  # every command that is printed keeps the choice
    if delete_memory and not remove: raise core.WsError('Use --delete-memory only with --undo.')
    if remove and dry_run: raise core.WsError('Use --undo or --dry-run separately.')
    selected = None
    if assistants is not None:
        if not assistants.strip(): raise core.WsError('No assistants given; valid: ' + ', '.join(name for name in setup.assistant_names() if name != 'ollama') + '.')
        selected = setup.validate_assistants([name.strip().lower() for name in assistants.split(',')], command='start')
        if 'ollama' in selected: raise core.WsError('Ollama has no repo wiring; choose another assistant for ws start.')
    if why := core.unclear_tree('so nothing was set up or removed'): raise core.WsError(why)
    try: result = subprocess.run(['git', 'rev-parse', '--show-toplevel'], capture_output=True, encoding='utf-8', errors='replace', timeout=10)
    except (OSError, subprocess.SubprocessError) as exc: raise core.WsError('Cannot inspect this Git repo. Run git --version to check that Git is installed and available on PATH, then retry ws start from your repository: ' + str(exc))
    if result.returncode: raise core.WsError('This folder is in no Git repository. Go to your project folder and run `ws start` there; for a new project run `git init` first.')
    repo = Path(result.stdout.strip()).resolve(); current = setup.branch(repo)
    if not current and not remove: raise core.WsError('Choose a git branch before ws start; detached HEAD has no task name.')
    if core.LINE_BREAK_RE.search(current) and not remove: raise core.WsError('This branch name has a line break or control character, so ws cannot name its task; rename the branch (git branch -m) and run ws start again.')
    if not remove and core.one_time_copy():  # before any write; --undo works from anywhere
        if not dry_run: raise core.WsError(core.ONE_TIME + ' Nothing was changed.')
        print(core.ONE_TIME, file=sys.stderr)
    if path(repo, LINK).exists():
        state = load(repo)
        if remove:
            return _undo_and_delete_memory(repo, state, yes) if delete_memory else undo(repo, state)
        root = Path(state['workspace'])
        try: same = workspace is None or Path(workspace).expanduser().resolve() == root.resolve()
        except (OSError, RuntimeError): same = False
        still = None  # after the question: is it still what the user was shown?
        if not same:
            # Only a moved folder: nothing is left at the old place, and the new one already lists this checkout.
            if os.path.lexists(root) or core._vtuple(state.get('kit_version') or '0.0.0') > core._vtuple(core.kit_meta()['version']):
                raise core.WsError(f'This repo is linked to {root}. Retry without --workspace, or undo setup before choosing another workspace.')
            found = workspace_path(workspace)
            if found == repo or repo in found.parents or not _lists(found, repo):
                if core.is_link(found / 'workspace.json') or not (found / 'workspace.json').is_file() or Path(state['exclude']).resolve() == own_exclude(repo).resolve():
                    raise core.WsError(f'This repo is linked to {root}, which is missing. {found} does not list this repository, so nothing was changed. Check the path and retry.')
                raise core.WsError(_one_move_at_a_time('This repository was moved too', found, root))
            if state.get('complete') is False or Path(state['exclude']).resolve() != own_exclude(repo).resolve():
                raise core.WsError(_one_move_at_a_time('An earlier setup of this repository was stopped halfway', found, root))
            if yes and not dry_run:  # a backup copy lists this repository too, so a person decides
                raise core.WsError(f'{root} is missing, and {found} lists this repository. Connect it only if it is the moved folder, not a backup copy: '
                                   f'run `{setup_command(["ws", "start", "--workspace", str(found)])}` in a terminal and answer the question. --yes does not answer it.')
            print(f'The private workspace moved from {root} to {found}. Connect {repo} to it there. Answer yes only if it is the moved folder itself, not a backup copy:', file=sys.stderr)
            print('  ' + str(repo / LINK) + ' (workspace path) and the repo files that name the old place', file=sys.stderr)
            still = _unmoved(root, found)
            root = found
            state['workspace'] = str(root)  # saved with the refreshed files, after their one question
            state['kit_version'] = '0.0.0'  # refresh() writes the real one last, so a stopped run is finished by the next start
        elif not os.path.lexists(root):
            raise core.WsError(start_line.gone(root))
        own_workspace_note(repo, root.resolve())
        listed = str(repo) in core.config(root).get('repos', []); same = False
        # Listed but the record still names another exclude file: an interrupted relink; finish it (rehome only ever writes this repo's own path).
        if not listed or Path(state['exclude']).resolve() != own_exclude(repo).resolve():
            if not listed and not moved(repo, state): raise core.WsError(_belongs_elsewhere(repo, root, state))
            if not listed or state.get('complete') is False or not _block_gone(repo, state):  # else only the lines are missing, see below
                old = '' if listed else moved(repo, state)
                if workspace and old and _place_gone(old) and (repo / '.git').is_dir() and state.get('complete') is not False and _block_gone(repo, state):
                    if not _same_project(repo, root, old, yes, dry_run): return None
                    same = True
                if not rehome(repo, root, state, yes or same, dry_run, (selected, memory_dir, no_import, *kept), same): return None
                state = load(repo)
        if not hide_again(repo, root, state, yes or same, dry_run, same): return None
        if not dry_run: clear_temporary(repo, FILES, 60)
        chats = _about_chats(root, no_capture)
        if chats[0] == core.NO_CHATS: print('\n'.join(chats), file=sys.stderr)
        previous_clients = state.get('assistants', ['claude', 'codex'])
        if state.get('complete') is False and not core._vtuple(state.get('kit_version') or '0.0.0') > core._vtuple(core.kit_meta()['version']):
            # An interrupted setup is redone from the start: undo returns ws's files, then a clean first run finishes it (saved memory is kept).
            print('Setup was interrupted; ws redoes it from the start (your own file content and saved memory are kept).', file=sys.stderr)
            clients = list(dict.fromkeys(previous_clients + (selected or [])))
            repair_plan(repo, root, state, clients, '' if diff else _diff_hint(selected, workspace and root, memory_dir, no_import, *kept))
            # A repair imports only what this run asks for: --memory-dir, or a yes to its own question.
            importing = bool(memory_dir) and not no_import
            ours = [repo / n for n in state['files']]  # ws's own files leave with the undo: never an import source
            rows = memory_import.preview(repo, memory_dir, dry_run=dry_run, skip=ours) if importing else []
            if dry_run or not confirm(yes, dry_run): return None
            if not importing and not no_import and state.get('import_memory') is True:
                if yes: print(f'This repair imports no memory; to import it, run `ws start --undo`, then `{_rerun(selected, None if root == Path.home().resolve() / ".ai-dev-workspace" / repo.name else root, memory_dir, False, *kept)}`.', file=sys.stderr)
                elif rows := memory_import.preview(repo, skip=ours):
                    print('Also import these files into private memory? The repair works without it. [y/N] ', end='', file=sys.stderr)
                    try: importing = _answer('the repair was not applied') in ('y', 'yes')
                    except EOFError: print(file=sys.stderr)
            if importing: memory_import.unchanged(repo, memory_dir, rows, ours)  # before the undo: a refusal changes nothing
            undone = undo(repo, state, redo=True)
            if undone.get('partial'):
                print('Setup is incomplete or local files changed; review them before using this recovery:\n' + reconnect_text(repo, state), file=sys.stderr); return undone
            return start(True, False, root, False, memory_dir, not importing, assistants=','.join(clients), diff=diff, approved=rows if importing else None, no_capture=no_capture)
        several = finished = False
        try: task = branch_task(root, repo, current)
        except core.WsError:  # several match: only the last line would name one
            mine = core.branch_matches(root, repo, current, core.task_list(root)); unfinished = [t['id'] for t in mine if t['status'] != 'done']
            task = unfinished[0] if len(unfinished) == 1 else ''; several = len(unfinished) > 1; finished = bool(mine) and not unfinished
        if not task or not core.task_path(root, task).exists(): task = ''
        plugin_now = claude_plugin_enabled(repo, state.get('claude_config_dir', ''))
        wanted = [c for c in (selected if selected is not None else previous_clients)]
        blocked_why = {}
        repairs, blocked = [], {}  # recorded hook files that are gone or no longer ws-wired; and ones ws will not touch because it cannot read them
        for client, name in HOOK_TABLE:
            # Older failed additions can list the client without ever recording its files.
            if client not in wanted or (client not in previous_clients and name not in state['files']): continue
            where, detail = hook_file_state(repo, root, client, plugin_now)
            if where == 'unreadable' or (where == 'unwired' and detail):
                blocked[client] = name; blocked_why[client] = detail
            elif where in ('missing', 'unwired'):
                repairs.append(name)
        for client, name in blocked.items():
            if blocked_why.get(client) == 'symlink':
                print(f'{name} is a symlink (or sits under one), and ws will not write through a symlink, so {client} is not wired. Replace it with a regular file or remove it, then run ws start --yes again.', file=sys.stderr); continue
            print(f'{name} cannot be merged into (it is not valid JSON, or its "hooks" has the wrong shape), so ws left it untouched and {client} is not wired. Fix or move that file, then run ws start --yes again.', file=sys.stderr)
        skipped = {n: why for n in (CLAUDE_RULE, *RETIRED) if (n in state['files'] or n == CLAUDE_RULE and 'claude' in wanted) and (why := off_limits(repo, n))}
        for name, why in skipped.items(): report_skipped(repo, name, why, root)
        aside = set(repairs) | set(blocked.values()) | set(skipped)  # ws does not look through a symlink, nor judge a file it left alone
        incomplete = any(not path(repo, n).is_file() for n in state['files'] if n not in aside and n not in RETIRED)
        edited = [n for n, e in state['files'].items() if n not in aside and path(repo, n).is_file() and hashlib.sha256(path(repo, n).read_bytes()).hexdigest() != e['sha']
                  and not (n in JSON_FILES and stripped(n, path(repo, n).read_bytes()) is not None)  # valid JSON is merged, not kept
                  and not (n in RETIRED and e.get('before') is not None and path(repo, n).read_bytes() == base64.b64decode(e['before']))]  # already given back
        intact = [n for n in edited if n == '.codex/config.toml' and codex_block_current(root, path(repo, n).read_bytes())]  # customized, but ws's own entry is intact
        customized = [n for n in edited if n not in intact and not (n == '.codex/config.toml' and codex_refresh(path(repo, n).read_bytes(), state['files'][n], root) is not None)]
        partial = incomplete or bool(customized) or bool(blocked)
        if incomplete and still and not dry_run:  # no refresh follows, so save the new place here
            if not confirm(yes, dry_run): return None
            still()
            core.atomic_write(path(repo, LINK), json.dumps(state, indent=2) + '\n')
            print(f'{LINK} now names {root}; the other files of the setup still name the old place until the recovery below is done.', file=sys.stderr)
        if incomplete: print('Setup is incomplete or local files changed; review them before using this recovery:\n' + reconnect_text(repo, state), file=sys.stderr)
        for n in intact: print(f'{n}: kept your customization; its ai-dev-workspace entry is current; nothing to do.', file=sys.stderr)
        for n in customized:
            if n == '.codex/config.toml': print(f'{n}: kept your edits, but its ai-dev-workspace entry differs from this version (or the file cannot be read as TOML), so it was not changed and the repo setup stays pending. Run ws connect codex to print the expected block, then fix that entry by hand.', file=sys.stderr)
            elif not incomplete: print(f'Kept your edits: local files changed since ws wrote them, review: {n}', file=sys.stderr)
        newer = core._vtuple(state.get('kit_version') or '0.0.0') > core._vtuple(core.kit_meta()['version'])
        if not incomplete and newer: print('Repo setup is from a newer ai-dev-workspace version; update this kit (ws update or pipx upgrade) before changing it.', file=sys.stderr)
        if state.get('plugin') and state.get('claude_config_dir') and not claude_dir() and claude_plugin_enabled(repo, state['claude_config_dir']):
            print('Plugin mode kept: checked the Claude config dir saved at the last ws start (' + state['claude_config_dir'] + ') because CLAUDE_CONFIG_DIR is unset here. To leave plugin mode, disable the plugin there.', file=sys.stderr)
        # Files the user edited are kept; the rest still refresh, so one edited file does not leave hooks stale.
        additions = [client for client in (selected or []) if client not in previous_clients]
        if additions and (incomplete or newer):  # no refresh below, so do not commit a selection we cannot install
            raise core.WsError(f"Could not add {', '.join(additions)}. Resolve the setup warning above and retry with --assistants {','.join(selected)}.")
        refresh_for = [c for c in wanted if c not in blocked] if blocked else selected  # a client whose file ws cannot read is left out of the merge
        refreshed = refresh(repo, root, state, yes, dry_run, keep=edited, current=intact, selected=refresh_for, lines='' if diff else _diff_hint(selected, workspace and root, memory_dir, no_import, *kept), still=still) if not incomplete and not newer and (still or repairs or state.get('kit_version') != core.kit_meta()['version'] or state.get('hook_packs', []) != hook_packs(root) or state.get('plugin', False) != claude_plugin_enabled(repo, state.get('claude_config_dir', '')) or (claude_dir() and state.get('claude_config_dir', '') != claude_dir()) or customized or additions or set(RETIRED) & set(state['files']) or _stale_here(root, repo)) else []
        change = no_capture and not core.chats_off(root)
        if refreshed is None or change and not refreshed and not dry_run and not confirm(yes, dry_run):  # one question: a refresh has asked already
            if change: print('`--no-capture` was not applied. ' + _about_chats(root, False)[0], file=sys.stderr)
            return None
        if change:
            if not dry_run: _save_no_capture(root)
            refreshed = [*refreshed, 'workspace.json']
        if not dry_run and not newer and state.get('repo') != str(repo):  # a record of 0.4.2 or older: it is at its listed place now
            state['repo'] = str(repo)
            core.atomic_write(path(repo, LINK), json.dumps(state, indent=2) + '\n')
        if additions and not dry_run:
            state['assistants'] = list(dict.fromkeys(previous_clients + additions))
            core.atomic_write(path(repo, LINK), json.dumps(state, indent=2) + '\n')
        if not partial and not newer and (selected is None or 'codex' in selected) and ('codex' in state.get('assistants', ['claude', 'codex']) or 'codex' in additions) and '.codex/config.toml' not in state['files']:  # a newer setup is never changed
            if not upgrade_codex(repo, root, state, yes, dry_run): return None
        if dry_run and repairs and not partial: return None  # a preview is not a completed repair
        say_taken_back(repo, [LINK, *state['files']])
        unconfigured = {}  # check expected hooks even when a previous run never recorded the file
        for client, name in HOOK_TABLE:
            if client in wanted and (not dry_run or client in blocked or name in repairs):
                where, _ = hook_file_state(repo, root, client, claude_plugin_enabled(repo, state.get('claude_config_dir', '')))
                if where in ('missing', 'unreadable', 'unwired'): unconfigured[client] = name
        partial = partial or bool(unconfigured)
        behind = core._vtuple(state.get('kit_version') or '0.0.0') < core._vtuple(core.kit_meta()['version'])  # as ws status --versions sees it
        stale = [c for c in previous_clients if c not in selected] if selected is not None and behind else []
        return dict(root=str(root), repo=str(repo), stale=stale, already=True, partial=partial, unconfigured=unconfigured, refreshed=refreshed, assistants=state.get('assistants', ['claude', 'codex']), task=task, several=several, finished=finished, branch=current, codex_status=state.get('codex_status', 'connected'), cli_found=core.cli_found())
    if remove: clear_temporary(repo, FILES); raise core.WsError('No repo setup to undo; run ws start first.')
    root = workspace_path(workspace or Path.home() / '.ai-dev-workspace' / repo.name)
    shared = None  # the checkout whose workspace this worktree joins
    older = False  # this worktree keeps its own workspace; say so once the answer and the setup record are known
    renamed = ''  # the folder that the notes were saved for, when a person says that it is this one now
    found, problem = core.repository_setups(repo)
    if workspace:
        shared = next((other for used, other in found if used == root), None)
    elif (repo / '.git').is_file() and _lists(root, repo):
        older = True  # an older version gave this worktree its own memory
    elif found or problem:
        root, shared = core.repository_workspace(repo)
    if root == repo or repo in root.parents: raise core.WsError('Choose a workspace outside the repo with ws start --workspace <dir>.')
    fresh = not root.exists() or empty_folder(root)  # an empty folder holds no memory, so it is set up like a missing one
    if not shared and (found or problem) and (repo / '.git').is_file() and empty_folder(root):
        if not found: raise core.WsError(problem)
        raise core.WsError(f'This repository already has memory in {found[0][0]}, so the empty folder {root} was not set up. '
                           'Run ws start without --workspace to join it.')
    if not workspace and not shared and (used := _named_elsewhere(root, repo)):
        raise core.WsError(
            f'This repository already has notes in {start_line.shown(used)}, the folder that WS_ROOT names. They remain unchanged, and nothing was set up. '
            'Next: to go on with these notes, run\n  ' + _rerun(selected, used, memory_dir, no_import, *kept)
            + '\nor, to begin with new notes in another folder:\n  unset WS_ROOT\n  ' + _rerun(selected, None, memory_dir, no_import, *kept))
    if not fresh:
        config_file = root / 'workspace.json'
        if config_file.is_file():
            try:
                cfg = core.config(root)
                repos = cfg.get('repos', []) if isinstance(cfg, dict) else None
                if not isinstance(repos, list) or any(not isinstance(name, str) for name in repos):
                    raise ValueError('Invalid workspace repos')
            except (OSError, ValueError, RecursionError) as exc:
                raise core.WsError(
                    f'Cannot use {config_file}. Leave it unchanged and restore it from a known backup if it is yours, '
                    'or choose an unused location with `ws start --workspace "NEW-WORKSPACE-PATH"`.') from exc
        else:
            repos = []
        renamed, why = _renamed_from(root, repo, repos) if workspace and not shared and not found and str(repo) not in repos else ('', '')
        if renamed and not _same_project(repo, root, renamed, yes, dry_run): return None
        if str(repo) not in repos and not shared and not renamed:
            raise core.WsError(
                f'Workspace belongs elsewhere or is not a workspace: {root}. {why}Leave it unchanged. Next: use an unused folder:\n  '
                + _rerun(selected, _free_workspace(root, repo), memory_dir, no_import, *kept))
    earlier, known = _earlier_notes(root, repo) if not fresh and not workspace and not shared else ('', None)  # who names the folder has answered
    if earlier and known is False:
        new = found[0][0] if found else _free_workspace(root, repo)  # a worktree joins the notes of its own repository
        raise core.WsError(
            f"Existing notes found in {start_line.shown(root)}: {earlier}. They remain unchanged, and nothing was set up. We can't confirm that they belong "
            'to this repository: it has none of the commits they name. Next: for a new project, run\n  ' + _rerun(selected, new, memory_dir, no_import, *kept)
            + '\nor, if it is the same project, go on with these notes:\n  ' + _rerun(selected, root, memory_dir, no_import, *kept))
    task = branch_task(root, Path(renamed) if renamed else repo, current)
    if not fresh and core.task_path(root, task).is_file() and (saved := core.saved_by_another(root, task, repo)):
        raise core.WsError(_saved_by_original(repo, root, task, Path(saved[0]), selected, memory_dir, no_import, *kept))
    detected = [d['assistant'] for d in setup.detect() if d['cli_available'] or d['apps']]
    clients = ['claude', 'codex'] + [c for c in detected if c in ('cursor', 'copilot', 'gemini', 'antigravity')]
    if selected is not None: clients = selected
    plugin = claude_plugin_enabled(repo)  # the plugin brings Claude's memory hooks and MCP server; pack hooks stay
    desired = render(repo, root, clients, lambda n: path(repo, n).read_bytes() if path(repo, n).exists() else None, plugin)
    if 'codex' in clients: desired.update(codex_files(repo, root))
    tracked = subprocess.run(['git', '-C', str(repo), 'ls-files', '--', LINK, *desired], capture_output=True, encoding='utf-8', errors='replace', check=True).stdout.strip()
    if tracked: raise core.WsError(_tracked_refusal(tracked.splitlines(), clients, workspace and root, memory_dir, no_import, *kept))
    exclude = repo / subprocess.check_output(['git', '-C', str(repo), 'rev-parse', '--git-path', 'info/exclude'], encoding='utf-8', errors='replace').strip()  # root-anchored; absolute output wins
    if exclude.is_symlink(): raise core.WsError('Start refuses a symlinked Git exclude file. Replace it with a plain file, then rerun `ws start`.')
    block = ('\n# ws:start:' + core.digest_text(str(repo))[:12] + '\n' + '\n'.join('/' + n for n in (LINK, *desired, '.claude/worktrees/', TEMPORARY)) + '\n# /ws:start\n').encode()  # Claude Code's linked worktrees live under .claude/worktrees/
    before = {n: path(repo, n).read_bytes() if path(repo, n).exists() else None for n in desired}
    print(f'Preview: files in {repo}{"" if taken_back(repo, [LINK, *desired]) else " (Git-excluded)"} and private workspace {root}', file=sys.stderr)
    say_taken_back(repo, [LINK, *desired])
    if earlier and known is None: print(f'Notes from before are taken over: {earlier}. Another project was at this place? Then '
                                        + ('use a folder of its own:\n  ws start --undo\n  ' if yes and not dry_run else 'answer no and use a folder of its own:\n  ')
                                        + _rerun(selected, _free_workspace(root, repo), memory_dir, no_import, *kept), file=sys.stderr)
    if around := core.notes_in_git(root): print(core.notes_in_git_text(around), file=sys.stderr)
    if shared: print(f'Another worktree of this repository ({shared}) uses this workspace; this folder joins it and shares its memory.', file=sys.stderr)
    emptied = fresh and root.exists()  # a disconnected disk can leave an empty folder where saved memory was expected
    if emptied: print(f'{root} is empty: this creates a NEW memory. {EMPTY_CHECK}', file=sys.stderr)
    which = ('only for ' + ', '.join(clients) + ', as chosen with --assistants.' if selected is not None else
             'for ' + ', '.join(clients) + ' (Claude and Codex always, plus detected assistants).')
    missing = [c for c in clients if c not in detected]
    if missing: which += ' Not found on this computer: ' + ', '.join(missing) + '.'
    if len(clients) > 1:
        one = next((c for c in clients if c in detected), clients[0])
        which += ' For one only: ' + _rerun([one], workspace and root, memory_dir, no_import, *kept)
    print('Assistant files: ' + which, file=sys.stderr)
    left = left_out(repo, clients, plugin)
    # A genuine terminal, fresh files only: keep full previews for imports, existing
    # content and explicit diffs. Do not change the text seen by scripts.
    compact = (fresh and not emptied and not shared and not diff and not left
               and set(clients) <= {'claude', 'codex'} and all(data is None for data in before.values())
               and exclude == repo / '.git/info/exclude'
               and sys.stdout.isatty() and sys.stderr.isatty() and not os.environ.get('WS_JSON'))
    imports = None
    import_text = ''
    if compact:
        buffer = io.StringIO()
        with contextlib.redirect_stderr(buffer):
            imports = approved if approved is not None else [] if no_import else memory_import.preview(repo, memory_dir, dry_run=dry_run)
        import_text = buffer.getvalue()
        compact = not imports and not import_text
    chats = _about_chats(root, no_capture); off = chats[0] == core.NO_CHATS; hooks = set(desired) & set(HOOK_FILES)
    if hooks and compact:
        print(('Approved hooks run by themselves. ' if off else 'Approved hooks read local transcripts before compaction and at stop (even with --no-import). ')
              + 'Briefs go to your assistant provider.', file=sys.stderr)
    elif hooks:
        print('Once approved in the assistant, the hooks run by themselves. ' + ('' if off else 'Before compaction and at stop they read the local session transcript (also with --no-import). ')
              + 'What a brief shows goes to the provider of your assistant.', file=sys.stderr)
    if hooks or off: print('\n'.join(chats), file=sys.stderr)
    _say_left_out(left)
    if 'copilot' in clients: print('Copilot instructions are normally shared; these stay private for local VS Code. Cloud agents require a committed copy; ask before sharing.', file=sys.stderr)
    quiet = not diff
    if compact:
        print('Repo files: ' + ', '.join(sorted([LINK, *desired])) + ', .git/info/exclude (local exclusions)', file=sys.stderr)
    else:
        if quiet: print(f'  {LINK}: the record of this setup', file=sys.stderr)
        else:
            for name in (LINK, *desired): print('  ' + str(repo / name), file=sys.stderr)
    if 'claude' in clients and CLAUDE_RULE not in desired: report_skipped(repo, CLAUDE_RULE, off_limits(repo, CLAUDE_RULE), root)
    if not compact:
        for name, data in desired.items():
            show_wiring(name, before[name] or b'', data, quiet, root=root)
        if quiet: print(_diff_hint(selected, workspace and root, memory_dir, no_import, *kept), file=sys.stderr)
        print('  ' + str(exclude) + ' (local exclusions)', file=sys.stderr)
    yours = [n for n, data in before.items() if data is not None and n != CODEX_CONFIG]  # existing untracked files join the exclude block
    if yours: print('Hidden from git status until ws start --undo (already yours): ' + ', '.join(yours), file=sys.stderr)
    outside = {'workspace.json', '.ws/lock', core.LINKED, '.ws/claims/' + task + '.json', 'vault/Tasks/' + task + '.md'}
    if fresh: outside |= {p.relative_to(core.KIT / 'template').as_posix() for p in (core.KIT / 'template').rglob('*') if p.is_file()} - {'routing-presets.json'} | set(upgrade.skills()) | set(upgrade.pointer_files()) | {'routing.json', 'vault/Project/Codebase map.md'}
    if compact:
        print(f'Private files ({len(outside)}, relative to workspace):', file=sys.stderr)
        # Show every path literally; group by purpose, never replace names by a wildcard.
        local = {n for n in outside if '/' not in n or n.startswith('.ws/')}
        notes = {n for n in outside if n.startswith('vault/')}
        for group in (local, notes, outside - local - notes):
            if group: print('  ' + ', '.join(sorted(group)), file=sys.stderr)
        print('Diff, no writes: ' + _rerun(selected, workspace and root, memory_dir, no_import, *kept, '--dry-run', '--diff'), file=sys.stderr)
    elif dry_run and diff:
        for name in sorted(outside): print('  ' + str(root / name), file=sys.stderr)
    else:  # the private files are ws's own; --dry-run --diff lists each one
        print(f'  plus {len(outside)} private workspace files ({_rerun(selected, workspace and root, memory_dir, no_import, *kept, "--dry-run", "--diff")} lists them)', file=sys.stderr)
    # A repair hands on the rows its user approved; apply() writes their stored text and never reads the sources again.
    if imports is None:
        imports = approved if approved is not None else [] if no_import else memory_import.preview(repo, memory_dir, dry_run=dry_run)
    elif import_text:
        print(import_text, end='', file=sys.stderr)
    unset = 'nothing was set up' + (f'. To set up without importing, run `{_rerun(selected, workspace and root, None, True, *kept)}`' if imports else '')
    try: agreed = confirm(yes, dry_run, bool(imports), outcome=unset)
    except core.WsError:  # the input ended at the question
        raise core.WsError(f'No confirmation; use ws start --yes or --dry-run. N{unset[1:]}.') from None
    if not agreed:
        if not dry_run: print('N' + unset[1:] + '.', file=sys.stderr)
        if older: own_workspace_note(repo, root)
        return None
    if approved is None: memory_import.verify(imports)  # approved rows were checked before the undo
    if 'codex' in clients and '.codex/config.toml' not in desired and not core.client_connected(root, 'codex', global_only=True) and not path(repo, '.codex/config.toml').is_file(): raise core.WsError('Codex config disappeared during confirmation; retry ws start.')
    if path(repo, LINK).exists(): raise core.WsError('Setup record appeared during confirmation; keep it safe and review before ws start.')
    if any((path(repo, n).read_bytes() if path(repo, n).exists() else None) != data for n, data in before.items()): raise core.WsError('Local config changed during confirmation; review it before retrying.')
    tracked = subprocess.run(['git', '-C', str(repo), 'ls-files', '--', LINK, *desired], capture_output=True, encoding='utf-8', errors='replace', check=True).stdout.strip()
    if tracked: raise core.WsError(_tracked_refusal(tracked.splitlines(), clients, workspace and root, memory_dir, no_import, *kept))
    previous_exclude = exclude.read_bytes() if exclude.exists() else b''
    leftover = _without_stale_block(previous_exclude, core.digest_text(str(repo))[:12], exclude)  # refuses before anything is written
    if not shared and (not root.exists() or empty_folder(root)):  # a joined workspace is never created here
        try: core.init(root, repo.name, repos=[str(repo)], clients=[])
        except OSError as exc:
            if not isinstance(exc, PermissionError) and exc.errno != errno.EROFS:
                raise
            raise core.WsError(f'Workspace path is not writable: {root}. Choose an unused writable location with '
                               '`ws start --workspace "NEW-WORKSPACE-PATH"` outside this repo.') from exc
    owned = {n: dict(before=base64.b64encode(data).decode() if data is not None and n != CODEX_CONFIG else None, sha=hashlib.sha256(data or b'').hexdigest()) for n, data in before.items()}
    directories = {p.relative_to(repo).as_posix() for n in desired for p in (repo / n).parents if repo in p.parents and not p.exists()}
    state = dict(kit_version=core.kit_meta()['version'], hook_packs=hook_packs(root), plugin=plugin, claude_config_dir=claude_dir(), codex_status='connected' if '.codex/config.toml' in desired or _codex_pasted(repo, root) else 'connected via global config' if core.client_connected(root, 'codex', global_only=True) else 'manual step pending', workspace=str(root), files=owned, left_out=sorted(left), import_memory=not no_import, complete=False, exclude_previous='', exclude_before=base64.b64encode(leftover).decode(), assistants=clients, repo=str(repo), directories=sorted(directories, key=lambda n: n.count('/'), reverse=True), exclude=str(exclude), exclude_block=base64.b64encode(block).decode())
    if shared:  # list this checkout, after confirmation, if the other one still vouches for it
        if (root, shared) not in core.repository_setups(repo)[0]: raise core.WsError('The other worktree setup changed during setup; review it before retrying ws start.')
        with core.lock(root):
            cfg = core.config(root)
            if str(repo) not in cfg['repos']:
                cfg['repos'].append(str(repo))
                core.atomic_write(root / 'workspace.json', json.dumps(cfg, indent=2) + '\n')
    if renamed:
        with core.lock(root):
            cfg = core.config(root)
            if not _place_gone(renamed) or renamed not in cfg['repos']: raise core.WsError('Workspace changed during setup; review it before retrying ws start.')
            cfg['repos'] = [str(repo) if name == renamed else name for name in cfg['repos']]
            core.atomic_write(root / 'workspace.json', json.dumps(cfg, indent=2) + '\n'); relink_tasks(root, renamed, str(repo))
    if no_capture: _save_no_capture(root)  # before a hook exists
    registration = safe_delete.guard(root) if os.name == 'nt' else core.lock(root)
    with registration:
        if not (root / 'workspace.json').is_file() or str(repo) not in core.config(root).get('repos', []):
            raise core.WsError('Workspace changed during setup; review it before retrying ws start.')
        if path(repo, LINK).exists(): raise core.WsError('Setup record appeared during confirmation; keep it safe and review before ws start.')
        if leftover != previous_exclude:  # only now: these lines can be those of a setup that has just run, and another worktree may have added its own
            core.atomic_write(exclude, _without_stale_block(exclude.read_bytes(), core.digest_text(str(repo))[:12], exclude))
        core.atomic_write(path(repo, LINK), json.dumps(state, indent=2) + '\n')
    core.atomic_write(exclude, (exclude.read_bytes() if exclude.exists() else b'') + block)
    state.pop('exclude_previous'); state.pop('exclude_before'); core.atomic_write(path(repo, LINK), json.dumps(state, indent=2) + '\n')
    for name, data in desired.items(): record_file(repo, state, name, data)
    new_task = not core.task_path(root, task).exists()
    if new_task: core.task_new(root, task, current, branch=current, repo=str(repo))
    core.claim(root, task, 'local')
    if new_task:
        with core.lock(root):
            target = core.task_path(root, task); text = core.read_exact(target)
            meta = core.parse_meta(text)
            template = core.section((core.KIT / 'template/vault/Templates/Task.md').read_text(encoding='utf-8'), 'Next action')
            if (core._local_claim_matches(root, task, meta) and meta.get('status') == 'ready'
                    and not meta.get('checkpoint_at') and core.section(text, 'Next action') == template):
                core.atomic_write(target, core.set_meta(core.set_section(text, 'Next action', ''), {'status': 'in_progress'}))
    memory_import.apply(root, repo, task, imports)
    state['complete'] = True; core.atomic_write(path(repo, LINK), json.dumps(state, indent=2) + '\n')
    if older: own_workspace_note(repo, root)
    return dict(root=str(root), repo=str(repo), already=False, assistants=[c for c in clients if not (plugin and c == 'claude')] + (['claude (plugin)'] if plugin else []), task=task, branch=current, codex_status=state['codex_status'], cli_found=core.cli_found(), starter=starter(repo, root), new_memory=emptied)
