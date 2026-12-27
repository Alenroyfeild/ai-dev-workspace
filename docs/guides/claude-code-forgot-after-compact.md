# Claude Code forgot what we decided after /compact: what to do

If ws is already connected and Claude Code’s hooks are approved, say “Save this decision and my next step with ws, and what did not work.” Ask what was saved; if it misses something, ask it to run ws brief or type the command yourself. The native remedies below still work without ws.

`/compact` replaces the conversation with a summary, and so does the automatic compaction of a long session. A decision that was only said in the chat can be missing from that summary. A decision in the right file can be loaded again.

## Now

Say the decision again in one sentence, with the reason. Then ask: "What did we decide, what did we rule out, and what is the next step?" Correct the answer before you let it go on, and write the decision down in one of the ways below.

## Next time, the simplest way first

**1. A rule that always holds: put it in `CLAUDE.md`.** Claude Code reads the `CLAUDE.md` in the root of your project again after `/compact`. A `CLAUDE.md` in a subfolder loads only on demand.

**2. Tell the summary what to keep.** Name it when you compact:

```text
/compact keep the decision about integer cents and the next step
```

For the automatic compaction, add a section to `CLAUDE.md`, for example the one below. The summary follows it as well as it can.

```markdown
# Compact instructions

Keep every decision with its reason, what was ruled out, and the next step.
```

**3. A notes file for the task.** Keep a short `HANDOFF.md` with the decision, what failed and the next step, and ask Claude to read it after a compaction. It needs no tool and works with any assistant that can read files. Keep it up to date yourself.

**4. Let a hook show that file.** On macOS and Linux, put this in `.claude/settings.json`. If that file already has `hooks`, add this to them, and add the entry to an existing `SessionStart` list instead of replacing it. What the hook prints goes to Claude's provider, so keep secrets out of the file.

```json
{
  "hooks": {
    "SessionStart": [
      {
        "matcher": "compact",
        "hooks": [{ "type": "command", "command": "cat \"$CLAUDE_PROJECT_DIR\"/HANDOFF.md" }]
      }
    ]
  }
}
```

**5. `ws`, when you work on several branches or also with Codex.** `ws` (AI Dev Workspace) keeps such notes for each Git branch, outside the repository, and sets up the hook for you: `ws start` once ([quick start](../../README.md#quick-start)), then

```sh
ws remember "Totals are integer cents, because floats lost a cent"
ws checkpoint --status in_progress --next "Write the refund test"
```

The text at session start and after a compaction then shows both, if the hook ran. If it does not appear, run `ws brief`. More: [keep your next step through compaction](keep-the-next-step-through-compaction.md).

## What none of these can do

They cannot bring back a decision that nobody wrote down. Claude can still overlook a note, and its own summary may hold an older next step beside the new one. So ask the question above after each compaction.

Sources, read on 2026-12-23: [what survives compaction](https://code.claude.com/docs/en/context-window#what-survives-compaction), [memory](https://code.claude.com/docs/en/memory), [compaction instructions](https://code.claude.com/docs/en/costs), [hook after compaction](https://code.claude.com/docs/en/hooks-guide#re-inject-context-after-compaction).
