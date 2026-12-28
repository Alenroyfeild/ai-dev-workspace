# Agent team

How this repository defines its agents, splits work between them and keeps them honest. Terms are in the [Glossary](GLOSSARY.md).

This page is for contributors working on ai-dev-workspace with Claude Code. The agent files are not installed into user workspaces.

## The agents

The three Claude subagents in `.claude/agents/` match roles that `ws` already routes in `template/routing.json`.

| Agent | `ws` role | Tools | Writes? | Model |
|---|---|---|---|---|
| `ws-explorer` | `explorer` | Read, Glob, Grep | Only its memory folder | haiku |
| `ws-reviewer` | `reviewer` | Read, Glob, Grep | Only its memory folder | opus |
| `ws-builder` | `worker` | Read, Glob, Grep, Edit, Write, Bash | In its own worktree only | sonnet |

`ws-explorer` runs on Haiku. On a small 5-question search bench of this repository (5/5 for each model), Haiku matched Sonnet at about 1/13 of the cost.

The lead is your main Claude Code session. It is the only agent that commits, opens PRs or writes task memory. `ws-builder` is instructed not to commit or push; nothing enforces that.

List them in Claude Code with `/agents`. Check the files are valid with:

```sh
python3 -m unittest tests.test_agent_definitions
```

## Agent memory

`ws-explorer` and `ws-reviewer` keep notes between sessions with Claude Code's `memory: local`. Each has its own folder, `.claude/agent-memory-local/<agent>/`, with a `MEMORY.md` that loads when the agent starts.

- The folders are in `.gitignore`, together with `.claude/agent-memory/`, so notes are never committed to this public repo. Check with `git check-ignore -v .claude/agent-memory-local/ws-explorer/MEMORY.md`.
- Turning memory on gives an agent Write and Edit everywhere. `.claude/settings.json` runs `.claude/hooks/agent_memory_only.py` before every Write, Edit and NotebookEdit. When the caller is `ws-explorer` or `ws-reviewer` (the hook input's `agent_type`), it blocks any write outside that agent's own folder, including `..` and symlink escapes, and blocks when it cannot decide. Other sessions and agents pass. The hook lives in settings, not in the agent files, because some setups skip loading an agent whose front matter has hooks.
- The hook needs `python3` on `PATH`. If it is missing, Claude Code treats the failed hook as non-blocking, so install Python 3 before using these agents.
- To clear an agent's memory, delete its folder.

## How work flows

The lead does the work itself by default. Subagents are optional: use one when a part of the task needs its own context, not because the task has a role for it.

1. The lead reads the task and `AGENTS.md`, then writes the goal, why it matters and how to tell it is done.
2. For a broad search that would fill the lead's context, the lead may send bounded questions to `ws-explorer`. Each answer comes back with `file:line` evidence.
3. For a change the lead does not want in its own context, it may hand it to `ws-builder`. It edits in a git worktree and runs the focused tests.
4. When the change is finished, the lead sends the whole diff to `ws-reviewer` once. Each finding is one `UNVERIFIED file:line: problem. fix.` line. Do not review every step.
5. The lead checks the findings, reruns the focused tests, then commits and opens the PR to `dev`.

The reviewer is independent of the builder. It starts in a fresh context, reads the diff itself and does not trust the builder's summary. For a second opinion from another model, run `ws delegate APP-1 --role reviewer --diff HEAD~1..HEAD`, which routes to the provider set in `template/routing.json`.

Passing tests is not the same as correct. The reviewer looks for what no assert covers: wrong behavior, broken repo rules and quiet tech debt. If it finds a problem, the lead sends the finding back to the builder for another pass.

Workers never accept their own work. This is the same rule `ws delegate` uses: "lead decides and reviews, workers do bounded work".

For other assistants, `ws delegate APP-1 --role explorer` and `--role reviewer` prepare the same bounded request for any routed provider. See [Write-capable workers](AGENT-ORCHESTRATION.md) for the planned write path.

## Optional: an advisor model

Claude Code has an experimental advisor: a second model, ranked at or above the main model, that the main session can consult. This kit does not configure it; you turn it on yourself. See the [advisor docs](https://code.claude.com/docs/en/advisor).

- Enable it with `claude --advisor opus`, `/advisor opus` in a session, or the `advisorModel` setting. Turn it off with `/advisor off` or the env var `CLAUDE_CODE_DISABLE_ADVISOR_TOOL=1`.
- The advisor must rank at or above the main model. A Sonnet main session can use an Opus advisor.
- Claude decides when to consult it, often before committing to an approach, when an error keeps recurring and before declaring a task done. The timing is model-driven, and no setting forces or caps calls.
- The advisor sees the full conversation. Its tokens bill at the advisor model's rates and count toward plan usage limits.
- Subagents, including the three above, inherit the configured advisor.
- It is available on the Anthropic API, but not on Bedrock, Vertex Agent Platform or Foundry.

## Agent spec checklist

Before adding an agent, answer these in its file:

- **Scope.** One job, named in the `description` so the lead knows when to delegate.
- **Tools.** The fewest that do the job. Read-only agents get no Edit, Write or Bash.
- **Guardrails.** What it must never do, such as commit, push or read credentials.
- **Output contract.** What it returns and how it marks unchecked claims.
- **Checks.** A test in `tests/test_agent_definitions.py` that fails if the guardrail breaks.
- **Owner.** The maintainer who updates the agent when `AGENTS.md` or a model changes.

Keep `description` short. Claude loads every agent's description at session start, and the full body only when that agent runs.

## Harness rules

- Start with general tools (read, search, edit, shell). Add a dedicated tool only for an action you need to gate, log or audit.
- Load detail on demand. Skills and agent bodies load only when used; keep `AGENTS.md` short.
- Use a subagent for isolated work that would fill the lead's context, such as a broad search or a review.
- Gate actions that are hard to undo. Tags, releases, publishing and force-pushes need the maintainer's yes.
- After each model upgrade, ask what scaffolding is no longer needed, and remove it if the checks still pass.
- Give the goal, the reason and the completion criteria. Prescribe steps only where their order or completeness matters.
- Write instructions in plain case. All-caps words such as MUST, CRITICAL or IMPORTANT act as an uncalibrated effort signal and raise cost; use the assistant's effort setting instead. `tests/test_instruction_style.py` checks the instructions this repo ships.
- Check finished work once against its completion criteria. Do not add "double-check" steps or a reviewer on every tool call. Send a specific failure back and limit retries.
- Show the real time and token limits a run should plan around, and say whether speed or thoroughness matters more. Keep hard limits as backstops.
- Give unattended runs a way to report a problem with the task or environment: `ws checkpoint <ID> --status blocked --note "Blockers=<what is missing>"`. `ws needs-you` lists it.

## Checking and improving agents

A change to `AGENTS.md`, a skill, an agent file, an MCP tool or the model can help one task and quietly break others. Score the harness at two levels:

- **End-to-end benchmarks.** Whole tasks in real repositories, scored by how many succeed. `bench/` holds the workspace's continuity benchmark. Only the maintainer starts benchmark runs.
- **Fast behavior checks.** Unit-test-style checks on the trace, the list of tool calls an agent made. Did it run the tests before saying done? Did it ask when the task was ambiguous? These explain why a benchmark score moved.

Then:

- Run the same fixed cases before and after a change to an agent's prompt, tools or model. `bench/` holds the workspace's cases.
- Read the traces of failures, group them, and fix the largest group first. Rerun all cases to catch regressions.
- Keep some cases held out, and do not tune against them.
- Set a budget and a stop rule before you start tuning.

### Keep or revert

When you tune an agent, skill or `AGENTS.md` against fixed cases, treat each try as a ratchet:

1. Write the rules first: which files the try may change, which it must never change (the cases and their graders), the time budget per run, and what to do when a run crashes.
2. Make each try on its own branch, from the current best commit.
3. Run the same cases with the same budget. Keep the try only if the score improves. Otherwise reset the branch.
4. Log every try, kept or not, with its score and why it was dropped, so nobody repeats it. `ws checkpoint APP-1 --note "Do not redo=<try: why it failed>"` records it in task memory.
5. Prefer the simpler change when scores tie.

A ratchet rejects changes that only pay off after a later step. Test those by hand.

### Protected benchmark files

An agent being scored must not be able to change the score. `.claude/settings.json` runs `.claude/hooks/protect_bench.py` before every Write, Edit, NotebookEdit and Bash call in this repo. It blocks changes to `bench/checks/`, `bench/scenarios/` and `bench/results/`, and blocks when it cannot read the call.

- File tools are checked by resolved path, compared without regard to case, so `..`, symlinks and `BENCH/Checks` cannot get around it. Other checkouts and worktrees of this repo are protected too.
- Bash commands are checked by pattern and only for write signs (`>`, `tee`, `rm`, `mv`, `cp`, `sed -i`, `touch`, `git checkout`, `find -delete` and the like) aimed at a protected path. Ordinary work that merely names one, such as `git commit -m "fix bench/checks typo"`, passes. This part is best-effort.
- The hook needs `python3` on `PATH`; without it Claude Code treats the failed hook as non-blocking, so nothing is protected.
- To change those files yourself, start Claude Code with `WS_BENCH_EDIT=1 claude`. Do not set it for tuning runs.
- Check it with `python3 -m unittest discover -s tests -p test_protect_bench_hook.py`.

### Loop protocol template

Before a long-running loop, such as tuning a skill against `bench/`, write its protocol in the task record or a file next to the work. Copy this:

```markdown
# Loop protocol: <what is being tuned>

Goal: <one score, and which direction is better>
Cases: <the fixed cases; held-out cases never used for tuning>
May change: <files>
Must not change: bench/checks/, bench/scenarios/, bench/results/, <others>
Budget: <time or tokens per try>, <tries in total>
Keep a try when: <score improves by at least X>; on a tie keep the simpler change
Crash or timeout: <log it as a failed try and continue | stop and report>
Stop when: <budget spent | N tries in a row without improvement>
Log: <where each try's score and reason go>
Owner: <who reviews the result>
```

## Sources

- [karpathy/autoresearch](https://github.com/karpathy/autoresearch), March 2026: the keep-or-revert loop with a fixed budget and protected scoring code.
- [Google Cloud Tech on X](https://x.com/GoogleCloudTech/status/2129999268446400616): four layers of an agent loop, including an independent reviewer agent and scoring the harness with benchmarks and trace checks.
- [How Anthropic's engineers turn ideas into AI agents](https://claude.com/resources/articles/how-anthropics-engineers-turn-ideas-into-ai-agents), December 7, 2026: agent specs, splitting work into subagents, evals and hill-climbing.
- [Unhobbling agent harnesses](https://claude.dev/blog/unhobbling-agent-harnesses/), December 8, 2026: remove scaffolding newer models no longer need, such as verification rituals, mandatory delegation, emphasis words and hidden resource limits.
- [Harnessing Claude's intelligence](https://claude.com/resources/articles/harnessing-claudes-intelligence), April 2, 2026: harness design rules.
- [Claude Code subagents](https://code.claude.com/docs/en/sub-agents): agent file format and fields.
