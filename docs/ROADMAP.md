# Roadmap

The pre-1.0 tool is usable for personal session memory and consent-based team sharing.
Compatibility claims stay limited to tested behavior; see the [client table](CLIENT-VERIFICATION.md).

## 0.7.0 (in release candidate)

See [the 0.7.0 changelog](../CHANGELOG.md#070-unreleased) for the full release and its limits.

- [x] `ws check --try` saves each measured try, and `ws task tries` lists which were kept, undone or failed.
- [x] `ws remember` and `ws validate` name decisions that contradict each other, `ws validate` also one that tells to use a file which is gone. So do the brief and `ws resume` when they have room.
- [x] Of a long output, `ws check` shows an assistant the start, the lines that may name a failure and the end; a log keeps the rest.
- [x] After a README edit alone, the brief names the document, so a code change can be told apart.
- [x] `--note "Do not redo: ..."` with a colon is saved too.
- [x] `ws run import codeburn` reads the export of CodeBurn 0.9.28 and later.

## 0.6.0 (released)

See [the 0.6.0 changelog](../CHANGELOG.md#060-2026-12-29) for the full release and its limits.

- [x] On a new branch without a saved decision, the brief, `ws resume` and session start show decisions of the branch it came from.
- [x] `ws remember --replaces` can replace a rejected approach, and a likely correction gets a hint.
- [x] `ws start --no-capture` saves nothing from your chats.
- [x] `ws brief` says when a test result or the next step may be out of date.
- [x] `ws task list --unfinished` lists open tasks, and `ws pr-notes --recorded-check` adds the last recorded check.
- [x] A line that you mark private by hand is left out by the brief, by search and by the other commands that print notes.
- [x] Notes are kept and shown right with renamed or reused branches, removed worktrees, a new `.git` and several projects in one notes folder.
- [x] Search finds words in Telugu, Hindi, Tamil, Chinese, Japanese and Korean.
- [x] In a terminal `ws remember`, `ws checkpoint` and `ws search` answer in short plain lines.
- [x] Saving waits longer while another session works, and says so in the terminal.
- [x] Everyday errors and mistyped commands say what to type, and `ws status` can say that another assistant has a newer brief.
- [x] The quick start, tutorial and help are shorter, and `docs/HANDOFF-COMPARISON.md` says when a plain handoff file is enough.

## 0.5.0 (released)

See [the 0.5.0 changelog](../CHANGELOG.md#050-2026-12-26) for the full release and its limits.

- [x] The README has a text to paste into Claude Code, which then sets `ws` up and asks before it writes.
- [x] The line at session start goes by the newest `ws check`, as the brief and `ws resume` do, and after a failure all three say whether the last pass still matches your files; `ws recap`, and `ws needs-you` for the tasks it lists, name a check that failed or is older than the code.
- [x] A failed test is history, not a rejected approach: it no longer stands under `Do not redo`.
- [x] `ws check` keeps a next step that you saved in another terminal while it ran, and names the step that a save replaces (`replaced_next`).
- [x] The line at session start in Claude Code and Codex now also says whether the last check still counts, and `Memory NOT loaded:` when saved notes could not be read.
- [x] When the tested code changes, the brief names your last `ws check` command as the first step.
- [x] `ws start` shows a shorter plan before its question; `--diff` adds the changed lines.
- [x] When the notes in a folder may be from another project (they name commits and none of them is in this repository), `ws start` stops, leaves them as they are and prints how to go on.
- [x] A check that failed stays named until the same command, or one that covers it, passes; `ws check` records a result also when no next step is saved.
- [x] A separate Git repository inside a connected project no longer shows or changes the notes of the outer one.
- [x] After you rename or move a project, `ws start` in its new place connects its notes again.
- [x] The hooks and the tool server keep working when pipx or `uv tool` rebuilds the environment of `ws` with another Python version. Run `ws start` once in each project after the update; Codex then asks you to approve the changed hooks.
- [x] A newest decision of up to 60 words (500 characters) stands whole in the brief; `ws remember`, `ws checkpoint` and `ws check --next` say when what you saved does not fit whole.
- [x] When the notes are older than 14 days, the start line, `ws brief` and `ws resume` say how old they are.
- [x] `uvx ai-dev-workspace demo` and `pipx run ai-dev-workspace demo` run the offline demo.

## 0.4.2 (released)

See [the 0.4.2 changelog](../CHANGELOG.md#042-2026-12-23) for the full release and its limits.

- [x] Without a task ID, a task is picked only where the repository is clear.
- [x] Git worktrees of one repository share one private workspace.
- [x] `ws status` and `ws doctor` show when a session hook last handed over the brief.
- [x] `ws status --versions` reports local versions, and `ws doctor` shows observed Claude hook settings.
- [x] Three short guides: worktrees, AGENTS.md and CLAUDE.md, and moving a half-done task.
- [x] `ws start` no longer hides `AGENTS.md`; setup, repair and undo are safer.
- [x] The Claude Code hooks on Windows are written so they also start without Git Bash.

## 0.4.1 (released)

See [the 0.4.1 changelog](../CHANGELOG.md#041-2026-12-22) for the full release and its limits.

- [x] The tutorial runs in a fresh temporary folder instead of an existing one.
- [x] The tutorial's first step and two guides' try-it blocks clear inherited `GIT_` variables and `WS_ROOT` and stop unless Git is using the new demo repo.
- [x] The guides and the framework example stop if a temp folder cannot be made.
- [x] The no-pipx install stops without changing anything if `~/.ws` already exists.
- [x] The tutorial explains the `configured (CLI not found)` report.
- [x] Windows workspace readers retry while another `ws` process saves.
- [x] The first `ws check` with no claimed task shows a retry command that works.
- [x] `ws start` explains how to retry when the default workspace folder belongs to something else.
- [x] Clearer README, plugin and package copy, plus an [install-by-client guide](INSTALL-BY-CLIENT.md).

## 0.4.0 (released)

See [the 0.4.0 changelog](../CHANGELOG.md#040-2026-12-21) for the full release and its limits.

- [x] Saved check evidence: `ws check` records what passed, the brief and `ws resume` say whether it is still current, and `ws check --tail N` keeps long output short.
- [x] `ws lesson suggest` proposes lessons from repeated dead ends, duplicates and stale paths without saving anything.
- [x] The guards pack now also guards Codex (rules file) and Gemini CLI (`BeforeTool` hook).
- [x] `status_aliases` for vaults with their own status words, and a `ws validate` warning for outdated model ids.
- [x] Client documentation: parity table, other clients, cost settings, long output and long runs.

## 0.3.0 (released)

See [the 0.3.0 changelog](../CHANGELOG.md#030-2026-12-12) for the full release and its limits.

- [x] `--resume PARTIAL.json` for paired rollout runs, so a cohort stopped by a usage limit continues without rerunning scored trials.
- [x] Keep long-lived memory readable: the brief keeps whole sentences, newest first, with a count of what it left out and a way to open each older item.
- [x] Standing instructions that always reach the next session, separate from one task's log: `ws lesson add "<rule>" --always`, plus user rules that follow you across workspaces.
- [x] A human "start here" page generated from memory (standing rules, current facts, open questions, next actions): `ws task show <ID> --start-here`.
- [x] Upgrades say which repos still run older wiring and the exact command to refresh them; `ws start` keeps hooks and config entries you changed, and previews the real diff.
- [x] Imported vaults: accept common status spellings (`ws task fix-status`) and relative wikilinks.

## 0.2.0 (released)

See [the 0.2.0 changelog](../CHANGELOG.md#020-2026-11-20) for the full release and its limits.

- Adds update checks and upgrade diagnostics (Experimental).
- Adds confirmed deletion of a repo's private workspace, refusing shared workspaces and symlinks.
- Preserves saved handoff Markdown within the brief budget and shows task status.
- Hardens guards, feedback redaction and recall privacy checks.
- Records that automatic transcript capture is not reliable; save important facts with `ws checkpoint` and `ws remember`.

## Previously available

- [x] Install from PyPI with `pipx install ai-dev-workspace` (see [Setup](SETUP.md)).
- [x] Keep tasks, decisions, lessons and handoff notes in Markdown you control.
- [x] Start, checkpoint, search and pick up work across sessions.
- [x] Connect Claude Code and Codex in one step (`ws start`); capture decisions from both clients' transcripts as unverified notes.
- [x] Share selected team knowledge after reviewing each preview, or read it from a linked synced folder (read-only).
- [x] Use local packs, workspace upgrades, codebase maps and permission-based assist.
- [x] Route and delegate read-only work with a disposable-workspace self-test.
- [x] Publish measured session-memory results with method and limits in [MEASUREMENTS.md](MEASUREMENTS.md).
- [x] Print a task's decisions and checks as a PR description, including tried-and-rejected approaches (`ws pr-notes`) and a weekly recap (`ws recap`).
- [x] Pull approved team notes automatically at session start, after consent.
- [x] Start lighter: 7 core MCP tools listed by default.
- [x] Refresh repo setup after an upgrade (`ws start` again), keeping your edits.
- [x] Warn in the brief when files named in the next action changed since the checkpoint, or the code was rolled back past it.
- [x] Carry dead ends into the brief (`Do not redo:`, from the task's Do not redo and Failures), and warn when saved memory names deleted or renamed files or uncommitted edits that were reset away.
- [x] Opt-in `guards` (blocks risky shell commands, secrets and skipped tests; `WS_GUARDS=off`) and advisory `discipline` hook packs for Claude Code and Codex.
- [x] Score a repo's AI assistant setup with `ws audit`, and try remembered decisions offline with `ws demo`.
- [x] **Claude Code Plugin** (Preview): install from this repo's marketplace (see [Advanced](ADVANCED.md#claude-code-plugin-preview)).
- [x] **Codex Plugin** (Preview): `.codex-plugin/plugin.json` and `hooks/codex-hooks.json` (see [Advanced](ADVANCED.md#codex-plugin-preview)).
- [x] **Cursor Plugin** (Preview): `.cursor-plugin/plugin.json`, `hooks/cursor-hooks.json`, and generated rules `.mdc` (see [Advanced](ADVANCED.md#cursor-plugin-preview)).
- [x] **Worker Provider Fallback** (Preview): for `ws delegate --run`, retries the next declared headless provider if a CLI errors, times out, or returns a quota rejection.
- [x] **OpenAI-Compatible Gateway Provider** (Preview): configure an OpenAI-compatible `base_url` provider for read-only delegation (see [Advanced](ADVANCED.md#openai-compatible-gateway-preview)).
- [x] **Compact MCP Recall**: MCP `search_vault` returns compact IDs, titles, and dates first; pass a selected ID as `detail` for full bounded content without enlarging the seven-tool core catalog (see [Advanced](ADVANCED.md#compact-mcp-recall)).
- [x] **Lesson Promotion Drafts**: `ws lesson promote <id>` suggests explicit, inactive rule drafts from repeated lessons or dead ends without altering active project rules (see [Advanced](ADVANCED.md#draft-a-rule-from-repeated-lessons)).
- [x] **Lesson Review**: `ws lesson review [--days N]` lists old lesson date stamps for manual review without changing or deleting saved lessons.
- [x] **Opt-in Behavior Pack**: `ws pack add behavior` installs concise cross-client engineering guidelines (think first, minimal changes, surgical edits, verify work) into `AGENTS.md`; cleanly removable with `ws pack remove behavior` (see [Packs](PACKS.md#behavior-guidelines)).
- [x] **Opt-in Digest Pack** (Preview): advertises `digest_file` over MCP and emits an advisory size hint for tool outputs exceeding 40 KB (see [Packs](PACKS.md#optional-digest-advice)).
- [x] **Antigravity Session Hooks** (Preview): configures `.agents/hooks.json` with `SessionStart` brief injection and `PreToolUse` safety guards (see [Client Verification](CLIENT-VERIFICATION.md)).
- [x] **claude-mem Import** (Preview): `ws import claude-mem --db <file> --project <name>` previews checkpointed claude-mem SQLite copies read-only with safety allowlists and caps (see [Advanced](ADVANCED.md#import-a-claude-mem-copy)).
- [x] **MCP Client Roots Discovery** (Preview): MCP plugin servers can discover a ws-started repository from client roots while remaining inactive for unlinked or invalid roots (see [Advanced](ADVANCED.md#plugin-runtime-packaging-preview)).
- [x] **Codex SessionStart Catch-up** (Preview): recovers changed transcript content for the locally claimed task, including resumed turns without a callback; unsafe and ambiguous transcript sources are skipped (see [Advanced](ADVANCED.md#codex-sessionstart-catch-up)).
- [x] **Update and Upgrade Route**: `ws update --check` reports the installation type, local Git state and manual choices without changing anything; `ws upgrade` prints a migration result block; `ws doctor` flags half-migrated stores; `ws update` and `ws upgrade --yes` say that running sessions need a reload (see [Setup](SETUP.md)).
- [x] **Delete Private Memory**: `ws start --undo --delete-memory` previews and, after confirmation, removes the recorded private workspace; plain undo still keeps memory (see [Repo start](REPO-START.md)).
- [x] **Next Task Claim** (Experimental): `ws task next` selects and claims the next eligible task atomically, also over MCP.
- [x] **Plugin listing metadata**: marketplace metadata and logos for the Claude Code, Codex and Cursor plugins and `server.json`.
- [x] **Release Surface Check**: `scripts/release-verify` compares the published release surfaces for one version and reports stale entries.

## Next (toward 1.0)

From the first weeks of real daily use (a long-lived non-code workspace and an imported vault):

- [ ] Five outside users on their own repos for a week, and a recorded fresh install on Linux.
- [ ] Test Cursor, Copilot and Gemini CLI in live client sessions.
- [ ] Add automatic decision capture only where another client exposes a suitable transcript or equivalent.

## Later, if users need it

- [ ] Consider write-capable assistant workers only after the isolation checks pass.
- [ ] Add analytics or vector search only if current notes and search do not meet real needs.

## Not planned

- A hosted service or database. The workspace stays centered on local files and small tools.
