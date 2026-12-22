# AI Dev Workspace
**Restart or switch AI coding assistants and reopen the right Git task:** its decisions, next step and what not to retry. No background AI; local Markdown you control.

Works in Claude Code and Codex, one task per Git branch. If resuming the chat or a plain `HANDOFF.md` you keep updated already works for you, keep doing that. [Compare options](#compared-with).

[![PyPI version](https://img.shields.io/pypi/v/ai-dev-workspace)](https://pypi.org/project/ai-dev-workspace/) [![CI](https://github.com/Alenroyfeild/ai-dev-workspace/actions/workflows/test.yml/badge.svg)](https://github.com/Alenroyfeild/ai-dev-workspace/actions) [![Python 3.9+](https://img.shields.io/badge/python-3.9+-blue.svg)](https://www.python.org/) [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE) <!-- Demo GIF -->

**Try the offline demo first.** On macOS or Linux, use Python 3.9+, Git and [pipx](https://pipx.pypa.io/stable/installation/) with its apps on PATH. Installation needs internet access. Already installed? Run just `ws demo`.
```bash
pipx install ai-dev-workspace && ws demo
```
## Quick start
Look for “Store totals as integer cents.” and “Write the storage tests.” A fresh process reads both back, then the demo removes its workspace. No assistant starts. You can stop here.

**Try a real handoff.** Replace `~/code/myapp` with a [throwaway Git repo](docs/TUTORIAL.md). The branch is the task: create a branch first. This block creates it, previews Codex setup without importing memory and asks before applying setup and saving the example. Enter skips both and keeps the branch. For Claude Code, use `claude` instead of `codex` in both `ws start` lines.
```bash
cd ~/code/myapp && git switch -c my-first-task &&
ws start --dry-run --assistants codex --no-import &&
printf 'Apply Codex setup and save the example? [y/N] ' &&
read -r answer && [ "$answer" = y ] &&
ws start --yes --assistants codex --no-import &&
ws remember "Use the retry wrapper, not raw requests" &&
ws checkpoint --status in_progress --next "Add the retry test in tests/test_api.py" &&
ws brief
```
In a fresh Codex session on this branch, ask “What did we decide, and which test comes next?” Expect the retry wrapper and retry test. Session-start loading is best-effort. If needed, run `ws brief` here and share only the relevant lines. **Did your first restart recover the decision and next step?** [Tell us](https://github.com/Alenroyfeild/ai-dev-workspace/issues/new?template=feedback.yml) in one sentence, even if it worked. The form is public: leave out private repo names and session text.

Other installs: run `python -m pip install ai-dev-workspace` inside a fresh virtual environment or use `uv tool install ai-dev-workspace`. Keep `ws` on PATH for hooks. See [setup](docs/SETUP.md) and [client support](#compatibility).

More: [5-minute tutorial](docs/TUTORIAL.md) · [CLI commands](docs/COMMANDS.md) · [Advanced usage](docs/ADVANCED.md).

![Offline simulation, no live assistant: a decision saved under Claude Code shows up in the brief that Codex starts from (animation)](https://raw.githubusercontent.com/Alenroyfeild/ai-dev-workspace/main/docs/demo.gif)

## The 5 commands

| Command | What it does |
|---|---|
| `ws start` | Connect this repo to private memory outside the checkout; previews first |
| `ws remember "<decision>"` | Save one decision or correction in your claimed task |
| `ws checkpoint --status in_progress --next "<exact next step>"` | Save status and the exact next step |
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

Cursor, Copilot (VS Code), Gemini CLI and Antigravity are fixture-tested: CI checks the hook and config files `ws` writes for them, but no live session is on record yet. Linux and Windows: CI only. Tried one of them? Tell us through [How did it go?](https://github.com/Alenroyfeild/ai-dev-workspace/issues/new?template=feedback.yml), even when it worked. Details: [Experimental features](docs/EXPERIMENTAL.md) and [client verification](docs/CLIENT-VERIFICATION.md).

## Plugin and videos

Prefer a Claude Code plugin? It is a Preview and not yet in Anthropic's official plugin directory; install it from this repo's marketplace:
```text
/plugin marketplace add Alenroyfeild/ai-dev-workspace
/plugin install ai-dev-workspace@ai-dev-workspace
```
Live-checked on beta.7 (2026-11-05). The plugin still needs the CLI and `ws start` in each repo. See [install by client](docs/INSTALL-BY-CLIENT.md) for Codex Preview, hook trust, and repo setup for other clients.

<!-- videos:start -->
### Watch (videos for 0.3.0)

- [Watch the 2-minute explainer](https://youtu.be/sfcBNSELq-8)
- [Under the hood: real commands, real output](https://youtu.be/ZmwwgYzZUJY)
- Feature shorts: [Switch assistants](https://youtu.be/GAX8Jbl4KqY) · [Resume the next step](https://youtu.be/d4iicMtNq0o) · [Dead ends](https://youtu.be/Pf5JuXsKz98) · [Skills](https://youtu.be/NI69JfxGR_s) · [Team workspace (Preview)](https://youtu.be/-BlKcnaS6yM) · [Guards](https://youtu.be/_jmPEb2wSj4) · [Assistants](https://youtu.be/R6-hfqvz1YA) · [Install as a plugin (Preview)](https://youtu.be/BnbVLSl1vVs) · [Review old lessons](https://youtu.be/mcec1EtTi0A) · [Guards read git's grammar](https://youtu.be/GSZikn9b9qE) · [Check before updating](https://youtu.be/VbDFCLC5qPY) · [Read the upgrade result](https://youtu.be/m7JLC4pFLmg) · [Delete private memory](https://youtu.be/vacxo_HHfpc) · [Claim the next task](https://youtu.be/2O4C0JhMaxw) · [See what needs you](https://youtu.be/Ii9zBbFFBS8) · [Run a check and save it](https://youtu.be/9Wp22CgH5IY) · [Export a handoff](https://youtu.be/EenKB7BJENI) · [Start-here page](https://youtu.be/Xf6upyDVaiI)
- Earlier editions: [0.1.0b5](https://youtu.be/w5EwQNO8Lz0)
<!-- videos:end -->

## Example

Two sessions, one task. Session 2 starts from the saved note, not from your memory of session 1:

```text
Session 1 — You: “Empty email returns missing_email; leave signup unchanged.”
Assistant: “I’ll trace login and keep the decision with this task.”
You: “Save a checkpoint and stop here.”

Session 2 — You: “Continue the login fix.”
Assistant: “The saved note says return missing_email and leave signup unchanged.”
You: “Yes, continue.”
```

- **Switch Claude Code ↔ Codex mid-task:** save a checkpoint, then continue with a bounded brief from the saved task memory; client context can differ ([guide](docs/guides/share-memory-claude-code-codex.md)).

## Features

| Feature | Status | What it does | Docs link |
|---|---|---|---|
| Session brief | Stable | Injects bounded task memory at session start; transcript captures are unverified | [Overview](docs/OVERVIEW.md) |
| Decisions & handoffs | Stable | Saves status, next action, and explicit rulings (`ws checkpoint`, `ws remember`); automatic capture is best-effort | [Commands](docs/COMMANDS.md) |
| Dead ends | Stable | Records failed approaches and displays a bounded `Do not redo:` in the brief | [Concepts](docs/CONCEPTS.md) |
| Lessons | Stable | Records cross-task guidance through the lesson tools; tools should save only when the user asks or approves | [Commands](docs/COMMANDS.md) |
| MCP server | Stable | Exposes 7 core tools by default; others by name on request via stdio | [MCP](docs/MCP.md) |
| Guards pack | Stable | PreToolUse hook denies risky commands and secrets before they run, including git push options; a safety net, not a security boundary | [Packs](docs/PACKS.md) |
| Skills packaging | Stable | Format checked; third-party installer not verified; CLI and setup still required | [Skills](docs/SKILLS.md) |
| Compact MCP recall | Stable | MCP search returns short ID, title and date cards first; sanitized detail only on request, labelled untrusted | [Advanced](docs/ADVANCED.md#compact-mcp-recall) |

Not in the 1.0 promise: see [Experimental features](docs/EXPERIMENTAL.md).

## How it works

```text
Claude Code / Codex / Cursor / Copilot / Gemini ── startup & capture hooks ──┐
Antigravity ── startup hook only; no automatic capture ─────────────────────┤
        (Cursor, Copilot, Gemini and Antigravity are fixture-tested)          ▼
~/.ai-dev-workspace/<repo-name>/           (private, outside repo)
  ├── workspace.json                       (settings, active task, packs)
  └── vault/
      ├── Tasks/<id>.md                    (status, next action, decisions, blockers)
      └── Learnings.md                     (reusable cross-task lessons & dead ends)
        ▲
        │ (MCP stdio connection: 7 core tools by default; others by name)
  Local Assistant (MCP client)
```

Memory storage makes no background model calls. Task memory is plain Markdown you own.

## Compared with

| Alongside | What it gives you | What `ws` adds |
|---|---|---|
| Built-in automatic memory (Claude Code auto memory, Codex memories) | Each assistant keeps its own notes about you and the project | A task brief with the next action, decisions, blockers and `Do not redo:`. The [native import](docs/COMMANDS.md#import-existing-memory) reads existing memory files |
| Built-in memory files (CLAUDE.md, AGENTS.md) | Plain instructions per assistant | Cross-assistant handoffs, active task state and `Do not redo:` constraints |
| A plain HANDOFF.md | Manual notes; it did well in earlier runs ([bench/README.md](bench/README.md)) | Cross-assistant automation, structured brief injection and staleness warnings |
| [claude-mem](https://github.com/thedotmack/claude-mem) | Captures tool use through hooks and compresses it with AI into SQLite + vector search, with no explicit commands | Explicit Markdown you own, no background model calls for memory, durable handoffs with next steps and dead ends ([guide](docs/guides/keep-decisions-without-background-ai.md)) |
| When to skip `ws` | A HANDOFF.md you reliably keep, or one assistant's own memory, may be enough if you switch assistants or sessions rarely | The measured gain over plain Markdown is not clear: the pass-difference interval includes 0, at 1.33x the tokens ([measurements](docs/MEASUREMENTS.md#handoff-as-written-vs-plain-markdown-2026-12-09)). `ws` earns its place when the handoff keeps getting skipped or stale |

## Known limits

- **Capture is best-effort:** Explicit CLI commands (`ws remember`, `ws checkpoint`) are deterministic; automatic transcript cue-word capture is best-effort.
- **Guards are a safety net:** Pattern matching blocks common risky commands and secrets in commands or written files, but is not an unbypassable security boundary.

## Privacy & safety

- **Private by default:** Memory is stored outside checkout paths in `~/.ai-dev-workspace/<repo-name>`. Generated hooks and configs stay out of git (`.git/info/exclude`), and `ws start --undo` removes the repo wiring ([remove it](docs/TUTORIAL.md#remove-it)).
- **Redaction is best-effort:** `ws` masks known API keys, tokens, and private spans (`<private>...</private>`), but does not reliably catch names or amounts. Review previews before sharing; regex redaction does not replace secret hygiene.
- **Network checks:** Session-start notices can check GitHub releases and linked issues about once a day; set `WS_OFFLINE=1` to disable these checks.
- **What the hooks run:** only in a repo set up with `ws start`, all on your machine. SessionStart injects the task brief; PreCompact and Stop read the local session transcript for cue-word decisions and remind you to checkpoint (Stop asks once when work is unrecorded; on Claude Code it does not ask while a background task or one-time wakeup is pending and the task was saved in the last 30 minutes); UserPromptSubmit blocks a prompt over 12 KB or 150 lines, saves it redacted to `.ws/inbox/<timestamp>.log`, and tells you to send a short question plus an excerpt of the saved file instead; it does not digest the paste itself (`!raw` alone on the first line skips this). On Claude Code it also lets through subagent reports, reminders and other sessions' messages, recognized by how they start ([Client parity](docs/CLIENT-PARITY.md)). The MCP server runs locally over stdio.

## Experimental

Commands beyond the [core commands](docs/COMMANDS.md#core) are [Experimental](docs/EXPERIMENTAL.md) and may change or be removed.

Updating? `ws update` updates the ws software (a package install prints the `pipx upgrade` command instead). Then `ws upgrade --dry-run` previews managed private-workspace updates and `ws upgrade --yes` applies them. Then run `ws start` in each repo to refresh its wiring. Running assistant sessions and MCP servers keep the old code until you start a new session or reload MCP connections.

| Feature | Release status | What it does | Docs link |
|---|---|---|---|
| `ws demo` | Stable | Creates an isolated sandbox repo to test commands safely | [Tutorial](docs/TUTORIAL.md) |
| `ws lesson review` | Stable | Read-only list of lessons with old date stamps (`--days N`); changes or deletes nothing | [Commands](docs/COMMANDS.md#search-and-lessons) |
| Native imports | Stable | Reads existing Claude and Codex memory files (`ws import native`) | [Commands](docs/COMMANDS.md#import-existing-memory) |

## Coming next

- **Common Agent Plugins manifest (PLG3):** parked and unavailable until Codex can load the root manifest without losing plugin hooks.
- **Codex plugin MCP through roots (PLG5):** parked and unavailable for Codex; codex-cli 0.155.1 offers no roots and cannot expand plugin MCP paths, so use `ws start` for MCP. Clients that offer roots get the beta.7 Preview.

## Documentation

- **Start:** [5-minute tutorial](docs/TUTORIAL.md) · [Setup guide](docs/SETUP.md) · [Demo walkthrough](docs/DEMO.md) · [Cross-client guide](docs/guides/share-memory-claude-code-codex.md)
- **Use:** [CLI commands](docs/COMMANDS.md) · [Packs catalog](docs/PACKS.md) · [Skills distribution](docs/SKILLS.md) · [MCP server](docs/MCP.md) · [Advanced usage](docs/ADVANCED.md)
- **Guides:** [Keep decisions without background AI](docs/guides/keep-decisions-without-background-ai.md) · [Stop retrying dead ends](docs/guides/stop-retrying-failed-approaches.md) · [Keep the next step through compaction](docs/guides/keep-the-next-step-through-compaction.md) · [Get better results with fewer tokens](docs/guides/get-better-results-with-fewer-tokens.md)
- **Reference:** [Overview](docs/OVERVIEW.md) · [Architecture](docs/ARCHITECTURE.md) · [Benchmark measurements](docs/MEASUREMENTS.md) · [Client verification](docs/CLIENT-VERIFICATION.md) · [Windows support](docs/WINDOWS.md) · [Roadmap](docs/ROADMAP.md)

## Status & contributing

`ai-dev-workspace` is pre-1.0 (v0.4.1 on PyPI). The results above link to reproducible runs, and results are published even when `ws` does not win ([principles](docs/PRINCIPLES.md)). Planned work is in the [Roadmap](docs/ROADMAP.md) and the [changelog](CHANGELOG.md).

Bugs: [Something broke](https://github.com/Alenroyfeild/ai-dev-workspace/issues/new?template=bug.yml). Tried it, it worked, or something confused you: [How did it go?](https://github.com/Alenroyfeild/ai-dev-workspace/issues/new?template=feedback.yml). Code and docs changes through [CONTRIBUTING.md](CONTRIBUTING.md). If `ws` saved you from re-explaining a task, a star helps other developers find it.

Released under the [MIT License](LICENSE). <!-- mcp-name: io.github.Alenroyfeild/ai-dev-workspace mcp-name: io.github.alenroyfeild/ai-dev-workspace -->
