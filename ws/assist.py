"""Local suggestions and explicit permission; never install or edit client config."""
import datetime
import json
import re
import shlex
import subprocess
import tempfile
from pathlib import Path
from . import core


def state(root):
    path = root / '.ws/assist.json'
    return core.load_json(core.retry_file_access(path.read_text, encoding='utf-8'), '.ws/assist.json', 'delete it (only snooze and offer history is lost)') if path.exists() else {}


def save(root, data):
    core.atomic_write(root / '.ws/assist.json', json.dumps(data) + '\n')


def cost_data():
    if not core.shutil.which('codeburn'):
        return {}, {}
    # notices runs at every session start: reuse one Codeburn scan per day instead of ~30 s of subprocesses.
    cache = Path.home() / '.cache' / 'ai-dev-workspace' / 'codeburn-assist.json'
    try:
        cached = json.loads(core.retry_file_access(cache.read_text, encoding='utf-8'))
        if cached.get('day') == core.now()[:10]:
            return _dict(cached['report']), _dict(cached['usage'])
    except (OSError, ValueError, KeyError, AttributeError):
        pass
    report, usage = _scan()
    if report or usage:
        cache.parent.mkdir(parents=True, exist_ok=True)
        core.atomic_write(cache, json.dumps({'day': core.now()[:10], 'report': report, 'usage': usage}))
    return report, usage


def _dict(value):
    return value if isinstance(value, dict) else {}  # Codeburn output of any other shape is ignored


LEARN_HISTORY_LIMIT = 50
LEARN_PROPOSAL_ID = re.compile(r'learn-[a-f0-9]{24}')


def _learn_history(data):
    raw = data.get('learn_proposals', {}) if isinstance(data, dict) else {}
    if not isinstance(raw, dict): return {'offered': [], 'declined': []}, True
    offered, declined, evidence = raw.get('offered', []), raw.get('declined', []), raw.get('evidence', {})
    if not isinstance(offered, list) or not isinstance(declined, list) or not isinstance(evidence, dict):
        return {'offered': [], 'declined': []}, True
    offered = list(dict.fromkeys(item for item in offered if isinstance(item, str) and LEARN_PROPOSAL_ID.fullmatch(item)))
    declined = list(dict.fromkeys(item for item in declined if isinstance(item, str) and item in offered))
    evidence = {key: value for key, value in evidence.items() if key in offered and isinstance(value, dict)}
    return {'offered': offered, 'declined': declined, 'evidence': evidence}, len(offered) > LEARN_HISTORY_LIMIT


def _record_learn_offers(data, identifiers, evidence_refs=None):
    history, malformed = _learn_history(data)
    offered, declined, evidence = history['offered'], history['declined'], history['evidence']
    evidence_refs = evidence_refs or {}
    accepted = []
    if malformed: return accepted
    for identifier in identifiers:
        if not isinstance(identifier, str) or not LEARN_PROPOSAL_ID.fullmatch(identifier): continue
        if identifier in offered or identifier in declined:
            continue
        if len(offered) >= LEARN_HISTORY_LIMIT: break
        offered.append(identifier); accepted.append(identifier)
        if isinstance(evidence_refs.get(identifier), dict): evidence[identifier] = evidence_refs[identifier]
    if accepted or 'learn_proposals' not in data:
        data['learn_proposals'] = {'offered': offered, 'declined': declined, 'evidence': evidence}
    return accepted


def present_suggestions(root):
    """Present suggestions and record only newly offered lesson proposal IDs."""
    items = suggestions(root)
    learn_ids = [item['id'] for item in items if LEARN_PROPOSAL_ID.fullmatch(item.get('id', ''))]
    if not learn_ids: return items
    from . import learn_propose
    refs = {item['id']: item['source_refs'] for item in learn_propose.candidates(root) if item['id'] in learn_ids}
    with core.lock(root):
        data = state(root)
        accepted = set(_record_learn_offers(data, learn_ids, refs))
        if accepted: save(root, data)
    return [item for item in items if item['id'] not in learn_ids or item['id'] in accepted]


def mcp_suggestions(root):
    """present_suggestions for MCP clients: a lesson review names the assist tool, not a shell command."""
    return [dict(item, command=f'assist tool with {{"id": "{item["id"]}"}}')
            if LEARN_PROPOSAL_ID.fullmatch(item.get('id', '')) else item for item in present_suggestions(root)]


def review(root, identifier):
    from . import learn_propose
    proposal = learn_propose.review(root, identifier)
    if proposal.get('stale'): return proposal
    refs = proposal['source_refs']
    with core.lock(root):
        data = state(root)
        history, malformed = _learn_history(data)
        if malformed:
            return {'id': identifier, 'stale': True,
                    'message': 'Lesson proposal history is unavailable; nothing was saved.'}
        previous = history['evidence'].get(identifier)
        if previous and previous != refs:
            # Explicit review refreshes only opaque refs; another review revalidates the refreshed evidence.
            history['evidence'][identifier] = refs
            data['learn_proposals'] = history
            save(root, data)
            return {'id': identifier, 'stale': True, 'evidence': proposal['evidence'],
                    'message': 'Source evidence changed since this proposal was offered. Review again to inspect the refreshed evidence; nothing was saved.'}
    return proposal


def _rows(value):
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def _scan():
    executable = core.shutil.which('codeburn') or 'codeburn'  # Windows npm shims are codeburn.CMD; only the full path launches
    try:
        report = subprocess.run([executable, 'optimize', '--format', 'json'], capture_output=True, encoding='utf-8', errors='replace', timeout=15)
        since = (datetime.date.fromisoformat(core.now()[:10]) - datetime.timedelta(days=30)).isoformat()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'usage.json'
            export = subprocess.run([executable, 'export', '-f', 'json', '-o', str(path), '--from', since], capture_output=True, encoding='utf-8', errors='replace', timeout=15)
            return _dict(json.loads(report.stdout)), _dict(json.loads(path.read_text(encoding='utf-8')) if export.returncode == 0 else {})
    except (OSError, ValueError, RecursionError, subprocess.TimeoutExpired):
        return {}, {}


def observe(root, payload, *, selected_task=None):
    if not payload.get('session_id') and not payload.get('transcript_path'):
        return
    with core.lock(root):
        data = state(root)
        if payload.get('hook_event_name') in ('SessionStart', 'sessionStart') and payload.get('session_id'):
            data.pop('long_session_bytes', None)
            if selected_task is None:
                current = core.sole_local_claim(root)
            else:
                current = selected_task if core.session_local_claim(root, selected_task) else ''
            bindings = data.setdefault('session_tasks', {}); sid = core.digest_text(str(payload['session_id']))
            previous = bindings.pop(sid, current)
            from . import closed_followup
            keep_closed = not current and closed_followup.is_closing_session(root, previous, payload.get('client'), payload['session_id'])
            bindings[sid] = previous if keep_closed else current if previous == current else ''
            while len(bindings) > 200:
                del bindings[next(iter(bindings))]
            for task in core.task_list(root):
                if task['id'] != current:
                    continue
                meta = core.task_read(root, task['id'], ['Next action'])['meta']
                count = meta.get('checkpoint_count', '0')
                record = data.setdefault('sessions', {}).setdefault(task['id'], {})
                sid = core.digest_text(str(payload['session_id']))
                if record.get('last') != sid:
                    record.update(last=sid, count=(record.get('count', 0) if record.get('checkpoint') == count else 0) + 1, checkpoint=count)
        try:
            transcript = payload.get('transcript_path')
            size = Path(transcript).stat().st_size if isinstance(transcript, str) and transcript else 0
            if size > 2000000:
                data['long_session_bytes'] = size
        except OSError:
            pass
        save(root, data)


def session_task(root, session_id):
    if not session_id: return None  # Legacy hooks without a session ID retain claim selection.
    try:
        sid = core.digest_text(str(session_id))
        return state(root).get('session_tasks', {}).get(sid, '')
    except (OSError, ValueError, AttributeError): return ''  # Unknown bindings cannot authorize capture.


def feature_suggestions(root, add):
    if core.upgrade_due(root):
        add('upgrade', 'Kit is newer than this workspace or .ws-new proposals await review', 'ws upgrade --dry-run', 'local-reversible')
    from . import orchestration
    path = root / '.ws/delegate-selftests.json'
    try: records = json.loads(core.retry_file_access(path.read_text, encoding='utf-8')) if path.is_file() else {}
    except (OSError, ValueError): records = {}
    if not isinstance(records, dict): records = {}
    seen = set()
    # Only users who delegate need a sandbox selftest; new workspaces get no paid-run pitch.
    for role in ('worker', 'explorer', 'reviewer') if (root / '.ws/briefs').is_dir() else ():
        try: binding = orchestration.route(root, role)
        except core.WsError: continue
        provider = binding.get('provider')
        record = records.get(provider, {})
        if (binding.get('available') and provider in ('codex', 'claude') and provider not in seen
                and core._detected(provider) and not (isinstance(record, dict) and record.get('executed'))):
            add('selftest-' + provider, 'Routed read-only provider has no executed selftest: ' + provider,
                'ws delegate --selftest --provider ' + provider, 'paid-run' if provider == 'codex' else 'local-reversible')
        seen.add(provider)
    for client, checks in (('cursor', ['cursor', 'app:Cursor']), ('vscode', ['code', 'app:Visual Studio Code']), ('gemini', ['gemini'])):
        if core._detected(checks) and not core.client_connected(root, client):
            add('connect-' + client, 'Installed client has no matching workspace connection: ' + client, 'ws connect ' + client, 'changes-config')


def _checkpoint_total(root, tasks):
    checkpoints = 0
    for task in tasks:
        try:
            checkpoints += int(core.task_read(root, task['id'], ['Next action'])['meta'].get('checkpoint_count', 0))
        except (TypeError, ValueError):
            pass
    return checkpoints


def _workspace_established(root):
    if _checkpoint_total(root, core.task_list(root)) >= 3:
        return True
    try:
        created = datetime.date.fromisoformat(str(core.config(root).get('created', ''))[:10])
        today = datetime.date.fromisoformat(core.now()[:10])
        return today - created >= datetime.timedelta(days=7)
    except ValueError:
        return False


def suggestions(root, include_hidden=False):
    data, items = state(root), []
    def add(identifier, why, command, safety, saving='unmeasured'):
        items.append(dict(id=identifier, why=' '.join(core.redact(why).split()), command=command, safety=safety, estimated_saving=saving))
    feature_suggestions(root, add)
    from . import learn_propose
    history, history_malformed = _learn_history(data)
    proposals = learn_propose.candidates(root)
    available = [proposal for proposal in proposals if not proposal['matches']['exact']
                 and proposal['id'] not in history['offered'] and proposal['id'] not in history['declined']]
    if available and (history_malformed or len(history['offered']) >= LEARN_HISTORY_LIMIT):
        items.insert(0, dict(id='learn-history-full',
                             why='Lesson proposal history is full; review and clean .ws/assist.json before new offers.',
                             command='ws assist', safety='local-reversible', estimated_saving='unmeasured'))
    else:
        learned = []
        for proposal in available:
            why = f"Same check failure repeated in unfinished task {proposal['task']}; inspect evidence and edit the proposed lesson."
            if proposal['matches']['near']:
                why += ' A similar saved lesson exists; compare it before saving.'
            learned.append(dict(id=proposal['id'], why=why, command='ws assist review ' + proposal['id'],
                                safety='local-reversible', estimated_saving='unmeasured'))
        items[0:0] = learned
    repos = core.config(root).get('repos', [])
    mapped = core.vault(root) / 'Project/Codebase map.md'
    if repos and (not mapped.exists() or core.time.time() - mapped.stat().st_mtime > 14 * 86400):
        add('map', 'Configured repository map missing or older than 14 days', 'ws map ' + shlex.quote(repos[0]), 'local-reversible')
    if repos and core.shutil.which('graphify') and not (Path(repos[0]) / 'graphify-out').exists():
        add('graph', 'Graphify installed; configured repository has no graphify-out directory', 'graphify ' + shlex.quote(repos[0]), 'external')
    tasks = core.task_list(root)
    if not core.lesson_search(root, '') and _checkpoint_total(root, tasks) >= 5:
        add('lesson', 'No lessons after at least 5 recorded checkpoints', 'ws lesson add "<what happened → rule>"', 'local-reversible')
    for task in tasks:
        record = data.get('sessions', {}).get(task['id'], {})
        count = core.task_read(root, task['id'], ['Next action'])['meta'].get('checkpoint_count', '0')
        if task['claimed_by'] and record.get('checkpoint') == count and record.get('count', 0) >= 3:
            add('checkpoint-' + task['id'], 'Claim has spanned 3 sessions without a new checkpoint: ' + task['id'], '/handoff (Claude) or $handoff (Codex)', 'local-reversible')
    if _workspace_established(root):
        for tool in core.tools(root):
            if (tool['level'] == 'recommended' and not tool['installed']
                    and core.tool_policy(root, tool)['mode'] != 'off'):
                add('tool-' + tool['name'],
                    'Recommended tool is missing: ' + tool['name'] + '. Review options and ask before installing.',
                    'ws tools', 'changes-config')
    if data.get('long_session_bytes'):
        add('long-session', f"Transcript exceeded 2000000 bytes ({data['long_session_bytes']}); start fresh after handoff", '/handoff (Claude) or $handoff (Codex)', 'local-reversible')
    guard = core.repeat_guard(root)
    if guard:
        add('trace', guard, 'ws trace ' + guard.split()[1].rstrip(':'), 'local-reversible')
        items.insert(0, items.pop())
    report, usage = map(_dict, cost_data())
    used = [row['Server'].lower() for row in _rows(usage.get('mcp')) if isinstance(row.get('Server'), str)
            and isinstance(row.get('Calls'), (int, float)) and not isinstance(row.get('Calls'), bool) and row['Calls'] > 0]
    pinned = [name.lower() for name, value in core.config(root).get('tool_overrides', {}).items() if value == 'on']
    for finding in _rows(report.get('findings')):
        text = json.dumps(finding).lower()
        if any(name in text for name in ['ccd_', 'claude-in-chrome', 'ai-dev-workspace', 'workspace', *used, *pinned]):
            continue
        if 'mcp' in text and 'mcp' not in usage:
            continue  # Missing usage evidence: fail closed for connector advice.
        if finding.get('class') == 'keep':
            continue
        identifier = str(finding.get('id', ''))
        if re.fullmatch(r'[a-zA-Z0-9_-]+', identifier):
            try: saving = float(finding.get('estimatedSavingsUSD') or 0)
            except (TypeError, ValueError): saving = 0.0
            add('cost-' + identifier, 'Review Codeburn: ' + str(finding.get('title') or '') + '; ' + str(finding.get('explanation') or '')[:180],
                'codeburn optimize --format json', 'changes-config', f'up to ${saving:.2f} in the scanned period (estimate)')
    today = core.now()[:10]
    return [item for item in items if include_hidden or data.get('permissions', {}).get(item['id'], {}).get('until', '') <= today][:2 if not include_hidden else len(items)]


def decide(root, identifier, decision, until=None):
    if isinstance(identifier, str) and LEARN_PROPOSAL_ID.fullmatch(identifier):
        if decision not in ('accepted', 'declined'):
            raise core.WsError('Lesson proposals may only be accepted for review or declined; they are never auto-saved.')
        proposal = review(root, identifier)
        if proposal.get('stale'):
            raise core.WsError('This lesson proposal is stale; inspect the current task trace before deciding.')
        with core.lock(root):
            data = state(root)
            history, malformed = _learn_history(data)
            if malformed: raise core.WsError('Lesson proposal history is full or invalid; review .ws/assist.json before deciding.')
            if identifier not in history['offered'] and len(history['offered']) >= LEARN_HISTORY_LIMIT:
                raise core.WsError('Lesson proposal history is full; review and clean .ws/assist.json before new offers.')
            _record_learn_offers(data, [identifier])
            history, _ = _learn_history(data)
            if decision == 'declined' and identifier not in history['declined']:
                history['declined'].append(identifier)
            data['learn_proposals'] = history
            save(root, data)
        return {'id': identifier, 'decision': decision, 'saved': False,
                'next': 'Edit the draft and run `ws lesson add "<approved text>"` yourself.'}
    items = {item['id']: item for item in suggestions(root, True)}
    if identifier not in items or decision not in ('accepted', 'declined', 'snoozed', 'always'):
        raise core.WsError('Choose a current suggestion and accepted, declined, snoozed or always.')
    if decision == 'always' and identifier not in ('map', 'trace'):
        raise core.WsError('Always is allowed only for map and trace, never installs or configuration changes.')
    if decision == 'snoozed':
        # Strict YYYY-MM-DD: Python 3.11+ also accepts 20261001 or 2026-W43-1, which would compare wrongly as text.
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', until or ''): raise core.WsError('Snoozed requires --until YYYY-MM-DD.')
        try: day = datetime.date.fromisoformat(until)
        except ValueError: raise core.WsError('Snoozed requires --until YYYY-MM-DD.')
        if day <= datetime.date.fromisoformat(core.now()[:10]): raise core.WsError(f'--until {until} is not in the future; pick a later date.')
    if decision == 'declined':
        until = (datetime.date.fromisoformat(core.now()[:10]) + datetime.timedelta(days=30)).isoformat()
    with core.lock(root):
        data = state(root); data.setdefault('permissions', {})[identifier] = dict(decision=decision, until=until or '')
        save(root, data)
    return {'id': identifier, 'decision': decision, 'until': until}


def apply(root, identifier):
    if isinstance(identifier, str) and LEARN_PROPOSAL_ID.fullmatch(identifier):
        raise core.WsError('Lesson proposals are never auto-saved; edit the draft and run `ws lesson add "<approved text>"` yourself.')
    permission = state(root).get('permissions', {}).get(identifier, {}).get('decision')
    items = {item['id']: item for item in suggestions(root, True)}
    if identifier not in items or identifier not in ('map', 'trace') or permission not in ('accepted', 'always'):
        raise core.WsError('Accept a current map/trace suggestion first; run other commands yourself after review.')
    return core.codebase_map(root) if identifier == 'map' else core.trace(root, items['trace']['command'].split()[-1])


def notices(root, limit, existing=()):
    candidates = [dict(id='notice-' + core.digest_text(json.dumps(item)), notice=item) for item in existing] + suggestions(root, True)
    from . import learn_propose
    learn_ids = {item['id'] for item in candidates if LEARN_PROPOSAL_ID.fullmatch(item.get('id', ''))}
    refs = {item['id']: item['source_refs'] for item in learn_propose.candidates(root) if item['id'] in learn_ids}
    with core.lock(root):
        data = state(root); seen = data.get('offered', [])
        items = [item for item in candidates if item['id'] not in seen and data.get('permissions', {}).get(item['id'], {}).get('until', '') <= core.now()[:10]][:limit]
        learn_ids = [item['id'] for item in items if LEARN_PROPOSAL_ID.fullmatch(item.get('id', ''))]
        learned = set(_record_learn_offers(data, learn_ids, refs))
        if learn_ids:
            items = [item for item in items if item['id'] not in learn_ids or item['id'] in learned]
        data['offered'] = seen + [item['id'] for item in items]; save(root, data)
    return [item['notice'] if 'notice' in item else dict(kind='toolbox' if item['id'].startswith('tool-') else 'assist', tool=item['id'].removeprefix('tool-'),
                 message=item['why'] + (' Review options with ws tools before installing.' if item['id'].startswith('tool-') else ' Ask before applying.'),
                 suggest=item['command']) for item in items]
