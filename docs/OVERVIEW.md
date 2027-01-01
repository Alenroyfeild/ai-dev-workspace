# Extended overview

[Back to the concise README](../README.md).

**Start here (this page)** · [Tutorial: your first handoff](TUTORIAL.md) · [Concepts: everyday use](CONCEPTS.md)

**Look something up:** [Setup](SETUP.md) · [Commands](COMMANDS.md) · [Advanced](ADVANCED.md) · [All documentation](../README.md#documentation).

**For contributors:** [Architecture](ARCHITECTURE.md) · [Measurements](MEASUREMENTS.md) · [Client verification](CLIENT-VERIFICATION.md) · [Roadmap](ROADMAP.md).

[![Tests](https://github.com/Alenroyfeild/ai-dev-workspace/actions/workflows/test.yml/badge.svg)](https://github.com/Alenroyfeild/ai-dev-workspace/actions/workflows/test.yml)
[![Release](https://img.shields.io/github/v/release/Alenroyfeild/ai-dev-workspace?include_prereleases)](https://github.com/Alenroyfeild/ai-dev-workspace/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](../LICENSE)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue)

**Set ws up once per project and approve the hooks: your assistant is instructed to save decisions and next steps in Markdown you own.**

Shared memory for **Claude Code and Codex**, with historical [live session results](MEASUREMENTS.md); Cursor, GitHub Copilot and Gemini CLI are fixture-tested (CI). In the recorded Claude-to-Codex runs, decisions carried across sessions. Plain files in a folder you own, a small CLI (`ws`) and an MCP server. No account, no telemetry, nothing to install beyond Python 3.9+ and git.

## Measured, not claimed

Same task, same prompts, fresh sessions. Product decisions were given only in conversation in session 1; session 2 had to finish the task and follow them (six hidden checks). Reproduce with [`bench/`](../bench/README.md); method and limits in [docs/MEASUREMENTS.md](MEASUREMENTS.md).

| Session 1 → session 2 | Without workspace | With workspace |
|---|---|---|
| Claude Code → Claude Code | 0/5 | **5/5** |
| Claude Code → Codex (different assistant) | 0/5 | **5/5** |
| Codex → Codex | 0/3 | **3/3** |

Later Codex → Codex runs (n=5 each) were less favourable: the workspace passed 1/5 and 2/5, while a plain `HANDOFF.md` control passed 4/5 and 5/5. See [bench/README.md](../bench/README.md).

In the first golden run, when product decisions were given in one session, a fresh session followed all of them in 5 of 5 runs with the workspace and 0 of 5 without, for about $0.06 more per session. Small n and synthetic tasks: this shows decisions surviving across sessions and assistants, not general productivity.

## What it looks like

A real run on the released beta (Claude Code, synthetic app). Session 1, with no `/handoff`:

```text
you:     The app crashes on an empty email at login (APP-123). Product decided today:
         an empty email must return 'missing_email', and signup must not change.
         Find the root cause, but don't edit yet. I have to leave.
```

Next day, a brand-new session:

```text
you:     hi
claude:  Picking up task APP-123 (fix login crash). Next action from the saved record:
         in app/auth.py's login(), catch the ValueError from normalize(email) and return
         {'ok': False, 'error': 'missing_email'}, without touching app/email.py or
         app/signup.py. Want me to go ahead and implement that fix now?
```

The decision was captured from the conversation and the session-start brief brought it back.

## Quick start

The [README](../README.md#quick-start) walks you through installing, running `ws start` and approving hooks yourself. After that say “Save this decision and my next step with ws, and what did not work. Then tell me what you saved.” Ask “Run my tests through ws check” for tests. No commands to learn for everyday work; assistants can miss a save, so verify what was saved with `ws brief`. The [tutorial](TUTORIAL.md) also offers a manual exercise in a disposable repo. Advanced installs and client-specific setup are in [SETUP.md](SETUP.md).

## What you get

**Memory that follows the work**
- One Markdown record per task: objective, evidence, blockers, next action, handoff. Hooks are configured to capture conversation decisions and inject a short brief (under 280 words) at session start. Historical Claude and Codex sessions exercised some hooks; Cursor, Gemini CLI and VS Code Copilot are fixture-tested (CI). See Client compatibility for limits.
- **Stale-memory check**: the brief watches files named in the next action, the saved Handoff and the latest captured block. A path may be repository-relative, workspace-relative, or a basename no other current file has. It reports up to five changed files and three deleted or renamed files since the checkpoint, or a rollback past it. For a changed file it says "Re-read <file> before acting; if it contradicts this handoff, stop and ask"; for a deleted or renamed one, "Check what replaced <file> before acting; …"; when both happen, it says both. It quotes the saved line that names it (never a line marked private) and adds changed JSON field names or line counts (never file values). Uncommitted edits alone stay silent while HEAD has not moved.
- **Dead ends**: tried-and-failed approaches from the task's Do not redo and Failures sections (not the failed runs `ws check` noted there) appear in the brief as `Do not redo:`, so a new session does not retry them.
- **Lessons** ("what happened → rule"), ranked by the files you are changing, so a mistake made once is not repeated.
- Search vault notes, lessons and past Claude, Codex, Cursor and Gemini sessions (`ws sessions search`).

**Works with your assistant's own features**
- Copilot and Cursor get the current task in their own instruction files (`.github/copilot-instructions.md`, a Cursor rule), making decisions available without hooks (fixture-tested in CI; no live session recorded).
- `ws import native` brings existing Claude, Codex and Gemini built-in memories into the task (read-only, preview first); `ws status` shows Codex goal status beside your task.
- Route roles to the models you prefer (`routing.json`), delegate read-only work to a second assistant (`ws delegate`), and see what your tools cost in context (`ws tools --cost`).

**Task flow**
- Claims so two sessions do not edit the same task; a session that changed files without updating its task is asked to checkpoint.
- `ws next` shows work that is not blocked; `ws task depend` and `ws task import` (Spec Kit `tasks.md`, Task Master `tasks.json`).
- `ws pr-notes` prints a task's decisions, reasons, tried-and-rejected approaches and checks as a PR description; `ws recap` lists the week's tasks and decisions.

**Try and check**
- `ws demo` saves a sample decision in a disposable workspace and reads it back in a fresh process, offline, without starting an assistant. It ends with a test that passed before the code changed, and what a new session is told then.
- `ws audit` scores a repo's AI setup (instructions and their size, broken file references, memory, hooks, MCP server count, stale tasks) and lists up to 3 fixes. Read-only and offline.

**Trust**
- Plain files you can read, diff, commit and share. Setup previews local changes and merges supported files; ambiguous workspace updates go beside them as `.ws-new`. Read the diff before approving.
- Captures are redacted (keys, tokens, credential URLs), home paths become `~`, `<private>` text is never stored. With `ws start --no-capture`: Nothing is saved from your chats.
- A confirmation prompt with no input (an assistant running `ws sync` without `--yes`) stops with a message instead of a traceback.
- Big pastes go to a local inbox instead of your context (`ws paste`, `ws digest --focus`).

All commands: [docs/COMMANDS.md](COMMANDS.md). Plain-language guide: [docs/CONCEPTS.md](CONCEPTS.md).

## Feature reference

| Feature | Status | What it does | Docs link |
|---|---|---|---|
| Session brief | Stable | Injects bounded task memory at session start; transcript captures are unverified | [Overview](OVERVIEW.md) |
| Decisions & handoffs | Stable | Saves status, next action, and explicit rulings (`ws checkpoint`, `ws remember`); automatic capture is best-effort | [Commands](COMMANDS.md) |
| Dead ends | Stable | Records failed approaches and displays a bounded `Do not redo:` in the brief | [Concepts](CONCEPTS.md) |
| Lessons | Stable | Records cross-task guidance through the lesson tools; tools should save only when the user asks or approves | [Commands](COMMANDS.md) |
| MCP server | Stable | Exposes 7 core tools by default; others by name on request via stdio | [MCP](MCP.md) |
| Guards pack | Stable | PreToolUse hook denies risky commands and secrets before they run, including git push options; a safety net, not a security boundary | [Packs](PACKS.md) |
| Skills packaging | Stable | Format checked; third-party installer not verified; CLI and setup still required | [Skills](SKILLS.md) |
| Compact MCP recall | Stable | MCP search returns short ID, title and date cards first; sanitized detail only on request, labelled untrusted | [Advanced](ADVANCED.md#compact-mcp-recall) |

Not in the 1.0 promise: see [Experimental features](EXPERIMENTAL.md).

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

## Additional commands and updating

Commands beyond the [core commands](COMMANDS.md#core) are [Experimental](EXPERIMENTAL.md) and may change or be removed.

Updating? `ws update` updates the ws software (a package install prints the `pipx upgrade` command instead). Then, in each repo, `ws upgrade --dry-run` previews the updates of its private workspace, `ws upgrade --yes` applies them, and `ws start` refreshes the wiring. Running assistant sessions and MCP servers keep the old code until you start a new session or reload MCP connections.

| Feature | Release status | What it does | Docs link |
|---|---|---|---|
| `ws demo` | Stable | Runs a disposable example repo without starting a live assistant | [Tutorial](TUTORIAL.md) |
| `ws lesson review` | Stable | Read-only list of lessons with old date stamps (`--days N`); changes or deletes nothing | [Commands](COMMANDS.md#search-and-lessons) |
| Native imports | Stable | Reads existing Claude and Codex memory files (`ws import native`) | [Commands](COMMANDS.md#import-existing-memory) |

## How it compares

| | AI Dev Workspace | Manual HANDOFF.md | Built-in assistant memory | claude-mem | Beads |
|---|---|---|---|---|---|
| Works across different assistants | yes, measured Claude → Codex | yes, if each is told to read it | one assistant | several (Claude Code, Codex, Gemini, and others) | yes, through its CLI/MCP |
| Plain files you can commit and share | yes, Markdown | yes, one file | local files; scope and sharing vary by client | local store | Dolt database; versioned sync, JSONL export |
| Captures conversation decisions automatically | yes (Claude, Codex hooks) | no, written by hand at the end | when the model chooses to | yes | no, the agent files issues |
| Task status, claims and dependencies | yes | yes, edited by hand | per tool (Claude Tasks, Codex goals) | no | yes |
| Warns when memory may be stale | yes | no, relies on dates | not documented | not documented | not applicable |
| Published, reproducible benchmark | yes, [bench/](../bench/README.md) | no | no | no | no |

Use it with them, not instead: `ws import native` reads built-in memories, `ws task import` reads Spec Kit and Task Master output, and it runs alongside skill packs in the same session.

Already writing a HANDOFF.md by hand? `ws checkpoint` saves the same state and next step per task, and the brief hands them to whichever assistant opens the repo next. Handoff patterns compared in [codex-claude-code-config](https://github.com/AnastasiyaW/codex-claude-code-config/blob/main/alternatives/session-handoff.md).

## Client compatibility

| Capability | Claude Code | Codex | Cursor | Copilot | Gemini CLI | Antigravity |
|---|---|---|---|---|---|---|
| Rules | fixture-tested | fixture-tested | fixture-tested | fixture-tested | fixture-tested | fixture-tested |
| MCP tools | proven | proven | fixture-tested | fixture-tested | fixture-tested | fixture-tested |
| Hooks | proven | proven | fixture-tested | fixture-tested, Local only | fixture-tested | fixture-tested; SessionStart/PreToolUse |
| Skills | fixture-tested | fixture-tested | Preview plugin only; fixture-tested | not wired yet (client supports skills) | not wired yet (client supports skills) | not wired |
| Automatic capture | proven | proven | fixture-tested | fixture-tested, v1 transcript only | fixture-tested | not wired |

"Proven" means exercised in historical real sessions of that client, not every event or version; see [live session measurements](MEASUREMENTS.md). "Fixture-tested" means automated tests check the generated config and hook input/output against saved fixtures and the client's docs; no live session for that capability is on record. Copilot hooks target the VS Code Local harness ([details](SETUP.md)).

The table describes repo wiring from `ws start`. All three native plugins are
**Preview**: Claude Code needs the CLI and `ws start`, is not in Anthropic's official
directory, and is untested on Windows; Codex hooks need a trusted manual desktop
install, have no live hook proof, and provide no MCP; Cursor is fixture-tested only,
not submitted, with no verified install command. See [plugin limits](ADVANCED.md#plugin-runtime-packaging-preview).

## FAQ

**Claude Code and Codex already have memory. Why this?** Claude Code and Codex can recall earlier work through their own memory systems. ws is for task state and decisions saved on purpose, in files that configured clients of different assistants can read at session start. The handoff is measured: decisions given in Claude were followed by Codex in 5 of 5 runs.

**Is it another CLAUDE.md?** No. Rules files say how to work; this records what is happening: the current task, its next action, decisions, blockers and lessons, updated as you work and kept short.

**Does it send my code anywhere?** Task memory stays in local files unless you explicitly share it. Your assistant sends prompts to its own provider. Preview gateway delegation sends a redacted brief (at most 400 words) to the `base_url` you configure; the gateway gets no tools or file access ([limits](ADVANCED.md#openai-compatible-gateway-preview)). The kit also checks GitHub for a new release once a day (`WS_OFFLINE=1` turns that check off).

**Does it cost tokens?** The brief is under 280 words. In the benchmark a completion session cost about $0.05 to $0.06 more with the workspace ($0.047 and $0.058 in the two Claude runs in [MEASUREMENTS.md](MEASUREMENTS.md)); the gain is correctness across sessions, not lower spend.

**Can a team share it?** The workspace is plain files: commit it to a private repo. Claims show who is working on which task. A team can also link a synced folder and read its shared notes, read-only (`ws team link /path/to/shared-folder --folder --attest-private`). See [docs/TEAM.md](TEAM.md).

**Worktrees, `AGENTS.md` or a usage limit?** Short guides: [Git worktrees with one memory](guides/git-worktrees-claude-code-one-memory.md), [which assistant reads AGENTS.md](guides/which-assistant-reads-agents-md.md) and [moving a half-done task](guides/move-a-half-done-task-when-a-limit-hits.md).

## Optional packs

| Pack | Adds | Needs |
|---|---|---|
| `behavior` | Opt-in engineering guidelines: think first, minimal changes, surgical edits, and verify work (Stable in beta.6; under 70 words; advisory only) | nothing |
| `obsidian` | Open the memory as a linked Obsidian vault | [Obsidian](https://obsidian.md) |
| `local-llm` | Free on-device log triage | [Ollama](https://ollama.com) and a small model |
| `ios` | iOS build triage, Simulator debugging, App Store review runbooks | Xcode |
| `guards` | Claude Code, Codex and Gemini CLI hooks (Windows PowerShell too) that deny `rm -rf` / `Remove-Item -Recurse -Force` and destructive `find -delete` / `find -exec rm` on home or root, `git reset --hard`, force push, every remote branch deletion (`git push remote :branch`, `--delete` or `-d`), `git clean -f`, secrets in commands or files, and newly skipped tests. Git dry runs (`--dry-run` / `-n`) and local cleanup such as `find ./build -delete` stay allowed. To delete a remote branch, use `gh pr merge --delete-branch`, the GitHub UI, or `WS_GUARDS=off` for one session. Gemini CLI gets the same rules through a `BeforeTool` hook in `.gemini/settings.json` (matcher `run_shell_command|write_file|replace`, written by `ws connect gemini` and `ws start`, removed when the pack is off). The guard also denies edits that remove or narrow the ws guard in `.claude/settings*.json`, `.codex/hooks.json`, `.agents/hooks.json` and `.gemini/settings.json`. Run `ws start` again in each repo after adding or removing the pack. For Codex, `ws start` also writes `.codex/rules/ai-dev-workspace.rules`, the subset of these checks a fixed command prefix can express, which Codex enforces itself in trusted projects; `WS_GUARDS=off` does not turn those rules off, so run such a command in your own terminal ([Client parity](CLIENT-PARITY.md)). A best-effort safety net for honest mistakes, not a sandbox or a security boundary: it reads the command text and cannot see through variables, scripts or MCP shell tools. Claude Code shows a denial as "PreToolUse:Bash hook error": that is its label for any hook block, and the command was stopped as intended. | nothing |
| `discipline` | Advisory only: after the same shell command fails 3 times in a session, Claude Code and Codex are told to stop retrying, form one hypothesis and save the dead end. Never blocks; stores a hash of the command, not the text | nothing |
| `web`, `library`, `ml` | A few starter rules for that kind of repo (under 70 words each); the first `ws start` suggests the one that fits | nothing |
| `codex-worker` | Legacy ACP read-only worker, kept for existing users | Node, `acpx`, a Codex sign-in |

`ws pack add <name>`. Your own domain is a folder with a `pack.json`: [docs/PACKS.md](PACKS.md).

## Privacy and status

Task notes stay in your workspace; delegation and feedback send data only when you run them, and feedback is previewed first. Beta: tested on macOS, Linux and Windows (`python3 -m unittest discover -s tests`) and released often. Linux: CI only; no live session on record. Windows: CI only; see [CHANGELOG.md](../CHANGELOG.md) and [docs/ROADMAP.md](ROADMAP.md). How we build it: [docs/PRINCIPLES.md](PRINCIPLES.md). Architecture: [docs/ARCHITECTURE.md](ARCHITECTURE.md). Contributing and packs: [CONTRIBUTING.md](../CONTRIBUTING.md).

## License

MIT. The `codex-worker` pack downloads and patches `@agentclientprotocol/codex-acp` (Apache-2.0) on your machine; nothing of it is redistributed here.
