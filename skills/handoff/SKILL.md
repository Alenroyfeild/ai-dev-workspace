---
name: handoff
description: Use when checkpointing or handing off verified progress.
compatibility: Requires ws on PATH (pipx install ai-dev-workspace) and a Git repository initialized with ws start.
---

When an injected brief has the active task, exact next action and evidence, go straight to work. If a named field is missing or conflicting, use one scoped `ws resume [ID]`; search lessons or the vault only if that read leaves a relevant gap. MCP `brief` is an alternative only when configured. Without an injected brief, use one `ws resume [ID]` for state, next action, blockers, checkpoint, lessons and local notices; ask if the task is ambiguous.
For the current session, use one checkpoint per stop point. `ws check` runs its command: give it a repeatable test, never a command that must run once. With no test to run, use `ws checkpoint --status in_progress --next "..."`. Done means the task Objective is met, not only this request. When the task Objective is met, run the final test once as `<test> && ws checkpoint <ID> --status done` (done only if it passes); with no test, `ws checkpoint <ID> --status done` alone, without `--next`; for unfinished work, keep `--status in_progress` and an exact `--next`. From verified work, run `ws checkpoint <ID> --status <current-status> --next "<exact unfinished step>" --note "Evidence=<checklist items below>" --note "Blockers=<blockers or None>"`. If an approach was tried and failed or was rejected this session, add `--note "Do not redo=<approach: why it failed>"` so the next session, in any assistant, skips it. Preserve still-relevant evidence; never invent checks or include secrets/private identifiers.

In the Evidence note, record verified progress using this handoff checklist:
- working tree: `git status -sb` and unpushed commits
- branch/PR and CI status if known
- running processes: dev servers, background processes, or tmux sessions, with attach or inspection commands
- checks run and exact results (pass/fail counts or test names)
- risks: remaining uncertainties, fragile assumptions, or known failure modes

Read back sections with `ws task show` only if the save result is unclear; state the saved next action. This saves workspace memory only; do not commit or push.
