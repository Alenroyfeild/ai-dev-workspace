---
name: handoff
description: Use when saving verified task progress, checkpointing or handing off an exact next action.
compatibility: Requires ws on PATH (pipx install ai-dev-workspace) and a Git repository initialized with ws start.
---

If a session-start brief was injected, use it and the user's task ID; ask if the task is ambiguous, then read only sections needed and missing from the brief with `ws task show <ID> --section "<section>"`. Without an injected brief, use the user's task ID or run `ws brief`; ask if ambiguous, then read `ws task show <ID> --section "Next action" --section Evidence --section Blockers`.
For the current session, use one checkpoint per stop point. When nothing remains, use `ws checkpoint <ID> --status done` without `--next`; for unfinished work, keep `--status in_progress` and an exact `--next`. From verified work, run `ws checkpoint <ID> --status <current-status> --next "<exact unfinished step>" --note "Evidence=<checklist items below>" --note "Blockers=<blockers or None>"`. If an approach was tried and failed or was rejected this session, add `--note "Do not redo=<approach: why it failed>"` so the next session, in any assistant, skips it. Preserve still-relevant evidence; never invent checks or include secrets/private identifiers.

In the Evidence note, record verified progress using this handoff checklist:
- working tree: `git status -sb` and unpushed commits
- branch/PR and CI status if known
- running processes: dev servers, background processes, or tmux sessions, with attach or inspection commands
- checks run and exact results (pass/fail counts or test names)
- risks: remaining uncertainties, fragile assumptions, or known failure modes

Read back sections with `ws task show` only if the save result is unclear; state the saved next action. This saves workspace memory only; do not commit or push.
