# Long runs with ralph-loop

Anthropic's official `ralph-loop` Claude Code plugin ([source](https://github.com/anthropics/claude-plugins-official/tree/main/plugins/ralph-loop)) keeps one session working on the same prompt until a check passes. ws supplies what the loop lacks: saved state that survives compaction. ws does not install or manage the plugin.

## How the plugin works

A Stop hook blocks the session from ending and feeds the same prompt back. Its state is `.claude/ralph-loop.local.md`, tied to the session that started the loop. The loop ends when the last assistant message contains `<promise>TEXT</promise>` with exactly the promise text you set, or when `--max-iterations` is reached (the default is unlimited). There is one promise string only: no second one for "blocked". On Windows the plugin needs Git Bash.

## When a loop fits

Use it for a task with an automatic check: tests that must pass, a linter that must be clean, a migration with a verifier. Do not use it for work that needs judgment, design decisions or production debugging; the loop cannot tell good from passing, and nobody is there to decide.

## Prompt template

Always set `--max-iterations`. It is your only stop when the task is stuck, because printing the promise means done, never "gave up".

The plugin pastes your arguments into a shell command line. Put the prompt in single quotes and leave out apostrophes. Inside double quotes, backticks and `$` would run as commands when the loop starts, and `<` or `>` would be read as file redirects. Example for task T-12 whose check is `python3 -m pytest tests/test_parser.py`:

```text
/ralph-loop 'Task T-12. Start with ws resume T-12 and follow its next action. Do one step. Run python3 -m pytest tests/test_parser.py. Then record the result with ws checkpoint T-12, status in_progress, and the exact next step as next. If the check passes, use status review in that checkpoint and print <promise>CHECK PASSES</promise>. Never print the promise while the check fails.' --completion-promise 'CHECK PASSES' --max-iterations 20
```

Each iteration then starts from the saved next action and blockers, not from chat history. If the loop reaches the limit, the last checkpoint holds the state; run `ws resume <ID>` yourself and decide. Record a real blocker with `ws checkpoint <ID> --status blocked --next "<what unblocks it>"` and stop the loop with `/cancel-ralph`. The `pickup` skill does the same as `ws resume`; the `handoff` skill does the same as `ws checkpoint`.

## How the ws hooks interact

Claude runs every matching hook for an event, and a block from any of them wins. ws installs SessionStart, PreCompact, Stop and UserPromptSubmit hooks, so they run alongside ralph's Stop hook.

- The ws Stop hook (`ws nudge`) can block once. It does when work is unrecorded or a claimed task has no checkpoint for 30 minutes, and it asks for a checkpoint. It does not block again when `stop_hook_active` is set, so it cannot trap the loop. The checkpoint step in the template keeps it quiet.
- PreCompact tells the summary to keep the stale-checkpoint reminder. Compaction will happen in a long run; the task record is what survives it.
- With the `guards` pack, the PreToolUse guard still screens risky commands and edits on every iteration. The loop does not bypass it.
- Add `.claude/ralph-loop.local.md` to `.gitignore` if your repo does not ignore `*.local.md`. The ws template `.gitignore` already contains `*.local.md`, which covers it.

## Cost

Each iteration is a full turn in the same session, and the context keeps growing. Pick a small `--max-iterations`, check progress after the first few rounds, and clear the loop with `/cancel-ralph` if it repeats itself.
