---
name: handoff
description: Use when checkpointing or handing off verified progress.
compatibility: Requires ws on PATH (pipx install ai-dev-workspace) and a Git repository initialized with ws start.
---

Save this session's verified state for the next session.
If the task ID is unknown, run one `ws resume` first.
For the current session, use one checkpoint per stop point. `ws check --task <ID> --next "<exact next action>" -- <test>` runs the test and saves its result; choose a repeatable test, never a command that must run once. With no test to run, use `ws checkpoint <ID> --status in_progress --next "..."`. The task is done only when its Objective is met. When that Objective is met, run `[<test> &&] ws checkpoint <ID> --status done`; set done only when the final test passes. With no test, `ws checkpoint <ID> --status done` alone, without `--next`; for unfinished work, keep `in_progress` and an exact `--next`. From verified work, run `ws checkpoint <ID> --status <current-status> --next "<exact unfinished step>" --note "Evidence=<checklist items below>" --note "Blockers=<blockers or None>"`. If an approach was tried and failed or was rejected this session, add `--note "Do not redo=<approach: why it failed>"` so the next session, in any assistant, skips it. Preserve still-relevant evidence; never invent checks or include secrets/private identifiers.

In the Evidence note, record verified progress using this handoff checklist:
- working tree: `git status -sb` and unpushed commits
- branch/PR and CI status if known
- running processes: dev servers, background processes, or tmux sessions, with attach or inspection commands
- checks run and exact results (pass/fail counts or test names)
- risks: remaining uncertainties, fragile assumptions, or known failure modes

Read back sections with `ws task show` only if the save result is unclear; state the saved next action. This saves workspace memory only; do not commit or push.
