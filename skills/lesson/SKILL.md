---
name: lesson
description: Use when the user asks to save a lesson or rule from a mistake (for example "add a lesson" or "remember not to do that again").
compatibility: Requires ws on PATH (pipx install ai-dev-workspace) and a Git repository initialized with ws start.
---

Use the user's requested lesson and verified session context to form one line: what happened → rule. Ask if either part is missing; omit secrets and private identifiers.
When verified context identifies relevant files or an area, suggest optional `--path "<relative repo glob>"` (repeatable) and `--area "<area>"` tags; do not guess paths. Run `ws lesson add "<what happened → rule>"` with the agreed tags, then `ws lesson search "<distinctive words>"` to confirm it was recorded. Report the saved rule briefly. Briefs prefer lessons matching files changed from the claimed task's starting commit, then its title/area.
