# How to keep your next step when Claude Code or Codex compacts the conversation

For a plain file, use the template below. If using ws, run ws start and approve the hooks after installation. Before compaction, ask your assistant to save the current decision and next step with ws. Ask what it actually saved. Typing the commands below is an alternative, and ws brief is the fallback if the new context misses a fact.

Compaction replaces a long conversation with a summary, and a new session starts without it. Either way the assistant can lose the plan or retry a dead end. [Claude Code forgot what we decided after /compact](claude-code-forgot-after-compact.md) covers ways without extra tools. This page shows the way with `ws`. `ai-dev-workspace` saves the next action, decisions and dead ends outside the chat. A fresh brief can show them again. It does not stop compaction, and it makes no model calls.

## A plain handoff file

Keep a short `HANDOFF.md` in the project and update it before you stop or switch sessions.

Copy this template and replace the prompts with facts from your own task. You do not need to install anything.

```markdown
## Current task
Goal and branch; what is unfinished?

## Decisions
What did we decide, and why? Note any replaced decision.

## Do not retry
Which approach failed, and under what conditions?

## Last check
Command, actual result, commit and what it covered.

## Still unverified
What has changed or remains untested?

## Next action
One concrete thing to do when you return.
```

If you are not sure the old check applies to the current files, write "not verified now". Keep secrets out of the handoff, and share only what the next session needs.

In the next session, ask the assistant to read the file and compare it with Git; rerun the check before relying on an old result.

Commit small finished steps: Git keeps the code, not your reasons. To go back to the same conversation, use the client's own resume ([Claude Code sessions](https://code.claude.com/docs/en/sessions)).

This works as long as somebody updates the file and compares it with the code. `ws` takes over the comparing: a brief says when the files differ from the ones the last check tested.

## What the hooks do

`ws start` registers four Claude Code hooks (SessionStart, PreCompact, Stop, UserPromptSubmit) with no matcher. Claude Code runs a SessionStart hook without a matcher for every start source, including `compact` ([hooks reference](https://code.claude.com/docs/en/hooks)), so the brief is injected again right after a compaction, a resume or a new session.

- **SessionStart** injects the bounded brief: decisions, next action, blockers and `Do not redo:`. It is capped at about 280 words with the exact checkpoint commands, and `[truncated: see task record]` marks clipped text ([Commands](../COMMANDS.md)).
- **PreCompact** (Claude Code) prints a reminder as plain text, headed `Keep in the summary:`, so the compaction summary can carry it. This only happens when a claimed task has had no checkpoint for 30 minutes, or when the task's last two recorded attempts both failed. It suggests `ws checkpoint <ID> --status in_progress --next "<exact next step>"`.
- **Stop** (Claude Code) asks for a checkpoint at the end of an answer when the session edited files and has not updated its task. It asks again after each answer until the task is saved.
- **PreCompact and Stop** also try to capture decisions that carry a cue word from the local transcript. Captures are redacted, unverified and best-effort.

Codex uses the same brief at session start. Its PreCompact and Stop hooks only capture decisions: they print no reminder and no checkpoint request.

## Before long or risky work

Save the exact next step while you still know it, and update it as the work moves:

```sh
ws checkpoint --status in_progress --next "Run the migration on staging, then rerun tests/test_orders.py"
ws remember "Totals are integer cents; do not reintroduce floats"
```

Give a task id after `checkpoint` if you have more than one task claimed (`ws task list`). Record a failed approach with the `Do not redo` note ([stop retrying failed approaches](stop-retrying-failed-approaches.md)):

```sh
ws checkpoint --status in_progress --next "Try the batch endpoint" \
  --note "Do not redo=Per-row updates time out above 10k rows"
```

## Check what survives

Read the saved task brief yourself:

```sh
ws brief
```

```text
Next action: Try the batch endpoint
Do not redo: Per-row updates time out above 10k rows
```

If the next action is missing or old, checkpoint again. The brief shows saved state only. It cannot recover a decision nobody saved, and the newest instruction in your chat still wins over it.

## Limits

- `ws` does not prevent or delay compaction, and it does not see what the summary contains.
- A brief is context, not an order: the assistant can ignore it.
- Automatic capture is best-effort and unverified. Use `ws remember` and `ws checkpoint` for anything that matters.
- Per [Client verification](../CLIENT-VERIFICATION.md): the Claude Code plugin has a live check (beta.7, 2026-11-05: session-start brief, MCP tools, guard after `ws start`); the Claude Code and Codex hook output was checked against each client's documentation only, and the Codex plugin's hook output is not live-tested; Antigravity hooks are fixture-tested. Benchmark results and their limits are in [Measurements](../MEASUREMENTS.md).
