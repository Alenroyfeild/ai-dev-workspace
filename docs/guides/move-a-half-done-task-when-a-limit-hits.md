# Claude Code usage limit reached: how to continue the task in Codex or another assistant

If ws was already set up and its hooks approved before the limit, ask your assistant to save the decision, next step and what failed with ws while it can still respond. If the limit has hit, use the plain-file or manual command alternatives below. The other assistant may need you to ask it to run ws brief.

Write a short file: the goal, what is done, the next step and what failed. Ask the other assistant to read it and check it against Git.
That works with any assistant and needs no tool. You can write the file yourself, so it works after the limit too.
If you can wait, Claude Code (v2.1.234 or later) can continue the task after the limit resets ([usage limits](https://code.claude.com/docs/en/costs)).

## A plain file

In the repository, add the notes. `>>` keeps anything already in the file.

```sh
cat >> HANDOFF.md <<'NOTES'
# Handoff
Goal: fix the login timeout
Done: the failing test is written
Next step: renew the token in client.py
Do not redo: a longer timeout only hides the bug
NOTES
git status --short
git diff --stat
```

If Git opens a pager, press `q` to leave it.

Open the other assistant in the same folder and say:

> Read HANDOFF.md, check it against git status and git diff, then continue with the next step.

Delete the file when the task is done, or keep it out of your commits.

## If it happens often: ws

`ws` (AI Dev Workspace) keeps the same notes per Git branch, outside the repository, and its hooks show them when a session starts.
Install it as in the [quick start](../../README.md#quick-start). On your task branch, run setup and answer `y`:

```sh
ws start --assistants claude,codex
```

Save as you go, not only at the limit:

```sh
ws remember "The token is renewed in client.py, not by each caller."
ws checkpoint --status in_progress --next "Renew the token in client.py" --note "Do not redo=A longer timeout only hides the bug"
ws brief
```

These are terminal commands, so you can run them after the assistant has stopped.
Then open the other assistant in the same folder and trust the hooks when it asks. Codex skips new hooks until you trust them
([Codex hooks](https://learn.chatgpt.com/docs/hooks)). `ws brief` prints the same notes if you prefer to paste them.

For an assistant without hooks, or on another computer, write a file to take along:

```sh
ws export --handoff -o ws-handoff.md
```

It does not overwrite an existing file. Delete it after use, so you do not commit it by mistake.

## What this does not do

- It does not move the chat. The other assistant gets your notes and the files in the repository.
- It does not resume a stopped run or raise a limit.
- Save what matters yourself. Automatic capture misses most decisions said in everyday words,
  and it reads the assistant only from its last message.

## When you do not need this tool

- The limit resets soon and you can wait.
- You move rarely: the plain file above is enough.
- You stay with one assistant: reopen the same conversation ([Claude Code sessions](https://code.claude.com/docs/en/sessions),
  [Codex commands](https://learn.chatgpt.com/docs/developer-commands)).

See the [Two assistants, one project](two-assistants-one-project.md) manual example.
