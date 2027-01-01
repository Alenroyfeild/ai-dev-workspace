# How to write better prompts for Claude Code and Codex: ten habits

After you install ws, run ws start and approve the hooks, your assistant is instructed to run the ws commands for you. Ask it to save the decision and next step, run your tests through ws check, and tell you what it saved. The commands below are a reference if you prefer typing, not requirements to memorize; verify important saves.

A good request names the outcome, the context, the limits and how to tell that it is done. You can use these ten habits without any tool. This guide names the relevant `ws` (`ai-dev-workspace`) commands. The task record is outside the chat. Save a short brief and check the result without a model. It has no token-saving mode, and this guide makes no savings promise; section 3 shows how to measure your own.

Plan limits and model names change. Check what your plan and machine actually offer before you pick a tier.

## 1. Ten principles

**a. Brief with outcome, context, constraints and done-when.** OpenAI's [Codex best-practices guide](https://learn.chatgpt.com/guides/best-practices) suggests these four as a useful default. Claude Code's [costs page](https://code.claude.com/docs/en/costs) says specific requests avoid broad scanning and that a verification target lets Claude check its own work. In `ws`: the outcome is `ws task new ID "Title" --objective "..."`; done-when is a fixed checklist, `ws task criteria ID add "<outcome>"` (`ws` warns when a task is saved done while criteria are unmet); constraints are decisions, `ws remember "<decision>" --task ID`, and standing rules, `ws lesson add "<rule>" --always` (at most 8).

**b. Scope the context.** Keep CLAUDE.md and AGENTS.md short; the costs page suggests under 200 lines for CLAUDE.md and moving workflow detail into skills. Use one task brief per session and `/clear` between unrelated tasks. Send wide exploration to a [subagent](https://code.claude.com/docs/en/sub-agents), so only a summary returns. This keeps the main context shorter, but the subagent’s own requests still count toward your usage. Codex's [AGENTS.md page](https://learn.chatgpt.com/docs/agent-configuration/agents-md) favours layered files, and its [best-practices guide](https://learn.chatgpt.com/guides/best-practices) asks for a short, accurate one.

**c. Keep durable summaries.** Before you stop, clear or compact: `ws checkpoint ID --status in_progress --next "<exact next step>"`. For a fresh session or another client: `ws export --handoff --goal "<goal>"`. One such file works for any client, so you do not re-explain the task per tool. The SessionStart and PreCompact hooks bring the brief back after a compaction; see [Keep the next step through compaction](keep-the-next-step-through-compaction.md).

**d. Avoid duplicate exploration.** Record dead ends: `--note "Do not redo=<what failed and why>"`. Before re-investigating, run `ws search "<words>"` (saved memory), `ws sessions search "<words>"` (local transcripts) and read the lessons. `ws lesson suggest` is read-only and lists dead ends repeated across tasks. See [Stop retrying failed approaches](stop-retrying-failed-approaches.md).

**e. Use deterministic checks before model judgement.** `ws check -- <test command>` runs the test and saves its result as evidence. It reports when that evidence may be outdated. Pass `--task ID` if several tasks are claimed. Save a next action (or give one with `--next`). A passing check then moves the task to review; a failure leaves it in progress. Without a next action, ws saves only the result. `ws digest FILE` summarises a big log without a model; the costs page makes the same point about trimming test output before the model reads it. A passing check is useful evidence for the behavior it actually covers; it does not by itself mean the task is finished.

**f. Choose the model by availability and difficulty.** `ws doctor --text` has a Routes line showing which CLIs are on your PATH; `routing.json` maps roles (lead, worker, reviewer and others) to providers ([Advanced](../ADVANCED.md)). Use token-free tools first (they use no model tokens): tests, grep, `ws digest`, `ws search`. The costs page suggests Sonnet for well-scoped tasks and a lower `/effort` for simple ones; the Codex [best-practices guide](https://learn.chatgpt.com/guides/best-practices) likewise matches reasoning effort to the task. A local model counts only if `ws doctor` shows it available. Do not assume any tier is free: check your plan.

**g. Scope evidence and batch checks.** Save the result, not the whole log. Of a long output, `ws check -- <cmd>` shows an assistant the start, the lines that may name a failure, and the end. It saves the whole output, redacted, to a log file (up to 64 MiB) if you need more. Give the model `ws digest FILE`, not a pasted log. End a step with lint and tests in one command: `ws check -- sh -c "<lint> && <test>"`. One evidence record covers both, and the model reads one result.

**h. Escalate only when useful.** Start with the smallest model and effort the task supports. Move to higher effort, a stronger model or a second reviewer only if a check keeps failing. Consider the same for design-heavy or hard-to-undo changes. Record why: `--note "Risks=<reason>"` or `ws remember "<decision>"`. The costs page says to start with Opus for complex work and use Sonnet for lighter, well-scoped tasks; it gives no rule beyond that.

**i. Verify results.** Re-run the check yourself, read the diff, and ask a fresh session or a different model to review with the review brief below. Record what you saw: `ws check` saves it, or `ws task criteria ID pass N --evidence "<what you saw>"`.

**j. Measure before you believe a saving.** See section 3.

## 2. Templates

Task brief. Paste it as your first message, or fill the same fields with the commands above.

```text
Outcome:     <one sentence: what is true when this is done>
Context:     <files, tickets, what already exists; point to ws task show ID --start-here>
Constraints: <what must not change, libraries to avoid, size limits>
Done when:   <checkable items; the test command that must pass>
Plan:        <optional, 2-5 steps; stop and report if a check fails>
Escalate if: <optional, e.g. the same check fails twice>
Verify by:   <exact command; then summarise the diff, do not paste it>
```

Worked example:

```text
Outcome:     The sync client retries a failed request 3 times with backoff.
Context:     sync/client.py; a backoff helper already exists in util/retry.py.
Constraints: No new dependency. Do not touch the public method signatures.
Done when:   pytest tests/test_sync.py passes, including a new retry test.
Plan:        1 failing test, 2 retry loop, 3 run the tests. Stop if a check fails.
Escalate if: the same test fails twice; then propose a stronger model or reviewer.
Verify by:   pytest tests/test_sync.py -q ; list the files you changed.
```

Review brief. Give it to a fresh session or a different model.

```text
Review commit <sha> on branch <name> against this brief: <paste Done when>.
Check: the done-when items, edge cases, and anything outside the brief that changed.
OK means: the checks pass when you run them, and the diff matches the brief.
Run the checks yourself; do not trust my summary.
End with a list of what you did NOT check.
```

End-of-session checklist:

```text
[ ] ws checkpoint ID --status in_progress --next "<exact next step>"
[ ] Dead ends saved: --note "Do not redo=<approach and why it failed>"
[ ] Evidence saved: ws check -- <test command>   (pass `--task ID` if several are claimed; with a saved next action a pass moves the task to review; or ws task criteria ID pass N --evidence "...")
[ ] Next action names a file or command, not "continue"
```

A short scoped AGENTS.md. Put task detail in the task record, not here.

```text
# Project rules
Commands: <build>, <test>, <lint>
Conventions: <3 to 5 lines that a model could not guess>
Verify: run <test command> before saying done
Task detail: not here. Run ws brief, or ws task show ID --start-here
```

## 3. Measure it yourself

One synthetic workspace; your sizes will differ. On `dev` with PR #654 (2026-12-19), `ws brief` printed 697 characters (11 lines). The task had 1 decision, 1 standing rule, 1 next action, 1 Do not redo and 1 criterion. The generated `AGENTS.override.md` was 747 bytes, `CLAUDE.local.md` 701 bytes and `GEMINI.md` 700 bytes. The sizes include the workspace path, so they vary with path length (for example 683 to 828 bytes for the same setup). Newer setups write `.claude/rules/ai-dev-workspace.md` instead of the first two files, and Codex gets the text from its session-start hook. Reproduce the sizes in your repo:

```sh
ws brief | wc -c
wc -c .claude/rules/ai-dev-workspace.md
```

Injected text size is not total cost. [Measurements](../MEASUREMENTS.md) reports 1.33x total tokens for one synthetic Codex benchmark task. The pass difference (30 of 30 against 27 of 30) was not clear at the 95% level. It does not say what your tasks will cost.

A small A/B for your own task:

1. Pick one task with a test. Write two briefs: say, a one-line request and the template above.
2. Run each in a fresh session, same model and effort.
3. Compare tokens. Claude Code: run `/usage` and read the Session block ([costs](https://code.claude.com/docs/en/costs)). Codex: its [pricing page](https://learn.chatgpt.com/docs/pricing.md) names `/status` for remaining limits; compare the limit before and after, or use any token figure your Codex client prints.
4. Compare the result: `ws check -- <test command>` for each run.
5. Save what you learned: `ws lesson add "<which brief style won on which task>"`.
6. Repeat on two or three more tasks. One run is noise.

`ws` can also read CodeBurn, an optional third-party usage tool. When `codeburn` is on your PATH, `ws run import codeburn` imports its local records and `ws notices` may show its suggestions. `ws` does not install it. See [Commands](../COMMANDS.md).

## 4. Keep learning local

- `ws stats --text` shows task sizes and capture health: IDs and counts, no memory text.
- `ws lesson suggest` proposes lessons from your own repeated dead ends. Read-only.
- `ws feedback add "<note>"` and `ws feedback list` stay on your machine. `ws feedback submit N` previews the GitHub issue first.
- `ws notices` shows a new release, fixed issues and unshared feedback.

`ws` has no telemetry and sends no usage data. By default it makes two read-only GitHub checks, a release check and a linked-issue sync, at most once a day and cached; `WS_OFFLINE=1` skips them. Commands you run yourself can reach the network:
- `ws feedback submit N` shows a preview of the issue. Only with `--yes` does it create the GitHub issue (through `gh`, or it prints a URL to open); `WS_OFFLINE=1` skips that too.
- `ws team link <remote>` checks that the remote is private by calling `gh` or `glab`, and clones it. With `WS_OFFLINE=1` it refuses to link a remote.
- An optional gateway route that you configure in `routing.json` sends the redacted brief to the URL you set when you run `ws delegate --run`. `WS_OFFLINE=1` does not gate it, so leave it unconfigured if you want nothing to leave the machine ([Advanced](../ADVANCED.md#openai-compatible-gateway-preview)).

See [Privacy and safety](../../README.md#privacy--safety).

## 5. Limits

Capture of decisions is best effort. Only Claude Code and Codex are live-tested, on macOS. Token numbers come from the clients, not from `ws`.
