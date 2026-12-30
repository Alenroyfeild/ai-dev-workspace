# Claude Code lost context after a restart: how to keep saved decisions between sessions without a background AI

Once you install ws, run ws start and approve the hooks, ask the assistant to save the decision and next step with ws and tell you what it saved. No daily commands to learn. The example below is the manual equivalent; it requires no live assistant and does not prove automatic recovery.

Each Claude Code session begins with a fresh context. `CLAUDE.md` and Claude's auto memory carry knowledge over ([Claude memory docs](https://code.claude.com/docs/en/memory)). Put a rule that always holds in `CLAUDE.md` first. For decisions that belong to one task, two tools go further, in different ways: [claude-mem](https://github.com/thedotmack/claude-mem) and `ai-dev-workspace`. Pick on how you want memory made, not on a scoreboard.

## How they differ

**claude-mem** (Apache-2.0 open-source core, per its [licensing documentation](https://github.com/thedotmack/claude-mem/blob/main/docs/license.md)) captures tool usage through lifecycle hooks (SessionStart, PostToolUse, Stop and others). AI compresses it into summaries. SQLite stores sessions and observations with full-text and optional semantic search. It can also save a note on purpose. It has a local web viewer and optional cloud sync. Its README lists Claude Code, Codex, Gemini and several other clients.

**ai-dev-workspace** focuses on explicitly saved decisions, next actions, blockers and dead ends, as plain Markdown outside your repo. It makes no model calls of its own ([Concepts](../CONCEPTS.md)). A short brief is injected at session start in Claude Code, Codex and the other connected assistants. Hooks can also capture cue-word decisions, but those are redacted, unverified and best-effort ([Commands](../COMMANDS.md)).

## Try the explicit way

On Windows, use Git Bash or WSL with `ws` available in that shell. This block sets both `HOME` and `USERPROFILE` to a throwaway location.

```sh
sh -c 'unset WS_ROOT $(command env | LC_ALL=C command sed -n "s/^\(GIT_[A-Za-z0-9_]*\)=.*/\1/p") &&
h=$(mktemp -d) && r=$(mktemp -d) && cd "$r" && git init -q --template= &&
{ [ "$(git rev-parse --git-dir)" = .git ] || { echo "Stop: Git is not using the new demo folder; open a new terminal and retry." >&2; false; }; } &&
HOME="$h" && USERPROFILE="$h" &&
{ if command -v cygpath >/dev/null 2>&1; then
    USERPROFILE=$(command cygpath -w "$h")
  fi; } &&
export HOME USERPROFILE &&
ws start --yes && ws remember "Prices are integer cents" &&
ws checkpoint --status in_progress --next "Add the rate limit to /login" && ws brief'
```

This uses a throwaway home and repo, clears inherited `GIT_` variables and `WS_ROOT`, and stops if a temp folder cannot be made. In your own repo run `ws start` (it previews first), then the `remember`, `checkpoint` and `brief` lines. The next session, in any connected assistant, starts with the brief:

```text
Handoff (explicitly saved): Decision: Prices are integer cents
Next action: Add the rate limit to /login
```

Remove the repository setup with `ws start --undo`. Your saved notes are kept.

## Bring claude-mem observations over

Already use claude-mem? Make a checkpointed copy of its SQLite file (the importer refuses active WAL or journal files), then preview:

```sh
ws import claude-mem --db ./claude-mem-copy.db --project my-project
ws import claude-mem --db ./claude-mem-copy.db --project my-project --apply
```

The first command only previews up to 50 observations. `--apply` asks before saving them as private, unverified decision and lesson records. The source is never modified and imported text is not treated as instructions. Review the records before relying on them ([details](../ADVANCED.md#import-a-claude-mem-copy)).

## When to choose which

| You want | Better fit |
|---|---|
| Automatic recall of what happened, without writing anything down | claude-mem |
| Semantic search across a large history | claude-mem |
| Decisions you can read, diff and edit by hand | ai-dev-workspace |
| No extra model usage or vector store for memory | ai-dev-workspace |
| A handoff with a next action and dead ends across assistants | ai-dev-workspace |

They can run side by side: the importer above is the bridge, and neither replaces the other's strengths.

## Limits

- ai-dev-workspace only remembers what is saved. If nobody runs `ws remember` or `ws checkpoint`, automatic capture is best-effort.
- The published benchmark covers decisions given in conversation, Claude Code to Claude Code and Claude Code to Codex. It did not compare against claude-mem ([Measurements](../MEASUREMENTS.md)).
- The import is fixture-tested against claude-mem's SQLite columns, not against every version.
