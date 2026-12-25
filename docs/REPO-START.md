# Private memory from your repo

Not ready to wire a repo? `ws demo` shows the save-and-resume loop offline in a sandbox it removes afterwards, and `ws start --dry-run` lists what setup would write without writing it.

Run `ws start` inside the Git checkout. It previews each repo file it would write and
only counts the private workspace files (`ws start --dry-run --diff` lists them), asks once,
and stores memory in ~/.ai-dev-workspace/<repo-name>. Use
`--workspace <dir>` to choose another external folder, or `--yes` for scripts.
If it finds notes that do not seem to belong to this project, it stops and prints [both ways on](#another-project-in-the-same-folder).
The current branch names the automatically claimed task. Run it again for status.
`ws start` names the task for the current branch after it: characters such as `/` become `-`, long names are cut at 80 characters, and a hash suffix is added only if that name is already taken (`fix/login-bug` gets `fix-login-bug`). A branch you switch to after setup gets its task later, when an assistant session starts there or your first `ws remember` or `ws checkpoint` creates it; that ID is `BR-` plus a 10-character hash, and running `ws start` again does not create it. Existing branch tasks keep their IDs and saved text. Next action stays empty until you save a real checkpoint; setup does not count as remembered work.

If your home folder is kept in Git (or the folder you chose lies inside another repository), a
`git add -A` there would take your notes along. `ws start` says so before it writes and
names the line for that repository's `info/exclude`; `ws doctor` says it for a setup that
exists. ws changes nothing in that repository.

Claude gets .claude/rules/ai-dev-workspace.md, settings.local.json and a project
.mcp.json; Codex gets project hooks. Git's local info/exclude keeps all repo
additions private. If you delete or replace `.git` later, that file goes with it: run
`ws start` again before your next `git add`. If another project begins in the same folder,
run `ws start --undo`, then `ws start`: it shows the command for notes of its own.
Setup stops if a target file is tracked or is a symlink, with two
exceptions. A tracked .mcp.json, .cursor/mcp.json, .vscode/mcp.json or
.agents/mcp_config.json stays as it is and is left out, with a message: that assistant
gets no ws tools (MCP) from this setup, and the notes, the hooks and the `ws` commands
work without them. The instruction files are skipped with a message too: the Claude
rules file, and an old CLAUDE.local.md or AGENTS.override.md. Without the rules file, Claude gets the
rules from the session-start hook.

Your AGENTS.md keeps loading as before: ws writes no CLAUDE.local.md or
AGENTS.override.md, because either one stops its client from reading AGENTS.md.
Claude reads the short task-memory rules from the rules file. Codex gets them
from the session-start hook, so they arrive only after you trust the hook.

Setups made by 0.4.1 or earlier have both files. The next `ws start` removes them
and restores any text you had there before setup. A file you edited since is
kept, with a warning: move your lines elsewhere, delete it and run `ws start`
again. If your repo has its own CLAUDE.md, Claude skips AGENTS.md unless that
file imports it with a line `@AGENTS.md`; the old setup imported it for you.
Trust hooks/MCP in each client when asked. No assistant is launched by setup.
Detected Cursor, VS Code/Copilot and Gemini are offered in that same confirmation.
Their repo hooks, MCP entries and private instruction files are Git-excluded;
tracked secondary instructions are kept. Copilot cloud agents require a committed
copy: setup explains this and never commits or silently shares instructions.

In a second Git worktree of the same repository, `ws` uses the same private memory, with a separate task per branch, unless that worktree already has its own workspace. Run `ws start` there too for automatic loading; see [Git worktrees](ADVANCED.md#git-worktrees).

`ws start --undo` removes unchanged repo wiring, restores preexisting local
files and removes only its Git exclude block. Edited local files are kept and
reported; private memory outside the repo is retained. Nothing is committed.
Undo never deletes a file that Git tracks: it takes out only its own part where
that is safe, otherwise leaves the file as it is, and names it. A tracked JSON
file or `.codex/config.toml` that holds only what `ws` wrote, unchanged, stays
and is emptied (JSON: `{}`), so you can commit that. Where `ws` text or entries
remain in a tracked file, the last line names the file and what to take out.

To also delete the recorded private workspace, run `ws start --undo --delete-memory`
from the repo and confirm the displayed path and task count. Use `--yes` to confirm
in scripts. This permanently deletes its saved tasks and memory.
Deletion refuses symlinks or junctions in the workspace, and stops if another
listed repo is wired to it or cannot be inspected.

Codex MCP: if global Codex config already connects this workspace, start reports
"configured". Otherwise start creates `.codex/config.toml` only when it is absent
(Git-excluded, removed by `--undo`). An existing project config is never edited or
backed up: start prints the MCP block and its destination, and start and doctor show
"manual step pending" until the block stands in it as it was printed. Existing repo setups
offer the connection in one confirmation without replacing hooks or saved memory.
`ws connect codex` preview/`--write` remains available; it edits global config, with a backup.

Sources: [Claude local memory](https://code.claude.com/docs/en/memory),
[local settings](https://code.claude.com/docs/en/settings),
[MCP scopes](https://code.claude.com/docs/en/mcp),
[Codex project instructions](https://developers.openai.com/codex/guides/agents-md/),
[project config](https://developers.openai.com/codex/config-basic/),
[project MCP settings](https://developers.openai.com/codex/mcp/),
[hooks and trust](https://developers.openai.com/codex/hooks/),
[Cursor hooks](https://cursor.com/docs/hooks),
[VS Code local hooks](https://code.visualstudio.com/docs/agent-customization/hooks),
[Copilot instructions and harnesses](https://code.visualstudio.com/docs/agent-customization/custom-instructions),
[Gemini hooks](https://geminicli.com/docs/hooks/reference/).

## Another project in the same folder

After you rename or move a project, run `ws start` in its new place to connect its notes again.
Did it get a new `.git` too? Then run `ws start --workspace <folder of the old notes>` in a
terminal. `ws` shows what these notes are and asks whether it is the same project.

Notes stay when you delete or rename a project. If you then set up another project in the
same folder, `ws start` finds them. When they name commits and none of those is in your
repository, it stops, changes nothing and prints two commands: one for a new project, one
to go on with these notes. A folder that you name with `--workspace` is taken as your answer.
If you delete only `.git` and begin a new repository in the same folder, the old notes still
show there, also after `ws start`. Notes saved before the old project had its
first commit name none: `ws start` goes on with them and prints the command for notes of
their own. Use a new folder for a new project.
