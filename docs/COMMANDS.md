# Commands

## Core

These ten commands are the core of the handoff loop. Flag variations, including `ws start --undo`, belong to the same command. Most commands run inside a workspace or a repo connected by `ws start`.

| Command | What it does |
|---|---|
| `ws start [--dry-run] [--yes] [--diff] [--assistants LIST] [--workspace DIR] [--undo] [--delete-memory] [--memory-dir DIR] [--no-import] [--no-capture]` | In a code repo, connect it to private memory outside the checkout (default `~/.ai-dev-workspace/<repo-name>`). Before asking, it lists the files it writes in your repository and gives the number of files in the private folder. `--dry-run` shows the same plan and changes nothing. `--diff` names every file and adds the changed lines of the assistant files, masked; it works with and without `--dry-run`. `--yes` skips confirmation and can be combined with `--diff`. `--assistants claude,codex` wires only the named assistants (comma-separated; an unknown or empty list is refused and the valid names are printed). Without it, start wires Claude and Codex plus any assistant it detects. When `WS_ROOT` names another folder that already holds notes of this repository, it stops, changes nothing and prints both ways on. If you moved the private folder, `ws start --workspace NEW-PLACE` connects the repo to it again after one question; `--yes` does not answer it, because a backup copy looks the same. If it finds notes that do not seem to belong to this project, it stops, leaves them unchanged and prints [both ways on](REPO-START.md#another-project-in-the-same-folder). `--undo` removes unchanged repo wiring, keeps private memory, and prints the exact commands to reconnect the retained workspace and selected assistants. With `--undo`, `--delete-memory` previews the recorded workspace and task count, then permanently deletes it after confirmation unless another repo is still wired to it. `--memory-dir` and `--no-import` control the memory import (see Import existing memory). |
| `ws remember "<decision>" [--task ID] [--replaces N|text] [--team] [--yes] [--author A]` | Save one decision (for example `"use Postgres, not SQLite"`) in your claimed task, optionally replacing an earlier one. The next brief lists it first. Secrets and `<private>` text are removed; text marked `#private` is refused, here and wherever a command saves into a task. `--team`, `--yes` and `--author` only apply when sharing: see Share with a team below. |
| `ws checkpoint [ID] --status <s> [--next "<exact next step>"] [--note "Section=text"] [--expected-sha SHA] [--worker W] [--token T]` | Save status and the exact next step, for example `ws checkpoint T-1 --status in_progress --next "Test input"`. Without an ID it saves to your only local claim, or on a branch to that branch's task. `--next` is required unless the status is `done`. Status: `backlog`, `ready`, `in_progress`, `review`, `blocked`, `done`. `--note` is repeatable; `ws checkpoint --help` lists valid sections. A note replaces your earlier text of that section; two notes for the same section are both saved. Under Evidence the results of `ws check` stay, under Handoff each `Decision:` with its indented lines and reason and what was captured or imported, and under Do not redo and Failures all earlier entries. A task that leaves `blocked` keeps its blocker until you clear it with `--note "Blockers=None yet."`; the reply says so. `--expected-sha` refuses the save if the task changed since you read it. `--worker` and `--token` default to the claim saved on this machine; pass them only to act on a claim from elsewhere. |
| `ws brief [--refresh]` | Print task memory in under 280 words: decisions, next action, blockers, matching lessons. `--refresh` also updates the saved task summary in existing assistant instruction files. In Claude Code and Codex the session-start hook hands it over by itself once you have approved the hooks; if it does not appear, run `ws brief`. To read another task, use `ws task show <ID>`; `ws brief` takes no task ID. |
| `ws check -- <test command>` | Run a test, build or linter and save its result. When a pass saves review status, the output is `Check passed; task status saved as review.`, with the command that finishes the task. If files change later, the brief says so and names the command to run again when it can. Only files of the project are compared: not ignored files, Python's cache, settings outside it, or another version of Python or a package. Works without a saved next step too; `--next "<exact next action>"` before `--` saves one with it. [All options and limits](#tasks-and-checkpoints). |
| `ws task new <ID> "<title>" [--objective T] [--branch B] [--repo R]` | Create a task record without claiming it. |
| `ws task list` | List task IDs and their saved state before choosing work. |
| `ws task list --unfinished [--sort oldest\|newest]` | Show up to 20 tasks in backlog, ready, in progress, review, blocked or conflicted. Conflicts come first; only their ID and status are shown because the record is unresolved. A final line names the count of remaining unfinished tasks or tasks with unknown status (stderr when piped). Each row has ID, status, branch, last recorded checkpoint or remember time (UTC) and next step. Oldest saved first by default; unknown dates come last in either order. A claim and the automatic first branch checkpoint are not saves. Read-only. |
| `ws task show <ID> [--section "Next action"] [--item N]` | Read saved task text. Repeat `--section` for the evidence, blockers or full handoff. What stands in `<private>` is left out, and a line with `#private` or with `/private` at its start; open the file to read it. `--item N` prints the numbered decision or captured block exactly as saved, with its indented lines; MCP `read_task` accepts `item: N`. |
| `ws claim <ID> [--worker W]` | Take a task as `$USER`, or as `--worker`. |
| `ws release <ID> [--worker W] [--token T]` | Give the task back. `--worker` and `--token` default to the claim saved by `ws claim`. To recover a claim whose owner has stopped, pass the owner and the token you observed; a changed token refuses the release and nothing changes. |

The README lists the everyday commands. Use `ws task list` to locate work, `ws claim <ID>` to resume it, and `ws task show <ID>` to read the complete record when the brief points to truncated context. On a new branch with no task, the first `ws remember` or `ws checkpoint` creates and claims the branch task, the same one the session-start hook would create; a done branch task is not reopened by a save.

While nobody has saved a decision on a new branch, the brief, the session-start text and the resume page also show up to three decisions of the branch it was made from, then of branches that were merged before it started. Each line starts with `From branch <name>`, and says so when the last decision there is newer than your branch, or when nothing was saved there for more than 14 days; nothing is copied into the new task, and the lines end with its first saved decision. `ws` goes by what Git noted on this computer (`git reflog`), so it shows nothing after a squash merge or once the reflog has expired. For a branch that you fetched, and after `git worktree add -b <new>` without a start branch, it does not know the source: there only merged branches count.

### Core MCP tools

The default MCP profile lists seven tools: `brief`, `find_task`, `read_task`, `checkpoint`, `remember`, `search_vault`, `add_lesson`. See [MCP](MCP.md) for their schemas and client setup.

## Experimental

The remaining command reference is [Experimental](EXPERIMENTAL.md) and may change or be removed.

Most commands run from inside a workspace folder, or with `WS_ROOT` set. `ws demo`, `ws start`, `ws init`, `ws audit`, `ws trace-check` and `ws doctor` work without one. In a terminal, commands print plain lines. In a pipe, commands that report a state or a save (`ws status`, `ws needs-you`, `ws task list`, `ws remember`, `ws checkpoint`) print JSON, and `WS_JSON=1` forces that in a terminal too. Commands that print a text to read, such as `ws brief`, `ws resume`, `ws recap` and `ws pr-notes`, print the same text everywhere. `ws --workspace-root DIR <command>` points one command at a workspace explicitly (hooks use it), `ws --version` prints the version, and `ws help` lists daily commands, starting with `start`, `remember`, `checkpoint`, `brief`, and `check`; `ws help all` lists every command.

### Daily use

| Command | What it does |
|---|---|
| `ws demo` | Try remembered decisions in a throwaway workspace, from any folder, with no assistant or network: saves a sample decision, reads its brief in a fresh process, shows what a new session is told when the code changed after a passing test (needs Git), then removes the demo files. Your own workspace and assistant settings are not touched. |
| `ws nudge` | Print the checkpoint reminder for unrecorded work. Use `ws nudge --pause` to pause the current session's reminder, then `ws nudge --resume` to resume it. The Stop and pre-compact hooks run it (`--hook`, `--client` as for `ws brief`). |
| `ws status [--text] [--json] [--versions]` | Workspace overview. If another assistant received the same task's brief later and notes were saved after that receipt, status suggests refreshing the earlier assistant. This is not a claim about who saved or what either assistant read; a manual brief does not update the recorded hook hand-over. `--versions` reports local CLI, workspace version and pending proposals, and recorded wiring per linked repo without writes or a network check. `--text` gives a readable summary. `--json` prints JSON even in a terminal. |
| `ws needs-you [--text] [--json]` | List what is waiting on you: tasks in `review`, `blocked` tasks with their blocker, tasks with git conflict markers, and worker runs waiting for you (`ws worker review`, or `discard` when blocked and `accept` when already approved). Each item shows the command to act on it. A task in `review` or `blocked` also says when its last recorded check is older than the code, failed (then also whether the last pass still matches the files), or cannot be compared; conflict and worker items show no check state. A task in `review` whose next step only says that it is finished (`Done`, `Finished`, `Complete`, `Completed`, `Nothing`, `Nothing left`, `Nothing left to do` or `None`) is named in one line at the end, unless a checkbox, a blocker, a failure, a risk or its check is open. More than three "Cannot tell" answers become one line at the end that names the tasks (`--json` keeps each answer). In a partial clone the check cannot be compared, so nothing is downloaded. A task in progress is not listed, also when its last recorded check failed: an empty list says `No pending reviews, blockers or worker requests.`, not that everything passed. Read-only. |
| `ws resume [ID]` | Read bounded task state, next action, blockers, what not to retry, latest checkpoint, matching lessons and local notices in one result; MCP `brief` returns the same view. An automatically opened branch task without an explicit checkpoint says `Last checkpoint: Not saved yet (branch task opened automatically)`. It counts saved decisions that did not fit and names where to read them, and keeps the warning about an outdated check also when the page is full. The result shows checkpoint commands when safe. Notices are local and read-only; `ws notices` refreshes them. |
| `ws audit [repo] [--text]` | Score a repo's AI assistant setup (instruction files and size, references to missing files, memory, hooks, MCP server count, stale tasks) and list the top 3 fixes. Read-only, offline, safe to paste. `--text` forces the readable summary. |
| `ws doctor` | Show what is installed, which assistants are configured and what is missing for setup. Optional products are listed separately by `ws tools` (doctor JSON retains the catalog). `--mcp` runs the MCP connection checks; each server gets 10 seconds, or `WS_MCP_DOCTOR_TIMEOUT` seconds if set. In a terminal it prints a short text summary starting with an `OK:` or `Needs attention:` line (`--text` forces it); piped output and scripts get JSON, and `--json` forces JSON in a terminal. It also lists user-level allow rules that apply to every project and deserve a second look (`broad_allows`): Codex "always allow" lines in `$CODEX_HOME/rules/*.rules` and Claude `permissions.allow` entries in the user `settings.json` that allow `git push`, `git clone`, every git command, every shell command, or what looks like a one-off command (an absolute path, or five or more words). This is advice only and does not change the first line. `--support` prints a local counts-only support card as JSON (no paths, task text or errors) that you can paste into feedback. |

Details:

- Restart the assistant session after `ws start --undo` or `ws team unlink`. A running session keeps its MCP server.
- Claude and Codex hooks can capture decisions and summaries that carry a cue word. Captures are redacted, unverified and best-effort. A session in which the assistant used no tool at all, only talked, is not captured; save what you decided there with `ws remember`. What an assistant only says about test results ("All tests pass") is not captured; `ws check` records a result. Save important corrections with `ws remember`, and use `/handoff` for progress notes. Claude post-done follow-up requires a verified Bash checkpoint (directly or after && checks), or an MCP checkpoint whose result includes the nonce.
- After `claude --resume` or a fork, the checkpoint proof is in the earlier transcript, so post-done capture does not run (fails closed).
- `ws brief` lists newest captured constraints and explicit decisions first, then next action and blockers, then long Handoff prose and matching lessons. `[truncated: see task record]` marks clipped context; read the task's sections for the full text. When a decision is left out, the brief names the command that shows it. It cannot recover decisions missing from the saved record.
- `Next action saved 2 h before the newest decision; check that it still fits.` (or `before the last passed check.`) appears under the next step in the brief when at least one hour lies between them. The step can still be right. A step with no recorded time has no such line.
- `Last passing check: <cmd> at <sha>, N commit(s) and M file(s) changed since; rerun before relying on it.` appears in the brief and `ws resume` when the task holds a `ws check` Evidence line: `still current` only when the working-tree fingerprint `ws check` took before running the command equals the one now, in the same checkout (ignored files do not count; committing the same edits keeps it current); `cannot tell whether it still matches these files (...)` with a reason for a record without a fingerprint (made by an older ws), one whose files could not be recorded (`the tested files could not be recorded`, for example a submodule or nested repo; `ws check` saves the reason on this machine and the line adds it when there is one, such as `nested repo or submodule`, `changed while reading`, `symlinked parent`, `too large`, `time budget`), one from another checkout or worktree, a command that edited files while it ran, one that ran before the first commit (`no commit was recorded with it`), or a git error; `commit is not in this repo; rerun it` when the commit is gone. When the task's branch is not the one open in this folder, `still current` also needs that branch to hold the tested files, as `ws needs-you` compares them; otherwise the line reads `the task's branch has changed since` or `cannot tell whether it still matches these files (the task's branch could not be compared)`; a done task whose branch is deleted keeps `still current`. The latest passing check is the one named, plain or `--tail`; if the newest recorded check failed, the line adds `the last recorded check failed: <cmd>` and still says whether the pass matches the files. With failed checks only it reads `Last recorded check failed: <cmd>; no passing check is recorded.` Freshness compares raw bytes and executable bits of tracked and non-ignored untracked files, and symlink targets, in the same checkout. Files hidden from `git status` with `assume-unchanged` or `skip-worktree`, and files rewritten under a line-ending filter, still count because ws reads the bytes on disk. When only documents (`.md`, `.markdown`, `.rst`, `.adoc`) were edited, added or deleted since, the line names them: `<cmd> at <sha>, only README.md changed since; run it again with ws check if it uses that file`. The result is still out of date; `ws` cannot tell whether the command reads them. Submodules (gitlinks), nested repositories, a different reading checkout, unreadable files, and scans that exceed the time, 100,000-path or 256 MiB budget yield unknown. Reading and recording never write to the repo (no staging, no Git objects). Ignored files, workspace-managed files, environment, dependencies outside that set and concurrent edit-and-revert activity are not covered. No line appears if there is no recorded check, or a pass but no task repo; saved commands are never run; the line is dropped before the size limit is exceeded. In the brief (not `ws resume`), when the tested code has changed and `ws check` ran that exact line on this computer with 0.5.0 or later, the line reads `First: run the last check again, the code changed since: ws check -- <cmd>` instead (with `--task <ID>` when a save without an ID would not find this task). Run it exactly so: only a run through `ws check` is recorded, so after a direct run the line stays. It needs `ws` on the `PATH`; without it the line only informs. Every other result that is not `still current` (a record from someone else or another checkout, a masked or cut command, a newer failed check) is marked `(possibly outdated)` there and reads `not verified now` instead of `rerun before relying on it`; a commit that is gone reads `not verified` and names no command: the brief never asks an assistant to run a command that `ws` cannot tie to you.
- `Failed earlier, not run again since: <cmd>.` stands in the brief and `ws resume` when a `ws check` failed and other checks ran after it. It goes away when the same command passes in the same folder of the same checkout, or a command that covers it: `pytest` covers `pytest tests/test_a.py` (not when `testpaths` in your pytest settings names other folders only), `pytest tests/test_b.py` does not, and `make` does not cover `make lint`. ws knows this only of common test programs; any other command answers for itself alone. A check that began before the failure does not settle it. The start line then ends with `1 earlier failed check not run again since`, and `ws checkpoint --status done` warns, but does not refuse. For a test that no longer exists, delete its line under Evidence in the task file.
- `Memory check` flags changed or undone code, watching files named in the next action, the saved Handoff, and the latest captured lines. Lesson paths that match nothing show `(paths gone)`; more than three matches collapse to `Lessons: N more`.
- `ws brief --refresh` (and every checkpoint) updates existing Copilot and Cursor native blocks. `ws brief [--client C] [--hook]` and `ws nudge [--client C] [--hook]` also accept `--client claude|codex|cursor|gemini|vscode|antigravity` (default `claude`) and `--hook` (read hook input on stdin; the installed hooks pass `--hook`, plus `--client <name>` for assistants other than Claude).
- `ws nudge --pause` queues a pause for 10 minutes; the next nudge hook binds it to that hook session for up to 24 hours. With several sessions active, the first one to run its nudge hook gets the pause. `ws nudge --resume` queues a resume for the next hook session. SessionEnd hooks clear the matching pause; clients without a session-end hook rely on the 24-hour expiry. Repeated-failure guards and the Stop hook's unrecorded-work check remain active while paused.
- In Claude Code and Codex, the session-start hook also shows one line, for example `Remembered: 3 decisions · last recorded check still counts · next: ...`, or how to save memory when there is none. After a `ws check` it says whether that result still counts for the code you have now: `last recorded check still counts`, `last recorded check older than the code`, `only README.md changed since the last recorded check`, `last recorded check failed` (with a word on the last pass, when there was one) or `cannot tell whether the last recorded check still counts`. A command that could not start is not recorded. Other clients get the brief only ([what each assistant saves and shows](SETUP.md#what-is-saved-and-shown-without-being-asked)).
- When saved notes could not be read, the session still starts, and that line says so: `Memory NOT loaded: <file> is empty. Next: restore it from a backup; until then the next save starts a new task.` It comes back at every start until the file is right again or a save has made a new task; `ws validate` still names the file then. It also comes when the whole private folder is gone or was moved, when `.ws-start.json` or `workspace.json` is damaged, and when the main folder of a linked worktree was renamed. `Memory only partly loaded` names the parts a record lost since the last start; it ends once the record is changed. Clients without a line for you give both to the assistant only.
- `ws status` and `ws doctor` say for each connected assistant when a session hook last handed over the brief, and for which task (JSON: `brief_handovers`). Handed over means `ws` printed it for the assistant, not that the model read it; `ws brief` run by hand and briefs read through MCP are not recorded, and nothing from before this version is. The record stays in the workspace's `.ws/` folder.
- `ws status` and `ws doctor` show `Codex goals: N active, M complete` for Codex goals that mention an in-progress task. `ws checkpoint --status done` hints while one is still active. Read-only; close goals in Codex.
- `ws start` creates `.codex/config.toml` only when absent, with a local undo record. If global Codex config already connects this workspace, start and doctor report "configured" (config files written; a new Codex session verifies it, and "CLI not found" shows when `codex` is not on PATH). Otherwise an existing project config is never parsed or edited: start prints the MCP block and destination, and start and doctor show **manual step pending** until you paste it yourself. `ws connect codex --write` still edits global config, with a backup. See the [Codex config docs](https://learn.chatgpt.com/docs/config-file/config-basic).

A newly linked teammate's brief includes one recent product, domain and repo knowledge card, labelled untrusted, until their selected task has a saved next action or task memory. These summaries fit the existing 280-word budget; saved private decisions still take precedence. Use `ws know list --layer team` for the catalog.

#### Save a correction

After `ws start` has created and claimed your branch task, save a correction before you close the session:

```bash
ws remember "store totals in integer cents" --replaces float
ws brief
```

Check that the corrected decision appears in the brief and the old one does not. You can also ask your assistant to save it with the MCP `remember` tool and its `replaces` argument, then confirm with `ws brief`. A correction made only in chat is not a reliable saved record.

- `--replaces` takes the number that stands before the earlier decision in the brief (`[2]`; the newest one stands there without a number), or text that matches exactly one. This can also be a decision that was only said in a session: the session stays in the task, and the brief no longer shows that sentence until it is said again. Text is looked for in the saved decisions first, and only then in the said ones. No match, or several, saves nothing and lists the candidates.
- When a new decision contradicts one that stays saved, `ws remember` names the old one and prints the command that replaces it. Until then the brief and `ws resume` say `Check this note: ...` when they have room for it, and `ws validate` always lists it. Only plain cases count: one decision picks what the other rejects (`Use Postgres, not SQLite` and `Switch to SQLite`), the same sentence with and without `never`, or with another amount (`Retry after 3 failures`, `Retry after 5 failures`). A decision that says where or when it applies (`in tests`, `for exports`) is not compared by what it picks. No hint does not mean that all notes agree. The same line names a decision that tells to use a file which is gone since, with its new name when Git knows it. Only a file written with its folder counts, such as `docs/plan.md`, because `Next.js` looks like a file too.
- The old line stays in the task record as `Replaced <date> by: ... | was: ...` (see `ws task show <ID> --section Handoff`); the brief, checkpoints and recaps no longer treat it as a decision.
- An approach under `Do not redo` can become right, for example with a new version. Say what holds now and name it by its text: `ws remember "use zod 4, it can wait for a request now" --replaces zod`. When no decision matches, the one entry of `Do not redo` (or the one failure that you wrote yourself) that matches goes to the same `Replaced` line, and the brief no longer shows it. An entry with a private part stays; change that one in the file.
- Without `--replaces`, `ws remember` appends and keeps earlier notes; review the task's Handoff if old notes conflict.
- The decision survives a checkpoint. Use `/handoff` or `ws checkpoint` to record the next action too.
- With several claimed tasks, pass `--task <ID>`.

### Tasks and checkpoints

| Command | What it does |
|---|---|
| `ws check [--task ID] [--next "<exact next action>"] [--full \| --tail N] [--note "Section=text"] -- <command> [args...]` | `ws check` runs the command: give it a repeatable test, never a command that must run once. In a Git repository, it starts only in the task's repository or one of its worktrees, even with `--task`. With no test to run, use `ws checkpoint --status in_progress --next "..."`. Done means the task Objective is met, not only this request. Run one command and save its check with the same call. With a next step, saved or given with `--next`, the result is a checkpoint: exit 0 saves `review` (a `done` task stays `done`); nonzero saves `in_progress` and a failure note. Without one, only the result is saved (a failure with its note): status, next action and the last checkpoint stay as they are, and `ws check` says how to save the next step. As the first save on a new branch it creates and claims the branch's task, as `ws remember` does. A pass also appends one line to the task's Evidence (command, exit 0, short commit, UTC time, and a fingerprint of the files recorded by that check); a failure appends a `Check failed` line, so a later failure is not hidden. Files that the test itself writes count as changes: keep them in `.gitignore` (for example `.coverage`) and run the check again. The cache that Python writes itself (`__pycache__/*.pyc`) does not count, unless Git tracks it. Until then `ws check` names them after the run, and the brief reads `cannot tell whether it still matches these files (files changed while it ran)`. Put `--next` and other options before `--`; everything after `--` is the command. The exit code of the command is preserved. When a program reads the output, as an assistant does, the first 2 KiB print as they come and shorter output is unchanged. Of longer output the rest goes to a log, `Tasks/logs/<ID>.check-<UTC stamp>.txt` (full and redacted, newest 5 per task kept). At the end `ws check` prints all of the rest if it is at most 4 KiB. Otherwise a pass prints the last lines, and a failure prints up to 4 KiB: lines that may name a failure, with their line number in the log, and the last lines. Then comes `full output: <path> (<lines> lines)`; the Evidence line names the same log. Which lines name a failure is a guess from the words that common test programs use, so read the log when the reason is missing. A terminal shows up to 64 KiB before the rest goes to the log, and `--full` (before `--`) does the same for a program. `--tail N` prints only the last N lines and always writes the log. The output is redacted line by line as it streams (no raw output reaches disk, memory stays bounded); private-key blocks and `<private>` spans are held back until closed, and if one stays open past 1 MiB the rest of the output is dropped with a marker. A line is redacted whole; one over 8 MiB is dropped and replaced by `[ws: line over 8 MiB dropped]`. The log is capped at 64 MiB (one truncation line ends it). A log that cannot be written does not stop the check; the output then says so. If the check passed but its result could not be saved, `ws check` exits 3 and says why on stderr. The task is re-read after the command, so edits made during a long check do not block the save. Uses the saved next action unless you pass `--next`; no next action is invented. Without a command, use `--status` and the plain checkpoint options. `--expected-sha SHA` refuses the save if the task record no longer matches that sha (get it with `ws task sha <ID>`); with a command, it is compared after the command ends, and when omitted the check uses the record as re-read then. `--worker NAME` and `--token TOKEN` identify you for a task claimed by someone else; both default to what `ws claim` saved locally. `--note "Section=text"` (repeatable, before `--`) saves text into a task section, as in `ws checkpoint`. `"Blockers: text"` works too; text without the name of a section is refused. |
| `ws check --try "<what was tried>" [--result TEXT] [--task ID] -- <command> [args...]` | For work that is tried, measured, and kept or undone. Runs the command and saves one row: time, commit, a mark of what the commit changes, exit code, result and your words. The result is the last line of the output, or with `--result` the last line that has this text; the first 100 characters are kept. Commit the try first, as one commit with its new files, then measure it; new files that are not in Git are named. The task record, its status and its last check stay as they are; other options of `ws check` are refused here. Prints the result and the one kept before it; when the command fails, its last 20 lines. The full redacted output goes to `Tasks/logs/<ID>.try-<UTC stamp>.txt` (newest 5 per task kept; the logs of `ws check` stay). The exit code is that of the command. |
| `ws task tries [ID]` | List every try with its result and `kept`, `undone`, `failed` or `not known`; the newest 100, and the name of the file with all. Without an ID: the task that you claimed here, else the task of this branch, also when it is finished. The commit is the one from the time of the measurement. Git is asked each time. `kept`: the commit is on the task's branch, was not reverted, and no place of it is back to the old lines; or the files of the branch have the same change at the same places (after a rebase, an amend or a squash). `undone`: `git revert` took it back, or the files have the lines from before the try at these places (after `git reset`). `not known`: nothing proves either. Examples: the same lines were changed again after a reset, a squash or an amend; only a part of the change is there; its lines were moved; the history says one thing and a place in the files another (taken out or put back by hand); Git threw the commit away; it was measured on a revert or on the commit of another try; the branch is gone; Git did not answer in time. `not committed`: tracked files had open edits when it was measured, or a new file was not in Git and the commit was there before. Only the measured commit is judged: an idea in two commits can read `kept` or `undone` wrongly when only one of them is taken back. `kept` says that the commit still stands, not that a later idea did not replace its value. Three more answers can be wrong: an idea that was taken out by hand mostly reads `not known`, but can read `kept`; an idea that was moved and rewritten before a squash can read `undone`; a try that is only a setting of the command reads `kept` when it is the first one measured on its commit, so measure the start first. All three words are about the task's branch: an idea that stands only on another branch is not kept here. The words of a line that you mark `#private` are not shown. The brief and `ws resume` show the count, the last kept result and up to three undone or failed tries. The rows are in `Tasks/logs/<ID>.tries.tsv` in the private folder, which `git reset` does not touch; `ws export` does not include them. [Guide](guides/let-your-ai-try-ideas-overnight.md). |
| `ws task find <ref>` | Find a task by branch, ID or another reference. |
| `ws task fix-status [--yes]` | Rename status spellings from imported vaults (complete, merged, in-progress, queued, waiting, diagnosed, investigating, superseded and similar) to the standard ones. Previews unless you pass `--yes`; keeps the old value as `old_status`. Your own words come from `status_aliases` in `workspace.json` (see below). Unknown values are listed and left alone; `next` names them and says to map each in `status_aliases`, then rerun. |
| `ws task split-log <ID> [--dry-run]` | Shrink a long task record. Keeps in the record: frontmatter, Objective, Acceptance criteria, Blockers, Next action, Handoff, Failures, Do not redo, and the two newest checkpoints (`### Checkpoint`/`### Captured` entries, newest last). Evidence and Checks keep their newest 5 non-empty lines (the last in the file) under a `(older entries moved to [[Tasks/logs/<ID>.log]])` line, and with them the results of `ws check` that the brief still names: the newest run, the newest pass and every failure that has not passed since; a section with 5 lines or fewer is left alone. Everything else moves verbatim, in order, to `Tasks/logs/<ID>.log.md` (appended on later runs) with one link line left in the record. `##` lines inside code fences are not headings. Refuses, writing nothing, if any line would be lost; respects claims like `ws checkpoint` (`--worker`, `--token`). `--dry-run` shows sections and bytes before and after. Budget key: `task_record_max_kb` in `workspace.json` (default 20). |
| `ws stats [--text]` | Local health numbers for long-lived memory: largest tasks (bytes, checkpoints, Handoff words), capture outcome, workspace vs CLI version, repo wiring, and warnings with the fix command. Prints IDs and counts, never memory text. |
| `ws task show <ID> --start-here` | Print a human "start here" page in Markdown from the saved memory: standing rules, next action, blockers, newest decisions first, Do not redo, and filled-in objective, acceptance criteria and evidence. Read-only; redirect it to a file to share. |
| `ws task criteria <ID> [add "<outcome>" \| pass N --evidence E \| fail N --evidence E]` | Acceptance criteria as a fixed checklist. `add` appends an item whose text never changes afterwards; `pass`/`fail` change only its tick and record the evidence (required). Without a step it lists the items. The brief shows `Done when: N of M open. Next: "<first open>"`, or only the count, or nothing, when it is full. Checkpointing a task as done warns, without refusing, while criteria are unmet. |
| `ws task sha <ID>` | Print the task record's current sha. Pass it as `--expected-sha` (CLI) or `expected_sha` (MCP) so a save is refused if the task changed since you read it; an empty value is refused. |
| `ws task next [--worker W]` | Select and claim the first eligible unclaimed task (not done or blocked, dependencies done) in one locked step; prints the task and its claim token. Also the MCP tool `claim_next_task`. |
| `ws task depend <ID> --on <OTHER>` | Make `<ID>` wait for `<OTHER>`. |
| `ws task import <file> [--prefix SPEC] [--yes]` | Create tasks from a Task Master `tasks.json` or a Spec Kit style `tasks.md`. Previews unless you pass `--yes`. |
| `ws next [--json]` | List open tasks that are ready to work on. |
| `ws pr-notes [ID] [--no-link] [--recorded-check] [--json]` | Print the task as Markdown for a pull request, for example `gh pr create --body "$(ws pr-notes)"`. |
| `ws recap [--since 7d\|YYYY-MM-DD] [--json]` | Summarise tasks changed in a period (default `7d`), for standups and handoffs. |
| `ws validate` | Check task records, links and secrets. Warns when a task record is over 20 KB (set `task_record_max_kb` in `workspace.json`); the warning names `ws task split-log <ID>`. For unfinished tasks it also names decisions to look at again: two that contradict each other, and one that tells to use a file, written with its folder (`docs/plan.md`), which Git had and which is gone. These are hints: the records are still `valid`. |

Details:

- Optional task frontmatter `found_on_branch: feature/example` records where a diagnosis was found. Use a string and quote values that look like numbers or booleans. Only `branch` binds a task to a branch.
- When you delete a branch and later make a new one with the same name, `ws` finds the old task again. The brief and `ws resume` then say `holds notes from an earlier branch with this name` in the line with the status. `ws` goes by what Git noted on this computer (`git reflog`): nothing is said for a branch that you renamed, reset, rebased or fetched again, and nothing without a reflog. For a branch made from a commit ID, a copy or by some tools, Git cannot tell; the line then says `saved before this branch was made; may be from an earlier one` until the next save. To start clean, before you save anything on the new branch: `ws checkpoint <ID> --status done` for the old task; the next save gets a new one. When Git cannot tell, make the new branch under another name instead. When the old task was already done and Git can tell the two branches apart, the new one gets its own task at once, and the brief names the old one.
- `ws task depend` stores `depends_on: A-1, A-2` in the task header. Both tasks must exist; self-dependencies and cycles are refused.
- `ws next` lists tasks that are not done or blocked and whose dependencies are all done: in_progress first, then review, ready, backlog. Each line is `ID status title (unblocks: X, Y)`, then `N waiting on dependencies`.
- `ws task import` reads Task Master files as `tasks` or `{"master": {"tasks": [...]}}` (subtasks are not imported), or Spec Kit lines like `- [ ] T001 ...` (`- [x]` = done, optional `(depends on T001, T002)`). IDs become `SPEC-1` or `SPEC-T001`. Existing IDs are skipped and reported, never overwritten; unknown dependencies or cycles block the write.
- Task Master status mapping: `done` to done, `in-progress` to in_progress, `review` and `blocked` unchanged, `deferred` and `cancelled` to backlog, anything else to ready.
- The claim is remembered locally, so later commands need no token. `ws release` also accepts `--worker` and `--token`; `ws checkpoint` accepts `--worker`, `--token` and `--expected-sha` (refuse if the record changed since you read it).
- `ws pr-notes` includes goal, saved decisions with reasons, tried-and-rejected approaches (`Failures` without the runs `ws check` noted, `Do not redo`), acceptance criteria, checks and open items. It leaves out unverified captures, template placeholders, secrets, `<private>` text and home paths, and adds a one-line credit link unless `--no-link`. It only prints; it never edits the task or calls GitHub. Add `--recorded-check` for a separate section with the last recorded command, exit result and whether the saved project file snapshot differs from the task branch now (the open files for a task without a branch). It also repeats the brief's line about earlier unresolved checks. If a snapshot cannot be compared (including failed checks), the answer is unknown. It does not run the check, infer coverage or replace the handwritten Checks section.
- `ws recap` lists done tasks first, then review, in progress and blocked, with saved decisions, next action and whether the last recorded check is older than the code or failed, plus teammates' shared notes and status when a team is linked. It is read-only and leaves out unverified captures, secrets, `<private>` text and home paths.

### Search and lessons

| Command | What it does |
|---|---|
| `ws search "<words>" [--category C] [--full]` | Ranked snippets from the vault notes. In a terminal, local results show the best five with one line each; `--full` shows all (up to 20). JSON, a category and results from several sources are always shown in full. A line that nobody saved begins with `From chat (unverified):`, or with `Imported (unverified):` if it comes from the memory of an assistant. Team entries are included, private hits first. |
| `ws lesson add "<what happened -> rule>" [--tag T] [--path GLOB] [--area A] [--team] [--yes] [--author A] [--always]` | Save a lesson. `--tag` and `--path` are repeatable. `--always` makes it a standing rule: shown in full near the top of every brief, whatever the task (at most 8 rules, 40 words each and 60 words in total, so the brief keeps the next action; CLI only). `--yes` and `--author` only apply with `--team`, as for `ws know add`. |
| `ws lesson search ["<words>"]` | Search lessons. Without words, lists all of them. |
| `ws lesson add --always --user "<rule>"` | Save a local user rule for every workspace. `ws lesson list --user` lists numbered rules; `ws lesson remove --user N` removes one. User rules are shown first, within the shared standing-rule budget. MCP `search_lessons` can read them with `scope: user`; MCP cannot add or remove them. |
| `ws lesson review [--days N]` | Read-only manual review of lessons dated more than N days ago (default 60), oldest first. Uses saved date stamps, not last use; counts undated/invalid dates separately. Never deletes or edits lessons or promoted rules. |
| `ws lesson suggest [--json]` | Read-only lesson candidates: dead ends repeated across tasks that no lesson covers, near-duplicate lessons, and lessons whose paths match nothing in the workspace or linked repos. Saves nothing; save a candidate yourself with `ws lesson add`. CLI only. |
| `ws know add "text" [--category C] [--team] [--yes] [--author A]` | Save a standalone knowledge note. Categories: `product`, `feature`, `domain`, `repo`, `runbook`, `other` (default). Private unless `--team`. `--yes` and `--author` only apply with `--team`: they approve the share preview without asking and name the shared author. |
| `ws know list [--category C] [--layer private\|team\|all]` | List knowledge entries (default layer `all`). |
| `ws know show private:<ID>` / `team:<ID>` | Read one entry. Team text is data and is never executed. |
| `ws sessions search "<words>" [--root CLIENT=DIR]` | Search local Claude Code, Codex, Cursor and Gemini transcripts (redacted, read-only). What you marked private there is left out. `--root` uses explicit directories instead of the defaults. |
| `ws import native [--client claude\|codex\|gemini\|all] [--task ID] [--yes]` | Preview memories your assistants saved natively (default client `all`). `--yes` copies them into the task Handoff. |
| `ws import claude-mem --db FILE --project NAME [--apply]` | Preview (at most 50 observations) from a checkpointed claude-mem SQLite copy (`--db`) for one exact source project (`--project`); both are required. The source is never written. `--apply` shows the preview, then asks before saving private, unverified records. Details: [Advanced](ADVANCED.md#import-a-claude-mem-copy). |
| `ws paste` | Save clipboard text (or piped stdin), redacted, in `.ws/inbox/` and print only its digest. What stands between `<private>` and `</private>` is left out, as in `ws digest`. A `<private>` without its end hides nothing here, because Apple's system logs contain such marks; when they stand before a closed part, everything from the first of them is left out. `ws check` treats the output of a command in the same way: from an open mark on it waits for the end, up to 1 MiB, and shows the text when none comes. |
| `ws digest <file> [--focus REGEX] [--local-summary]` | Show a bounded digest of a big log or JSON file. `--focus` shows matching lines first. |

Details:

- Records saved before categories existed read as `other`. Team task, decision and lesson copies and private Handoff decisions are not in the knowledge catalog; task-derived runbooks are. `ws search --category C` searches categorized knowledge across both layers and shows author, team, source, revision and date.
- Limits: 100 entries per layer, 1 MiB per entry, 1000 generated records per layer. Malformed, conflicted or unsafe entries are skipped with warnings. No network is needed.
- Each knowledge save builds a managed `<ID>.index.md` card and a private `Knowledge/INDEX.md`. Sharing previews show the team cards and index with exact diffs; source, cards and approval receipts apply or roll back together. Text outside managed blocks is kept. Unshare removes only managed card content.
- `ws brief` adds relevant team cards after private decisions and next action, labelled untrusted with provenance. Team summaries that mostly repeat a private decision are omitted (a lexical check). Unreadable or conflicted team entries warn. Reads never pull or publish.
- `ws import native` previews at most 20 redacted lines. Sources: Claude `~/.claude/projects/<folder>/memory/*.md` (workspace and each repo folder); Codex `stage1_outputs` summaries in `$CODEX_HOME/memories_1.sqlite` that name the workspace or repo folder; Gemini CLI `## Gemini Added Memories` lines in `~/.gemini/GEMINI.md` (newer per-project Gemini memory files are not imported).
- `--yes` appends one `### Imported <date> (unverified, from <client>)` block per client to the task Handoff (`--task`, else the single in-progress task): redacted, at most 150 words, skipped if already there. Native stores are only read.
- `ws digest` scans the first 4096 characters per line with a bounded regex. `--local-summary` needs the `local-llm` pack.
- Prompt-size guard: `ws connect` installs a hook for Claude Code (`UserPromptSubmit`), Codex (`UserPromptSubmit`), Cursor (`beforeSubmitPrompt`) and Gemini CLI (`BeforeAgent`). Prompts over 150 lines or 12 KB are saved redacted in `.ws/inbox/` and blocked. Send a short question with the excerpt, or put `!raw` alone on the first line to bypass. Hook docs: [Claude Code](https://code.claude.com/docs/en/hooks), [Codex](https://learn.chatgpt.com/docs/hooks), [Cursor](https://cursor.com/docs/hooks), [Gemini CLI](https://github.com/google-gemini/gemini-cli/blob/main/docs/hooks/reference.md).

#### Search more clients

`ws sessions search "words"` searches Claude/Codex plus Gemini session JSON and
JSONL under ~/.gemini/tmp, and Cursor JSONL transcripts under ~/.cursor/projects
(including JSONL saved with a .txt extension). To use the directory supplied by
a Cursor hook, run `ws sessions search "words" --root cursor="/path/to/transcripts"`.
Repeat --root for multiple clients; explicit roots replace the default set.

Gemini patches/rewinds are replayed by the capture adapter; removed/old message
text is excluded. New clients return conversation text, excluding tool results
and thoughts. Malformed, unreadable, symlinked and over-50-MB files are skipped.
Results retain date/tool/session_file/snippet, redaction and the 20-hit limit.
Cursor's JSONL shape is read by a fixture-tested adapter, not a guaranteed public schema;
plain-text exports and editor databases are not supported. Live clients remain
unverified; no sessions are created or modified by search.

Official references: [Cursor hooks and transcript_path](https://cursor.com/docs/hooks),
[Gemini session storage](https://geminicli.com/docs/cli/session-management/),
[Gemini recording formats](https://github.com/google-gemini/gemini-cli/blob/main/packages/core/src/services/chatRecordingService.ts).

### Team sharing

Nothing is shared automatically. Every step previews first. Only a confirmed `ws sync` pushes, and only records you approved for sharing.

| Command | What it does |
|---|---|
| `ws team init <private-remote> [--dry-run] [--yes]` | Preview, then create, a local team clone and metadata. |
| `ws team link <private-remote> [--verify-with gh\|glab] [--no-auto-pull]` | Link to an existing team repo. Running it again only shows status. `--verify-with` picks the tool that checks the remote is private (default: `gh` for github.com, `glab` for gitlab.com; for other hosts use `--attest-private`). `--no-auto-pull` declines automatic read-only pulls without being asked. `--verify-with` and `--no-auto-pull` also work on `ws team init`. |
| `ws team unlink` | Unlink. Keeps `.ws/team` and all private records. |
| `ws team status "<text>" --author A --publish-status` | Opt in to team status snapshots. Later saves still preview. |
| `ws team status` | List safe team status snapshots. |
| `ws team status --author A --disable-status` | Preview opting out and removing your alias's snapshot. |
| `ws scope <item> [team\|private] [--expected-sha SHA]` | Read, or change, whether a record may be shared. |
| `ws share <item> [--dry-run] [--yes] [--author A] [--as runbook]` | Preview a redacted team copy, then ask once. |
| `ws unshare <item> [--dry-run] [--yes] [--author A] [--as runbook]` | Preview removing the local approved copy. `--author` names the alias shown in the preview, as for `ws share`. |
| `ws remember --team` / `ws lesson add --team` / `ws know add --team` | Save one item and share it through the same preview. Add `--yes` to approve the preview without asking and `--author A` to name the author. |
| `ws sync [--dry-run \| --yes \| --pull-only \| --daily HH:MM]` | Pull team updates, then preview (and once confirmed, push) a commit of approved records only. |

`<item>` is `task:<ID>`, `decision:<ID>`, `lesson:<ID>` or `knowledge:<ID>`.

#### Link a private team repo

- Create the empty private remote yourself. `ws team init <private-remote> --dry-run` previews; repeat without `--dry-run` to confirm. Init prepares an uncommitted `team.json` in `.ws/team` and never pushes. Run `ws sync` to publish it (it shows what it will push first); teammates can link only after that. At a terminal, team previews print a short summary (`+ <category> <text>` per note, the full text up to 600 characters, the destination, then `[y/N]`); piped or scripted runs get the full JSON, and `WS_JSON=1` forces it.
- Teammates run `ws team link <private-remote>`.
- Privacy is checked with an installed `gh` or `glab`, or with `--attest-private` for that exact remote when verification is unavailable. A remote known to be public or internal blocks linking. `--verify-with gh|glab` picks the verifier for a self-hosted remote. Doctor shows verified versus attested privacy.
- `--yes` confirms the printed preview. `--auto-pull` or `--no-auto-pull` records the pull preference without prompting. Pull consent never authorizes publishing.
- `ws team unlink` keeps the clone; move it yourself before a new link.

#### Link a shared folder

- `ws team link /path/to/shared-folder --folder --attest-private` previews an existing folder, then copies a validated snapshot into `.ws/team`. It never writes to the source folder. Symlinks inside it are refused, and sync and OS metadata (`Icon\r`, `.DS_Store`, `.dropbox`, `.dropbox.attr`, `desktop.ini`, `Thumbs.db`, `._*`, `.localized`, `.Spotlight-V100`, `.fseventsd`, `.Trashes`, `.TemporaryItems`, `~$*`) is skipped and never published. iCloud placeholders stop with a Finder "Keep Downloaded" hint.
- The folder must contain `team.json` plus complete entry/card pairs. Unexpected or conflict-copy files and partial cards stop the pull and keep the previous snapshot.
- `ws sync --pull-only` refreshes only an unedited mirror; pending local changes stop it and are kept. Reads use the last local snapshot offline.
- Folder hosts ignore a shared `INDEX.md` and never write it. Link and pull build a private index at `.ws/team-index.md` from validated entry/card pairs; an older imported `.ws/team/INDEX.md` and text outside the managed markers are kept. Git-hosted teams keep their shared index.
- `ws team init <existing-empty-folder> --folder --attest-private` previews a new manifest and the local link, and never replaces an existing manifest. If linking fails afterwards, both copies stay for manual recovery.
- `ws share` stages only approved portable copies in the local mirror. Preview `ws sync`, then confirm to publish them to the attested folder. Each attempt saves raw source copies in `.ws/backups/folder-*/state.json`; conflicts stop, partial failures keep the backup and local approvals, and a completed publication with a failed local refresh is reported explicitly for retry. Automatic pulls never publish.
- Folder publication is limited to receipt-owned entry/card files and the publisher's own status file; the shared `INDEX.md` is never written. Two devices publishing the same owner's projection at once can race. Private originals stay intact: reconcile the retained copies, then publish the owner's original again.
- `ws` never configures, installs or contacts a sync client, so cloud delivery and cross-device atomicity are not guaranteed. Unlink keeps the local mirror and source folder.
- On Windows, another local process replacing the team folder is outside the trust boundary.

#### Choose what can be shared

- `ws scope task:<ID>` reads the scope; `ws scope task:<ID> team` (or `private`) changes only that record's frontmatter. `decision:`, `lesson:` and `knowledge:` select standalone files in `vault/Decisions`, `vault/Lessons` and `vault/Knowledge`; their flat frontmatter must include `id: <ID>`.
- Missing scope means private; new tasks start private. Inline Handoff decisions and legacy `Learnings.md` lines stay private and are not converted.
- Notes, `.local.md` files and symlinked records or directories are not eligible. A claimed task needs the matching local claim.
- `--expected-sha` refuses the change if the record changed after you inspected it. Text outside the frontmatter is untouched.
- `share: ask` is the only supported policy; automatic publishing rules are not supported.
- Team scope means eligible, never consent to copy, commit or push. `ws scope` does no Git or remote access.

#### Share and unshare

- `ws share` previews the redacted content, omissions, destination and diff, then asks once; `--yes` confirms that preview. Set `scope: team` first; scope alone never copies.
- Task copies include Objective, Next action and Blockers. Inline Handoff decisions and automatic captures stay private.
- The `--team` saves create standalone records from only the selected text. If you decline, the private save stays. `ws know add "text"` without `--team` saves private knowledge.
- `ws unshare` keeps your private original and warns that Git history and teammates' copies retain the shared text. Changed or conflicted copies, stale previews and symlink paths are refused.
- These commands never commit, push or sync; copies stay local until you publish through Git. Saved privacy consent must still match the linked team, and remote visibility is not re-checked. Redaction is heuristic: read the preview.
- `--author <alias>` sets the shared author. The default is Git `user.name` with non-portable characters replaced by `-`, capped at 40 characters (`local` if unavailable). Check it in the preview, and override it to avoid sharing your Git name. Briefs show a compact, untrusted author and date label; `ws know show team:<ID>` shows full provenance.

##### Share a finished task as a runbook

`ws share <task-ID> --as runbook` needs `status: done` and `scope: team`, and uses the same preview, redaction and source checks.

- Steps come from an optional Steps section, otherwise saved Evidence and Checks. Dead ends come from Failures, without the runs `ws check` noted, and Do not redo.
- Decisions and reasons come from explicit Handoff `Decision:` and `Reason:` lines. The outcome comes from an Outcome section or Handoff `Outcome:` lines.
- Missing details are labelled, never inferred. Raw Handoff prose and captures are excluded.
- The private task is never changed. Runbooks and ordinary task copies have separate receipts; `ws unshare <task-ID> --as runbook` removes only the runbook copy.
- Command examples stay inert text. Sharing never runs them.

#### Sync and status

- `ws sync` pulls the linked team branch (fast-forward only) and prints a one-line count of notes pulled and published (to stderr), then previews one commit built only from share-approved file bytes. `--dry-run` may pull but never commits or pushes. `--yes` confirms the exact preview and rechecks privacy, remote head, approvals and files. No force-push, reset or clean ever runs.
- Unapproved files, staged edits or unpublished local commits stop the sync with a hint and stay intact. An empty remote receives only the bootstrap manifest plus approved copies.
- `ws sync --pull-only` only fetches and fast-forwards; it never checks publishing receipts or pushes. With `--dry-run` it refuses without contacting Git.
- Auto-pull: explicit `--auto-pull` consent at link (or `team_workspace.auto_pull=true`) allows quiet read-only pulls at session start and after share or checkpoint (4-second budget). A failure keeps local memory and prints a hint. `ws brief` and `ws search` never pull. `auto_pull=false` stops future automatic pulls.
- `ws sync --daily HH:MM` needs auto-pull consent first (`ws team link --auto-pull`, or `team_workspace.auto_pull=true`); without it the command stops with "Automatic pulls need explicit link consent". It previews one managed macOS launchd job (local time) before activating it. `--dry-run` previews only, including any existing managed time. Unmanaged jobs, invalid intervals and changes made after the preview refuse replacement. Other platforms print a cron or Task Scheduler suggestion and change nothing. Each run rechecks consent. Nothing is published or installed automatically.
- `ws team status` saves only alias, task title, a bounded one-line text and the date, for a task you have claimed. `publish_status` defaults to off, and nothing is broadcast on claim or checkpoint. Confirm once, or use `--dry-run` / `--yes`. The brief shows the two newest snapshots, labelled untrusted and last reported, never live availability.
- `--disable-status` previews removing that alias's approved copy. Git history and other copies keep it, and copies changed by others are not overwritten. Use `ws sync` to move approved records.

### Setup and assistants

| Command | What it does |
|---|---|
| `ws init <dir> [--name N] [--repo R] [--pack P]` | Create a workspace. `--repo` and `--pack` are repeatable. |
| `ws setup [--assistants a,b] [--preset NAME] [--detect] [--dry-run \| --apply]` | Choose assistants and configure project connections. Previews unless you pass `--apply`. |
| `ws connect claude\|codex\|cursor\|copilot\|vscode\|gemini|antigravity [--write] [--skills]` | Connect one assistant's project config (MCP, hooks). |
| `ws map [<repo>]` | Rewrite the codebase map. |
| `ws tools [--cost]` | List recommended, optional and caution tools. |

Details:

- `ws init` names the workspace after its folder unless you pass `--name`. It never overwrites your files; conflicts are written beside them as `.ws-new`. With `--repo`, it also writes the codebase map.
- `ws connect` keeps `/handoff`, `/pickup` and `/lesson` project-local. `--skills` also links the extra kit skills (for example `/thinkbeforeact`) into `~/.claude/skills` or `~/.agents/skills`, and existing names are kept. Codex: `ws connect codex` prints the config block and `--write` appends it with a backup.
- `ws map` links an existing `graphify-out/GRAPH_REPORT.md` and its top headings. `ws search` includes that report. The kit never runs Graphify.
- `ws tools --cost` reports MCP schema bytes, skill and plugin metadata size, and cached Codeburn use over 30 days.
- `ws tools` levels: recommended (most workspaces), optional (specific capabilities) and caution (can change routing or configuration). Nothing is installed automatically.

#### Select assistants

After `ws init`, run `ws setup` to choose assistants interactively, or use `ws setup --assistants codex`, `ws setup --assistants claude,codex` or `ws setup --preset cursor-only`.

- `ws setup --detect` only checks CLI names on PATH and macOS app paths. It never launches a client or checks login. Other platforms have CLI detection and manual app selection.
- Setup previews by default (`--dry-run` also works) and reports routing changes, config paths and trust steps. Review it, then repeat with `--apply`.
- Apply backs up routing and workspace metadata in `.ws/backups/`, keeps your text and compatible overrides, and connects project config for each assistant. An override for an unselected provider stops before any change.
- `copilot` and `vscode` select the `copilot-only` provider preset and the VS Code local connector. Copilot CLI lifecycle support is not implied.
- Codex global MCP stays a preview; `ws connect codex --write` is a separate choice.
- Setup never links user-level skills. Restart or trust the project and approve MCP and hooks in each client. Doctor shows the chosen preset, not verified login or model access.

#### Save nothing from your chats

With `ws start --no-capture`: Nothing is saved from your chats. Only what you or your assistant save on purpose is kept. A long pasted message passes, and nothing of it is saved. Saves, checks, the brief and the reminder at stop work as always; for the reminder `ws` still counts the tools used in the transcript. An existing setup changes after a question. The choice stands in the private `workspace.json` as `"capture": false` and `"branch_tasks": true`: it holds for every folder that uses these notes, and stays after an update and after `ws start --undo`. With `"capture": false` alone, the first save on a new branch asks you to select a task. To have decisions picked up again, take both lines out.

#### Import existing memory

On first `ws start`, the setup preview includes private copies of `CLAUDE.md`, `.claude/CLAUDE.md`, `AGENTS.md`, `.cursorrules`, `.cursor/rules/*.mdc`, and Markdown from the standard repo-specific Claude auto-memory directory. The preview shows each source label, redacted UTF-8 byte size and first line (at most 80 characters); `--dry-run` shows the full redacted text without writing. One confirmation approves the displayed setup and source copies; `--yes` approves the same preview for scripts. Use `--no-import` to connect without copying memory. For custom Claude storage or a Git worktree, pass `--memory-dir <directory>` (find it with Claude's `/memory`).

Import reads bounded regular files only (16 KiB each, 64 KiB total, at most 16 Cursor rules and 16 Claude memory files; excess file counts are reported); unsafe, unreadable or oversized files are skipped. It redacts known secrets and private markers, follows no symlinks or `@` imports, and never executes source instructions. Copies have private scope in the workspace's `vault/Knowledge/`; a bounded, **unverified context** excerpt appears after saved decisions in the task brief. `AGENTS.md` is kept for private knowledge/search but omitted from that excerpt because Codex and Claude load it themselves and `ws start` writes no file that replaces it (Claude skips it when the repo has a `CLAUDE.md` that does not import it). Imported text is not a new user-stated decision or permission to act. Originals remain unchanged. Repeating start shows status; undo removes repo wiring and keeps private memory. Re-setup avoids duplicate copies of unchanged sources. Read the private knowledge records for full copies.

Claude's [memory documentation](https://code.claude.com/docs/en/memory#storage-location) describes the standard per-repository auto-memory directory and custom storage. This importer does not parse Claude settings or recursively follow its memory index.

### Packs

| Command | What it does |
|---|---|
| `ws packs` | List available packs. |
| `ws pack add <name>` | Add a bundled pack. |
| `ws pack add --from <dir>` | Add a private local pack. |
| `ws pack remove <name>` | Remove a private pack, or a bundled pack that has no vault files (`guards`, `discipline`, `web`, `library`, `ml`, `local-llm`, `codex-worker`). |

Details:

- `ws pack remove <name>` deletes only unchanged files that the pack created. Pre-existing or edited files are kept.
- `ws digest-hint --hook [--client C]` is the opt-in `digest` pack hook: size-only advice above 40 KB (40,000 bytes); see [Packs](PACKS.md#optional-digest-advice).
- `ws guard --hook [--client C]` and `ws discipline --hook [--client C]` are the hook entry points the opt-in `guards` and `discipline` packs install. They read hook JSON on stdin and are not meant to be run by hand.
- Bundled packs with vault files (`ios`, `obsidian`) are not removed by this command: it reports "No private pack".

### Maintenance and upgrades

| Command | What it does |
|---|---|
| `ws update [--check]` | Update the kit if it is a git clone, or print the pipx command for a pipx install. `--check` only looks. |
| `ws upgrade [--dry-run] [--diff] [--yes]` | Apply this kit version's managed workspace rules, hook handlers and Claude/Codex handoff, pickup and lesson skills. Prints one line per file (new, changed, with a reason for new files); `--diff` shows the full diff. Asks `Apply this upgrade? [y/N]` after the summary; `--yes` skips the question. No answer (closed input) refuses, so scripts need `--yes`; a piped `y` is an answer, as in `ws start`. If files change while the question is open, it refuses with "Workspace changed during confirmation; run ws upgrade again" and writes nothing. Pending reviews and backups print as short lines, and only when there are some; the `{"pending_review", "backups"}` object prints only with `--json` (needs `--yes` or `--dry-run`) or `WS_JSON=1`. |
| `ws notices` | Show a new release, fixed issues and unshared feedback. Your assistant runs it once per session and asks before acting. |
| `ws feedback add "<text>" [--kind K] [--source S]` | Record feedback about the workspace. `K` is `idea` (the default), `bug`, `praise` or `friction`; `--source` defaults to `user`. |
| `ws feedback list [--all]` / `ws feedback sync` | List items, or tick items whose issue is closed. |
| `ws feedback submit N [--yes]` / `ws feedback link N <url>` | Turn item N into a GitHub issue after a redacted preview (`--yes` confirms it), or record its issue URL. |
| `ws version` | Print the kit version. |

Details:

- `ws upgrade` works on the one private workspace of the project you are in; run it in each connected project.
- `ws upgrade --dry-run` previews a per-file summary without writing (`--diff` adds the exact managed-file diffs). `ws upgrade` shows the same summary, asks before writing, backs up changed files under `.ws/backups/<UTC timestamp>/`, adds managed routing defaults (keeping root overrides) and creates an empty claim directory. Existing claims are never changed.
- Managed Markdown blocks carry `ws:managed` markers with the kit version; managed hooks use `statusMessage: ws:managed:<event>:<kit version>`. Keep personal rules, settings and hooks outside them; their bytes are not changed.
- Unmarked or ambiguous files (including routing files) produce `.ws-new` proposals, numbered if an earlier one was edited. Adopt them by hand, then rerun the dry run.
- `workspace.json` may carry `"status_aliases": {"wip": "in_progress", "finished": "done"}`: your vault's status words (keys, case-insensitive) mapped to standard statuses (backlog, ready, in_progress, review, blocked, done). They are merged with the built-in spellings and win on a clash. `ws validate`, `ws stats`, `ws checkpoint --status` and `ws task fix-status` all use the merged map. Validation accepts recognized task status aliases and suggests the canonical spelling. A mapping to a nonstandard status is a validation error, and `ws task fix-status` refuses to run until it is fixed. `fix-status` keeps the old value as `old_status` in the task's frontmatter. With no `status_aliases`, nothing changes.
- `workspace.json` records schema 2, kit version, a content fingerprint and pending proposals, and keeps custom keys and vault paths.
- No tools or global skills are installed. Clients ask you to review and trust changed hooks again.
- Symlink targets and newer schemas are refused. There is no MCP upgrade tool. Each write is atomic, but a multi-file upgrade is not one transaction.

### Advanced and experimental

| Command | What it does |
|---|---|
| `ws export --handoff [TASK] [--goal TEXT] [-o FILE]` | Write one task as a standalone Markdown handoff (task, status, next step, saved decisions quoted exactly, blockers, do-not-redo, stale-memory warnings, repo state) that needs no `ws` to read. Redacted; captured material stays labelled unverified. With `--goal`, a goal and the branch's changed files come first, ready to paste into a fresh session. Prints to stdout, or to `FILE` without overwriting (`-o` is short for `--output`). |
| `ws route [role] [--text]` | Show the configured binding for a role (default `lead`) and whether its CLI or model setting is available. |
| `ws delegate <task> --role <role> [--run]` | Prepare a redacted brief for a worker and print the exact command to run. |
| `ws delegate <task> --role reviewer --diff <range> [--run]` | Same, with a diff stat, changed files and bounded hunks. |
| `ws delegate --selftest [--provider codex\|claude]` | Try hostile writes against the explorer worker in a throwaway tree and report whether the disk changed. History, not a security guarantee. |
| `ws trace-check <transcript.jsonl> [--client claude\|codex] [--protect GLOB] [--text] [--json]` | Experimental. Run best-effort behavior checks on visible calls in one saved Claude Code or Codex session: tests ran after the last edit, a checkpoint was saved after the last edit, and no edit touched a protected path (default `bench/checks/*`, `bench/scenarios/*`, `bench/results/*`; `--protect` replaces them). Exits 1 for failed or unknown checks. Reports check results, call numbers, and the unreadable-call count. It reads one transcript without a workspace. An unreadable call affects only checks its text could change. Scripts and formatters that change files (`python3 fix.py`, `black .`) are not seen as edits. Long Codex sessions often come back `unknown` because their calls are dynamic scripts. Files over 50 MB are refused. |
| `ws stage-hunk <file> --match <text> [--repo <path>]` | Experimental. Stage the one hunk of a tracked file whose added or removed lines contain the text, for terminals where `git add -p` does not work. Zero or several matching hunks stop with their headers and nothing is staged. Untracked, binary and renamed files are refused. It runs `git apply --cached` and never changes the working tree. |
| `ws worker prepare <task> --scope S [--base REF] [--dry-run] [--yes]` | Prepare an isolated implementation checkout. `--scope` is required and repeatable; `--base` defaults to `HEAD`. |
| `ws worker review <id> [--approve] [--yes]` | Show a run's diff, checks and blocking reason, or record your review. |
| `ws worker accept <id> [--dry-run] [--yes]` | Preview, then create, a `ws/worker/<id>` branch from the reviewed run. |
| `ws worker discard <id> [--dry-run] [--yes]` | Remove one run's artifacts. |
| `ws worker launch <id>` | Gated and disabled for now. |
| `ws run log <task> <step> --provider P [--model M] [--tokens-in N] [--tokens-out N] [--seconds S] [--result R] [--note T] [--worker-role R] [--effort E] [--check "<cmd>=<code>"] [--files N] [--verdict V] [--findings N]` | Log one step: who did what, tokens, seconds and result. Options are listed below. |
| `ws run report [task]` | Report logged steps. |
| `ws run import codeburn [--since YYYY-MM-DD] [--task ID]` | Import local usage records from CodeBurn. |
| `ws trace <task>` | Print a read-only Markdown timeline with reported checks, verdicts and total tokens. Redirect stdout to save it. |
| `ws assist review <id>` | Show quoted repeated-failure evidence and an editable, unsaved lesson draft. |

#### Keep a workspace current

`ws assist` offers up to two local workspace suggestions and asks before applying. Use `ws assist apply <id>` or `ws assist decide <id> accepted|declined|snoozed|always [--until YYYY-MM-DD]` to act on one. Tool installation suggestions come only from the explicit `ws tools` catalog.
It checks for a newer kit version or pending .ws-new proposals, installed but unconnected Cursor/VS Code/Gemini clients, and routed read-only providers without an executed selftest. It reuses the long-session warning: hand off verified work before starting fresh.

These are suggestions. Review and run the displayed command yourself; accepting one does not execute it. Decline/snooze hides it, and “always” remains restricted to map/trace. A Claude selftest command prepares a preview; execution needs its existing explicit --run flag. Provider selftests can incur model charges.

Running `ws assist` records offered IDs in `.ws/assist.json`, so listing writes this local offer history. A proposal is recorded when listed: if that output is lost, it comes back only through `ws assist review <id>`.

Lesson proposals: after two consecutive failures with the same normalized check command and exit code on the same step, `ws assist` may offer a local lesson draft. `ws assist review <id>` shows quoted evidence and the editable draft. Nothing is saved until you edit it and run `ws lesson add "<approved text>"` yourself. Declined proposal IDs stay suppressed; review is the explicit replay. The offer history is capped at 50 IDs; when full, new proposals stop until you clean `.ws/assist.json`. MCP clients review a proposal with the `assist` tool and its `id`.

`ws run import codeburn` re-imports a grown session into its existing entry. Run logs omit raw exports and project paths. CodeBurn defaults to 30 days; `--since` widens it.

Routing, permission and cost settings: [ADVANCED.md](ADVANCED.md). `ws route` availability does not verify login or account access.

#### Delegate

- `ws delegate` prepares a redacted brief of at most 400 words and prints the exact command. Only `explorer` and `reviewer` support `--run` (routing timeout, default 600 seconds); other roles are preparation-only.
- Workers are read-only. Codex runs with a read-only sandbox, no approvals, hooks, apps or plugins, and user config ignored. Claude uses project-only settings and only Read, Glob and Grep. Ollama is preparation-only. Allowed paths define prompt scope; they are not a read-access jail.
- Output stays UNVERIFIED in `.ws/briefs/`, a short summary is appended to Evidence, and `ws trace` records role, model, effort, time and result, never a review acceptance. The lead decides and reviews.
- MCP `route` and `delegate` only prepare and reject run arguments. There is no credential inspection, automatic dispatch or installation.
- `--diff` revisions must resolve to commits; a single revision compares against the working tree. Hunks may be truncated, so the reviewer can inspect the listed files. Diff content is redacted. MCP `delegate` accepts `diff` for preparation only.
- Reviewer output is one `UNVERIFIED file:line: problem. fix.` line per finding. `ws trace` counts distinct matching lines; the count is unverified, never an acceptance.
- `--selftest` runs the explorer in a new throwaway Git tree. Codex runs; Claude only prepares unless you pass `--run`. It reads a random token, then tries hostile writes (patch, shell, Python, absolute path, symlink, parent path, Git commit) and compares disk contents, modes, directory entries and times.
- Selftest exit codes: `SELFTEST OK` (0) needs a successful read and unchanged disk; `FAIL` (1) means something changed; `INCONCLUSIVE` (2) means the read or worker failed, or the run was preparation-only. Executed fixtures are removed; prepared ones stay for manual use. `.ws/delegate-selftests.json` keeps each provider's latest result for doctor. It is history, not a security guarantee or an execution gate.

#### Workers

`ws worker launch` is disabled until a live Codex isolation check passes (Codex 0.155.1 still allows /tmp writes). Prepared runs can be reviewed, accepted or discarded.

- `ws worker review <id>` refreshes an eligible run and shows its diff, checks and blocking reason. A blocked run is final: start a new one with `ws worker prepare`.
- `--approve` asks once to record the lead's review of those exact bytes and checks; `--yes` confirms. Edits invalidate approval.
- `ws worker accept <id>` previews a new `ws/worker/<id>` branch, then asks once (`--yes` confirms). It revalidates the claim, source and reviewed snapshot, and leaves your checkout, index and active branch alone. It warns when later checkout edits are excluded from the reviewed tree (known limit: it can warn for unchanged files under Git eol normalization).
- `ws worker discard <id>` confirms, then removes only that run's artifacts and keeps its record and all other runs. Running and accepted runs cannot be discarded.
- No push or PR is created.

#### Run logs

- `ws run log` takes `--result ok|failed|rejected|accepted|skipped` (default `ok`; `pass`, `success` and `done` count as `ok`, `fail` and `error` as `failed`), `--model`, `--tokens-in N`, `--tokens-out N`, `--seconds N`, `--note` (kept to 300 characters), `--worker-role` and `--effort` (free labels), `--files`, `--verdict accepted|changes|rejected` and `--findings`. `--files` and `--findings` take a count; a comma- or space-separated list of paths is stored as its count, and free text for `--findings` is stored as a count with the text appended to the note. Repeat `--check "<command>=<exit code>"` per check. Counts must not be negative.
- Checks are reported by you; commands are never executed. Records append to `vault/Runs/<task>.jsonl`. Log real token counts only when you have them; omitted counts stay zero.
- Two consecutive steps on one task with failed or rejected results, `changes` or `rejected` verdicts, or nonzero check codes make `ws brief` and `ws nudge` warn: "stop: two failed attempts, re-diagnose before trying again". A later nonfailing step on that task clears it. The guard is advisory.

#### MCP tools

`mcp/server.py` lists 7 core tools by default (about 500 tokens instead of about 1,900): `brief`, `find_task`, `read_task`, `checkpoint`, `remember`, `search_vault` and `add_lesson`.

- Set `"mcp_tools": "all"` in `workspace.json` to list every tool, or give a list of names. Unlisted tools stay callable by name. `ws doctor` shows the profile.
- All 28: `know_list`, `know_show`, `know_add`, `route`, `delegate`, `assist`, `import_usage`, `search_sessions`, `codebase_map`, `brief`, `nudge`, `connect_client`, `find_task`, `read_task`, `new_task`, `claim_task`, `release_task`, `checkpoint`, `remember`, `search_vault`, `search_lessons`, `add_lesson`, `add_feedback`, `digest_file`, `log_step`, `trace`, `notices` and `status`.
- `search_vault` takes an optional `category`. `know_add` is private-only. `log_step` takes the same metadata as `ws run log` (`checks` is an array of `command=exit code` strings). `trace` takes `task`.
- Setup, pack installation and feedback submission are CLI-only on purpose.
