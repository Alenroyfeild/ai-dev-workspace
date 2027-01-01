# Setup guide

Quick path: `ws start` ([README](../README.md), [tutorial](TUTORIAL.md)). This page is the advanced, manual path: `ws init` then `ws connect`.

Every step after 2 is optional. `ws doctor` checks your workspace and assistant setup: a short text summary in a terminal, JSON when piped or with `--json`. For optional products, explicitly run `ws tools`.

## Quick-start help

Install `ws` in one of three ways: with [uv](https://docs.astral.sh/uv/getting-started/installation/), run `uv tool install ai-dev-workspace`; without either tool, use [Python alone](TUTORIAL.md#1-install-and-make-a-demo-repo); with [pipx](https://pipx.pypa.io/stable/how-to/install-pipx.html) (needs Python 3.11+), run `pipx install ai-dev-workspace`.

Use your repo path; generated files stay out of commits. Saved notes live outside your repository folder by default. `Set up:`, `Refreshed setup:` or `Already set up:` means that it worked; if the same line says `manual step pending`, also do the step printed further up. **configured (CLI not found)** means that this assistant is not installed here yet; your notes work without it. Until then, type the `ws` commands yourself. If it finds notes that do not seem to belong to this project, it stops and shows your options. For the preview, check the repository, the files it would write and the saved-notes folder; accept only the intended changes.

Codex needs no Claude install. If you connect both assistants to the same repository, save important facts once and verify the saved notes with `ws brief`; a new session still needs its own normal trust and hook approval. More: [CLI commands](COMMANDS.md) · [Advanced usage](ADVANCED.md) · [Claude-assisted setup](#let-claude-code-set-it-up).

## Let Claude Code set it up

Optional: paste into Claude Code in your repo (tested with Claude only). Review each step and approve hooks yourself.
```text
Set up ws (the PyPI package
ai-dev-workspace) in this repository.
It saves my decisions and my next
step for a new session. Keep this
order, and do not go on without my yes:
1. Run `ws --version`. If it is
   missing, show me
   `pipx install ai-dev-workspace`
   and wait for my yes before you run it.
2. Run `ws start --dry-run --no-import`.
   Tell me the repository, the files
   it would write and the private
   folder, and that its hooks read
   local session transcripts.
   Then wait for my yes.
3. Only after that yes run
   `ws start --yes --no-import`.
   After a no, change nothing.
4. Ask me for one decision and my
   next step. Save my words with
   `ws remember "..."` and
   `ws checkpoint --status in_progress`
   with `--next "..."`, then show me
   `ws brief`.
5. Tell me to open a new session in
   this folder and to ask it what
   was decided. Never approve hooks
   or permissions for me.
```

## 1. Install the kit

For an isolated CLI, install from PyPI with `pipx install ai-dev-workspace`. This includes templates, packs, skills and the MCP server; generated client configs and hooks use the install's Python environment. `ws update` prints `pipx upgrade ai-dev-workspace` for this installation. It does not run pipx for you; `ws update --check` still checks release notes. A plain venv installation uses that venv's pip with the original source to update. The git-clone alternative follows:

```bash
git clone https://github.com/Alenroyfeild/ai-dev-workspace.git ~/ai-dev-workspace
echo 'export PATH="$HOME/ai-dev-workspace/bin:$PATH"' >> ~/.zshrc && source ~/.zshrc
ws --help
```

macOS, Linux and Windows. Linux: CI only; no live session on record. Windows: CI only. Requires Python 3.9+ and git. No pip packages.

Offline (no PyPI access): use the git-clone route above, which needs no install step. To pip-install from a source checkout without network, install `wheel` into that venv first (an older venv's setuptools cannot build without it), then run `pip install --no-index --no-build-isolation <checkout>`.

## 2. Create a workspace

One workspace per product (it can serve several repos). `ws map` also links an existing `graphify-out/GRAPH_REPORT.md` and its top headings; `ws search` searches that report. The kit never runs Graphify.

```bash
ws init ~/work/myapp-workspace --name myapp --repo ~/code/myapp --pack obsidian
cd ~/work/myapp-workspace && ws doctor
```

Keep the workspace in its own git repo (`git init`) so the memory is versioned. Put it in a private repo if it holds company knowledge.

Existing files are kept. Proposed kit content goes beside them as `.ws-new`; review and apply it manually. Existing sidecars are kept too.

### Only notes, no assistant

To save and read notes without connecting an assistant, make the notes folder yourself and name it in your terminal. Nothing is written into your repository, and no chat is read:

```bash
ws init ~/ws-notes/myapp --repo ~/code/myapp
export WS_ROOT=~/ws-notes/myapp
cd ~/code/myapp && ws remember "Round at the invoice line" && ws brief
```

Every command of the README's table of everyday commands, except `ws start`, then works in this repository, in its branches and in its worktrees. `ws init` also suggests `ws connect`; leave that out. It puts settings for assistants into the notes folder; they do nothing unless you open an assistant in that folder. `export` lasts until you close the terminal. In another repository `ws` refuses to save into these notes: make a folder of its own there. To connect an assistant later, keep these notes with `ws start --workspace ~/ws-notes/myapp`.

## 3. Connect your assistant

Run `ws connect claude`, `ws connect cursor`, `ws connect codex`, `ws connect copilot`, `ws connect vscode`, `ws connect gemini`, or `ws connect antigravity`. Project config collisions are staged as `.ws-new` and kept for review. Codex prints a global-config preview; it is not applied unless you run `ws connect codex --write`, which appends it with a backup and refuses conflicting entries. VS Code uses `.vscode/mcp.json`; Gemini CLI uses `.gemini/settings.json`. The managed `.github/copilot-instructions.md` and `GEMINI.md` pointers tell those clients to follow `AGENTS.md`; existing files are preserved and the proposed pointer is staged as `.ws-new`. `ws doctor` lists the connections and pointer files; `ws doctor --mcp` starts configured servers to check them. Approve the server in the client before using its tools.

On `ws checkpoint` and `ws brief --refresh`, the current brief is also written into a managed `current-task` block in the existing `.github/copilot-instructions.md` and (when `.cursor/` exists) `.cursor/rules/ws-current-task.mdc`, so the task's decisions are available in their instruction files at session start (fixture-tested in CI; no live session recorded); text outside the block is never touched. `AGENTS.md`, `CLAUDE.md` and `GEMINI.md` are left alone because those clients get the brief from their session-start hooks. Set `"native_writeback": false` in `workspace.json` to turn this off.

On Windows, generated hooks containing `%` in a workspace, kit or interpreter path use the built-in Windows PowerShell encoded launcher with no profile. It starts the same Python executable directly, forwarding UTF-8 stdin and preserving stdout/stderr and exit status; paths are never interpreted as cmd variables. `ws upgrade` recognizes only this exact launcher and preserves other hooks. Ordinary paths keep the existing command form, except for the Claude Code hooks that `ws start` writes: they start with the unquoted interpreter path, or use the launcher when that path has a space or another special character, so that PowerShell can start them too. The hooks of the Claude Code plugin (`hooks/claude-hooks.json`, they start with `sh`) need Git for Windows; the hooks written by `ws start` do not. References: [cmd variable substitution](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/cmd), [PowerShell encoded commands](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_powershell_exe?view=powershell-5.1).

### Client compatibility

| Capability | Claude Code | Codex | Cursor | Copilot | Gemini CLI | Antigravity |
|---|---|---|---|---|---|---|
| Rules | fixture-tested | fixture-tested | fixture-tested | fixture-tested | fixture-tested | fixture-tested |
| MCP tools | proven | proven | fixture-tested | fixture-tested | fixture-tested | fixture-tested |
| Hooks | proven | proven | fixture-tested | fixture-tested, Local only | fixture-tested | fixture-tested; SessionStart/PreToolUse |
| Skills | fixture-tested | fixture-tested | Preview plugin only; fixture-tested | not wired yet (client supports skills) | not wired yet (client supports skills) | not wired |
| Automatic capture | proven | proven | fixture-tested | fixture-tested, v1 transcript only | fixture-tested | not wired |

#### What is saved and shown without being asked

| | Claude Code | Codex | Cursor | Copilot (VS Code Local) | Gemini CLI | Antigravity |
|---|---|---|---|---|---|---|
| Saved from the conversation, marked unverified | sentences that sound like a decision, and the last summary | the same | the same | the same, v1 transcript only | the same | nothing |
| When | each time it finishes an answer, and before the conversation is compacted | the same, and at the next start what came after that | after an answer, before compaction, at the end | after an answer and before compaction | after an answer, before compaction, at the end | never |
| Reminded to save | yes, when files changed but the task was not updated, or the last save is 30 minutes old | no | no | no | no | no |
| The assistant gets at session start | the brief | the brief, once you trust the hook | the brief; may arrive late | the brief | the brief | the brief |
| You see at session start | one line | one line | nothing | nothing | nothing | nothing |
| Tried in real sessions | yes | yes | tests only | tests only | tests only | tests only |

Do not rely on the first row alone. It looks for certain words and misses most decisions said in everyday words, and it never changes the saved next step, the blockers or a check result. Those are right only when you or the assistant save them: `ws remember`, `ws checkpoint --next "..."`, `ws check -- <test>`.

The table describes repo wiring from `ws start`. All three native plugins are
**Preview**: Claude Code needs the CLI and `ws start`, is not in Anthropic's official
directory, and is untested on Windows; Codex hooks need a trusted manual desktop
install, have no live hook proof, and provide no MCP; Cursor is fixture-tested only,
not submitted, with no verified install command. MCP plugin server roots discovery (Preview)
activates only from a client root that is an already started workspace and refuses others. See [plugin limits](ADVANCED.md#plugin-runtime-packaging-preview).

**Antigravity (agy):** `ws connect antigravity` writes project `.agents/mcp_config.json`; rules use the existing `AGENTS.md`/`GEMINI.md`. `ws start` detects `agy` or the Antigravity app, previews repo-local MCP, `.agents/hooks.json` and `GEMINI.md` wiring, and restores previous files on undo. Existing project config is preserved or staged as `.ws-new`; no global Gemini/Antigravity state is changed. Restart/trust the project, approve MCP access, then request `brief` and save decisions with `remember`/`checkpoint`. **Preview in 0.2.0:** rules, MCP, SessionStart brief and PreToolUse guard hooks via `.agents/hooks.json` are fixture-tested; MCP and hooks are not verified live, and a signed-in native session is not yet proved. Automatic capture and plugin import are not wired. Antigravity has a different hook dialect from Gemini CLI. References: [rules](https://antigravity.google/docs/rules/), [MCP config](https://antigravity.google/docs/mcp?tab=cli), [hooks](https://antigravity.google/docs/hooks/), [plugins](https://antigravity.google/docs/plugins?tab=cli).

**VS Code Local hooks:** `ws connect vscode` installs `.github/hooks/ai-dev-workspace.json` with SessionStart brief context and non-blocking Stop/PreCompact capture. `ws upgrade` updates managed commands and keeps other settings/hooks. Approve hooks in the client and select the Local harness; no user configuration is modified. The [Local reference](https://code.visualstudio.com/docs/agents/reference/hooks-reference) documents optional `transcript_path`, but not a stable transcript format. Capture accepts only the observed `copilot-agent` version-1 JSONL [Microsoft implementation](https://github.com/microsoft/vscode/blob/main/extensions/copilot/src/extension/chat/vscode-node/sessionTranscriptService.ts): conversational content and tool-use presence, excluding attachments, reasoning and tool arguments/results. Missing/unknown transcripts do nothing. This is fixture-tested, not editor-session proof. Agent Host Copilot uses the [different Copilot SDK protocol](https://code.visualstudio.com/docs/agent-customization/hooks) and is **rules plus MCP only** here.

**Two Copilot hook files:** `.github/hooks/ai-dev-workspace.json` is the shared file `ws connect vscode` writes (and `ws upgrade` maintains). `.github/hooks/ws.json` is the per-repo local file `ws start` writes for a task checkout; when the task wiring is undone, ws removes only its own entries from it and keeps yours.

“Proven” means exercised in a historical client session, not every event or version; see the [live session measurements](MEASUREMENTS.md). “Fixture-tested” means the generated config and hook input/output are checked by automated tests against saved fixtures and the client's docs, with no live session for that capability on record. “Not wired yet” means the client supports the feature but the workspace does not install it for that client yet. Captured text is always unverified and should be reviewed.

**Claude Code** – open the workspace folder. `CLAUDE.md` loads `AGENTS.md`; `.mcp.json` registers the MCP server. Claude Code asks once to approve the project MCP server; approve it (or check with `claude mcp list`). To work on code in another folder, add that folder as an additional working directory.

**Codex** – open the workspace folder; Codex reads `AGENTS.md`. For MCP tools, add to `~/.codex/config.toml`:

```toml
[mcp_servers.ai-dev-workspace]
command = "python3"
args = ["/path/to/ai-dev-workspace/mcp/server.py", "--root", "/path/to/myapp-workspace"]
```

For Cursor, Copilot and Gemini CLI, use the `ws connect` command above to write the client-specific project config. Other MCP clients can use the stdio command and arguments shown for Codex.

**Think-before-act skill (Claude Code)**:

```bash
mkdir -p ~/.claude/skills && ln -s ~/ai-dev-workspace/skills/thinkbeforeact ~/.claude/skills/thinkbeforeact
```

Start a new session; `/thinkbeforeact <request>` is then available. New skills only appear in sessions started after they are installed.

## 4. Optional: Obsidian (read the memory comfortably)

1. Install Obsidian from https://obsidian.md (free).
2. `ws pack add obsidian` (skip if you used `--pack obsidian`).
3. In Obsidian: *Open folder as vault* → choose `<workspace>/vault`.

You get links between notes, the graph view and full-text search. The assistants do not need Obsidian; it is for you.

## 5. Optional but recommended: Ollama (free local model)

Cheap mechanical jobs (log triage, extraction) can run on your machine at no token cost.

```bash
brew install ollama
ollama serve &
ollama pull qwen3.5:4b
ws pack add local-llm
python3 ~/ai-dev-workspace/packs/local-llm/summarize.py build.log
```

Without Homebrew, see https://ollama.com/download; instead of `ollama serve` you can start the Ollama app. The model above is a download of several GB, depending on the variant. Runtime RAM depends on the model and context; smaller instruct models may work, but quality varies.

The model only sees the deterministic digest, and its answer is checked against the source file.

## 6. Optional: a domain pack

`ws packs` lists them (e.g. `ios`). `ws pack add ios` adds runbooks and rules for that platform. Missing your domain? Write a pack: [PACKS.md](PACKS.md).

## Updates and feedback

The assistant can check `ws notices` at session start. `ws tools` lists optional tools; nothing installs automatically. `ws assist` offers local workspace suggestions and asks before applying. Optional routing, tool profiles and cost controls are in [Advanced settings](ADVANCED.md).

## Upgrading

For local branches without an upstream, backups and custom-hook checks, see the [existing-installation upgrade guide](UPGRADE-CHECK.md#upgrade-an-existing-installation).

Short route: `ws update` (the ws software); then in each repo `ws upgrade --dry-run`, `ws upgrade --yes` (managed private-workspace files) and `ws start` (repo wiring). Running assistant sessions and MCP servers keep the old code until you start a new session or reload MCP connections; `ws update` and `ws upgrade --yes` print this once when they really changed something.

1. `pipx upgrade ai-dev-workspace` (or `pip install -U ai-dev-workspace` in a venv install).
2. `ws upgrade` in each workspace, or in its repo; `ws upgrade --dry-run` previews it.
3. `ws start` in each repo to refresh its hooks.
4. `ws doctor` to confirm; it says `Next: ws upgrade` while the workspace is older than the kit.

## Daily loop

`ws connect claude` or `ws connect codex` never writes to your global folders by default; the project skills `/handoff`, `/pickup` and `/lesson` are already in the workspace. To also link the extra kit skills (such as `/thinkbeforeact`) globally, run it once with `--skills`: `~/.claude/skills` for Claude, `~/.agents/skills` for Codex. Existing names are kept; check the command's notice. Restart the client after connecting. With `ws` on PATH, Claude's `/handoff` saves the current task's next action, evidence and blockers, `/pickup` reads that task memory in a new session, and `/lesson` records a requested rule. In Codex, use `$handoff`, `$pickup`, and `$lesson` (or select them with `/skills`). These skills use the CLI without MCP. Init and MCP connection calls do not install global skill links.

New workspaces include Claude Code and Codex project hooks. Approve their hook definitions in the client. SessionStart injects `ws brief`; Claude Stop requests a checkpoint when a claimed task has had no save for at least 30 minutes, and asks again after later answers until it is saved. Plain `ws nudge` is read-only. Stop/PreCompact capture cue-bearing user sentences and the last assistant summary/next step after tool use, redacted and capped at 150 words per dated Captured block in Handoff only. Each session replaces its own block; existing human text, Evidence and Next action stay intact. Capture requires exactly one locally owned, unfinished claim. A short, chat-only session with no tool use normally saves nothing automatically in Claude Code or Codex; use `ws remember` to save an important decision. Claude behavior is unchanged; Codex supports chat JSONL and persisted response-item JSONL, excluding injected context by its metadata. Missing/unreadable or unsupported transcripts are skipped; of a log over 50 MB, text is taken only from the last 20 MB; the earlier part is read only to check that it is the same, unchanged session. Captured text remains unverified; use the handoff skill for precise memory. Text inside `<private>...</private>` is cut before capture, messages containing `#private` or starting with `/private` are skipped, words of them that the assistant's last answer repeats are saved as `(private)`, absolute home paths become `~/...` and the workspace root `.`, and auth headers, URL credentials and `.env`-style `*_KEY/TOKEN/SECRET/PASSWORD=` values are redacted. With `ws start --no-capture`: Nothing is saved from your chats. `ws doctor` says so too. `"capture": false` alone in `workspace.json` also turns capture off (`ws doctor` reports `disabled_by_config`), but then the first save on a new branch asks you to select a task. The same private thing said in other words is not recognized, and what an assistant saves itself with a `ws` command is not compared with your marks. In a chat with a mark, `(private)` can also stand for an ordinary word that the marked sentence uses too.

Claude Code, Codex, Cursor and Gemini CLI have documented blocking prompt hooks: `UserPromptSubmit`, `UserPromptSubmit`, `beforeSubmitPrompt` and `BeforeAgent`, respectively. `ws connect` installs the guard for prompts over 150 lines or 12 KB; it saves a redacted copy under `.ws/inbox/` and asks for a short question plus the relevant excerpt. Put `!raw` alone on the first line to bypass. See [Claude](https://code.claude.com/docs/en/hooks), [Codex](https://learn.chatgpt.com/docs/hooks), [Cursor](https://cursor.com/docs/hooks) and [Gemini CLI](https://github.com/google-gemini/gemini-cli/blob/main/docs/hooks/reference.md) hook docs.

`ws connect cursor` writes its project MCP and hook settings; sessionStart supplies context, while stop, preCompact and sessionEnd can capture the provided transcript. `ws connect gemini` writes MCP settings and lifecycle hooks in `.gemini/settings.json`; SessionStart supplies context and AfterAgent captures each turn, with PreCompress/SessionEnd as additional opportunities. Gemini supports conversation JSON and append-only JSONL with content patches/rewinds; tool results and thoughts are excluded. Cursor and Gemini are fixture-tested, but their real clients remain untested. Cursor transcripts must be enabled; its sessionStart is fire-and-forget. Gemini SessionEnd/PreCompress are best-effort, so AfterAgent also saves. Copilot gets project rules, MCP configuration and VS Code Local hooks (see above), but no kit skills. See [Cursor hooks](https://cursor.com/docs/hooks), [Gemini hooks](https://geminicli.com/docs/hooks/reference/), and [Gemini configuration](https://geminicli.com/docs/reference/configuration/).

`ws upgrade --dry-run` lists each file it would add or change in one line (`--diff` for the full diff); new hook files say which client they serve. `ws upgrade` shows that summary and asks before applying (`--yes` skips the question; no answer, meaning closed input, refuses, so scripts must pass `--yes`; if files change while the question is open it refuses and you run `ws upgrade` again). It updates recognized workspace hook commands for connected clients, adds the prompt guard while preserving unrelated handlers, and stages `.ws-new` proposals for ambiguous/unmarked hook files. Review proposed files and approve changed hooks again; disabled/untrusted hooks cannot capture or block prompts. No global config is needed for lifecycle hooks.

For Codex, trust the workspace when prompted, then use `/hooks` to review and trust the generated `.codex/hooks.json`. Changed hook definitions need review again. A fresh session receives the saved next action and asks before starting it. See the current [Codex hooks docs](https://learn.chatgpt.com/docs/hooks#review-and-trust-hooks) and [skills docs](https://learn.chatgpt.com/docs/build-skills#where-codex-loads-local-skills).

`ws brief` and MCP brief/task reads do not acquire a write lock or refresh instruction files. Session-start hooks may record optional assist usage when storage is writable; an unwritable usage record does not block memory context. Use `ws brief --refresh` explicitly when you want native instruction files updated. Codex's read-only sandbox does not grant write access merely because a command reads memory.

To try the skills without personal links, put symlinks to the kit's `skills/handoff`, `skills/pickup` and `skills/lesson` directories under a throwaway workspace's `.agents/skills/`. Run Codex from that workspace with `ws` on PATH. For headless proof, use separate `codex exec --ephemeral` calls: first `$handoff <ID>` with an exact next action, then `$pickup` without supplying that action. Review hooks interactively first; `--dangerously-bypass-hook-trust` is only for automation that has already vetted every active hook. It does not replace project trust. `WS_OFFLINE=1` disables workspace network checks, not the Codex model session.

```text
ws task find <ticket>            # or MCP find_task
ws claim <ID> --worker me
… work: ws search, ws lesson search, ws digest, /thinkbeforeact …
ws checkpoint <ID> --status <s> --next "<exact next action>"
ws lesson add "what happened → rule"      # when something went wrong
ws feedback add "..." --kind friction     # when the workspace got in the way
ws release <ID>
```
