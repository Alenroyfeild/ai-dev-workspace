# Client parity: Claude Code and Codex

Every mechanism the kit installs for Claude Code or Codex, with the form it takes in each client, or a recorded gap.
`tests/test_client_parity.py` reads this table. It fails when a hook or a plugin component has no row, when a cell is empty, when a gap is recorded for something the client now has, or when a hook, plugin or repo row names an event or file the kit no longer installs. It does not notice a new repo file without a row, so add that row by hand; the command-rules, capture, MCP and native-import rows are kept by hand too.

How to edit:
- A change that adds a hook, a plugin component or a file that `ws start` writes adds or updates a row here.
- A cell names the form (events, files, keys) or says `Gap: <why, and what covers it>`.
- Verification status per client (live-tested, fixture-tested) stays in [Client verification](CLIENT-VERIFICATION.md).

| Mechanism | Claude Code | Codex | Notes |
|---|---|---|---|
| `hook:brief` Session-start brief | `SessionStart`, from the plugin (`hooks/claude-hooks.json`) or the repo hook `ws start` writes | `SessionStart`, from the plugin (`hooks/codex-hooks.json`) or the repo hook `ws start` writes | Context output is capped at 10,000 characters for both (`tests/test_client_context_caps.py`). |
| `hook:nudge` Save reminder before compaction and at stop | `PreCompact`, `Stop` | `PreCompact`, `Stop` | The Stop hook also captures decisions from the session (row `capture:decisions`). |
| `hook:paste` Prompt-size guard | `UserPromptSubmit` | `UserPromptSubmit` | Prompts over 150 lines or 12 KB are saved redacted ([Commands](COMMANDS.md)). |
| `hook:guard` Command and edit guard (`guards` pack) | `PreToolUse`, as a repo hook only (`ws pack add guards`, then `ws start`); matcher `Bash\|PowerShell\|Write\|Edit\|MultiEdit\|Monitor\|NotebookEdit` | `PreToolUse` on every tool, in the plugin and as a repo hook | The Codex guard allows tools it cannot read. The Claude plugin ships no guard: the guard is opt-in. Codex does not run `PreToolUse` for hosted tools such as `WebSearch` ([Codex hooks](https://developers.openai.com/codex/hooks.md), checked 2026-12-18). |
| `hook:discipline` Failed-command advice (`discipline` pack) | `PostToolUseFailure` on `Bash` | `PostToolUse` on `Bash` | Claude reports failed commands separately; Codex reports every `Bash` call. Advisory only. |
| `hook:digest-hint` Long-output digest hint (`digest` pack) | `PostToolUse` | `PostToolUse` | Advisory only. |
| `plugin:hooks` Plugin hooks | `.claude-plugin/plugin.json` key `hooks` (`hooks/claude-hooks.json`) | `.codex-plugin/plugin.json` key `hooks` (`hooks/codex-hooks.json`) | Plugin hooks stay inactive outside a repo where `ws start` has run. Codex plugin hooks need a trusted manual desktop install. Codex trusts a hook by its hash: new or changed hooks are skipped until you trust them again. |
| `plugin:mcpServers` MCP server in the plugin | `.claude-plugin/plugin.json` key `mcpServers` | Gap: the Codex plugin ships no MCP server; `ws start` writes it to `.codex/config.toml` instead (row `repo:mcp`) | See the 0.3.0 coverage table in [Client verification](CLIENT-VERIFICATION.md). |
| `plugin:skills` Skills (handoff, pickup, lesson, thinkbeforeact) | listed in `.claude-plugin/marketplace.json` (`skills`); `ws connect claude --skills` links them into `~/.claude/skills` | `.codex-plugin/plugin.json` key `skills` (`./skills/`); `ws connect codex --skills` links them into `~/.agents/skills` | Workspace copies (`.claude/skills`, `.agents/skills`) leave out `thinkbeforeact`. |
| `repo:instructions` Task-memory rule | `CLAUDE.local.md` (imports `AGENTS.md` when the repo has one) | `AGENTS.override.md` | Written by `ws start`, kept out of Git by its exclude block. |
| `repo:hooks` Repo hook file | `.claude/settings.local.json` (not written when the Claude plugin is on) | `.codex/hooks.json` | Codex loads `.codex/` only for trusted projects. |
| `repo:mcp` MCP server for the repo | `.mcp.json` (not written when the Claude plugin is on) | `.codex/config.toml` (`[mcp_servers.ai-dev-workspace]`) | Global Codex MCP config only with `ws connect codex --write`. |
| `mcp:tools` MCP tools and prompts | the same server (`mcp/server.py`): tools plus the handoff, pickup and lesson prompts | the same server, once MCP is wired (row `repo:mcp`) | Neither client gets slash-command files; the MCP prompts and the skills cover them. |
| `capture:decisions` Decision capture from the session | read from the Claude Code transcript at `PreCompact` and `Stop` | read from the Codex session at `PreCompact` and `Stop`; at `SessionStart` it also reads what the claimed task's previous session added after its last capture | Capture health is recorded per client; `capture: false` in `workspace.json` turns capture off. |
| `native:import` Read-only import of the client's own memory (`ws import native`) | `~/.claude/projects/*/memory/*.md` | `~/.codex` memories database and goals | Import only; ws never writes these. |
| `rules:commands` Static command rules enforced by the client | Gap: ws writes no `permissions.deny` list; the guard hook covers these commands (row `hook:guard`) | `.codex/rules/ai-dev-workspace.rules`, written by `ws start` while the `guards` pack is on: forbidden prefix rules for the guard's commands that a fixed prefix can express (`git reset --hard`, `git clean -f`, force push, remote branch delete, `rm -r` and `find -delete` on home or root, removing the pack) | Codex checks these rules itself and loads project rules only in trusted projects. The rules cannot see options in another order, `git -C <path>`, aliases or variables, so the guard hook stays the full check. `WS_GUARDS=off` turns off the hook, not these rules. Test them without a model: `codex execpolicy check --rules <file> <command>`. |

Not shipped for either client: a status line, subagent definitions (this repo's `.claude/agents` are maintainer tooling), and a `SessionEnd` hook (used for Cursor and Gemini CLI only).

Codex also has the events `PermissionRequest`, `PostCompact`, `SubagentStart`, `SubagentStop` and `SessionEnd`; the kit installs none of them for Codex. A `PreToolUse` hook that returns an unsupported field is reported as failed and the tool call continues ([Codex hooks](https://developers.openai.com/codex/hooks.md), checked 2026-12-18).
