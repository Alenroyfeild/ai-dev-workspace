---
title: Save what passed
duration_hint: 45s
status: Stable
ws_version: 0.4.0
---
## Problem
After a session ends, the next one cannot tell whether the tests passed, on which commit, or whether anything changed since.
## Steps
```sh
ws start --yes
ws task new T-1 "Add tests"
ws claim T-1
ws check --task T-1 --next "Review the result" --tail 3 -- python3 -c "print('ok')"
ws resume T-1
ws start --undo
```
## Guidance
When the command passes, `ws check` saves an Evidence line: the command, exit 0, the short commit and the UTC time. `ws resume` and the brief then say whether that check is still current, or list the commits and files changed since, so you know to rerun it.
`--tail N` prints only the last N lines of a long check and keeps the full redacted output in the task's `logs/` folder, newest five kept.
Limits:
Evidence shows that a command passed on a commit, not that the change is correct; rerun the check before relying on it.
A passing check is only as good as the command you chose.
## Narration
A saved note that says tests passed is only useful if the next session can trust it. The check command runs your command, and when it passes it saves the command, the commit and the time as evidence. The next `ws resume` shows that evidence line, and says whether the check is still current or what changed since. For long output, ask for just the last few lines; the full redacted output is kept in the task logs. Rerun the check before relying on it.
