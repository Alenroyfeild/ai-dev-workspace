# Spec Kit, OpenSpec or beads with Claude Code and Codex: one name for the spec and its saved notes

After setup and hook approval, tell your assistant the exact spec task ID and ask it to create or claim that task and save your next step with ws. Verify which task was selected; the manual commands below are an alternative for explicit advanced task naming.

If you plan with [Spec Kit](https://github.com/github/spec-kit), [OpenSpec](https://github.com/Fission-AI/OpenSpec) or [beads](https://github.com/gastownhall/beads), those tools already name the work. Give `ws` the same task ID. Your spec folder, issue and memory can then point at the same work. `ws` does not read or write those tools' files. It uses your string as a task name.

Task ids may use letters, digits, dot, dash and underscore, start with a letter or digit, and be at most 80 characters (`ws task new` rejects anything else).

Use a repository that is connected already (see the [quick start](../../README.md#quick-start)). Connect it before you create the spec branch: `ws start` makes a task for the branch it runs on, and the ID that your planner chose is then still free.

## Spec Kit

Spec Kit's `/speckit.specify` creates a feature spec directory, for example `specs/003-chat-system/`. With its Git integration it may also create a branch, but the names need not match ([Specify documentation](https://github.com/github/spec-kit/blob/main/templates/commands/specify.md)). Check both actual names; the following example assumes they match.

```sh
ws task new 003-chat-system "Chat system" --branch 003-chat-system --repo .
ws claim 003-chat-system
ws checkpoint 003-chat-system --status in_progress --next "Write the message model"
```

On that branch, `ws checkpoint` and `ws brief` without an id use this task. Caveat: if your branch has a slash (`feature/003-chat-system`), `ws` rejects it as an id; use the part after the slash and pass `--branch` with the full branch name.

## OpenSpec

An OpenSpec change lives in `openspec/changes/<name>/`, for example `openspec/changes/add-dark-mode/` ([OpenSpec concepts](https://github.com/Fission-AI/OpenSpec/blob/main/docs/concepts.md)). Use the folder name:

```sh
ws task new add-dark-mode "Add dark mode"
ws claim add-dark-mode
ws checkpoint add-dark-mode --status in_progress --next "Add the theme toggle"
```

Caveat: archiving moves the folder to a dated name (`openspec/changes/archive/2025-01-23-add-dark-mode/`). The task keeps the original name; mark it done with `ws checkpoint add-dark-mode --status done`.

## beads

beads ids look like `bd-a1b2`, with child ids like `bd-a3f8.1` ([README](https://github.com/gastownhall/beads)). Find the id with `bd show <id>`, then:

```sh
ws task new bd-a1b2 "Fix login retry"
ws claim bd-a1b2
ws checkpoint bd-a1b2 --status in_progress --next "Add backoff"
```

Dots are allowed, so `bd-a3f8.1` works too. Caveat: do not add a space or a `#` (`#42`, `bd a1b2`); `ws` rejects them with "Use letters, digits, dot, dash or underscore in task IDs".

## What `ws` does not do

- It does not read, write or sync `specs/`, `openspec/` or beads data. Changing a status in one tool does not change the other.
- It does not check that the id exists in the other tool. A typo makes a new, unrelated task.
- It does not rename a task when the other tool renames or archives its item.

See [Commands](../COMMANDS.md) for the full command list.
