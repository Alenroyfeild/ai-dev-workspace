# Client verification

Checked 2026-10-09 against the official documentation of each client. Only documentation was read; no client was installed or run, so "matches" means the generated config and hook output agree with the docs, not that a live session was exercised. Pinned by `tests/test_client_docs.py`.

Status: **matches** (code agrees with docs), **fixed**, **unclear** (docs silent or contradictory; code left as is).

Rename note, checked 2026-12-18: `https://cursor.com/docs` and the `/docs/hooks`, `/docs/context/rules` and `/docs/plugins/building` pages answer 308 and redirect to `docs.grok.com/build/...`. The product is now called Grok Build. The Cursor URLs below still redirect to the matching Grok Build page. Grok Build lets a stop or subagentStop hook set `loop_limit` (default 5 for Grok Build hooks, `null` for Claude Code hooks). Its terminal UI also reads hook files from `.claude/settings.json` and `.cursor/hooks.json`. See [Grok Build hooks](https://docs.grok.com/build/agents-window/hooks.md) and [terminal hooks](https://docs.grok.com/build/features/hooks.md).

Which mechanism each client gets, or the recorded gap, is in [Client parity](CLIENT-PARITY.md); a test keeps that table in step with the code.

Other clients (Grok Build, Copilot, Gemini CLI, Antigravity, Kiro, Devin) are tabled in [Other clients](OTHER-CLIENTS.md).

The VS Code rows below are about the older *Local* sessions, which VS Code removes in February 2027. The Copilot runtime that replaces them is not verified. Google keeps Gemini CLI only for company licenses and paid API keys ([who can still use it](OTHER-CLIENTS.md#gemini-cli)).

| Item | Our behaviour | Official doc says (URL) | Status |
|---|---|---|---|
| Cursor rule file | `.cursor/rules/ws-current-task.mdc`, front matter `description` + `alwaysApply: true` (no `globs`) | Project rules live in `.cursor/rules` as `.mdc` with `description`, `globs`, `alwaysApply`; `alwaysApply: true` ignores the other two (https://cursor.com/docs/context/rules) | matches |
| Cursor hooks file and shape | `.cursor/hooks.json`, `"version": 1`, flat entries `{type, command, timeout}` per event | Project file `.cursor/hooks.json`; `version` required, use `1`; entries are `{command, type, timeout...}` (https://cursor.com/docs/hooks) | matches |
| Cursor events | `sessionStart`, `preCompact`, `stop`, `sessionEnd`, `beforeSubmitPrompt` | All five are listed events (https://cursor.com/docs/hooks) | matches |
| Cursor timeout | `10` | Seconds (https://cursor.com/docs/hooks) | matches |
| Cursor transcript input | reads `transcript_path` | Common input field on every hook; `null` when transcripts are disabled (https://cursor.com/docs/hooks) | matches |
| Cursor sessionStart context | `{"additional_context": ...}` | `sessionStart` output accepts `additional_context` (string) and `env`; fire-and-forget (https://cursor.com/docs/hooks) | matches |
| Cursor prompt guard | `{"continue": false, "user_message": ...}` | `beforeSubmitPrompt` output `continue` / `user_message` (https://cursor.com/docs/hooks) | matches |
| Gemini settings path and MCP | `.gemini/settings.json`, `mcpServers` | Project `.gemini/settings.json`; `mcpServers.<name>` with `command`/`args` (https://geminicli.com/docs/reference/configuration/) | matches |
| Gemini hook events and nesting | `SessionStart`, `PreCompress`, `AfterAgent`, `SessionEnd`, `BeforeAgent`; event -> `[{hooks:[{type,command,timeout}]}]` | Same event names and nesting (https://geminicli.com/docs/hooks/reference/) | matches |
| Gemini timeout | `10000` | Milliseconds, default 60000 (https://geminicli.com/docs/hooks/reference/) | matches |
| Gemini SessionStart output | `{"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": ...}}` | `hookSpecificOutput.additionalContext` (https://geminicli.com/docs/hooks/reference/) | matches |
| Gemini prompt guard | `{"decision": "deny", "reason": ...}` | `BeforeAgent` `decision: "deny"` blocks the turn, `reason` required (https://geminicli.com/docs/hooks/reference/) | matches |
| Gemini memory store (`ws import native`) | Reads `## Gemini Added Memories` in `~/.gemini/GEMINI.md` | The memory tool page now says the agent edits Markdown files directly: repo `GEMINI.md`, a private per-project memory folder, or global `~/.gemini/GEMINI.md`; `/memory` documents only `list`, `refresh`, `show`, no `add` (https://geminicli.com/docs/tools/memory, https://geminicli.com/docs/reference/commands). The upstream `memoryTool.ts` on `main` no longer contains the section heading; per-project dir is `~/.gemini/tmp/<project-id>/memory` (https://github.com/google-gemini/gemini-cli/blob/main/packages/core/src/config/storage.ts) | unclear: kept the reader for files written by older versions; format of the new per-project memory is undocumented. Wording in `docs/COMMANDS.md` updated |
| Copilot instructions | `.github/copilot-instructions.md` | Repository-wide instructions file; `AGENTS.md` also supported (https://docs.github.com/en/copilot/how-tos/configure-custom-instructions/add-repository-instructions) | matches |
| VS Code (Local) MCP | `.vscode/mcp.json`, top-level `servers` | Top-level `servers` object (https://code.visualstudio.com/docs/copilot/customization/mcp-servers) | matches |
| VS Code (Local) hook file and shape | `.github/hooks/ai-dev-workspace.json`, flat `{type, command, timeout}` entries | Workspace hooks in `.github/hooks/*.json`; flat entries (https://code.visualstudio.com/docs/agent-customization/hooks) | matches |
| VS Code (Local) events, timeout | `SessionStart`, `PreCompact`, `Stop`; timeout `10` | Same PascalCase events; `timeout` in seconds, default 30 (https://code.visualstudio.com/docs/agents/reference/hooks-reference) | matches |
| VS Code (Local) SessionStart output | `hookSpecificOutput.additionalContext` | Same, with `hookEventName: "SessionStart"` (hooks reference above) | matches |
| VS Code (Local) Stop output | We never block on Stop (capture only) | Stop blocking is `decision: "block"` nested under `hookSpecificOutput`, not top-level. Irrelevant today because we emit `{}`; remember it if a VS Code Stop nudge is added | matches (note) |
| Claude Code SessionStart | `hookSpecificOutput.additionalContext` (plain stdout also accepted) | Same, plus optional `sessionTitle` (https://code.claude.com/docs/en/hooks) | matches |
| Claude Code Stop | `{"decision": "block", "reason": ...}` once, skipped when `stop_hook_active` | `decision: "block"` + `reason`; `stop_hook_active` input; cap of 8 continuations (https://code.claude.com/docs/en/hooks) | matches |
| Claude Code UserPromptSubmit | Prompt guard exits 2 with reason on stderr | Exit 2 blocks the prompt; `decision: "block"` also accepted (https://code.claude.com/docs/en/hooks) | matches |
| `CLAUDE_CODE_TASK_LIST_ID` | Not used (report only) | Documented: shares a task list across sessions, stored under `~/.claude/tasks/<id>/` (https://code.claude.com/docs/en/env-vars, https://code.claude.com/docs/en/interactive-mode) | documented, not implemented |
| Codex hooks | `.codex/hooks.json`, `SessionStart`, `PreCompact`, `Stop`, `UserPromptSubmit`; nested `{hooks:[{type,command,timeout}]}`, timeout `10` | Project `<repo>/.codex/hooks.json` (loaded when `.codex/` is trusted); same events and nesting; seconds; `/hooks` review and trust (https://learn.chatgpt.com/docs/hooks, redirected from https://developers.openai.com/codex/hooks) | matches |
| Codex hook output | SessionStart `additionalContext`; prompt guard `{"decision": "block", "reason": ...}` | SessionStart `hookSpecificOutput.additionalContext` (plain stdout also context); UserPromptSubmit `decision: "block"` or exit 2 (same page) | matches |
| Codex memories / goals (report only) | Reads `memories_1.sqlite` `stage1_outputs` | Memories are off by default, enabled with `[features] memories = true`; generated files under the Codex home, in `memories/` or `memories_v2/` depending on version and setup (https://learn.chatgpt.com/docs/customization/memories, read 2026-12-28); we read only the format named here. Goals: `/goal`, `features.goals` (https://developers.openai.com/codex/use-cases/follow-goals/). Upstream feature table: `memories` stable and off by default, `goals` stable and on by default (openai/codex `codex-rs/features/src/lib.rs`). The docs do not describe the `memories_1.sqlite` schema we read | unclear for the sqlite reader; not changed |

## 0.7.0 release coverage

These labels describe the released integrations, not new live-session evidence. On 2027-01-01 the code of 0.7.0 was checked in live Claude Code sessions (2.1.355, one model, macOS, small invented projects). After an update from 0.6.0 a new session named the saved decision, the ruled-out approach and the next step; an assistant named the right failure out of 3,004 lines of test output; a new session asked which of two contradicting decisions holds; and an assistant measured a baseline and two tries, kept one and undid one. Each was seen once. The first two checks needed a second run, because the permission list of the test was too narrow. Codex was not checked. On 2026-12-28 one Claude Code session (2.1.355, macOS) with the program of 0.6.0 made a task, saved two decisions, a failed way and the next step, and recorded a check. The Claude Code plugin check below dates from beta.7.
The repo setup (`ws start`, no plugin) was tried live on macOS with earlier builds of 0.5.0 on 2026-12-23: a new session named the saved decision, the ruled-out approach and the next step in 10 of 10 Claude Code sessions in a second worktree, in 10 of 10 after `/compact` (Claude Code 2.1.354), and in 10 of 10 Codex sessions (Codex CLI 0.167.0, folder and hooks trusted by hand). These were small invented projects with one model for each client. On 2026-12-24, sessions with Claude Code 2.1.355 ran on macOS with a later build of 0.5.0 (13012748).
The Codex rules file and the Gemini CLI guard hook added in 0.4.0 are fixture-tested only; neither was run in a live session.
All plugin paths require the CLI and `ws start` in the target repo.

| Integration | Release label and verification limit |
|---|---|
| Claude Code plugin | Preview; beta.7 live check (2026-11-05: marketplace install, session-start brief, MCP tools, guard after `ws start`), not in Anthropic's official directory; Windows untested. See [plugin setup](ADVANCED.md#claude-code-plugin-preview). |
| Codex plugin | Preview; hooks need a trusted manual desktop install; hook output not live-tested; no MCP server in the plugin (use `ws start`). See [limits](ADVANCED.md#codex-plugin-preview). |
| Cursor plugin | Preview; fixture-tested only, not submitted, no verified install command. Hook cwd and MCP startup assumptions need native proof. See [limits](ADVANCED.md#cursor-plugin-preview). |
| Antigravity hooks | Preview; SessionStart brief and PreToolUse guard output fixture-tested; no signed-in live session, automatic capture or plugin import. See [setup](SETUP.md). |

## Changes made

- `docs/COMMANDS.md`: Gemini memory import wording now says the heading comes from older versions.
- `tests/test_client_docs.py`: pins event names, nesting, every event's timeout units, Cursor `version`, MCP key names, the Cursor rule front matter, and non-Claude SessionStart context output. Prompt blocking (including Claude exit 2) is exercised by `tests/test_paste_guard.py`; Claude Stop output by `tests/test_finish_nudge.py`.
- The 2026-10-09 documentation audit required no code changes. The compatibility tables include the fixture-tested Antigravity hooks and plugin previews above.
