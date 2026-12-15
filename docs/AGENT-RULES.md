# Workspace rules in plain words

The rules block in your workspace `AGENTS.md` (between the `ws:managed` markers) is written in compressed shorthand to keep token cost low. This page spells out the same rules, one line of the block at a time, so you can review what your assistants are told. If a line here and the block ever disagree, the block is what assistants follow; please report the difference with `ws feedback add`.

| Block line starts with | What it means |
|---|---|
| `Read narrow` | Read only the files and sections the task needs; do not load whole folders. |
| `Brief/local claim: skip find/show/claim; No hooks: ws task find; ...` | If the session brief (injected by hooks) already shows the active task, or you already hold a local claim, do not look the task up again. Without hooks, run `ws task find` to locate the task and read its Next action, Blockers and Handoff; if there is none, create one with `ws task new`, then `ws resume ID`. Run `ws claim` before editing, unless you already hold a local claim. If someone else holds the claim, stop and ask. One writer per checkout. Hooks capture notes unless the workspace sets `capture: false`. |
| `ws notices: offer ...` | When the brief flags a notice (or once per session without hooks), offer to show it. Offer missing tools once. Install or apply nothing until the user says yes. |
| `Task+exact Next action+evidence: go straight to work` | If the brief has the task, an exact next action and its evidence, start working. If a field is missing or conflicting, run one scoped `ws resume ID`. Search lessons or the vault only if a relevant gap remains. |
| `Nontrivial code: need/reuse/risk gate ...` | Before non-trivial code changes: say why it is needed, what existing code can be reused, and the risk (flag or version gate); write a numbered plan with checks and proof. Claude Code users also have the `/thinkbeforeact` skill. |
| `Decisions: ws remember; logs: ws digest` | Save a decision with `ws remember`. For large logs, run `ws digest` and read the digest instead of the log. |
| `Delegating: ws run log per step; solo: skip` | When handing work to another assistant, log each step with `ws run log`. Working alone: skip it. |
| `Never commit or push unless asked this turn; preserve edits` | Commit or push only when the user asks in the current turn. Never discard the user's uncommitted edits. |
| `Stop: nothing new: skip; ...` | At the end of a session: if nothing new happened, save nothing. Otherwise run `ws check [--next "..."] -- <test>`, which runs the test (no one-shot commands; a failure records work in progress). When the objective is met, run `[<test> &&] ws checkpoint --status done`. Record mistakes with `ws lesson add`. |
| `Friction: offer ws feedback add` | If the workspace caused friction, offer to save feedback with `ws feedback add`; send it only on a yes, and never include company or client data. |

See also [Commands](COMMANDS.md) and [Concepts](CONCEPTS.md).
