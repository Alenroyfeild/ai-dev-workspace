---
title: Suggest lessons from dead ends
duration_hint: 45s
status: Stable
ws_version: 0.4.0
---
## Problem
The same dead end gets hit in several tasks, but nobody turns it into a lesson, and old lessons drift or repeat.
## Steps
```sh
ws start --yes
ws lesson add "Convert money to integer cents before comparing prices"
ws lesson suggest
ws start --undo
```
## Guidance
`ws lesson suggest` is read-only. It lists lesson candidates from dead ends repeated across tasks, near-duplicate lessons and lessons whose paths match nothing in the workspace or linked repo. `--json` prints the same result for scripts.
It saves nothing; after review, save a lesson with `ws lesson add`.
Limits:
Suggestions are matched on wording and paths, so some are wrong or missed; you decide what becomes a lesson.
The path check is skipped when the repo has no git file list.
## Narration
Lessons help only if someone writes them down. The suggest command reads your saved dead ends and lessons and lists candidates: dead ends that repeat across tasks, lessons that say nearly the same thing, and lessons that point at files that no longer exist. It never saves anything. You review the list and add a lesson yourself when one is worth keeping.
