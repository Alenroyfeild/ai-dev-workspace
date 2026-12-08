---
name: pickup
description: Use when resuming saved work or asking status or blockers without a task.
compatibility: Requires ws on PATH (pipx install ai-dev-workspace) and a Git repository initialized with ws start.
---

When an injected brief has the active task, exact next action and evidence, go straight to work. If a named field is missing or conflicting, use one scoped `ws resume [ID]` to read that section; search lessons or the vault only if that read leaves a relevant gap. MCP `brief` is an alternative only when configured. Without an injected brief, use one `ws resume [ID]` for task state, next action, blockers, latest checkpoint, lessons and local notices. Read only further sections needed; do not reread the vault.

Before continuing, compare the repository and environment state against the saved handoff to check for drift:
- compare the current branch and working tree (`git status -sb`) with the saved handoff
- verify whether uncommitted work or unpushed commits have changed
- check whether failing checks or broken tests noted in the handoff have been resolved or new failures appeared
If the branch changed, uncommitted work drifted, or test status differs from the saved Evidence, flag the drift to the user before resuming.

If the user asked you to continue or finish the task, go on and do the saved next action (noting any detected drift first). Otherwise state the next action, blockers, relevant evidence, and any detected drift, and ask whether to continue.
