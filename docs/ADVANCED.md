# Advanced settings

Most workspaces need only `ws tools`, `ws assist` and the defaults. These settings are optional; the CLI remains compatible with existing configuration.

## Preview and experimental features

| Feature | Status | What it does | Docs link |
|---|---|---|---|
| Claude Code plugin | Preview | Hooks + MCP + the handoff, pickup, lesson and thinkbeforeact skills; needs CLI + `ws start`; not in Anthropic directory; Windows untested | [Advanced](#claude-code-plugin-preview) |
| `ws task next` | Experimental | Selects and claims the next eligible task atomically (also over MCP) | [Commands](COMMANDS.md#tasks-and-checkpoints) |

See [Experimental features](#experimental-features) for the full list and its limits.

See [Long runs](#long-runs-with-ralph-loop) for using workspace checkpoints with the Claude Code Ralph Loop plugin.

## Experimental features

Experimental means: ships, but outside the 1.0 promise; the test level shown is today's.

Expect changes and gaps. Decision recorded 2026-11-12. Each line gives the label the feature carried in the README until now and its limit, copied from the README and docs; where a feature has no README label, the row says so. The 1.0 promise itself is in the [README](../README.md).

### Delegation, workers and routing

| Feature | Label until now | Limit | Docs |
|---|---|---|---|
| Delegation (`ws delegate`), workers (`ws worker`), routing (`ws route`), orchestration | No README label; listed under "Advanced and experimental" in COMMANDS.md | `ws delegate --run` starts only declared assistant CLIs or sends a redacted brief to an explicitly configured gateway; output is unverified. Write workers cannot be launched in this version (design note) | [Commands](COMMANDS.md#advanced-and-experimental), [Advanced](ADVANCED.md#routing), [Orchestration note](AGENT-ORCHESTRATION.md) |
| Worker fallback chain | Preview | Only declared providers and read-only roles run; timeout is a failed attempt | [Advanced](ADVANCED.md#routing) |
| Gateway provider | Preview | Local fake-server tests only; sends a redacted brief to configured base_url, without tools | [Advanced](ADVANCED.md#openai-compatible-gateway-preview) |

### Packs, imports and analysis

| Feature | Label until now | Limit | Docs |
|---|---|---|---|
| `ws audit` | Stable | Read-only stack/wiring suggestions from bounded local manifests; no login or live-client proof | [Commands](COMMANDS.md#daily-use) |
| `ws import claude-mem` | Preview | Fixture-tested SQLite copy import; newer upstream schemas may not import | [Advanced](ADVANCED.md#import-a-claude-mem-copy) |
| `ws digest` (digest pack) | Stable | Summarizes logs or JSON; focus scans the first 4096 characters per line | [Commands](COMMANDS.md#search-and-lessons) |
| Discipline pack | Stable | Advisory nudge when the same command fails repeatedly in a session | [Packs](PACKS.md) |
| MCP Registry | Preview | Pre-configured `server.json` catalog entry for MCP client discovery | [MCP](MCP.md) |
| `digest_file` MCP tool | Preview | Opt-in size-only advice; scoped file summaries, no automatic compression | [Packs](PACKS.md#optional-digest-advice) |
| Behavior pack | Stable | Opt-in engineering guidelines; advice, not enforcement or learned session patterns | [Packs](PACKS.md#behavior-guidelines) |
| Lesson promotion | Stable | Repeated-note similarity suggests a draft; no automatic rule installation | [Advanced](ADVANCED.md#draft-a-rule-from-repeated-lessons) |

### Team sharing and plugins

| Feature | Label until now | Limit | Docs |
|---|---|---|---|
| Team sharing | Preview | Private git-backed knowledge repo with consent-based pulls and previews. Multi-user flow tested on one Mac over a local HTTPS Git server: three separate profiles, sharing in both directions, generated Claude Code and Codex hook output. A hosted GitHub check and live assistant sessions are pending | [Team](TEAM-WORKSPACE.md), [Roadmap](ROADMAP.md) |
| Codex plugin | Preview | Hooks need a trusted manual desktop install; no MCP; hooks not live-tested | [Advanced](ADVANCED.md#codex-plugin-preview) |
| Cursor plugin | Preview | Fixture-tested only; not submitted; no verified install command | [Advanced](ADVANCED.md#cursor-plugin-preview) |
| Codex SessionStart catch-up | Preview | Recovers changed transcript content for the claimed task; fixture-tested, not live-tested with Codex resume | [Advanced](ADVANCED.md#codex-sessionstart-catch-up) |
| MCP plugin roots discovery | Preview | Plugin server finds a `ws start` repo from client roots; Codex offers no roots | [Advanced](ADVANCED.md#plugin-runtime-packaging-preview) |

### Other assistants

No live session is on record for these, so they are fixture-tested only. Cursor is now called Grok Build; `ws` commands keep the name `cursor`. Reports are welcome through [Something broke](https://github.com/Alenroyfeild/ai-dev-workspace/issues/new?template=bug.yml).

| Assistant | Status until now | Test proof |
|---|---|---|
| Cursor | fixture-tested (CI); live reports welcome | CI-tested |
| Copilot (VS Code) | fixture-tested (CI); live reports welcome | CI-tested |
| Gemini CLI | fixture-tested (CI); live reports welcome | CI-tested |
| Antigravity | Preview, fixture-tested; rules, MCP, SessionStart/PreToolUse hooks; no automatic capture | CI-tested |

See also [client verification](CLIENT-VERIFICATION.md).

## Commands added in 0.4.2

Reference for the 0.4.2 reports; full syntax is in [CLI commands](COMMANDS.md).

- `ws status` and `ws doctor` show per assistant when a session hook last handed over the brief and for which task. This records that it was printed, not that the model read it.
- `ws status --versions` reports local CLI, workspace and repo wiring versions without changing files or checking the network.

## Commands added in 0.4.0

Reference for the 0.4.0 commands and options that are not in the five-command quick start; full syntax is in [CLI commands](COMMANDS.md).

- `ws check` saves an Evidence line when the check passes; the brief and `ws resume` say whether that check is still current. `ws check --tail N` prints only the last N lines and keeps the full redacted output in `Tasks/logs/` (newest 5 kept).
- `ws lesson suggest [--json]` lists lesson candidates (repeated dead ends, near-duplicate lessons, lessons with stale paths). Read-only; it saves nothing.
- `ws stage-hunk <file> --match <text>` (experimental) stages the one matching hunk of a tracked file without touching the working tree.
- `ws validate`, `ws stats`, `ws checkpoint` and `ws task fix-status` honor `status_aliases` in `workspace.json`, which maps your vault's own status words to the standard ones.
- `ws validate` also warns when `routing.json` `_ws_managed.models_checked` is missing or older than this ws's own model list, or a managed model id is not one the kit lists; run `ws upgrade` to refresh it.

## Commands added in 0.3.0

Reference for the 0.3.0 commands that are not in the five-command quick start; full syntax is in [CLI commands](COMMANDS.md).

- `ws needs-you` lists what is waiting on you, with the command to act on each. Read-only.
- `ws stats [--text]` shows local memory health numbers; it prints no memory text.
- `ws validate` also warns when a task record is over 20 KB (`task_record_max_kb`) and names the standard status for a known spelling.
- `ws trace-check <transcript>` checks a saved Claude Code or Codex session and prints no command text.
- `ws export --handoff --goal "<text>"` writes a standalone handoff that starts with your goal and the changed files.
- `ws lesson add "<rule>" --always` saves a standing rule shown in every brief (at most 8 rules, 60 words in total).
- `ws task show <ID> --start-here` prints a start-here page from saved memory. Read-only.
- `ws task criteria <ID>` keeps acceptance criteria as a checklist the brief summarises.
- `ws task fix-status [--yes]` renames status spellings from imported vaults to the standard ones; it previews first.

## Teams, workers and gateways

Team sharing requires an explicit private repo with manual confirmation: [Team use](TEAM.md) and [Team workspace setup](TEAM-WORKSPACE.md). [Workers](COMMANDS.md#workers) are Preview; review their unverified output.

Memory storage makes no background model calls. `ws delegate --run` starts only declared assistant CLIs or sends a redacted brief to an explicitly configured gateway; output is unverified. Task memory is plain Markdown you own. See the [gateway preview](#openai-compatible-gateway-preview).

## Codex SessionStart catch-up

**Preview in 0.2.0; fixture-tested, not live-tested with Codex resume.**
When the Codex `SessionStart` hook requests a brief, it can catch up the last
captured session for the single locally claimed task. This covers appended turns
from a resumed session that received no capture callback. It saves bounded user
constraints and the last assistant summary/next step in an **unverified** Handoff
block, preserving manual notes and the verified Next action. Ordinary `ws brief`
reads do not trigger catch-up. `capture: false` disables it.

Catch-up needs an existing cursor in `.ws/codex-capture/<task>.json`. It looks for
exactly one matching session under the current `CODEX_HOME/sessions` (default
`~/.codex/sessions`); a transcript stored only in another home is skipped. It
checks the session ID and start timestamp, refuses symlinks/junctions and files
over 50 MiB, and requires the saved transcript prefix to be unchanged before
capturing added text. Missing, ambiguous, malformed, truncated or unsafe sources,
invalid cursors and absent/ambiguous local ownership leave the brief available
without catching up. Unchanged transcripts add no duplicate block. Private
markers and secrets still pass through the existing capture filters. Tests use
synthetic transcripts; they do not establish live hook delivery or capture rates.

## Several repositories in one workspace

In a listed repository or one of its worktrees, `brief`, `resume`, `nudge`, `remember`, `checkpoint` and `check` without a task ID use only that repository's tasks. In a folder that is in no Git repository, such as the workspace itself, they consider all of them. In a Git repository that is not listed they pick none, say so and save nothing: run `ws start` there to give it notes of its own. `recap`, `search`, `task list` and `status` always cover the whole workspace, so they can show text from its other repositories. A task ID you name works from anywhere; if it belongs to another repository, `ws` says which.

## Git worktrees

Worktrees of one repository normally share one private workspace; each branch has one task, also when `git worktree add --force` checks it out twice. In a linked worktree without its own setup, `ws brief`, `remember`, `checkpoint`, `check`, `resume`, `status` and `doctor` use, in this order: that folder's own setup, a `workspace.json` in or above it, then the setup of the main checkout, or else of another worktree. If the main checkout has no setup and two worktrees use different workspaces, `ws` names both and does not choose.

- `ws start` in the worktree joins the same workspace, shows that in the preview, and adds the hooks and instruction files there. Those files are local, so a new worktree loads nothing automatically until you do this.
- A worktree that already has its own workspace keeps it. `ws start` there prints both folders and the commands to switch; nothing is merged or deleted. An empty folder is not set up as new memory there.
- `ws start --undo` removes only that folder's files. `--delete-memory` refuses while another worktree is still connected.
- A branch's task follows the branch: when the branch is checked out in another worktree, that worktree uses the same task. After a worktree is removed, this works only on the computer where the task was made in that worktree or claimed, and not after `ws release`.
- A passing `ws check` from one checkout is not shown as current in another.
- A removed worktree that had run `ws start` stays in `repos` in `workspace.json`; `ws start --undo --delete-memory` names it, and you delete that entry first.

Git decides membership: the other checkout's own `git worktree list` must name this exact folder, and both must have the same Git common directory. For a hand-made `.git` file, a copied folder, a submodule or another repository `ws` picks no workspace by itself, also when it lies inside the set-up folder: run `ws start` there to give it notes of its own. A session that began in the set-up folder keeps its notes when the assistant changes into one of these. While `GIT_DIR`, `GIT_COMMON_DIR` or `GIT_WORK_TREE` is set, a worktree without its own setup finds no workspace this way. The plugins run only in folders that ran `ws start`.

## Routing

`ws route [role]` resolves a binding from `routing.json` (default role: lead). Availability means the CLI is on `PATH` and a model is configured; it does not verify login or account access. Ordered preferences choose an available provider and report every skipped provider; an explicit provider override pins one provider and stops if it is unavailable. There is no silent fallback. Root `role_overrides` can set provider/preference, tier, family, model or effort. Managed defaults may change on upgrade; root overrides are preserved. Claude family aliases and explicit Codex model IDs are supported. Ollama requires an already-installed local model; the kit never pulls models.

Preview in 0.2.0: `ws delegate <task> --role <role>` prepares a bounded, redacted brief and prints the exact command. Only explorer and reviewer support `--run`; all other roles are preparation-only. Codex uses read-only controls, Claude uses project-only settings and read tools, and Ollama is preparation-only. Fallback tries only the declared providers; a timeout counts as a failed attempt. The brief states the run's time limit (`timeout_seconds` in routing.json, default 600) and asks the worker to report what it has and what blocks it before then. Output is unverified and lead-reviewed. Allowed paths describe prompt scope, not an operating-system read boundary. See [command details](COMMANDS.md#delegate).

### OpenAI-compatible gateway (Preview)

Preview: a provider entry can point at any server that speaks the OpenAI chat-completions API, such as a local OmniRoute or LiteLLM proxy. The idea comes from users of those gateways; the implementation here is our own and shares no code with them. How far it is tested: only against a local fake server in our test suite, not against a live OmniRoute or LiteLLM, so try it with your own gateway first. Released in beta.6 as Preview; the local fake-server check is not live gateway proof.

Add the entry under `_ws_managed.providers` in `routing.json` (upgrades keep your providers), then route a role to it with `role_overrides`. Nothing uses the gateway unless you do both:

```json
"providers": {"gateway": {"kind": "openai-compatible", "base_url": "http://localhost:20128/v1", "model": "your-model-id", "api_key_env": "OPENAI_API_KEY"}}
"role_overrides": {"explorer": {"preference": ["gateway", "codex"]}}
```

- `ws delegate TASK --role explorer --run` sends the redacted brief (at most 400 words) as one chat request to `base_url/chat/completions` and stores the reply as unverified output. The gateway has no tools and no file access; what its upstream models do with the brief is up to that gateway.
- The key is read only from the environment variable named in `api_key_env` (omit it for a gateway that needs none). It is never stored, logged or printed, and is removed from replies. If the variable is unset the provider counts as unavailable and fallback moves on.
- `base_url` must be `http://` or `https://` without credentials, query or fragment. Loopback (`localhost`, `127.0.0.1`, `::1`) is the expected setup. A non-loopback host is allowed, but `ws route` and `ws delegate` print a warning that the brief leaves this machine, and a key is refused over clear-text `http://` there.
- Redirects are not followed, proxies from the environment are skipped for loopback, and there is no streaming, tool use or retry. A timeout or error counts as a failed attempt, so the fallback chain tries the next provider.
- Limits: the `timeout_seconds` setting applies to each network wait rather than the whole reply, and availability only checks the entry and the variable, not that the gateway is up or the model exists.

### Prepare a private implementation checkout

```sh
ws worker prepare TASK --scope src --scope tests --dry-run
ws worker prepare TASK --scope src --scope tests
```

The task needs a local claim and one declared Git repository. Preview shows the
pinned commit, allowed paths, provider and new private paths. One confirmation
creates a private clone and its detached worktree; `--yes` confirms for scripts.
`--base COMMIT_OR_BRANCH` selects the committed source; the default is HEAD.
Ignored files and uncommitted edits stay in the user's checkout. Tracked files
are copied, so preparation does not imply they were checked for secrets.
This version refuses submodules, tracked symlinks, unsafe scope paths and changed
claims. Metadata stays under the workspace's local `.ws/workers/`; interrupted
preparation keeps an incomplete record for inspection. It starts no client and
enables no write worker. Scope is a review contract, not a filesystem sandbox.

## Tool profiles and assist

`ws tools` is the explicit catalog for recommended, optional and caution tools. It reports availability and never installs anything. Set `tool_profile` in `workspace.json` to `lean` (core only), `standard` (recommended) or `full`; `tool_overrides` maps tool names to `on`, `off` or `ask`. These settings guide `ws doctor` and assist suggestions and never remove software. `ws tools --cost` estimates MCP schema bytes, skill/plugin metadata size and cached CodeBurn use.

`ws assist` offers up to two local workspace suggestions and asks before applying changes. `ws assist decide <id> accepted|declined|snoozed|always [--until YYYY-MM-DD]` stores permission in `.ws/assist.json`; declines are hidden for 30 days. `ws assist apply <id>` executes only accepted/always local map or trace actions. Other actions stay for review. Notices surface suggestions once per workspace. Cost analysis uses the daily CodeBurn cache and recent connector-use data; it excludes protected built-ins, the workspace server, in-use servers and tools pinned `on`. It never runs `codeburn optimize --apply`; missing usage evidence suppresses connector advice.

## Usage import

`ws run import codeburn [--since YYYY-MM-DD] [--task ID]` reads the local records of CodeBurn, in its formats `codeburn.export.v2` and `codeburn.export.v3` (CodeBurn 0.9.28 and later). Any other format is refused by name and nothing is imported. Matches require canonical repository paths and task windows; ambiguous records are skipped. Input totals include cache reads/writes, and reasoning tokens are not counted twice. Re-importing a growing session updates its existing entry keyed by task, session, provider and model. Task text remains unchanged; run logs retain neither raw exports nor project paths. CodeBurn exports 30 days by default. See [the export implementation](https://github.com/getagentseal/codeburn/blob/main/src/export.ts).


## Provider definitions

`routing.json` defines each provider's `cli` (a name on PATH), `models` family mapping, `tiers`, optional `headless` argv and manual `prepare` argv. Templates substitute `{model}`, `{effort}`, `{effort_json}`, `{repo}` and `{prompt}` without a shell. Review custom headless commands before using `--run`: routing data is trusted configuration, not a sandbox verifier. Old files receive missing command fields from kit data; upgrade preserves their provider settings and root role overrides. No credentials or provider discovery service is read.

Cursor, Copilot CLI and Gemini are **prepare-only and live-untested** here. Cursor's manual recipe uses [documented Ask/print flags](https://cursor.com/docs/cli/using), with [print parameters](https://cursor.com/docs/cli/reference/parameters). Copilot's manual recipe restricts tools using its [command reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-command-reference) and [allow/deny controls](https://docs.github.com/en/copilot/how-tos/copilot-cli/use-copilot-cli/allowing-tools). Gemini has no automatic worker recipe here: its [documentation](https://geminicli.com/docs/cli/plan-mode/) says that non-interactive Plan Mode returns to the approval mode of the launch; `ws` has not verified this as a worker path. Preparing a brief launches none of these clients; review it and the printed command before launching manually. Availability means PATH presence, not login or account access.


## Routing presets

Kit data in `template/routing-presets.json` defines `claude-only`, `codex-only`, `cursor-only`, `copilot-only`, `gemini-only`, `claude+codex` and `mixed`. A single-provider preset binds every default role to that provider and disables automatic delegation; it still prepares a brief and a manual command. Combined presets allow only the providers with read-only headless commands to execute explorer/reviewer work explicitly. A selected mixed preset limits every preference list to the chosen assistants. Missing login/model access is never inferred from PATH detection.

The generated `routing.json` records `preset`, `assistants` and `delegation_mode`. Upgrade uses that selection, retains user provider settings and root role overrides, and is idempotent. Legacy files without preset metadata keep their existing execution policy. Explicit user role overrides remain authoritative. Preview with `ws setup --assistants codex`, `ws setup --assistants claude,codex` or `--preset NAME`, then repeat with `--apply`; see [setup commands](COMMANDS.md#select-assistants).

## Framework recipes

Existing ADK or LangGraph users can opt into the [stub-model-tested MCP examples](examples/frameworks/README.md). They use four native-adapter tools and disposable memory, add no core dependencies, and distinguish saved task memory from framework execution state. Hosted models are untested.

Using Spec Kit, OpenSpec or beads? [Use their ids as task ids](guides/use-spec-tool-ids.md); `ws` only reuses the string and syncs nothing.

Internal Codex launch and collection exist only for the isolation probe. Public `workers.launch` and `ws worker launch <run-id>`
refuse to run and say why; no live client has passed the isolation check yet.
The run owns `worker.config.toml` and scratch, selects `worker-private` via CLI
config overrides, ignores user/project configuration and rules, disables hooks,
apps/plugins and approvals, and uses no legacy sandbox flag. Native tool access is
limited to runtime/checkout/private Git reads and checkout/scratch writes; network
is off. Authentication stays with the trusted client, outside worker tool roots. Tool
environments inherit no parent variables; only PATH, scratch HOME/temp and Git/Python
controls are passed. The real-client gate must verify this policy too.
Collection includes ignored/untracked files and deletions in a private Git index,
records an immutable tree/diff digest and completed command evidence, and blocks
scope, metadata, symlink, secret, binary-scan, diff-check or claim failures. Output
remains unverified; review it with `ws worker review`, `accept` or `discard` ([details](COMMANDS.md#workers)). [Official permission profiles](https://learn.chatgpt.com/docs/permissions).

## Plugin runtime (packaging preview)

The optional `python3 mcp/server.py --plugin` entrypoint discovers memory through
`.ws-start.json` in the current repo or its parents, or dynamically from client roots
when started outside the repo (Preview). When the client supports MCP roots, the server
activates only from a client root that is an already started workspace (`ws start`) and
refuses unstarted, invalid or unlinked roots; without roots or outside a started repo it still
speaks MCP, but tools return “Run ws start in this repo”; it does not use `WS_ROOT`.
`python3 bin/ws-plugin --client claude|codex` accepts a hook payload and delegates to
the existing memory hooks only for a validated repo link. Unknown events or invalid
links return `{}`. Existing CLI and server invocations are unchanged.

The released Codex plugin (Preview) is described [below](#codex-plugin-preview). Installing or enabling a Codex plugin does not trust its hooks; [review them first](https://developers.openai.com/plugins/build/plugins).

### Claude Code plugin (preview)

**Preview, released in beta.6; requires the CLI and `ws start`, not listed in Anthropic's official directory, Windows untested.** The repo is also a Claude Code plugin marketplace (`.claude-plugin/`). It wires the same four hooks as `ws start` (SessionStart, PreCompact, Stop, UserPromptSubmit) through `bin/ws-plugin`, the MCP server in `--plugin` mode, and the handoff, pickup, lesson and thinkbeforeact skills. It stays inactive until `ws start` has run in a repo, so `ws` itself is still needed.

```text
/plugin marketplace add Alenroyfeild/ai-dev-workspace
/plugin install ai-dev-workspace@ai-dev-workspace
```

Use the plugin or the repo connection from `ws start`, not both: with both, every session gets two briefs and two captures. The hooks run through `bin/ws-python`, which uses the first working `python3`, `python` or `py -3` (needs `sh`, as in Git Bash). The plugin's MCP server entry is started directly by the client and still calls `python3`; on Windows installs that only provide `python` or `py`, add a `python3.exe` copy or alias to PATH, or use `ws start` instead of the plugin. Windows is untested.

With the plugin enabled (`enabledPlugins` at user, project or local scope), `ws start` leaves Claude to it: no Claude hooks or `.mcp.json` entry, other assistants as usual. For a repo started before you enabled the plugin, `ws start` and `ws doctor` warn; run `ws start --undo`, then use the exact reconnect commands it prints to keep the same workspace and assistants. `ws start` saves the Claude config dir (`CLAUDE_CONFIG_DIR`) it checked and uses it when a later shell leaves the variable unset, so plugin mode is not dropped by accident. If you later disable the plugin, `ws doctor` says so and `ws start` puts Claude's hooks and MCP entry back. `ws start` regenerates the entries it wrote (its hooks and the `ai-dev-workspace` MCP server) on every refresh and removes them on undo, so put your own settings beside them, not inside them.

**Claude hook settings in `ws doctor`.** The report shows `disableAllHooks` observed in settings files, not whether a running Claude session executes hooks. From a Git checkout it lists the user file (`CLAUDE_CONFIG_DIR` or `~/.claude`), the project file and the current local file. Run from a subfolder, it also lists that folder's `.claude/settings.json`. For a linked worktree, it also lists the main checkout's local file when Git identifies it. Invalid and unreadable files are not treated as true or false. These observations change the first line only when Claude is connected; otherwise they are a note. This is not a complete Claude settings-schema check. When scopes differ, don't infer a winner: Claude Code version, worktree/launch mode, managed policy and session options can change which settings apply. Check the running session in Claude Code. See [Claude Code settings](https://code.claude.com/docs/en/settings#settings-files).

### Codex plugin (preview)

**Preview, released in beta.6: hooks require a trusted manual desktop install; no MCP server in this plugin, and hooks are not live-tested.** The same marketplace also installs a Codex plugin (`.codex-plugin/`): the handoff, pickup, lesson and thinkbeforeact skills, plus hooks for SessionStart, PreCompact, Stop and UserPromptSubmit (the same four as `ws start`) and PreToolUse, all through `bin/ws-plugin`. It stays inactive until `ws start` has run in a repo, so `ws` itself is still needed.

```text
codex plugin marketplace add Alenroyfeild/ai-dev-workspace
codex plugin add ai-dev-workspace@ai-dev-workspace
```

What is and is not verified:

- Fixture-tested: manifests, hook mapping, duplicate avoidance and the guard rule have unit tests.
- Checked against codex-cli 0.155.1 in a throwaway `CODEX_HOME` with no signed-in session: the install works, the skills list, and Codex finds the five hooks with the plugin root filled in (status "untrusted" until you trust them).
- Not live-tested: no real Codex session has fired these hooks yet, so what Codex does with their output is unconfirmed. Codex runs plugin hooks only for manual installs in the Codex desktop app and only after you trust them, and OpenAI does not accept plugins with hooks into its public directory. Not submitted anywhere.
- No MCP server in this plugin. With codex-cli 0.155.1, a plugin's MCP entry gets no plugin-root path expansion, so the server cannot start from the plugin. Use `ws start` (or `ws connect codex --write`) for the MCP tools; the skills use the `ws` command.
- The PreToolUse hook is the guard and acts only in a started repo whose workspace has the `guards` pack on; otherwise it allows everything. Like all ws hooks, any error lets the tool run.
- Both can be on: for each event that the `.codex/hooks.json` from `ws start` already handles, the plugin hook does nothing, so a session still gets one brief and one capture.

### Cursor plugin (preview)

**Preview, released in beta.6: fixture-tested only, not submitted, and not tested in Cursor; no verified install command.** The repo carries a Cursor plugin (`.cursor-plugin/plugin.json` and `marketplace.json`): the handoff, pickup, lesson and thinkbeforeact skills, one always-on rule (`rules/ai-dev-workspace.mdc`, generated from the same text `ws start` writes into `.cursor/rules`, and told to do nothing in a repo without `.ws-start.json`), hooks for sessionStart, preCompact, stop, sessionEnd, beforeSubmitPrompt and preToolUse through `bin/ws-plugin`, and the MCP server in `--plugin` mode. It stays inactive until `ws start` has run in a repo, so `ws` itself is still needed.

- Fixture-tested only: manifests, hook mapping, the rule file, duplicate avoidance and the guard output are unit tests written from [Cursor's plugin](https://cursor.com/docs/plugins/building) and [hooks](https://cursor.com/docs/hooks) docs. No Cursor install has loaded this plugin yet. Plugin hooks run from the plugin folder (`./bin/...`), except `stop` and `subagentStop`, which run from the workspace root (Cursor's hooks docs now redirect to [Grok Build hooks](https://docs.grok.com/build/agents-window/hooks.md), checked 2026-12-18). So the `stop` hook names `${CURSOR_PLUGIN_ROOT}` and falls back to `./bin` if the variable is unset. It is written as `sh -c 'set -f; IFS=; exec sh ...'`, one single-quoted word with no inner double quotes, so PowerShell (the desktop app runs hooks through it on Windows) hands it to `sh` unchanged and `sh` does the `${VAR:-.}` expansion itself; the empty `IFS` and `set -f` keep a plugin folder with spaces or glob characters in one piece. Only the Windows CI run proves the PowerShell leg. Where the docs were silent we assumed that the MCP server is started in the opened repo. If Cursor starts it elsewhere, its tools answer "run ws start" unless the client advertises roots for an already started workspace; use the `ws start` MCP entry instead.
- Not published: public listing needs Cursor's review (cursor.com/marketplace/publish) and nothing has been submitted. Cursor's docs describe importing a GitHub repo as a team marketplace; we have not run that, so there is no install command to show yet.
- The preToolUse hook is the guard and acts only in a started repo whose workspace has the `guards` pack on; otherwise it answers allow, because Cursor blocks a permission hook that prints nothing readable. Other hook errors let the action proceed.
- Both can be on: for each event that the `.cursor/hooks.json` from `ws start` already handles, the plugin hook does nothing.

Stable in beta.6: `ws audit` also inspects bounded local manifests for languages, declared test
commands and CI, then prints wiring commands for linked assistants or clients
with project-local configuration. These are suggestions: audit never runs test
scripts, installs tools or changes configuration. Config presence does not prove
that a client is authenticated. Unknown stacks remain unknown.
Idea credit: [Anthropic's claude-code-setup](https://github.com/anthropics/claude-plugins-official/tree/main/plugins/claude-code-setup)
(Apache-2.0); this cross-client implementation is independently written and fixture-tested.

### Import a claude-mem copy

Preview in 0.2.0 (fixture-tested schema; newer upstream schemas may not import): `ws import claude-mem --db <checkpointed-copy.db> --project <exact-name>` previews at most 50 observations. Add `--apply` to review and confirm private, unverified decision/lesson records; repeated imports reuse identical records. It never modifies the source, follows no instructions in imported text, and refuses active WAL/journal files. Oversized fields are excluded. See the privacy rules below before importing. Review the saved records before relying on or sharing them. Compatibility is fixture-tested against columns verified in [claude-mem's SQLite source](https://github.com/thedotmack/claude-mem/blob/bbb337902271db56849b7645fee0f3b77b9aabf6/src/services/sqlite/SessionStore.ts); no background worker or model call is used.

Privacy rules (case-insensitive): `#private` anywhere in the selected text fields excludes the whole observation; `#privately` does not match. In beta.6, an observation was excluded only when its combined text began with `/private`, ignoring leading whitespace. Since beta.7, the `/private` prefix is checked separately in each supported field (`title`, `subtitle`, `narrative`, `facts`, `text`), so a public title cannot hide a private narrative. Mentioning `/private` in the middle of a field does not trigger this prefix rule.

### Draft a rule from repeated lessons

Stable in beta.6: Three local lesson/dead-end occurrences with at least 60% word-set overlap can add a `ws lesson promote L-<id>` hint to the brief. It scans at most 200 entries and 256 KiB; this is a signal to review, not proof a rule is right. The explicit command writes `.ws/rule-drafts/<id>.md` in the workspace; it never installs rules/skills or overwrites an edited draft. Inspired by [Task Observer](https://github.com/rebelytics/one-skill-to-rule-them-all), independently implemented without an observer or model calls. Review and copy useful wording into your code repo only when appropriate.

### Compact MCP recall

Stable in beta.6: MCP `search_vault` first returns bounded ID/title/date cards instead of snippets. Call it again with `detail: "<id>"` for up to 20,000 characters of sanitized content, labelled untrusted. Dates use saved metadata when available and file modification dates otherwise. Vault notes, validated team entries and configured codebase reports stay read-only; hidden/local-only files, run logs, traversal and escaping symlinks are refused. The core catalog remains seven tools; CLI `ws search` keeps its existing snippets. This applies the progressive-disclosure idea described by [claude-mem](https://github.com/thedotmack/claude-mem), using our own implementation and existing readers.

## Claude Code cost settings (opt-in)

Every line in this section is opt-in. `ws` does not write these settings: copy what you want into your own Claude Code settings file. Each key below was checked against the official Claude Code docs on 2026-12-18; versions and defaults change, so re-check before relying on them.

```json
{
  "env": {
    "CLAUDE_CODE_SUBAGENT_MODEL": "sonnet",
    "CLAUDE_CODE_AUTO_COMPACT_WINDOW": "200000",
    "BASH_MAX_OUTPUT_LENGTH": "30000"
  },
  "model": "opusplan"
}
```

- `CLAUDE_CODE_SUBAGENT_MODEL` sets the default model for subagents that are not given a model another way; it accepts an alias such as `haiku` or a full model name. A subagent's own `model` field takes precedence, and it does not change the built-in Explore and Plan subagents unless you also set `CLAUDE_CODE_SUBAGENT_MODEL_FORCE` to `1` (Claude Code 2.1.257 or later). Docs: [model configuration](https://code.claude.com/docs/en/model-config), [sub-agents](https://code.claude.com/docs/en/sub-agents#run-every-subagent-on-one-model).
- `CLAUDE_CODE_AUTO_COMPACT_WINDOW` is a token count (100000 or more) for how full the context gets before auto-compaction. It takes precedence over the `/autocompact` command, the `--autocompact` flag and the `autoCompactWindow` setting. Docs: [environment variables](https://code.claude.com/docs/en/env-vars), [set the auto-compact window](https://code.claude.com/docs/en/model-config#set-the-auto-compact-window). One user's measurement, not from the docs: in one setup a percentage override for auto-compaction was not honoured while this variable was.
- `BASH_MAX_OUTPUT_LENGTH` caps the characters of bash output read back into a command result (default 30000, maximum 150000; the value above is the default, lower it to trim). If the `bashOutputMaxChars` setting is set, Claude Code ignores this variable. Docs: [environment variables](https://code.claude.com/docs/en/env-vars).
- `"model": "opusplan"` uses Opus in plan mode and Sonnet when executing. Plan before you implement: the costs page recommends plan mode for complex tasks to avoid expensive re-work. Docs: [model configuration](https://code.claude.com/docs/en/model-config), [manage costs](https://code.claude.com/docs/en/costs#work-efficiently-on-complex-tasks).
- Compact instructions: add a section to your project `CLAUDE.md`, for example `# Compact instructions` followed by "When you are using compact, please focus on test output and code changes". For a single run, `/compact <what to keep>` works the same way. Docs: [manage costs](https://code.claude.com/docs/en/costs#manage-context-proactively).
- Check spending with `/usage`: the Session block shows token use and an estimated cost, and a `Prompt cache (main)` line shows the share of input tokens served from cache, misses and whether the cache is warm (Claude Code v2.1.251 or later; main conversation only). Docs: [manage costs](https://code.claude.com/docs/en/costs#prompt-cache-statistics).
- Start with a single agent before going multi-agent. Anthropic's engineering post reports that agents use about 4x more tokens than chat and multi-agent systems about 15x ([How we built our multi-agent research system](https://www.anthropic.com/research/multi-agent-research-system)); those multiples describe that research system, not Claude Code in general. The Claude Code costs page separately says agent teams use approximately 7x more tokens than standard sessions when teammates run in plan mode.

## Long output

If your agent keeps pasting huge test or build logs into its context, use one of these.

- Run the command through `ws check`. When an assistant reads the output, only the first 2 KiB, the lines that may name a failure and the last lines print, then the path of the log. Every such long check leaves a file on your disk: the full output is redacted as it streams (redaction can miss a secret) and saved in `Tasks/logs/<ID>.check-<UTC stamp>.txt` (the newest 5 per task are kept). `--tail N` prints only the last N lines.

  ```bash
  ws check -- pytest -v
  ```

  `--full` prints up to 64 KiB before it goes on in the log, as in a terminal. Redacting a long log takes time: about 1 second for each MB on the Linux computer where this was measured.

- Send a long command's output to a file, then read a digest of it, not the file. `--focus` shows the lines that match a regex first.

  ```bash
  make test > build.log 2>&1
  ws digest build.log --focus 'error|FAILED'
  ```

- Turn on the digest pack. Its hook adds a line of advice when a tool output is over 40 KB (40,000 bytes): use `ws digest <file>` before you read it again. In Claude Code it also adds a line when a `Read` repeats the same file, offset and limit and the file has not changed, whatever the size. It never changes or saves the output.

  ```bash
  ws pack add digest
  ```

  Then run `ws start` and restart the client, as in [Packs](PACKS.md#optional-digest-advice).

No `ws` hook rewrites or trims tool output. The provider's own cap is the hard limit: for Claude Code that is `BASH_MAX_OUTPUT_LENGTH`, see [Claude Code cost settings](#claude-code-cost-settings-opt-in) above.

## Long runs with ralph-loop

Anthropic's official `ralph-loop` Claude Code plugin ([source](https://github.com/anthropics/claude-plugins-official/tree/main/plugins/ralph-loop)) repeats the same prompt in one session until your completion phrase appears or the limit of rounds is reached. The phrase is what the assistant says, not a proof that a check passed. ws keeps the task notes that were saved, also across a compaction. ws does not install or manage the plugin.

### How the plugin works

A Stop hook blocks the session from ending and feeds the same prompt back. Its state is `.claude/ralph-loop.local.md`, tied to the session that started the loop. The loop ends when the last assistant message contains `<promise>TEXT</promise>` with exactly the promise text you set, or when `--max-iterations` is reached (the default is unlimited). There is one promise string only: no second one for "blocked". On Windows the plugin needs Git Bash.

### When a loop fits

Use it for a task with an automatic check: tests that must pass, a linter that must be clean, a migration with a verifier. Do not use it for work that needs judgment, design decisions or production debugging; the loop cannot tell good from passing, and nobody is there to decide.

### Prompt template

Always set `--max-iterations`. It stops a loop whose task is stuck, because printing the promise means done, never "gave up"; `/cancel-ralph` stops it by hand.

The plugin pastes your arguments into a shell command line. Put the prompt in single quotes and leave out apostrophes. Inside double quotes, backticks and `$` would run as commands when the loop starts, and `<` or `>` would be read as file redirects. Example for task T-12 whose check is `python3 -m pytest tests/test_parser.py`:

```text
/ralph-loop 'Task T-12. Start with ws resume T-12 and follow its next action. Do one step. Run python3 -m pytest tests/test_parser.py. Then record the result with ws checkpoint T-12, status in_progress, and the exact next step as next. If the check passes, use status review in that checkpoint and print <promise>CHECK PASSES</promise>. Never print the promise while the check fails.' --completion-promise 'CHECK PASSES' --max-iterations 20
```

Each iteration then starts from the saved next action and blockers, not from chat history. If the loop reaches the limit, the last checkpoint holds the state; run `ws resume <ID>` yourself and decide. Record a real blocker with `ws checkpoint <ID> --status blocked --next "<what unblocks it>"` and stop the loop with `/cancel-ralph`. The `pickup` skill does the same as `ws resume`; the `handoff` skill does the same as `ws checkpoint`.

### How the ws hooks interact

Claude runs every matching hook for an event, and a block from any of them wins. ws installs SessionStart, PreCompact, Stop and UserPromptSubmit hooks, so they run alongside ralph's Stop hook.

- The ws Stop hook (`ws nudge`) can block once. It does when work is unrecorded or a claimed task has no checkpoint for 30 minutes, and it asks for a checkpoint. It does not block again when `stop_hook_active` is set, so it cannot trap the loop. The checkpoint step in the template keeps it quiet.
- PreCompact tells the summary to keep the stale-checkpoint reminder. Compaction will happen in a long run; the task record is what survives it.
- With the `guards` pack, the PreToolUse guard still screens risky commands and edits on every iteration. The loop does not bypass it.
- Add `.claude/ralph-loop.local.md` to `.gitignore` if your repo does not ignore `*.local.md`. The ws template `.gitignore` already contains `*.local.md`, which covers it.

### Cost

Each iteration is a full turn in the same session, and the context keeps growing. Pick a small `--max-iterations`, check progress after the first few rounds, and clear the loop with `/cancel-ralph` if it repeats itself.
