# Agent team

How this repository defines its agents, splits work between them and keeps them honest. Terms are in the [Glossary](GLOSSARY.md).

This page is for contributors working on ai-dev-workspace with Claude Code. The agent files are not installed into user workspaces.

## The agents

The three Claude subagents in `.claude/agents/` match roles that `ws` already routes in `template/routing.json`.

| Agent | `ws` role | Tools | Writes? | Model |
|---|---|---|---|---|
| `ws-explorer` | `explorer` | Read, Glob, Grep | Only its memory folder | sonnet |
| `ws-reviewer` | `reviewer` | Read, Glob, Grep | Only its memory folder | opus |
| `ws-builder` | `worker` | Read, Glob, Grep, Edit, Write, Bash | In its own worktree only | sonnet |

The lead is your main Claude Code session. It is the only agent that commits, opens PRs or writes task memory.

List them in Claude Code with `/agents`. Check the files are valid with:

```sh
python3 -m unittest tests.test_agent_definitions
```

## Agent memory

`ws-explorer` and `ws-reviewer` keep notes between sessions with Claude Code's `memory: local`. Each has its own folder, `.claude/agent-memory-local/<agent>/`, with a `MEMORY.md` that loads when the agent starts.

- The folders are in `.gitignore`, together with `.claude/agent-memory/`, so notes are never committed to this public repo. Check with `git check-ignore -v .claude/agent-memory-local/ws-explorer/MEMORY.md`.
- Turning memory on gives an agent Write and Edit everywhere. A `PreToolUse` hook in each agent file, `.claude/hooks/agent_memory_only.py`, blocks any write outside that agent's own folder, including `..` and symlink escapes, and blocks when it cannot decide.
- The hook needs `python3` on `PATH`. If it is missing, Claude Code treats the failed hook as non-blocking, so install Python 3 before using these agents.
- To clear an agent's memory, delete its folder.

## How work flows

1. The lead reads the task and `AGENTS.md`, then writes a short plan.
2. The lead sends bounded questions to `ws-explorer`. Each answer comes back with `file:line` evidence.
3. The lead hands one planned change to `ws-builder`. It edits in a git worktree and runs the focused tests.
4. The lead sends the diff to `ws-reviewer`. Each finding is one `UNVERIFIED file:line: problem. fix.` line.
5. The lead checks the findings, reruns the focused tests, then commits and opens the PR to `dev`.

The reviewer is independent of the builder. It starts in a fresh context, reads the diff itself and does not trust the builder's summary. For a second opinion from another model, run `ws delegate APP-1 --role reviewer --diff HEAD~1..HEAD`, which routes to the provider set in `template/routing.json`.

Passing tests is not the same as correct. The reviewer looks for what no assert covers: wrong behavior, broken repo rules and quiet tech debt. If it finds a problem, the lead sends the finding back to the builder for another pass.

Workers never accept their own work. This is the same rule `ws delegate` uses: "lead decides and reviews, workers do bounded work".

For other assistants, `ws delegate APP-1 --role explorer` and `--role reviewer` prepare the same bounded request for any routed provider. See [Write-capable workers](AGENT-ORCHESTRATION.md) for the planned write path.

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

## Checking and improving agents

A change to `AGENTS.md`, a skill, an agent file, an MCP tool or the model can help one task and quietly break others. Score the harness at two levels:

- **End-to-end benchmarks.** Whole tasks in real repositories, scored by how many succeed. `bench/` holds the workspace's continuity benchmark. Only the maintainer starts benchmark runs.
- **Fast behavior checks.** Unit-test-style checks on the trace, the list of tool calls an agent made. Did it run the tests before saying done? Did it ask when the task was ambiguous? These explain why a benchmark score moved.

Then:

- Run the same fixed cases before and after a change to an agent's prompt, tools or model. `bench/` holds the workspace's cases.
- Read the traces of failures, group them, and fix the largest group first. Rerun all cases to catch regressions.
- Keep some cases held out, and do not tune against them.
- Set a budget and a stop rule before you start tuning.

## Sources

- [Google Cloud Tech on X](https://x.com/GoogleCloudTech/status/2129999268446400616): four layers of an agent loop, including an independent reviewer agent and scoring the harness with benchmarks and trace checks.
- [How Anthropic's engineers turn ideas into AI agents](https://claude.com/resources/articles/how-anthropics-engineers-turn-ideas-into-ai-agents), December 7, 2026: agent specs, splitting work into subagents, evals and hill-climbing.
- [Harnessing Claude's intelligence](https://claude.com/blog/harnessing-claudes-intelligence), April 2, 2026: harness design rules.
- [Claude Code subagents](https://code.claude.com/docs/en/sub-agents): agent file format and fields.
