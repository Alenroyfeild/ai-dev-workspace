# Glossary

Agent terms used in this repository, in plain words. Each term points to the `ws` command, file or doc where you can see it. For workspace terms such as task record, claim and checkpoint, see [Concepts](CONCEPTS.md).

## Agents and roles

| Term | Meaning | Where to see it |
|---|---|---|
| Agent | A model that works in a loop: it reads context, calls tools and decides the next step until the task is done. | Any Claude Code or Codex session. |
| Lead | The agent that plans, delegates and decides. It is the only one that accepts work or writes task memory. Also called the orchestrator. | `ws route lead` |
| Orchestrator | Same as lead. The code that prepares and records delegated work lives in `ws/orchestration.py`. | [Agent team](AGENT-TEAM.md) |
| Orchestration | Splitting a task into bounded pieces, handing each to a role, then reviewing and combining the results. | [Agent team](AGENT-TEAM.md#how-work-flows) |
| Role | A named job with its own provider preference and model tier: `lead`, `planner`, `worker`, `explorer`, `reviewer`, `local`. | `template/routing.json`, `ws route explorer` |
| Worker | An agent that does one bounded piece of work and reports back. It cannot accept its own work. | `ws delegate APP-1 --role worker` |
| Explorer | A read-only worker that searches and reports evidence. | `ws delegate APP-1 --role explorer`, `.claude/agents/ws-explorer.md` |
| Reviewer | A read-only worker, in a fresh context separate from the builder, that reports regressions as `UNVERIFIED file:line: problem. fix.` lines. | `ws delegate APP-1 --role reviewer`, `.claude/agents/ws-reviewer.md` |
| Builder | This repo's Claude subagent for the `worker` role. It edits in its own git worktree and never commits. | `.claude/agents/ws-builder.md` |
| Subagent | An agent the lead starts with its own fresh context, tools and instructions. Only its final answer returns to the lead. | `.claude/agents/*.md` |
| Agent definition | A Markdown file with front matter (`name`, `description`, `tools`, `model`) whose body is the subagent's instructions. | `.claude/agents/` |
| Agent spec | A short written plan for an agent: scope, tools, guardrails, checks and owner. | [Agent team](AGENT-TEAM.md#agent-spec-checklist) |

## Harness and context

| Term | Meaning | Where to see it |
|---|---|---|
| Harness | The program around the model that runs the loop: it sends context, runs tool calls, enforces permissions and keeps state. Claude Code and Codex are harnesses. | `ws connect claude` wires `ws` into one. |
| Tool | An action the harness lets the model call, such as Read, Edit or Bash. | `tools:` in an agent definition |
| MCP server | A process that offers tools to a harness over the Model Context Protocol. | `mcp/`, [MCP](MCP.md) |
| Skill | A folder with a `SKILL.md` the agent loads only when its description matches the task. | `skills/`, [Skills](SKILLS.md) |
| Hook | A command the harness runs at a fixed point, such as session start or before a tool call. | `hooks/`; after initial `ws start`, use `ws pack add guards` and run `ws start` again to review the new setup. |
| Context window | Everything the model can see in one turn. Subagents keep their own. | |
| Compaction | The harness summarizing old context so a long session can continue. | |
| Memory | Notes kept outside the context window and read back later. In `ws` that is the task record and lessons. This repo's read-only subagents also keep local, git-ignored notes. | `ws brief`, `ws lesson add`, [Agent memory](AGENT-TEAM.md#agent-memory) |
| Brief | The short summary `ws` injects at session start. | `ws brief` |
| Sandbox | An OS boundary that limits what tool calls can read, write or reach. | [Write-capable workers](AGENT-ORCHESTRATION.md#worktree-and-execution-boundary) |
| Worktree | A separate checkout of the repo, so a builder's edits do not touch yours. | `git worktree list` |
| Permission mode | How the harness asks before tool calls, for example `default` or `dontAsk`. | `permissionMode:` in an agent definition |

## Everyday workspace words

| Term | Meaning | Where to see it |
|---|---|---|
| Saved decision | A choice explicitly recorded in the task. | `ws remember`, `ws brief` |
| Correction | A new decision that replaces an earlier one when you identify it explicitly. A hint alone does not replace it. | `ws remember --replaces` |
| Next action | The one saved step to take when you return; it can be older than a newer decision. | `ws checkpoint --next`, `ws brief` |
| Earlier check passed | A saved result from an earlier run, not a new test result. | `ws brief` |
| Possibly outdated | The saved result may no longer match the files, or ws cannot verify it now. | `ws brief` |
| Older items | Saved decisions or captured text not shown in the short brief; the brief points to the full record. | `ws task show <ID> --item N` |
| Review | A task status that can follow a passing recorded check; it is not proof the work is finished. | `ws check`, `ws task list` |

## Checking agents

| Term | Meaning | Where to see it |
|---|---|---|
| Eval | A fixed set of cases with a pass rule, run the same way every time. | `bench/` |
| Loop protocol | The written rules for a long-running loop: goal, cases, files it may and must not change, budget, crash and stop rules. | [Agent team](AGENT-TEAM.md#loop-protocol-template) |
| Golden set | The frozen cases an eval runs on. Keep a held-out part you never tune against. | `bench/README.md` |
| Grader | The check that scores one case: code or a model with a rubric. | |
| Trace | The record of every step and tool call in a run. | `ws` run log, `.ws/` |
| Hill-climbing | Run the eval, group the failures, fix the biggest group, rerun to catch regressions. | [Agent team](AGENT-TEAM.md#checking-and-improving-agents) |
| Shadow mode | Running an agent beside the current process without acting on its output, then comparing. | |
| Behavior check | A fast test on a trace, such as "the agent ran the tests before finishing". | [Agent team](AGENT-TEAM.md#checking-and-improving-agents) |
| Regression | Something that worked before a change and fails after it. | `ws delegate APP-1 --role reviewer` |
