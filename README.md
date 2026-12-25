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
Already have a Git repository? Skip the demo. **Optional demo (macOS/Linux):** `uvx --from ai-dev-workspace ws demo` ([uv](https://docs.astral.sh/uv/getting-started/installation/)) or `pipx run --spec ai-dev-workspace ws demo`. Disposable example, no assistant or permanent install.

**1. Set up your repository.** Python 3.9+ and Git. Install with [pipx](https://pipx.pypa.io/stable/how-to/install-pipx.html) (Python 3.11+), or if uv is installed use `uv tool install ai-dev-workspace`; neither? [Python alone](docs/TUTORIAL.md#1-install-and-make-a-demo-repo):
```bash
pipx install ai-dev-workspace
```
`command not found: ws`? Run `pipx ensurepath` (uv: `uv tool update-shell`) and reopen the terminal. `ws start` connects Claude Code and Codex, and one of them is enough; to connect only one, add `--assistants claude` or `--assistants codex`. Replace `path/to/your/repository` with your actual project folder (quote spaces), or run just the second line in its terminal. Review the repo and the assistants in the preview; Enter declines (preview only: `ws start --dry-run`). Hooks read local transcripts even with `--no-import`; the provider receives the brief ([privacy](#privacy--safety)).
```bash
cd path/to/your/repository &&
ws start
```
Look for `Set up:` or `Already set up:` for your repo and assistants. `Codex: setup saved; verify in a fresh Codex session.` is not proof of delivery. Manual saves work before hook approval. **configured (CLI not found)** means that this assistant is not installed here yet; your notes work without it. If notes look unrelated, setup stops and prints its options. Generated files stay out of commits.

**2. Save where you stop.** Only after setup confirms the intended repository, replace both quoted placeholders with your actual decision and next action:
```bash
ws remember "<your actual decision>" &&
ws checkpoint --status in_progress --next "<your actual next step>" && ws brief
```
Check both facts in `ws brief`; branch `feature/refunds` may use task ID `feature-refunds`. Run `ws check -- <your test command>`. A test that passes sets the task to `review`: it says that the test ran, not that your work is finished. Update the next step when it changes.

**3. Verify recovery.** To see it work without an assistant, open a new terminal in the project and run `ws brief`. Use it too when an assistant does not show your notes ([diagnosis](docs/TUTORIAL.md#4-session-2-what-the-next-assistant-sees)); this does not prove automatic recovery. In your assistant, ask for your decision and next step:
- **Claude Code:** trust the folder and its local hooks when asked, then open a new session. It can also [do the setup for you](#let-claude-code-set-it-up).
- **Codex:** trust the folder, type `/hooks`, review and approve `.codex/hooks.json` entries; reopen Codex. Until approved, the Codex startup hook does not deliver the brief.

![Offline simulation, no live assistant: a decision saved under Claude Code shows up in the brief that Codex starts from (animation)](https://raw.githubusercontent.com/Alenroyfeild/ai-dev-workspace/main/docs/demo.gif)

More: [Tutorial](docs/TUTORIAL.md) · [CLI commands](docs/COMMANDS.md) · [Advanced usage](docs/ADVANCED.md) · [Tell us](https://github.com/Alenroyfeild/ai-dev-workspace/issues/new?template=feedback.yml) how it went (public form; no private names or session text).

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

Cursor (Grok Build), Copilot (older VS Code Local sessions), Gemini CLI (company licenses/paid API keys) and Antigravity: fixture-tested hook/config files, no live sessions on record. Linux and Windows: CI only. [Feedback](https://github.com/Alenroyfeild/ai-dev-workspace/issues/new?template=feedback.yml) · [Experimental features](docs/EXPERIMENTAL.md) · [Client verification](docs/CLIENT-VERIFICATION.md).

Other installs: [Setup guide](docs/SETUP.md).

## Let Claude Code set it up

Optional: paste into Claude Code in your repo (tested with Claude only). Review each step and approve hooks yourself.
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

Git branch task → local Markdown → bounded brief on demand or via reviewed hooks. Keep native project rules; verify fresh-session recovery. [Architecture and storage](docs/OVERVIEW.md#how-it-works).

## Compared with

| Alongside | What it gives you | What `ws` adds |
|---|---|---|
| Built-in automatic memory (Claude Code auto memory, Codex memories) | Assistant-specific editable notes (Codex: off until enabled) | One branch brief: next action, decisions, blockers, `Do not redo:`. [Import existing memory](docs/COMMANDS.md#import-existing-memory) |
| Built-in memory files (CLAUDE.md, AGENTS.md) | Shared project rules (including `AGENTS.md`) | The state of one task on one branch |
| A plain HANDOFF.md | Manual notes; it did well in earlier runs ([bench/README.md](bench/README.md)) | The brief of this branch, and whether your last recorded check still counts |
| [claude-mem](https://github.com/thedotmack/claude-mem) | Hook-based AI summaries, searchable SQLite, intentional notes | Your Markdown, no background memory model calls, branch next steps and dead ends ([guide](docs/guides/keep-decisions-without-background-ai.md)) |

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

- **Start:** [Tutorial](docs/TUTORIAL.md) · [Setup guide](docs/SETUP.md) · [Demo walkthrough](docs/DEMO.md) · [Cross-client guide](docs/guides/share-memory-claude-code-codex.md)
- **Use:** [CLI commands](docs/COMMANDS.md) · [Packs catalog](docs/PACKS.md) · [Skills distribution](docs/SKILLS.md) · [MCP server](docs/MCP.md) · [Advanced usage](docs/ADVANCED.md)
- **Guides:** [Claude Code forgot what we decided after /compact](docs/guides/claude-code-forgot-after-compact.md) · [Keep decisions without background AI](docs/guides/keep-decisions-without-background-ai.md) · [Stop retrying dead ends](docs/guides/stop-retrying-failed-approaches.md) · [Keep the next step through compaction](docs/guides/keep-the-next-step-through-compaction.md) · [Ten habits for clear briefs](docs/guides/get-better-results-with-fewer-tokens.md)
- **Reference:** [Overview](docs/OVERVIEW.md) · [Architecture](docs/ARCHITECTURE.md) · [Benchmark measurements](docs/MEASUREMENTS.md) · [Client verification](docs/CLIENT-VERIFICATION.md) · [Windows support](docs/WINDOWS.md) · [Roadmap](docs/ROADMAP.md)

## Status & contributing

Pre-1.0 (v0.5.0 on PyPI). Reproducible results, even when `ws` does not win ([principles](docs/PRINCIPLES.md)). [Roadmap](docs/ROADMAP.md) · [Changelog](CHANGELOG.md).

Bugs: [Something broke](https://github.com/Alenroyfeild/ai-dev-workspace/issues/new?template=bug.yml). Feedback: [How did it go?](https://github.com/Alenroyfeild/ai-dev-workspace/issues/new?template=feedback.yml). Contributions: [CONTRIBUTING.md](CONTRIBUTING.md). If `ws` saved you from re-explaining a task, a star helps other developers find it.

Released under the [MIT License](LICENSE). <!-- mcp-name: io.github.Alenroyfeild/ai-dev-workspace mcp-name: io.github.alenroyfeild/ai-dev-workspace -->
