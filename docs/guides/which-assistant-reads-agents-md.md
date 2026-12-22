# Which assistant reads AGENTS.md and CLAUDE.md, and how to keep one source

Keep shared rules in `AGENTS.md`. Claude Code reads it when there is no `CLAUDE.md` or `CLAUDE.local.md` in your folder or above it.
If you have a `CLAUDE.md`, add the line `@AGENTS.md` to it. Gemini CLI needs a setting.
You do not need `ws` (AI Dev Workspace) for any of this: it does not load instruction files.

## Who reads what

Checked against each product's documentation on 2026-12-22. These pages change, so follow the link before you rely on a row.

| Assistant | `AGENTS.md` | `CLAUDE.md` | Its own file | Source |
|---|---|---|---|---|
| Claude Code | When no `CLAUDE.md` or `CLAUDE.local.md` applies (v2.1.277 or later; a setting reads both) | Yes | `CLAUDE.md` | [memory](https://code.claude.com/docs/en/memory) |
| Codex | Yes; `AGENTS.override.md` wins; one file per folder; 32 KiB limit by default | Not one of its default names | `AGENTS.md` | [AGENTS.md guide](https://learn.chatgpt.com/docs/agent-configuration/agents-md) |
| Cursor (its rules page now leads to Grok Build docs) | Yes, root and subfolders | Not mentioned there | `.cursor/rules/*.mdc` | [rules](https://docs.grok.com/build/agents-window/rules) |
| GitHub Copilot CLI | Yes | Yes (also `GEMINI.md`) | `.github/copilot-instructions.md` | [support table](https://docs.github.com/en/copilot/reference/custom-instructions-support) |
| Copilot Chat in VS Code | Yes | No | `.github/copilot-instructions.md` | [support table](https://docs.github.com/en/copilot/reference/custom-instructions-support) |
| Gemini CLI (its page says Antigravity CLI replaced it) | Only if `context.fileName` lists it | Not mentioned there | `GEMINI.md` | [context files](https://geminicli.com/docs/cli/gemini-md/) |
| Antigravity | Yes | Not mentioned there | `GEMINI.md` | [rules](https://antigravity.google/docs/rules) |

## Keep one source

1. See what you have. Claude Code also looks in the folders above this one.

```sh
find . -maxdepth 2 \( -name 'AGENTS*.md' -o -name 'CLAUDE*.md' \)
```

2. Put the shared rules in `AGENTS.md`. If you have no `CLAUDE.md`, stop here for Claude Code.

3. If you keep a `CLAUDE.md`, import the shared file and delete any copied rules from it by hand:

```sh
printf '\n@AGENTS.md\n' >> CLAUDE.md
```

The import is in the [Claude memory docs](https://code.claude.com/docs/en/memory), which also describe a symlink.
Use the import if anyone works on Windows.

4. For Gemini CLI, add this to `.gemini/settings.json`, keeping the settings you already have:

```json
{"context": {"fileName": ["AGENTS.md", "GEMINI.md"]}}
```

5. Check it in a new session. The documentation of each product says how to see what was loaded; asking the assistant to
quote one of your rules is a rough test.

## If you also use ws

`ws audit` is read-only and lists the instruction files it found in the repository:

```sh
ws audit
```

With a `ws` newer than 0.4.1, `ws start` leaves your `AGENTS.md` and `CLAUDE.md` as they are. It adds its own private files for task memory, and offers to copy their text
into that memory; the preview shows this before you answer, and `--no-import` skips it.
Rules say how to work. The decisions and next step of one task are separate: you save those, and `ws` shows them again.

## When you do not need this tool

For this job, you never do: the files and one setting above are enough.
