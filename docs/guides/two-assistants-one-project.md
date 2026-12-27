# Two assistants, one project

Imagine you use Claude Code in the morning and Codex in the afternoon. Keep the same Git checkout and task branch. The saved facts matter more than the choice of assistant.

## Set up once

In the project, review the preview before approving the setup:

```sh
ws start --dry-run --assistants claude,codex
ws start --assistants claude,codex
```

In a real client, approve only the intended integrations yourself. Live client approval and automatic handoff were not tried in this example. See the [setup tutorial](../TUTORIAL.md).

## Before stopping in the morning

Ask your assistant to save an important decision and the next step; check what actually arrived. Here is the tested manual equivalent for a fictional invoice task:

```sh
ws remember "Invoice totals use integer cents."
ws checkpoint invoice-total --status in_progress --next "Add a tax rounding fixture." --note "Do not redo=Floating-point amounts were tried; rounding changed the total."
ws check -- python3 -m unittest -q
ws brief
```

Use the actual task ID printed by your save, and your project's actual test command. If a command fails, stop and resolve it before moving on.

## Resume in the afternoon

Open the same checkout and branch. In a terminal:

```sh
git status --short
ws brief
```

If a Git pager opens while you inspect changes, press `q` to leave it. Confirm the task, decision, next step and rejected approach. The recorded check describes that test run; run it again if the files changed. If the second assistant did not receive the brief automatically, ask it to read the relevant saved lines. It does not inherit the other assistant's chat or continue its stopped process.

**What was tested:** an isolated fictional repository and ordinary commands, one passing unittest, and two identical manual briefs showing the same task and facts. No signed-in assistant or live automatic handoff was tried, and no real morning-to-afternoon time elapsed.

See also [switching assistants](share-memory-claude-code-codex.md) and [continuing after a usage limit](move-a-half-done-task-when-a-limit-hits.md).
