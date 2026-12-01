---
name: handoff
description: Use when checkpointing or handing off verified progress.
compatibility: Requires ws on PATH (pipx install ai-dev-workspace) and a Git repository initialized with ws start.
---

Use an injected brief when it has the needed context; request only sections needed and missing from the brief. If more state is needed, use `ws resume [ID]` once, or MCP `brief` with optional `id`. Without an injected brief, use that same one-call read for state, next action, blockers, checkpoint, lessons and local notices; ask if the task is ambiguous.
For the current session, use one checkpoint per stop point. When nothing remains, use `ws checkpoint <ID> --status done` without `--next`; for unfinished work, keep `--status in_progress` and an exact `--next`. From verified work, run `ws checkpoint <ID> --status <current-status> --next "<exact unfinished step>" --note "Evidence=<checklist items below>" --note "Blockers=<blockers or None>"`. If an approach was tried and failed or was rejected this session, add `--note "Do not redo=<approach: why it failed>"` so the next session, in any assistant, skips it. Preserve still-relevant evidence; never invent checks or include secrets/private identifiers.

In the Evidence note, record verified progress using this handoff checklist:
- working tree: `git status -sb` and unpushed commits
- branch/PR and CI status if known
- running processes: dev servers, background processes, or tmux sessions, with attach or inspection commands
- checks run and exact results (pass/fail counts or test names)
- risks: remaining uncertainties, fragile assumptions, or known failure modes

Read back sections with `ws task show` only if the save result is unclear; state the saved next action. This saves workspace memory only; do not commit or push.
