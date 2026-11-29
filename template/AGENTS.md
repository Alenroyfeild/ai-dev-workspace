# Workspace rules

Read only what is needed; never ingest the whole vault or repo. Repos: `workspace.json`.

## Start of a session
1. Hooks create/claim branch tasks unless `capture:false`; brief follows branch. Without hooks, `ws task find <ticket-or-branch>` (MCP: `find_task`); read only Next action, Blockers and Handoff. If missing: `ws task new <ID> "<title>"`.
2. Claim before changes: `ws claim <ID>`. Local claims resume; another machine/person: stop and ask. One writer per checkout.
3. Offer `ws notices` once; apply only after yes, say nothing if empty. Suggest missing recommended tools once; install only after yes.
4. Before redoing, use `ws search "<words>"` (product, project, runbooks, analysis) and `ws lesson search "<words>"`.

## While working
- Before coding: needed? What could break (gate with flag/version check)? Reuse code? Numbered plan with checks? Proof? Claude: `/thinkbeforeact`.
- Save decisions/corrections needed later: `ws remember "<decision>"` (MCP: `remember`).
- Big logs or JSON: `ws digest <file>`; read the summary.
- Delegate to cheaper workers when it saves tokens; lead decides and reviews. Log each step: `ws run log <ID> <step> --provider <name> ...`.
- Never commit or push unless asked in that turn. Never discard the user's edits.

## Before stopping
- `ws checkpoint <ID> --status <status> --next "<exact next action>"`; make it sufficient to resume.
- Mistakes/lessons: `ws lesson add "what happened → rule"`.
- Workspace frustration, failed `ws` command or suggestion: offer `ws feedback add "..." --kind idea|bug|friction|praise`; record only after yes, never include company or customer details. Sharing happens later via the feedback notice.
