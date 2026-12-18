---
title: Guards for Codex and Gemini
duration_hint: 45s
status: Preview
ws_version: 0.4.0
---
## Problem
A guard that only protects one assistant leaves the others free to run destructive commands in the same repo.
## Steps
```sh
ws start --yes
ws pack add guards
ws start --yes
ws packs
ws start --undo
```
## Guidance
Preview (fixture-tested; not verified in a live Codex or Gemini CLI session): with the guards pack on, `ws start` also writes `.codex/rules/ai-dev-workspace.rules`, so Codex itself forbids `git reset --hard`, `git clean -f`, force push, remote branch deletion and recursive delete on home or root.
`ws connect gemini` and `ws start` write a `BeforeTool` hook in `.gemini/settings.json` that denies the same risky shell commands and secret writes. Edits that remove or weaken the guard are denied too. Turning the pack off removes the Gemini hook and the Codex rules file.
Limits:
Guards are a safety net for common mistakes, not a security boundary; obfuscated commands can get past them.
Codex loads project rules only for trusted projects, and the hook still does the full check.
## Narration
The guards pack now covers more than Claude Code. With it on, starting a repo also writes a Codex rules file and a Gemini hook, so risky commands like a hard reset or a force push are refused in all three assistants. Edits that try to weaken the guard are refused as well. This is fixture-tested rather than checked in a live session, and it is a safety net for mistakes, not a security boundary.
