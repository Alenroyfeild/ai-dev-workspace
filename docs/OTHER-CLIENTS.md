# Other clients: Grok Build, Copilot, Gemini CLI, Antigravity, Kiro, Devin

What `ws` installs for each client besides Claude Code and Codex (those two are in [Client parity](CLIENT-PARITY.md)). Every cell comes from the code in this repo or from the client's official docs, with the source named. Documentation checks were made on 2026-12-18; no client was run for this page. Verification limits per client are in [Client verification](CLIENT-VERIFICATION.md) and [Setup](SETUP.md#client-compatibility).

Status words: **proven** (live session recorded), **fixture-tested** (CI fixtures only, no live session), **not wired** (the kit does nothing for it).

Source shorthand: `core.py` is `ws/core.py`, `guards.py` is `ws/guards.py`, `cli.py` is `ws/cli.py`; each cite names the function or constant to read.

## Grok Build (formerly Cursor)

The kit still names this client `cursor` (`ws connect cursor`, `.cursor/` files). Cursor's docs now redirect to Grok Build ([Client verification](CLIENT-VERIFICATION.md), rename note).

| Item | What ws does | Source |
|---|---|---|
| Rule file | `.cursor/rules/ws-current-task.mdc`, `alwaysApply: true`, managed `current-task` block refreshed on `ws checkpoint` and `ws brief --refresh` (only when `.cursor/` exists) | `core.py` `NATIVE_FILES`, `CURSOR_RULE_HEAD`; [Setup](SETUP.md) native write-back paragraph |
| Hook file and events | `.cursor/hooks.json`, `version: 1`, flat entries, timeout 10: `sessionStart`, `preCompact`, `stop`, `sessionEnd`, `beforeSubmitPrompt` (the plugin file `hooks/cursor-hooks.json` also has `preToolUse`, timeout 15) | `core.py` `memory_hooks`, `core.py` `connect`; `hooks/cursor-hooks.json` |
| Prompt-size guard | `beforeSubmitPrompt`, blocks with `{"continue": false, "user_message": ...}` | `core.py` `memory_hooks`; `cli.py` `_block_prompt`; [Client verification](CLIENT-VERIFICATION.md) row "Cursor prompt guard" |
| Command guard | Plugin only: `preToolUse`, active when the `guards` pack is on and `ws start` has not wired the repo. `ws connect cursor` writes no `preToolUse`, because `pack_hooks` covers only claude, codex, antigravity and gemini | `hooks/cursor-hooks.json`; `ws/plugin_runtime.py` `GUARDED`, `main`; `core.py` `pack_hooks` |
| MCP wiring | `.cursor/mcp.json`, key `mcpServers` | `core.py` `MCP_LOCATIONS` |
| Capture | `stop`, `preCompact`, `sessionEnd` read `transcript_path` (transcripts must be enabled in the client) | `cli.py` `_main`; [Setup](SETUP.md) hooks paragraph |
| Status | fixture-tested; plugin Preview, not submitted | [Client verification](CLIENT-VERIFICATION.md) 0.3.0 table |

Recorded facts about Grok Build (checked 2026-12-18):

- `loop_limit` is a per-script cap on follow-ups for `stop` and `subagentStop` hooks. Default `5` for Grok Build hooks, `null` (no cap) for Claude Code hooks. Source: https://docs.grok.com/build/agents-window/hooks.md. The kit's `stop` hook never asks for a follow-up, so it does not use `loop_limit`.
- The terminal agent reads `~/.grok/hooks/*.json`, `<project>/.grok/hooks/*.json`, `.claude/settings.json` and `.cursor/hooks.json` (https://docs.grok.com/build/features/hooks.md). A repo wired for both Claude Code and Grok Build therefore has ws hooks in two files that this terminal agent reads. Whether the two are deduplicated is **not documented** on that page. The Agents Window page says all matching hooks from every source run, with no deduplication mentioned (https://docs.grok.com/build/agents-window/hooks.md). Treat double firing as possible, not confirmed.

## GitHub Copilot (VS Code)

This table is about the older *Local* sessions in VS Code. [VS Code's migration guide](https://code.visualstudio.com/docs/agent-customization/migrate-customizations) (checked 2026-12-23) says that Local is removed in February 2027 and the Copilot runtime takes its place, and it asks you to convert and test each hook. We have not tested the hooks of `ws` with the Copilot runtime.

| Item | What ws does | Source |
|---|---|---|
| Rule file | `.github/copilot-instructions.md`: pointer to `AGENTS.md` plus the managed `current-task` block | `core.py` `NATIVE_FILES`; [Setup](SETUP.md) |
| Hook file and events | `.github/hooks/ai-dev-workspace.json`, flat entries, timeout 10: `SessionStart`, `PreCompact`, `Stop` | `core.py` `memory_hooks`, `core.py` `connect`; [Client verification](CLIENT-VERIFICATION.md) VS Code rows |
| Prompt-size guard | Not wired: `memory_hooks` defines no prompt event for `vscode` | `core.py` `memory_hooks` |
| Command guard | Not wired: `pack_hooks` returns nothing for `vscode` | `core.py` `pack_hooks` |
| MCP wiring | `.vscode/mcp.json`, key `servers` | `core.py` `MCP_LOCATIONS` |
| Capture | `Stop` and `PreCompact`, only for the version-1 `copilot-agent` JSONL transcript; unknown formats do nothing | `ws/transcripts.py` `records`; [Setup](SETUP.md) "VS Code Local hooks" |
| Status | fixture-tested, Local harness only; Agent Host Copilot is rules plus MCP only | [Setup](SETUP.md) |

Copilot CLI: no setup of its own, but it can load hooks that `ws` wrote for other clients. [GitHub's hooks reference](https://docs.github.com/en/copilot/reference/hooks-reference) (checked 2026-12-22) says it combines `.github/hooks/*.json` (where `ws start` for Copilot writes `ws.json` and `ws connect vscode` writes `ai-dev-workspace.json`) with `.claude/settings.json` and `.claude/settings.local.json` (where the Claude Code hooks are). Whether those hooks then work in Copilot CLI is untested.

## Gemini CLI

**Who can still use it:** since 18 June 2026 Gemini CLI no longer serves free, Google AI Pro and Google AI Ultra accounts. [Google's announcement](https://developers.googleblog.com/an-important-update-transitioning-gemini-cli-to-antigravity-cli/) (checked 2026-12-23) keeps it for Gemini Code Assist Standard and Enterprise licenses and for paid API keys. It sends everyone else to [Antigravity](#antigravity).

| Item | What ws does | Source |
|---|---|---|
| Rule file | `GEMINI.md` pointer to `AGENTS.md` (existing files kept, proposal staged as `.ws-new`) | [Setup](SETUP.md) |
| Hook file and events | `.gemini/settings.json`, nested `hooks`, timeout `10000` ms: `SessionStart`, `PreCompress`, `AfterAgent`, `SessionEnd`, `BeforeAgent` | `core.py` `memory_hooks`, `core.py` `_connect_gemini` |
| Prompt-size guard | `BeforeAgent`, blocks with `{"decision": "deny", "reason": ...}` | `core.py` `memory_hooks`; `cli.py` `_block_prompt` |
| Command guard | Opt-in `guards` pack: `BeforeTool` on `run_shell_command`, `write_file` and `replace`, blocks with `{"decision": "deny", "reason": ...}` (written by `ws start` and `ws connect gemini`; fixture-tested) | `core.py` `pack_hooks`, `core.py` `_connect_gemini`; `guards.py` `hook`; `tests/test_gemini_guard.py` |
| MCP wiring | `.gemini/settings.json`, key `mcpServers`, merged with the hooks in one file | `core.py` `MCP_LOCATIONS`, `core.py` `_connect_gemini` |
| Capture | `AfterAgent` every turn, plus `PreCompress` and `SessionEnd` (best-effort); reads conversation JSON and JSONL | `cli.py` `_main`; `ws/transcripts.py` `records`; [Setup](SETUP.md) |
| Status | fixture-tested | [Setup](SETUP.md#client-compatibility) |

Gemini CLI documents `BeforeTool` as an event that fires before a tool is invoked and can block it with `decision: "deny"` (or `"block"`) plus a required `reason`, or with exit code 2 (https://geminicli.com/docs/hooks/reference/, checked 2026-12-18).

## Antigravity

Antigravity has its own hook and MCP files; it does not use `.gemini/settings.json` ([Google's migration guide](https://antigravity.google/docs/cli/gcli-migration/), checked 2026-12-23). `ws` writes the Antigravity files, but we have tested only the files, not a live session.

| Item | What ws does | Source |
|---|---|---|
| Rule file | `ws connect` writes no rule file; `ws start` writes a managed block in `GEMINI.md` and keeps the file if it is tracked | `core.py` `connect`; `ws/repo.py` `render`; [Setup](SETUP.md) "Antigravity" |
| Hook file and events | `.agents/hooks.json`, flat entries, timeout 10: `SessionStart`; `PreToolUse` when the `guards` pack is on | `core.py` `memory_hooks`, `connect`, `core.py` `pack_hooks` |
| Prompt-size guard | Not wired: no prompt event for `antigravity` | `core.py` `memory_hooks` |
| Command guard | `PreToolUse` (guards pack); maps Antigravity tool arguments to the common form, answers `{"decision": "allow"}` or `{"decision": "deny", "reason": ...}` | `guards.py` `hook` |
| MCP wiring | `.agents/mcp_config.json`, key `mcpServers` | `core.py` `MCP_LOCATIONS` |
| Capture | Not wired | `core.py` `connect` |
| Status | fixture-tested (SessionStart brief, PreToolUse guard); no signed-in live session | [Client verification](CLIENT-VERIFICATION.md) 0.3.0 table |

## Kiro

Not wired. The repo has no Kiro code, rule file, hook file or MCP location (searched `ws/`, `hooks/`, `docs/`).

## Devin

Not wired. The repo has no Devin code, rule file, hook file or MCP location (searched `ws/`, `hooks/`, `docs/`).
