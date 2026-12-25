# AI Dev Workspace
**Lost a decision or your next step after compaction or a new session?** Save it once with `ws`: a new session on that Git branch can start with it, and with what not to retry. If it does not, `ws brief` shows it. Local Markdown, for Claude Code and Codex.

**For you if** you switch between Claude Code and Codex, or come back to unfinished branches. **Not for you if** native resume or a `HANDOFF.md` that you keep up to date already gives you what you need. [Compare options](#compared-with). Saving makes no background model calls.

**Did your tests pass before or after the last edit?** Run them with `ws check -- <your test command>`. If files change later, `ws brief` says so:

```text
Next action: Write the refund test
First: run the last check again, the code changed since: ws check -- python3 -m unittest -q
```

`ws` compares files. Only running the test again shows whether it still passes.

[![PyPI version](https://img.shields.io/badge/pypi-v0.5.0-blue)](https://pypi.org/project/ai-dev-workspace/) [![CI](https://github.com/Alenroyfeild/ai-dev-workspace/actions/workflows/test.yml/badge.svg)](https://github.com/Alenroyfeild/ai-dev-workspace/actions) [![Python 3.9+](https://img.shields.io/badge/python-3.9+-blue.svg)](https://www.python.org/) [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE) <!-- Demo GIF -->

## Quick start
**Look first.** macOS/Linux: `uvx --from ai-dev-workspace ws demo` ([uv](https://docs.astral.sh/uv/getting-started/installation/)) or `pipx run --spec ai-dev-workspace ws demo`. Disposable example, no assistant. Windows: install below; preview in your repo: `ws start --dry-run --assistants codex`.

**1. Install and connect.** Python 3.9+ and Git. Default: [pipx](https://pipx.pypa.io/stable/how-to/install-pipx.html) (Python 3.11+).
```bash
pipx install ai-dev-workspace
```
Or uv: `uv tool install ai-dev-workspace`. Neither? macOS/Linux: `test ! -e ~/.ws && test ! -L ~/.ws && python3 -m venv ~/.ws && ~/.ws/bin/pip install ai-dev-workspace`; stop if it exists. Use `~/.ws/bin/ws` instead of `ws`. [Python-only instructions](docs/TUTORIAL.md#1-install-and-make-a-demo-repo).

`command not found: ws`? `pipx ensurepath` (uv: `uv tool update-shell`); reopen your terminal. Choose your repo path and branch.
```bash
cd path/to/your/repository &&
ws start --assistants codex
```
Claude Code: `--assistants claude`; both: `--assistants claude,codex`. Preview: `y` accepts; Enter declines. Hooks read local transcripts even with `--no-import`; the provider receives the brief ([privacy](#privacy--safety)). No automatic chat saves: set `"capture": false` in private `workspace.json` before approving hooks. **configured (CLI not found)** means that this assistant is not installed here yet; your notes work without it. Generated files stay uncommitted. Unrelated notes? Setup stops with recovery choices.

**2. Save where you stop.** Only after setup confirms your repo, explicitly save decisions and next steps:
```bash
ws remember "<your actual decision>" &&
ws checkpoint --status in_progress --next "<your actual next step>" && ws brief
```
Tests: `ws check -- <your test command>`. A test that passes sets the task to `review`: it says that the test ran, not that your work is finished. Update completed next steps.

**3. Verify recovery.** To see it work without an assistant, open a new terminal in the project and run `ws brief`. Stay on the same branch. In Codex, trust the folder, type `/hooks`, review and approve `.codex/hooks.json` entries, then reopen the session; no startup brief until approved. Ask a fresh session for the decision and next step. Missing? Run `ws brief` ([diagnosis](docs/TUTORIAL.md#4-session-2-what-the-next-assistant-sees)). [Tell us](https://github.com/Alenroyfeild/ai-dev-workspace/issues/new?template=feedback.yml) (public; no private text).

[Claude-assisted setup](#let-claude-code-set-it-up); Codex needs no Claude install. Preview: `ws start --dry-run`.

![Offline simulation, no live assistant: a decision saved under Claude Code shows up in the brief that Codex starts from (animation)](https://raw.githubusercontent.com/Alenroyfeild/ai-dev-workspace/main/docs/demo.gif)

**Three starting points:** [Start here](docs/OVERVIEW.md) · [Tutorial](docs/TUTORIAL.md) · [Concepts](docs/CONCEPTS.md).

## Everyday commands
| Command | What it does |
|---|---|
| `ws start` | Set `ws` up in this repository; shows the plan and asks first |
| `ws remember "<decision>"` | Save one decision or correction for this branch |
| `ws checkpoint --status in_progress --next "<exact next step>"` | Save status and the exact next step. Add `--note "Do not redo=<what failed, and why>"` to save what not to retry |
| `ws check -- <your test command>` | Run a test and save its result; if files change later, `ws brief` says so. `--next "<exact next step>"` before the `--` saves your next step with it |
| `ws brief` | Compact saved decisions, next action, blockers and rejected approaches; see `ws task show <ID>` for full notes (the brief names the ID) |
| `ws start --undo` | Remove the setup again; your notes are kept |
## Results

With no saved memory, a fresh Claude Code session met all six earlier decisions in 0 of 5 runs; with `ws`, in 5 of 5 (2026-10-06, synthetic repo). Against a plain Markdown handoff there is no clear win: 30 of 30 isolated paired trials passed with `ws`, 27 of 30 with the plain handoff (the interval of the difference, 0.00 to 0.23, includes 0), at 1.33x its total tokens (2026-12-09; one synthetic task, one model, one Mac).
Method, costs and limits: [handoff vs plain Markdown](docs/MEASUREMENTS.md#handoff-as-written-vs-plain-markdown-2026-12-09) · [decisions across sessions](docs/MEASUREMENTS.md#decisions-made-in-conversation-survive-into-the-next-session-2026-10-06) · [bench/README.md](bench/README.md), which also keeps the earlier runs where a plain handoff did better.

## Compatibility

| Assistant | Status | Test proof |
|---|---|---|
| Claude Code | supported, tested live on macOS | CI-tested; [live sessions](docs/MEASUREMENTS.md#claude-and-cross-assistant-runs-2026-10-09) |
| Codex | supported, tested live on macOS | CI-tested; [live sessions](docs/MEASUREMENTS.md#claude-and-cross-assistant-runs-2026-10-09) |

Cursor (now called Grok Build), Copilot (older Local sessions in VS Code), Gemini CLI (company licenses and paid API keys) and Antigravity are fixture-tested: CI checks the hook and config files `ws` writes for them, but no live session is on record yet. Linux and Windows: CI only. Tried one of them? Tell us through [How did it go?](https://github.com/Alenroyfeild/ai-dev-workspace/issues/new?template=feedback.yml), even when it worked. Details: [Experimental features](docs/EXPERIMENTAL.md) and [client verification](docs/CLIENT-VERIFICATION.md).

Other installs: [Setup guide](docs/SETUP.md).

## Let Claude Code set it up

Paste into Claude Code in your repository. Review each step and approve hooks yourself. Tested only with Claude Code.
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

[Tutorial: one task, two sessions](docs/TUTORIAL.md).

- **Switch Claude Code ↔ Codex mid-task:** save a checkpoint, then continue with a bounded brief from the saved task memory; client context can differ ([guide](docs/guides/share-memory-claude-code-codex.md)).

## Features

[Feature reference and architecture](docs/OVERVIEW.md#feature-reference) · [Experimental features and limits](docs/EXPERIMENTAL.md).

## How it works

Local Git branch task → saved Markdown → bounded brief, on demand or via reviewed startup hooks. Keep project rules in their native files; verify actual recovery in a new session. [Architecture and storage](docs/OVERVIEW.md#how-it-works).

## Compared with

| Alongside | What it gives you | What `ws` adds |
|---|---|---|
| Built-in automatic memory (Claude Code auto memory, Codex memories) | Each assistant can keep its own notes and chooses what goes in; you can read and edit them (Codex: off until you turn it on) | One brief per Git branch for both: next action, decisions, blockers and `Do not redo:`. The [native import](docs/COMMANDS.md#import-existing-memory) reads existing memory files |
| Built-in memory files (CLAUDE.md, AGENTS.md) | Rules that always hold; Claude Code and Codex can share one `AGENTS.md` | The state of one task on one branch |
| A plain HANDOFF.md | Manual notes; it did well in earlier runs ([bench/README.md](bench/README.md)) | The note of this branch when a session starts, and whether your last recorded check still counts |
| [claude-mem](https://github.com/thedotmack/claude-mem) | Records work through hooks, summarizes it with AI and makes it searchable in SQLite; it can also save a note on purpose | Markdown files you own, no background model calls for memory, next steps and dead ends per branch ([guide](docs/guides/keep-decisions-without-background-ai.md)) |

## Known limits

- **Capture is best-effort:** Explicit CLI commands (`ws remember`, `ws checkpoint`) are deterministic; automatic capture looks for cue words, misses most everyday-worded decisions and is unverified.
- **What `ws check` compares:** the files of the project. Ignored files, settings outside the project and another version of Python or of a package are not noticed; only a new run shows them.
- **Which folder may use a task:** without a task ID, `ws` picks none in a Git repository the workspace does not list (also a submodule or repository inside a connected project), in a new clone or with a broken link where `ws start` ran, on a detached HEAD, or with several claims on the branch. This prevents mix-ups; it is not access control. A repository listed by hand and never connected with `ws start` is recognised by its path alone.
- **Removed worktrees:** once a task is released, `ws start` in a new folder does not mention it. Find it with `ws task list` and read it with `ws task show <ID>`.
- **Guards are a safety net:** Pattern matching blocks common risky commands and secrets in commands or written files, but is not an unbypassable security boundary.

## Privacy & safety

- **Private by default:** Memory is stored outside checkout paths in `~/.ai-dev-workspace/<repo-name>`. Generated hooks and configs stay out of git (`.git/info/exclude`), and `ws start --undo` removes the repo wiring ([remove it](docs/TUTORIAL.md#remove-it)).
- **Redaction is best-effort:** `ws` masks known API keys, tokens, and private spans (`<private>...</private>`), but does not reliably catch names or amounts. Review previews before sharing; regex redaction does not replace secret hygiene.
- **Network checks:** Session-start notices can check GitHub releases and linked issues about once a day; set `WS_OFFLINE=1` to disable these checks.
- **What the hooks run:** only in a repo set up with `ws start`, all on your machine. Session start shows the task brief. Before compaction and at stop, they read the local session transcript for decisions (best-effort, saved as unverified) and remind you to save unrecorded work. A pasted prompt over 12 KB or 150 lines is blocked and saved redacted to `.ws/inbox/`; `!raw` alone on the first line skips this. Set `"capture": false` in `workspace.json` to turn transcript capture off. What each assistant supports: [Client parity](docs/CLIENT-PARITY.md). The MCP server runs locally over stdio.

## Experimental

[Optional tools, previews and their limits](docs/EXPERIMENTAL.md). **Updating?** Upgrade the CLI with your original install method. Then in each connected repo preview `ws upgrade --dry-run`, apply it with `ws upgrade --yes`, and run `ws start`. [Updating and checking versions](docs/UPGRADE-CHECK.md). Running assistants need a new session or reloaded MCP after changes.

## Documentation

**Start here:** [Overview](docs/OVERVIEW.md) · [Tutorial](docs/TUTORIAL.md) · [Concepts](docs/CONCEPTS.md).

**Look something up**
- Setup and examples: [Setup guide](docs/SETUP.md) · [Demo walkthrough](docs/DEMO.md) · [Cross-client guide](docs/guides/share-memory-claude-code-codex.md).
- Reference: [CLI commands](docs/COMMANDS.md) · [Packs catalog](docs/PACKS.md) · [Skills distribution](docs/SKILLS.md) · [MCP server](docs/MCP.md) · [Advanced usage](docs/ADVANCED.md) · [Windows support](docs/WINDOWS.md).
- Specific problems: [Claude Code forgot what we decided after /compact](docs/guides/claude-code-forgot-after-compact.md) · [Keep decisions without background AI](docs/guides/keep-decisions-without-background-ai.md) · [Stop retrying dead ends](docs/guides/stop-retrying-failed-approaches.md) · [Keep the next step through compaction](docs/guides/keep-the-next-step-through-compaction.md) · [Ten habits for clear briefs](docs/guides/get-better-results-with-fewer-tokens.md).

**For contributors**
- [Architecture](docs/ARCHITECTURE.md) · [Benchmark measurements](docs/MEASUREMENTS.md) · [Client verification](docs/CLIENT-VERIFICATION.md) · [Roadmap](docs/ROADMAP.md).

## Status & contributing

`ai-dev-workspace` is pre-1.0 (v0.5.0 on PyPI). We publish reproducible results, even when `ws` does not win ([principles](docs/PRINCIPLES.md)). [Roadmap](docs/ROADMAP.md) and [changelog](CHANGELOG.md).

Bugs: [Something broke](https://github.com/Alenroyfeild/ai-dev-workspace/issues/new?template=bug.yml). Feedback: [How did it go?](https://github.com/Alenroyfeild/ai-dev-workspace/issues/new?template=feedback.yml). Contributions: [CONTRIBUTING.md](CONTRIBUTING.md). If `ws` saved you from re-explaining a task, a star helps other developers find it.

Released under the [MIT License](LICENSE). <!-- mcp-name: io.github.Alenroyfeild/ai-dev-workspace mcp-name: io.github.alenroyfeild/ai-dev-workspace -->
