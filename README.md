# AI Dev Workspace
**Lost a decision or your next step after compaction or a new session?** Save it once with `ws`: a new session on that Git branch can start with it, and with what not to retry. If it does not, `ws brief` shows it. Local Markdown, for Claude Code and Codex.

Saving makes no background model calls. It also helps with switching assistants and usage limits. If native resume or a maintained `HANDOFF.md` already works for you, keep doing that. [Compare options](#compared-with).

[![PyPI version](https://img.shields.io/badge/pypi-v0.5.0-blue)](https://pypi.org/project/ai-dev-workspace/) [![CI](https://github.com/Alenroyfeild/ai-dev-workspace/actions/workflows/test.yml/badge.svg)](https://github.com/Alenroyfeild/ai-dev-workspace/actions) [![Python 3.9+](https://img.shields.io/badge/python-3.9+-blue.svg)](https://www.python.org/) [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE) <!-- Demo GIF -->

## Quick start
**1. Set it up in your own repository.** You need Python 3.9+ and Git. Install it once, in one of these ways: [pipx](https://pipx.pypa.io/stable/how-to/install-pipx.html), `uv tool install ai-dev-workspace` or [Python alone](docs/TUTORIAL.md#1-install-and-make-a-demo-repo):
```bash
pipx install ai-dev-workspace
```
`command not found: ws`? Run `pipx ensurepath` (uv: `uv tool update-shell`) and open a new terminal. Put your own path below; any folder of the repository works. `ws start` lists the files it will write in your repository for Claude Code and Codex, counts those in the private folder, and asks; Enter declines. Only one of them? Add `--assistants claude` or `--assistants codex`. The files stay out of your commits. The hooks also read local session transcripts, even with `--no-import`, and your assistant's provider receives the brief ([privacy](#privacy--safety)). If the path is wrong or setup fails, stop.
```bash
cd path/to/your/repository &&
ws start
```
**2. Save where you stop.** Only after setup confirms the intended repository, type this yourself (a chat that is already open may not be carried over): a decision you made, and in `--next` where you stopped and what comes next. `ws brief` shows what is saved for the next session:
```bash
ws remember "<your actual decision>" &&
ws checkpoint --status in_progress --next "<your actual next step>" && ws brief
```
**3. Open a fresh session** of your assistant on the same branch and ask what was decided and what comes next. **In Codex, trust the folder, type `/hooks`, approve the entries from `.codex/hooks.json` and open a new session:** until then nothing loads by itself. Trust only reviewed hooks. Answer missing? Run `ws brief`, share only the relevant lines and see the [startup diagnosis](docs/TUTORIAL.md#4-session-2-what-the-next-assistant-sees). **Did your first restart bring your notes back?** [Tell us](https://github.com/Alenroyfeild/ai-dev-workspace/issues/new?template=feedback.yml) in one sentence, also if it worked. The form is public: no private names, no session text.

**Rather let Claude Code do it?** [Paste this text](#let-claude-code-set-it-up); it asks before it writes. **Only want to look first?** On macOS or Linux, with [uv](https://docs.astral.sh/uv/getting-started/installation/), this saves an example, reads it back and removes it. No permanent install, no assistant starts. With pipx it is `pipx run --spec ai-dev-workspace ws demo`:
```bash
uvx --from ai-dev-workspace ws demo
```
![Offline simulation, no live assistant: a decision saved under Claude Code shows up in the brief that Codex starts from (animation)](https://raw.githubusercontent.com/Alenroyfeild/ai-dev-workspace/main/docs/demo.gif)

`ws start --dry-run` only shows the plan, `--no-import` leaves your existing memory files alone, `WS_OFFLINE=1` stops the network checks.
More: [Tutorial](docs/TUTORIAL.md) · [CLI commands](docs/COMMANDS.md) · [Advanced usage](docs/ADVANCED.md).

## Everyday commands

| Command | What it does |
|---|---|
| `ws start` | Connect this repo to private memory outside the checkout; previews first |
| `ws remember "<decision>"` | Save one decision or correction in your claimed task |
| `ws checkpoint --status in_progress --next "<exact next step>"` | Save status and the exact next step |
| `ws check -- <your test command>` | Run a test and save its result; if files change later, `ws brief` says so. Needs a saved next step |
| `ws brief` | Print the saved decisions, next action, blockers and `Do not redo:` on demand |
| `ws start --undo` | Remove the repo wiring again; private memory is kept |

## Results

An agent resuming from the `ws` handoff passed 30 of 30 isolated paired trials, against 27 of 30 for a plain Markdown handoff (the pass-difference interval, 0.00 to 0.23, includes 0, so not a clear win), at 1.33x its total tokens (2026-12-09; one synthetic task, one model, one Mac). With no saved memory, a fresh Claude Code session met all six earlier decisions in 0 of 5 runs; with `ws`, in 5 of 5 (2026-10-06, synthetic repo).
Method, costs and limits: [handoff vs plain Markdown](docs/MEASUREMENTS.md#handoff-as-written-vs-plain-markdown-2026-12-09) · [decisions across sessions](docs/MEASUREMENTS.md#decisions-made-in-conversation-survive-into-the-next-session-2026-10-06) · [bench/README.md](bench/README.md), which also keeps the earlier runs where a plain handoff did better.

## Compatibility

| Assistant | Status | Test proof |
|---|---|---|
| Claude Code | supported, tested live on macOS | CI-tested; [live sessions](docs/MEASUREMENTS.md#claude-and-cross-assistant-runs-2026-10-09) |
| Codex | supported, tested live on macOS | CI-tested; [live sessions](docs/MEASUREMENTS.md#claude-and-cross-assistant-runs-2026-10-09) |

Cursor, Copilot (older Local sessions in VS Code), Gemini CLI (company licenses and paid API keys) and Antigravity are fixture-tested: CI checks the hook and config files `ws` writes for them, but no live session is on record yet. Linux and Windows: CI only. Tried one of them? Tell us through [How did it go?](https://github.com/Alenroyfeild/ai-dev-workspace/issues/new?template=feedback.yml), even when it worked. Details: [Experimental features](docs/EXPERIMENTAL.md) and [client verification](docs/CLIENT-VERIFICATION.md).

Other installs: [Setup guide](docs/SETUP.md).

## Let Claude Code set it up

Open Claude Code in your repository and paste this. It shows the plan and waits for your yes before it installs or writes; the approval of hooks and permissions stays with you. Tried with Claude Code only.
```text
Set up ws (the PyPI package ai-dev-workspace) in this repository. It saves my decisions and my next step for a new session. Keep this order, and do not go on without my yes:
1. Run `ws --version`. If it is missing, show me `pipx install ai-dev-workspace` and wait for my yes before you run it.
2. Run `ws start --dry-run --no-import`. Tell me the repository, the files it would write and the private folder, and that its hooks read local session transcripts. Then wait for my yes.
3. Only after that yes run `ws start --yes --no-import`. After a no, change nothing.
4. Ask me for one decision and my next step. Save my words with `ws remember "..."` and `ws checkpoint --status in_progress --next "..."`, then show me `ws brief`.
5. Tell me to open a new session in this folder and to ask it what was decided. Never approve hooks or permissions for me.
```

## Plugin and videos

[Client installs and plugin previews](docs/INSTALL-BY-CLIENT.md) · [Two unfinished branches in 25 seconds (video)](https://youtu.be/-ARPb5tfL9I) · [Video lessons (published editions)](docs/video/README.md#watch-published-videos). The plugin route still needs the CLI and repo setup; it is not an official directory approval.

## Example

Illustration of the same exercise after verified recovery (not a live assistant recording):

```text
Session 1 — You: “Use the retry wrapper, not raw requests. Save that decision.”
You: “Add the retry test next, then stop.”

Session 2 — You: “What did we decide, and which test comes next?”
Assistant: “The saved note says use the retry wrapper and add the retry test.”
```

- **Switch Claude Code ↔ Codex mid-task:** save a checkpoint, then continue with a bounded brief from the saved task memory; client context can differ ([guide](docs/guides/share-memory-claude-code-codex.md)).

## Features

[Feature reference and architecture](docs/OVERVIEW.md#feature-reference) · [Experimental features and limits](docs/EXPERIMENTAL.md). Keep the simple handoff first.

## How it works

Local Git branch task → saved Markdown → bounded brief, on demand or via reviewed startup hooks. Keep project rules in their native files; verify actual recovery in a new session. [Architecture and storage](docs/OVERVIEW.md#how-it-works).

## Compared with

| Alongside | What it gives you | What `ws` adds |
|---|---|---|
| Built-in automatic memory (Claude Code auto memory, Codex memories) | Each assistant keeps its own notes and chooses what goes in | One brief per Git branch for both: next action, decisions, blockers and `Do not redo:`. The [native import](docs/COMMANDS.md#import-existing-memory) reads existing memory files |
| Built-in memory files (CLAUDE.md, AGENTS.md) | Plain instructions per assistant | Cross-assistant handoffs, active task state and `Do not redo:` constraints |
| A plain HANDOFF.md | Manual notes; it did well in earlier runs ([bench/README.md](bench/README.md)) | Cross-assistant automation, structured brief injection and staleness warnings |
| [claude-mem](https://github.com/thedotmack/claude-mem) | Captures tool use through hooks and compresses it with AI into SQLite + vector search, with no explicit commands | Explicit Markdown you own, no background model calls for memory, durable handoffs with next steps and dead ends ([guide](docs/guides/keep-decisions-without-background-ai.md)) |
| When to skip `ws` | A HANDOFF.md you reliably keep, or one assistant's own memory, may be enough if you switch assistants or sessions rarely | The measured gain over plain Markdown is not clear: the pass-difference interval includes 0, at 1.33x the tokens ([measurements](docs/MEASUREMENTS.md#handoff-as-written-vs-plain-markdown-2026-12-09)). `ws` earns its place when the handoff keeps getting skipped or stale |

## Known limits

- **Capture is best-effort:** Explicit CLI commands (`ws remember`, `ws checkpoint`) are deterministic; automatic capture looks for cue words, misses most everyday-worded decisions and is unverified.
- **Which folder may use a task:** without a task ID, `ws` picks none in a Git repository the workspace does not list, in a new clone or with a broken link where `ws start` ran, on a detached HEAD, or with several claims on the branch. This prevents mix-ups; it is not access control. A repository listed by hand and never connected with `ws start` is recognised by its path alone.
- **Removed worktrees:** once a task is released, `ws start` in a new folder does not mention it. Find it with `ws task list` and read it with `ws task show <ID>`.
- **Guards are a safety net:** Pattern matching blocks common risky commands and secrets in commands or written files, but is not an unbypassable security boundary.

## Privacy & safety

- **Private by default:** Memory is stored outside checkout paths in `~/.ai-dev-workspace/<repo-name>`. Generated hooks and configs stay out of git (`.git/info/exclude`), and `ws start --undo` removes the repo wiring ([remove it](docs/TUTORIAL.md#remove-it)).
- **Redaction is best-effort:** `ws` masks known API keys, tokens, and private spans (`<private>...</private>`), but does not reliably catch names or amounts. Review previews before sharing; regex redaction does not replace secret hygiene.
- **Network checks:** Session-start notices can check GitHub releases and linked issues about once a day; set `WS_OFFLINE=1` to disable these checks.
- **What the hooks run:** only in a repo set up with `ws start`, all on your machine. Session start shows the task brief. Before compaction and at stop, they read the local session transcript for decisions (best-effort, saved as unverified) and remind you to save unrecorded work. A pasted prompt over 12 KB or 150 lines is blocked and saved redacted to `.ws/inbox/`; `!raw` alone on the first line skips this. Set `"capture": false` in `workspace.json` to turn transcript capture off. What each assistant supports: [Client parity](docs/CLIENT-PARITY.md). The MCP server runs locally over stdio.

## Experimental

[Optional tools, previews and their limits](docs/EXPERIMENTAL.md). **Updating?** Upgrade the CLI with your original install method, preview `ws upgrade --dry-run` and approve, then refresh each connected repo with `ws start`. [Updating and checking versions](docs/UPGRADE-CHECK.md). Running assistants need a new session or reloaded MCP after changes.

## Coming next

Not available yet: one plugin manifest shared by all assistants (PLG3) and an MCP server inside the Codex plugin (PLG5). Both are parked; see the [roadmap](docs/ROADMAP.md) and [why](docs/INSTALL-BY-CLIENT.md#parked-plugin-experiments).

## Documentation

- **Start:** [Tutorial](docs/TUTORIAL.md) · [Setup guide](docs/SETUP.md) · [Demo walkthrough](docs/DEMO.md) · [Cross-client guide](docs/guides/share-memory-claude-code-codex.md)
- **Use:** [CLI commands](docs/COMMANDS.md) · [Packs catalog](docs/PACKS.md) · [Skills distribution](docs/SKILLS.md) · [MCP server](docs/MCP.md) · [Advanced usage](docs/ADVANCED.md)
- **Guides:** [Claude Code forgot what we decided after /compact](docs/guides/claude-code-forgot-after-compact.md) · [Keep decisions without background AI](docs/guides/keep-decisions-without-background-ai.md) · [Stop retrying dead ends](docs/guides/stop-retrying-failed-approaches.md) · [Keep the next step through compaction](docs/guides/keep-the-next-step-through-compaction.md) · [Ten habits for clear briefs](docs/guides/get-better-results-with-fewer-tokens.md)
- **Reference:** [Overview](docs/OVERVIEW.md) · [Architecture](docs/ARCHITECTURE.md) · [Benchmark measurements](docs/MEASUREMENTS.md) · [Client verification](docs/CLIENT-VERIFICATION.md) · [Windows support](docs/WINDOWS.md) · [Roadmap](docs/ROADMAP.md)

## Status & contributing

`ai-dev-workspace` is pre-1.0 (v0.5.0 on PyPI). The results above link to reproducible runs, and results are published even when `ws` does not win ([principles](docs/PRINCIPLES.md)). Planned work is in the [Roadmap](docs/ROADMAP.md) and the [changelog](CHANGELOG.md).

Bugs: [Something broke](https://github.com/Alenroyfeild/ai-dev-workspace/issues/new?template=bug.yml). Tried it, it worked, or something confused you: [How did it go?](https://github.com/Alenroyfeild/ai-dev-workspace/issues/new?template=feedback.yml). Code and docs changes through [CONTRIBUTING.md](CONTRIBUTING.md). If `ws` saved you from re-explaining a task, a star helps other developers find it.

Released under the [MIT License](LICENSE). <!-- mcp-name: io.github.Alenroyfeild/ai-dev-workspace mcp-name: io.github.alenroyfeild/ai-dev-workspace -->
