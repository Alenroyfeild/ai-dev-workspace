# Changelog

## 0.7.0 (2027-01-01)

Your assistant can try ideas on its own, and you see afterwards what it tried, what each try measured and what was kept. `ws` says when a new decision contradicts a saved one, and of a long test output your assistant sees the lines that may name the failure, also when they stand at the end. After you update the program, run these two commands in each project: `ws upgrade --yes`, then `ws start`. The hooks are the same as in 0.6.0, so Codex asks for no new approval.

### New

- `ws check --try "<what was tried>" -- <command>` saves each measured try with its result, and `ws task tries` lists the newest 100 with `kept`, `undone` or `failed`, also after `git reset`, `git revert`, a rebase or a squash, and with `not known` where nothing proves it. The next session reads the last kept result and what was undone. Your assistant runs both; you give it the goal ([guide](https://github.com/Alenroyfeild/ai-dev-workspace/blob/main/docs/guides/let-your-ai-try-ideas-overnight.md)).
- `ws remember` says at once when a new decision contradicts a saved one. `ws validate` names both, and also a decision that tells to use a file which is gone since. So do the brief and `ws resume` when they have room.

### Improved

- `ws check` shows an assistant the start of a long output, the lines that may name a failure and the end, and saves all of it in a log; `--full` shows up to 64 KiB as before.
- When only documents changed since your last `ws check`, the brief, `ws resume` and the line at session start name them (`only README.md changed since`), so you or your assistant can tell a README edit from a code change. The result still counts as out of date.
- `--note "Do not redo: …"` with a colon, or with the section in small letters, is saved like `--note "Do not redo=…"`; before it was refused. `ws remember … --note` names the command that takes the note.
- In a terminal, `ws resume` shows each decision on its own line when a task has three or more. The output for programs is unchanged.
- After an update that changes none of your setup files, `ws start --dry-run` and `ws start` now say that only the version in ws's own record changes. Before, they said only `Already set up`, while `ws status --versions` said `behind`.
- When the next step is an hour or more older than the newest decision, the brief adds "check that it still fits".

### Fixed

- `ws check` saves the result also when the script after `sh -c` has no ordinary space but, for example, a no-break space copied from a web page. Before, the test ran, then `ws check` stopped with a `RecursionError` and saved nothing. A script that `ws` cannot take apart is hidden whole as soon as it seems to hold a secret option.
- `ws run import codeburn` reads the export of CodeBurn 0.9.28 and later (`codeburn.export.v3`) as well; before it was refused. Any other format is refused by name.
- The first automatic note of `ws` on a new branch no longer writes over a next step that another terminal has just saved.
- The file that `ws export --handoff` writes, the page of `ws task show ID --start-here` and the brief of `ws delegate` now say whether the last `ws check` still fits the files. Before, a test that had passed before the last edit stood there without a word about it. The brief of `ws worker prepare` says that those checks ran in your files, not in the helper's copy.
- One privacy rule covers a chat, the answer saved from it and both searches of earlier sessions. The same thing said in other words is not recognized.
- Logs written by Windows PowerShell (UTF-16) are read as text. A log in two encodings, as `>>` there can make it, is refused with a hint.

### Known limits

- `ws task tries` says `kept` or `undone` when the history of Git and the files speak for it, otherwise `not known`. That is so when the same lines were changed again after a `git reset`, a squash or an amend, when they were moved, when Git threw the commit away after some weeks, and for a setting of the command that was measured on the commit of another try. A try that was taken back with `git revert` reads `undone`, also when the next one changes the same lines. Only the commit that was measured is judged, so give each idea one commit of its own: of an idea in two commits, `ws` can say `kept` or `undone` wrongly when only one of them is taken back. Three more answers can be wrong: an idea that somebody takes out by hand mostly reads `not known`, but can read `kept`; an idea that was moved and rewritten before a squash can read `undone`; and a try that is only a setting of the command reads `kept` when it is the first one measured on its commit, so measure the start first. A try that was measured before its commit reads `not committed`. New files that are not in Git are named when you measure; `ws` cannot tell whether the try needed them. The list stays on this computer; `ws search` and `ws export` do not include it.
- The hint about contradicting decisions reads only plain sentences in English, such as `Use Postgres, not SQLite` and `Switch to SQLite`. A pair that names a place, such as `Use Postgres for the orders` and `Use SQLite for the orders, not Postgres`, brings no hint. No hint does not mean that all notes agree. A gone file is found when the decision names it with its folder, such as `docs/plan.md`.
- When output is long, `ws check` keeps the newest 5 logs of a task and at most 64 MiB of each. The lines that may name a failure are found by their words; the log has the rest.
- An assistant can still miss a save or a check. For what matters, say "save this with ws".
- The list of tries, the shorter view of a long test output and the line about contradicting decisions in the brief were each seen to work once in a live Claude Code session (macOS, small invented projects). The rest was tried from the command line on Linux and macOS only, and nothing yet in a live Codex session.
- The [known limits of 0.6.0](https://github.com/Alenroyfeild/ai-dev-workspace/blob/main/CHANGELOG.md#060-2026-12-29) still hold.

## 0.6.0 (2026-12-29)

More of what you save is kept and shown right, also with renamed or reused branches, removed worktrees, a new `.git` and several projects in one notes folder. A line that you mark private by hand is left out by the brief, by search and by the other commands that print notes. The brief says when files changed after the last passing check. Search finds words in Telugu, Hindi, Tamil, Chinese, Japanese and Korean. After you update the program, run these two commands in each project: `ws upgrade --yes`, then `ws start`. The hooks are the same as in 0.5.0.

### New

- On a new branch without a saved decision, the brief, `ws resume` and the start of a session show up to three decisions of the branch it was made from, or of branches merged before, each with its branch name.
- `ws remember "<what holds now>" --replaces "<words of the old entry>"` can replace a `Do not redo` approach that is right today; the old entry stays in the task file, out of the brief. When several entries match, nothing is saved. A new decision that sounds like a correction brings a hint to use `--replaces`.
- `ws start --no-capture`: Nothing is saved from your chats. Only what you or your assistant save on purpose is kept; the first save on a new branch still makes its task, and a long pasted message passes without a copy. An existing setup changes after a question, and `ws doctor` says it in one line.
- The brief says when the next step was saved an hour or more before the newest decision or last passed check, for example "Next action saved 2 h before the newest decision." A step saved with an older version shows no such line.
- `ws task list --unfinished` lists up to 20 open tasks with their branch, last save and next step, oldest or newest first.
- `ws pr-notes --recorded-check` adds the last recorded check and whether recorded project files have changed since (yes, no or unknown); your handwritten checks stay.
- A save in the terminal that waits for another session says so after two seconds, and how long it waits at most. Scripts and assistants see nothing new.
- `ws status` can say that another assistant has a newer brief and that notes changed since yours.
- When a `<private>` part in a task file has no end, or goes over a heading, the brief, `ws resume` and commands that save into that task say which sections it hides and in which file to close it. Before, those notes were missing without a word.
- `ws start` handles a new `.git`. If saved notes name no commit of the new history, it says so and names the way to separate notes (silent in a shallow clone). After a rename, `ws start --workspace <old notes>` shows the old notes and asks whether it is the same project; `--yes` does not answer that.
- `docs/TASK-SAVE.md` is a short page on which task a save goes to, and the setup guide says how to save and read notes without connecting an assistant.
- `docs/HANDOFF-COMPARISON.md` is an example that you can run: it compares `ws` with a well-kept HANDOFF.md, and says when the plain file is enough.

### Improved

- `ws brief` marks a test result that may no longer fit the files as "possibly outdated" or "Earlier check passed".
- A long task brief makes room for up to three recent saved decisions beside rejected approaches, with links to the full notes. It prints the task ID once when the title is the same, and no blockers line when nobody saved one.
- Unverified chat text is labelled: `From chat (unverified)` in the numbered brief and in `ws search` (also `Imported (unverified):`), in the session-start line when there is no next step or decision to show, and in the brief when everything in it comes from chat.
- In a terminal `ws remember` and `ws checkpoint` answer with the task, what was saved and the command that shows it. The output for scripts is the same.
- In a terminal `ws search` shows the best five results with one line each; `--full` shows up to 20. The output for scripts is the same.
- A passing check names how to change a saved next step that it leaves unchanged, and the command, with the task ID, that finishes a task now in `review`. `ws resume` drops an unexplained count beside the last checkpoint. With no saved task, terminal `ws start` points to `ws brief`.
- Clearer messages when you set up, claim, save, pass a check or undo, and everyday command errors say what to do or what to type instead.
- Words people type first (`ws list`, `show`, `notes`, `log`, `history`, `summary`, `continue`, `find`, `add`, `forget`, `delete`, `install`, `hooks`, `test`, `stop`, `diagnose`, `example`, `pull`, `disconnect`, `ws init`, `ws connect`, `ws run pytest`, `ws remember -m`, `ws start --claude`, `--assistants claude codex`, `--disconnect`, unquoted next step) get one line with the right command; other unknown options name the help page.
- `ws start` says `Refreshed setup` when it renewed files of an older version and `Already set up` when nothing changed, and names missing Git exclude lines, as `ws doctor` does, without writing lost marks twice. `ws doctor --text` names one next step for ordinary setup problems.
- `ws help` puts five first-week commands first, including recording a check. The short help lists `check` and `release`, and uses plain `ws start` (Claude Code and Codex; `--assistants` picks one). Help of `ws task`, `check`, `checkpoint` and `remember` is shorter.
- A fresh terminal setup without imports shows a compact plan naming each file and explains what works without the assistant installed. In a terminal, `ws upgrade` ends with the next step and names the notes folder above its file list.
- `/private` marks a line as private also behind the signs of a heading or a table and behind `1)`, `(2)` and `a)`. The assistant tool `search_sessions` leaves out every message that `ws` would not capture.
- The save instruction for assistants names the long command once and asks to show the saved lines.
- The quick start and shorter tutorial show how to recover your first task, the current checkpoint confirmation, recorded check versus task review, and check results in PR notes. The quick start names installs without pipx, how to answer the preview and where to turn chat saving off.
- The setup page says that a short chat in which the assistant used no tool may save nothing by itself, and how to save a decision. `llms.txt` says when a plain handoff file is enough, what goes to your provider, and what a passed check does not prove.
- The documentation begins with three pages for new readers. Five small pages and the `ws assist` page are now parts of other pages; the old addresses still work and link there.

### Fixed

- When you rename a branch to a name that already has a task, the brief, `ws resume` and session start name the task holding the renamed branch's notes. If you later reuse the old name, notes saved there stay with it.
- A new branch with the name of a finished one gets its own task instead of a refused save. With the name of a deleted one, the brief, session start and `ws resume` say that the task holds notes from the earlier branch, or that Git cannot tell.
- A task of your own stays with its project when a worktree is removed or moved, released or unclaimed too. A second `ws start` no longer calls all tasks done while one is open. A task made in another checkout is taken in its branch's worktree. With shared notes, a task made on an open branch belongs to that project.
- The reminder to save before a stop or compaction names the open branch's task saved last and claimed on this computer, also one without a branch or with a renamed one, and asks nothing after a fresh save. The two-failed-tries warning also keeps to the open branch.
- A line you mark private by hand (`#private`, or `/private` at its start) is left out by `ws brief`, `resume`, `search`, `recap`, `needs-you`, `pr-notes`, `lesson search`, `export --handoff`, `task` commands, `--replaces` replies, the `brief` and `read_task` tools and team text. A later save keeps it wrapped in `<private>`.
- A line that you mark private in what `ws` saved from a running chat stays marked, also when it returns shortened, in another chat of the task, as the assistant's last words, or after the task ends. `ws lesson add` refuses text marked `#private`, like every other save.
- Text between `<private>` and `</private>` in a task file stays when a save replaces the text around it, if alone on its line or spanning lines. A part over a heading is closed and reopened, so new text below stays readable. Private words inside a sentence go with that sentence.
- `ws resume`, the `brief` tool and `ws export --handoff` say "Saved text hidden by private markers." for private Blockers, Handoff, Evidence, next step or `Do not redo` text, instead of "None" or "Not saved yet". The export no longer prints a replaced decision.
- `ws remember --replaces` leaves a decision marked private alone, also when its number is given or the private part begins in an earlier section, and a rejected approach with a marked line. It says so and saves nothing.
- `ws search` and `ws lesson search` find words in Telugu, Hindi, Tamil and other scripts with vowel signs, and two-sign words in Chinese, Japanese and Korean. Before, they refused such a word as too short.
- `ws start` stops when `WS_ROOT` names another folder that already holds notes of this repository, and prints both ways on, instead of silently beginning an empty one.
- A task made without a project, in notes that list several, is no longer shown or saved into from a project these notes do not list. Name its ID to use it there.
- Saving beside another session: the chat is read before the notes are locked, Git is asked once (also for the branch with many tasks), and typed and MCP saves wait up to 20 seconds (40 on Windows), not 4.
- A finished branch task tells you how to read its notes without reopening, setup shows the task the brief selected beside it, and terminal setup no longer says to continue it. A task ID passed to `ws brief` points to the command for reading it.
- On a new branch where nothing was saved, `ws resume` shows no checkpoint. The session-start line no longer says `No saved memory yet` when a criterion or private text is saved, or calls a renamed branch a saved handoff. The brief no longer promises to claim a task somebody else holds.
- `ws check` shows and keeps output after a `<private>` without its end, as `ws paste` does; Apple system logs contain such marks. After more than 1 MiB without an end the rest is still left out, and a line says so.
- A `<private>` mark around a piece of a key, token or password now hides the other piece too. Addresses like `postgres://user:password@host` hide the password also with a mark around the first word or `://`.
- A failed `pytest tests/integration/test_a.py` stays named after a plain `pytest` passes, when the project's `testpaths` keeps the plain run away from that file.
- `ws check` handles a progress bar quickly (with `--tail`, seconds instead of minutes), Ctrl-C says in one line that the last recorded check stays instead of a traceback, and a check still records its result if a reader closes the output early.
- When a task leaves `blocked`, the save says that its old blocker still stands in the brief and prints the command that clears it. Brief and resume save commands keep a blocked task blocked.
- Compact briefs can keep check evidence beside very long rejected approaches by pointing to the full text when space permits. Older decisions are counted instead of shown as one word like `Decision: Keep…`, and a label alone does not count as a shown decision.
- `ws remember` notes the commit also when `ws start` ran before the first commit, so a renamed project gets its notes back, even if another project lies at the old place by then.
- `ws start` shows the command that removes tracked setup files from Git on every run until `.ws-start.json` is untracked, and the one from `ws start --undo` works from any folder. After a kept file and a new `.git`, the next undo hides that file and the setup record again.
- Chat capture recognizes more everyday rules with don't, dont or do not; captured text stays unverified.
- `ws claim` and `ws task next` work when the computer sets no user name; they take the name `local`. `--worker` still wins.
- `ws digest` counts the lines of a file ending with a line break correctly, and gives a problem the line number that `grep -n` gives, also with progress bars or form feeds.
- Doctor JSON keeps the documented recommended, toolbox and tools fields while its text remains concise.
- The `discipline` pack no longer counts a command with an empty result, or one that Claude Code moved to the background, as a repeated failure.
- When Git answers too slowly while the brief or `ws resume` compares the files with the last passing check, they say that `ws` cannot tell whether it still counts. Before, the old pass could stand there without that warning.
- Tokens of more services are hidden, also without a name in front: GitLab deploys, Slack apps, SendGrid, DigitalOcean, Shopify, Linear, Figma, Tailscale, Atlassian, Vault, Docker, Databricks, Supabase, Postman, Telegram, Twilio, webhooks, and Groq, xAI, Replicate, Perplexity, NVIDIA and Tavily.
- More passwords are hidden: behind `passwd`, `pwd` and `passphrase`, with signs such as `!`, `&` or `@` inside, under names as Markdown and code write them (`**password:** …`), and after `curl -u` and options such as `--password …`, where the value needs 6 signs with a letter and a digit before any `&`; behind `aws_secret_access_key`, `secret_key` and `private_key`, where it needs 12 signs that mix letters and digits (as in `a1b` or `1a2`); behind `Authorization` without `Bearer` or `Basic` (16 such signs); in cookies (one such value of 8 signs hides the whole cookie); and in a Redis address without a user name.
- A private key that somebody wrote into a task file by hand is hidden in the brief, `ws resume`, `ws recap`, `ws pr-notes`, `ws search`, the list and the exported handoff; these pages read a file line by line and showed its lines. Some passwords and tokens on the line below their name are hidden there too, not every one. `ws task show` now hides secrets too.

### Known limits

- `ws` compares files; it does not run your tests again. Changes in ignored files, outside settings or installed packages are not noticed. After you rename a project folder, the brief says that it cannot tell whether the last check still counts, while the session-start line says that it does. Run the check again.
- When one check failed and another command passed after it, a task with a saved next step goes to `review`. `ws needs-you` and `ws recap` do not name the failure; the brief and `ws resume` do.
- What nobody saved is best effort. A pasted line that begins with `Decision:` is picked up from the chat as a decision, marked `unverified`. A long newest decision can be cut in the brief. Save decisions with `ws remember`; `ws task show <ID>` shows the whole record.
- `ws remember --replaces` does not take a rule that you only said in the chat ("do not ..."), although the brief shows it as `unverified`. When it no longer holds, end that session, then delete the sentence from its `### Captured` block in the task file.
- `#private` marks the line that you mark. When the same sentence stands in two `### Captured` blocks and you mark one, the other copy stays readable in the brief, search and `ws task show`. Mark both. The marked text stays in the task file.
- A `<private>` without its end hides what follows, also a newly saved next step; `ws` names the hidden sections, so close it there. A save that replaces a sentence with private words inside removes them too. Keep private notes under a heading of your own.
- An editor that still has a task file open writes its older text back when you save there, and newer saves are gone. Load the file again first. Write your own lines outside a `### Captured` block: the next capture writes that block again.
- If you delete a branch and reuse its name while its task is open, the earlier notes show, marked as possibly from an earlier branch. After your first save the mark goes and the old next step stays. Use a new name for new work.
- If you delete only `.git` and begin a new repository in the same folder, the old notes still show. `ws start` warns when they name a commit of the old history; the brief does not. For a new project, use a new folder.
- Another project can get your notes: a new clone at the old place of a renamed project, if you run `ws start` there first, or a new repository in a folder whose notes name no commit (started before the first commit, nothing saved since). In the second case `ws start` says that they are taken over.
- Git can see the setup files of `ws` (settings with folder names of your computer, no notes): after you replace `.git`, until you run `ws start`; inside a `.claude` that is its own repository or submodule; and in an outer repository after you remove a nested project's `.git`.
- Without a task ID, `ws` picks none on a detached HEAD, in a repository the workspace does not list, or with several claims on the branch. This is not access control. In a separate repository inside a connected project, `ws search`, `task list`, `next` and `recap` still show the outer project's tasks.
- The task is chosen when a command starts: if you switch branches during a long `ws check`, the result goes to the first task.
- Secret hiding is best effort: `ws check` saves a secret value that starts with `-`, and in a script with `redis-cli -a` it can hide a later `-a` value of another command. Secrets saved by older versions stay. Output after a `<private>` without its end is dropped beyond 1 MiB.
- Old records stay as written. A failure that 0.4.x saved from a subfolder can stay named after it passed there, and later lines of an old multi-line failed command still show under `Do not redo`. Delete such lines in the task file.
- The Windows hooks have not been tried by a person on a real computer without Git Bash. The Claude Code plugin's own hooks still need Git for Windows, and its live check dates from beta.7.

## 0.5.0 (2026-12-26)

`ws` is a command-line tool that helps Claude Code and Codex continue unfinished work from notes saved on your computer.

A session now starts with the state of your last recorded check: whether it still counts, whether the code changed since, or whether it failed. `ws start` stops at notes that may be from another project, for example one that was in the same folder before, and an update of Python no longer breaks the connection to your assistant when pipx or `uv tool` rebuilds the environment of `ws`. After you update the program, run these two commands in each project: `ws upgrade --yes`, then `ws start`. Codex then asks you to approve the changed hooks (`/hooks`).

### Fixed

#### Notes of the wrong project

- `ws start` looks whether the saved notes may be from another project, for example one that lay in the same folder before you deleted or renamed it. Up to 0.4.2 it could take them without a word. When those notes name commits and none of them is in this repository, it stops, changes nothing and prints two commands: one for a new project, one to go on with these notes. When they name no commit, it goes on as before and says so in one line. A folder that you name with `--workspace` is taken as your answer.
- A Git repository or submodule inside a connected project no longer gets the notes of that project: `ws brief` shows none of them there, and `ws remember`, `checkpoint` and `check` without a task ID save nothing, end with an error and name both ways on. A session that began in the project keeps its notes when the assistant changes into such a repository, also after a compact; before, they were gone and an empty task was added. If your home folder is kept in Git and connected, the projects below it no longer show its notes.
- When a worktree of another repository takes the folder where a task was saved, it no longer gets, claims or changes that task. `ws` leaves a task out only when it can prove that another project saved it; otherwise it shows the task as before. When the folder now belongs to a copy or a clone of the repository, `ws start` stops, names the original, and prints the commands to go on with its notes or to begin new ones.
- `ws` called from a Git hook goes by the folder it is called in. In a linked worktree, a submodule or `git rebase --exec`, Git gives its commands the variable `GIT_DIR`, and `ws` could then show, change or check the task of another project. `env -u GIT_DIR` is no longer needed there. In a home folder kept as a bare repository, with `GIT_DIR` and `GIT_WORK_TREE` set by hand, `ws` works if you ran `ws start` there; without it, or when the two variables do not belong together, it picks no task without an ID. Set `GIT_WORK_TREE` to the full path; for a home folder kept in the `.git` of an ordinary clone, set `core.worktree` in that clone.
- When Git does not answer, `ws` goes by the branch checked out in your folder and no longer takes a task on a guess or from another listed repository. After a parent folder is renamed, the task of the neighbouring repository is no longer taken as yours.
- With your own task for a branch (`ws task new ... --branch`, then `ws claim`) beside the untouched one from setup, the brief, a save without a task ID and a second `ws start` now pick the same task, yours. This also holds when several worktrees are set up, if you make the task in the worktree of its branch and the workspace lists none that you removed. Before, `ws brief` could show the empty one, and the save stopped with `No single claimed task`. When the workspace lists more than one folder, such a task now counts only on the branch that it names; before, a save without a task ID on another branch could go into it and replace its next step. With more than one repository listed, give `--repo` too: without it a second `ws start` does not name your task. After `git branch -m` such a task stays under the old name; `ws task list` shows it.

#### Notes that were gone, or not shown when a session started

- The hooks and the tool server keep working when the environment of `ws` is rebuilt with another Python version, by pipx, by `uv tool` or by you. Before, their lines named a folder or a program of the old version: Claude Code started without the notes, Codex refused every prompt, and the hooks of Cursor and Gemini CLI failed. When `ws` is gone, these hooks no longer stop a prompt, and Codex shows a line that the notes were not loaded. The guards of `ws pack add guards` need `ws`: while it is gone they can let a command through, as in 0.4.2. After `pip install --user` the lines still name one Python: when that version is replaced, run `ws start` again. `ws brief` and `ws status` say when the hooks of a project name a missing program. Codex skips the changed hooks until you approve them. If you go back to 0.4.2 and want `ws` out of a project, run `ws start --undo` before: 0.4.2 leaves the new lines in it.
- When saved notes cannot be read, the line at session start says `Memory NOT loaded:` with the cause and the way back. This covers a private folder that is gone, a damaged `.ws-start.json` or `workspace.json`, and a linked worktree whose main folder was renamed. Before, such a session started without a word, or with a new, empty task.
- After you rename or move a project, `ws start` in its new place connects its notes again, also when something else lies at the old place by then: an empty folder, another project (see "Known limits"), another worktree, or a new clone of the same project in which you have not run `ws start` yet. The notes of a worktree that you had removed come along. Before, `ws start` reported success but no longer showed the notes, or refused in a linked worktree. When you copied a project, the notes stay with the original.
- A linked worktree that was set up by itself and then moved with `git worktree move` can be connected again: run `ws start` in the new place. Before, it stopped with "Linked workspace belongs elsewhere". A setup of 0.4.2 or older does not name its own folder: when its notes folder is used by more than one, `ws start` still stops, changes nothing and names the way out. The brief in a moved worktree names the new folder.
- After you moved the private folder itself, connect a project again with `ws start --workspace NEW-PLACE`. Before, only undo and a new setup helped.
- `ws start` no longer stops when your team keeps `.mcp.json` (or `.cursor/mcp.json`, `.vscode/mcp.json`, `.agents/mcp_config.json`) in Git. It leaves that file as it is, says so, and sets up the notes, the hooks and the rules; only the `ws` tools (MCP) of that assistant are left out. Before, it wrote nothing and advised a setup without the assistant.
- When the task record of a branch has Git conflict markers, the line at session start, `ws brief` and every refused save now say so and name the file with its whole path.
- Decisions that you only said in a session, and that the hooks captured, stay readable in the brief after later sessions, marked `unverified`. Before, a short brief showed only those of the newest session, and a longer one showed the line `### Captured …` instead of the decision. A sentence that begins with `Decision:` counts as one, also when it holds the word "session"; what you say in the next sentence is not part of it. A question, "not decided" and "haven't decided" no longer count. In the list of older notes every line from the chat says `unverified`, also when it is no decision.
- `ws checkpoint --note "Handoff=..."` keeps the decisions that you only said in earlier sessions, what `ws import native` brought, and the indented lines and the reason of each `Decision:`. Before, it deleted them without a word. Two `--note` for the same section are both saved; before, the first one was lost.

#### The result of your last check

- A test that failed once is no longer shown under `Do not redo`. The failed run stays in the task as history, and the brief names it on a line of its own until it passes (see "Improved"). The brief and `ws resume` name the newest recorded check, and after a failed or killed one they also say whether the last pass still matches your files. When the passing and the failing command are both long, the brief no longer loses the words that say it failed.
- `ws check` no longer brings back an older next step. Without `--next` it keeps the step that is in the task when it saves, also one that you saved in another terminal while the check ran. Checks that end at the same moment are all recorded, and a finished check waits up to a minute for a busy workspace instead of losing its result.
- `ws task split-log` no longer cuts a `<private>` part in two, which showed the rest of it.
- `--note "Evidence=..."` keeps the results of `ws check` and replaces only your own text. Before, `ws checkpoint` deleted them, a failed check too, and `ws check` lost your text.
- A sentence such as "All tests pass", which an assistant only said, is no longer kept as the captured next step: a test result comes from `ws check`. When a session ends with changed files and nothing saved, the reminder also names the command of a check that ran before the newest edits.
- After `git commit --amend`, a rebase or a squash, the brief no longer says that the code is behind and the saved work may be undone. It says that the saved commit is not in this branch any more, or nothing when the files are the same. A check that ran before your first commit is no longer reported as a missing commit.

#### What the brief leaves out

- A newest decision of up to 60 words (500 characters) stands whole in the brief. When it does not fit beside a long rejected approach, the rejected approach is shortened or named with the command that shows it. Decisions that are left out always have a command, too.
- The brief shows the newest entry of the Handoff in whatever words it is written (a very long note: see "Known limits"), and counts older notes that do not fit, with the command that shows them. Before, a note without the word `Decision:` could be missing without a sign, and so could the indented second line of a decision (its "except"). A long blocker is cut and no longer missing.
- `ws remember --replaces N` takes the number that the brief shows for a decision. Before, it counted in another way when a decision was written as `- Decision:` or `Decided:`, and replaced a different one. It also takes a decision that you only said in a session, by its number or its words; the brief, `ws resume` and the assistant tool `brief` then no longer show that sentence until you say it again. A `Reason:` line goes with its decision when that is replaced, and a replaced decision no longer comes back as an unverified sentence from an earlier session.
- When not all rejected approaches fit, the brief, `ws resume` and the text at session start show the newest ones of each section ("Do not redo", "Failures") first and count the rest. Before, they showed the oldest ones, so the approach that failed last could be missing.
- `ws resume` and the MCP brief also show what not to retry; before, a session that read them could repeat a rejected approach. They say how many saved decisions did not fit and where to read them.
- The brief never cuts a standing rule (`ws lesson add "<rule>" --always`) in its middle, where it could lose its "except" and say the opposite. When a very long next step leaves no room for a rule, the brief says so and names `ws lesson list`.
- The captured summary also uses an explicit next step from Claude's last message when the transcript does not hold it yet; it stays marked as unverified. An empty or private next step no longer replaces an earlier one, and the brief no longer says "Captured plan differs from saved checkpoint" when the captured step only repeats the saved one or when nobody saved a step, or points to constraint details when there are none. When no next step is saved, the brief keeps the one that the last session named, marked `unverified`, also after several sessions; before, it was gone after about three, and the brief spoke of a saved checkpoint that nobody had saved.
- The sentence that `ws` itself writes into a new task no longer appears as your saved next step in `ws status`, the task list and the "start here" page.
- A line in your notes that starts like the brief's own line about the last check, for example from a pasted brief, is shown as a quotation (`> `), so it cannot be taken for a real result.
- A rule that you only said in the chat of an earlier session ("never ...", "do not ...") now also shows in a short brief. When the brief on the default branch lists your other open tasks, it also names the task of the branch itself if that one has saved notes.

#### Setup, update and undo

- After an update from 0.4.x, `ws doctor` names a project whose setup is from an earlier version and that `ws start` renews, also when its assistants are connected or only one of two worktrees was renewed, says how many more there are, and names `ws start` as the one step that is left. Before, it said "no assistant connected" or "OK" there. `ws start --assistants` names the assistants not yet refreshed.
- A setup, an update or an undo that was stopped partway (power loss, a closed window) is reported by `ws doctor` and `ws status --versions` with the next step; the next `ws start` finishes a setup or an update. A file you edited is kept.
- `ws start`, `init`, `connect`, `setup --apply`, `upgrade` and `pack add` run with `uvx` or `pipx run` stop before they write and name the install command. Before, they wrote hooks that were dead once the cache was cleared. `ws demo` and `--dry-run` work as before.
- When the private folder lies inside another Git repository, such as a home folder kept in Git, `ws start` and `ws doctor` name the line to add there so that your notes stay out of it. `ws` changes nothing in that repository.
- After you delete or replace `.git` in a connected project, or Git keeps its data at another place than before (`git init --separate-git-dir`, a linked worktree that became a repository of its own), `ws start` hides the files of its setup from Git again and names those that Git already tracks. Before, it said "Already set up", and the next `git add -A` took them along: hook and tool settings with folder names of your computer, no notes. `ws doctor` names such a project, and `ws start --undo` works there. For a copied or moved folder with a new `.git`, `ws start` changes nothing and prints the two commands that give it notes of its own.
- Two `ws start` at the same time no longer leave the setup files visible to Git, or their lines twice in the exclude file. A file that a stopped `ws start` left unfinished is hidden from Git after the next `ws start`, and that one, a later one or `ws start --undo` removes it. When a `.gitignore` takes setup files back in (a line such as `!.mcp.json`), each `ws start` names them, and it no longer says "Git-excluded".
- When `.ws-start.json` is gone or damaged, the next `ws start` recognises the `.codex/config.toml` that it wrote, hides it from Git again and does not ask you to paste a block that is already there. When you paste the block into a Codex config of your own, the manual step is done for `ws start` and `ws doctor`.
- `ws start --dry-run --diff` names every file that setup writes and shows the hook commands in full, and the commands it prints keep the options you gave. Copied without them, they showed the plan of another setup.
- `ws start --undo` takes only its own table out of `.codex/config.toml` and leaves your lines around it. When you changed that table, or wrote right after it, the file stays and undo names it.
- Smaller ones: on Windows, no second reminder is added beside a wrapper of your own that already runs it; in a folder whose `.git` Git itself does not accept, `ws` names the Git command that says why; `ws doctor` calls missing tools optional.
- When a `.gitignore` of yours would take the notes folder into Git, `ws start` names that file. Before, it could name `.git/info/exclude`, where a line does not help against it.

#### Commands and messages

- The way out that a message names now works when it is followed word for word: notes of its own after `ws start --yes` took over those of an earlier project, `git rm --cached` before an undo in a subfolder, the import of memory after a repair, a task that a stopped session still holds, a damaged `.ws-start.json` without a backup, a leftover MCP entry, a mistyped task ID, and "name a task by its ID". `ws task new` prints its next commands one per line, and `ws claim` and `ws task next` print a command that works when the computer has no user name set.
- The commands `ws` prints for you to paste quote file and folder names, so a strange name, for example from a teammate, cannot run as a command: `ws sync` when a pull is blocked or `team.json` is damaged, `ws stage-hunk` for a whole file, `ws init` for the new folder. A command for PowerShell stays correct when a folder name holds a curly quotation mark.
- The command that the hook for very long prompts prints, `ws digest .ws/inbox/...`, works in the project and in any folder of it. Before, it worked only in the private workspace folder.

#### Private text

- `ws checkpoint`, `ws check --note`, `ws task new`, `ws task criteria` and `ws task import` now refuse text marked `#private` (or a line that begins with `/private`), as `ws remember` does; the mark also counts behind a list sign, a number or a checkbox. Before, they saved it and the next brief showed it. A mark that an older version already saved stays in the record and blocks nothing: remove that line by hand. A message in the chat in which any line begins with `/private` is not captured, not only one that begins with it.
- `ws task show`, `ws search`, `ws needs-you`, `ws recap`, `ws task criteria` and the assistant tools `read_task` and `find_task` leave out what stands between `<private>` and `</private>` in a task file or note, as the brief does. Before, they printed it. The file keeps it: open the file to read it. A private point under "Acceptance criteria" keeps its number and is named `(private)`.
- `ws paste`, `ws digest` and the hook for very long prompts leave out what stands between `<private>` and `</private>`, and say so. Before, they saved or printed it. A `<private>` without its end hides nothing there, because Apple system logs contain such marks; when they stand before a closed part, everything from the first of them is left out.
- What you wrote between `<private>` and `</private>` stays in the file when a note under `Do not redo` or `Failures` or a `ws check` is saved; `ws check` without `--next` also keeps the private words of the saved next step. Before, such a save removed them. `--note "Evidence=..."` still replaces all of your own text in that section, and a part that you added to a line of `ws check` goes when that line is old enough to go. A `<private>` without its end in "Evidence" no longer swallows the results of later checks, and when a private part begins in one section and ends in a later one, a note that replaces only the first section leaves the rest private (see "Known limits").

### New

- The line you see at session start in Claude Code and Codex also says whether the last `ws check` still counts. When a record lost whole parts since the last start, the line says which ones. Other assistants get this as context, because they show no line to you.
- The README has a text to paste into Claude Code, which then sets `ws` up: it shows the plan and waits for your yes before it installs or writes.
- `ws needs-you` and `ws recap` say when the last `ws check` of a task is older than the code, failed, or cannot be compared, also for a branch that is not open or is open in another worktree, and `ws resume` no longer says `still current` when that branch changed. A task in review that is finished and waits for nothing is named in one line instead of being listed.
- `ws checkpoint` and `ws check` name the next step that a save replaces or clears (`replaced_next`). When that text held more than one sentence, for example a decision, the reply also says how to save it again.
- After `ws remember`, `ws checkpoint` and `ws check --next`, one sentence says when what you just saved does not fit whole in the brief that the next session gets, and names the command that shows it whole. It also says when a part was left out as private or hidden as a possible secret.
- When the notes are older than 14 days, the start line, `ws brief` and `ws resume` say "last saved N days ago".
- `uvx ai-dev-workspace demo` and `pipx run ai-dev-workspace demo` run the offline demo; without a command the same name is still the MCP server. The demo ends with a test that passed before the code changed, and shows what a new session is told then. It needs Git for that part, uses a throwaway repository, and leaves your own repositories and Git settings alone.

### Improved

- A check that failed stays named until the same command passes or one that covers it (`pytest` covers `pytest tests/test_a.py`; `mypy` does not cover `mypy --strict`): the brief and `ws resume` say `Failed earlier, not run again since: <command>`, the start line counts such checks, `ws task split-log` keeps them in the task, and saving a task as done warns. The same command in two folders, or in another worktree, counts as two checks, and a check that began before the failure does not settle it. Before, a later check of something else took the failure out of sight.
- `ws check` no longer refuses when no next step is saved: it runs the test, saves the result and says that the next step is missing. It invents no step and leaves the status as it is. As the first save on a new branch it creates the branch's task, as `ws remember` does.
- When the code tested by your last `ws check` changes, the brief names, as the first step, the `ws check` command that tests it again. It does so only for a whole, unmasked command that you ran on this computer with this version, at the top of the repo, and when `ws` is on the `PATH`. The note that says so lies in `~/.cache/ai-dev-workspace/check-runs`, never in a workspace.
- The cache that Python writes itself (`__pycache__/*.pyc`) no longer counts as a changed file, unless Git tracks it. When other files change while `ws check` runs a passing test, the sentence after the run names them; it advises `.gitignore` only for files that Git does not track. A check that 0.4.2 recorded with such cache files asks for one more run.
- The brief uses all of its room (still under 280 words with its commands): what must not be tried again stands there in whole sentences instead of only being counted, more older decisions are complete, and a long next step is no longer repeated in the command below it. `ws resume` shows more decisions and rejected approaches too.
- The last lines of a brief say when to run each command ("To save your place: ws checkpoint …", "When finished: ws checkpoint … --status done"). The line about acceptance criteria reads `Done when:` and gives the number of open ones and, while there is room, the first of them. The brief names the newest passing check once and hides machine fingerprints, and at a terminal a save no longer prints the record's checksum (`ws task sha <ID>` still does).
- `ws start` and `ws start --dry-run` show a shorter plan: each file in the repository once, the private files as a number, and one short paragraph about the hooks; `--diff` adds the changed lines and the full list. The plan names the assistants that it sets up, says which of them is not on this computer and how to take only one, and says before you agree that the hooks can read the local session transcript.
- A mistyped or half-typed command gets one line with the right one to copy: `ws save`, `ws note`, `ws done`, `ws` alone, `ws remember` without a text or without quotes, `ws checkpoint` without `--status`, `ws task new`, `ws claim`.
- Eight messages say in plain words what happened and what to do, among them: `ws check` when the test ran but its result could not be saved, a save that came after somebody else's, a last check that cannot be compared (before: "freshness unknown"), and the approval of hooks in Codex. In a terminal, or with `--text`, `ws needs-you` says what it looked for when its list is empty. JSON keys, headings and commands stay the same.
- `ws doctor` in a terminal, or with `--text`, no longer lists optional products of other makers; `ws tools` still shows them when you ask. Its JSON output still has them, with the commands that install them. For people who use only Codex, its lines come before those about Claude settings files.
- The Quick start begins with your own repository, saves a decision and the next step in one block, and says what a passing check means and how to find your notes again in a new terminal. The throwaway repository has one walkthrough, in the tutorial. The upgrade guide says where your notes are, how to update, what to look at before you agree, and how to go back to 0.4.2 or 0.4.0.

### Known limits

- `ws` compares files; it does not run your tests again. "Still counts" is about the newest recorded check, and ignored files, settings outside the project and other versions of Python or of a package are not noticed. When one test failed and another command passed after it, the task goes to `review`, and `ws needs-you` and `ws recap` do not name the failure; the line at session start counts it, and the brief and `ws resume` name it.
- What nobody saved is best effort. Save what matters with `ws remember` and `ws checkpoint`. A sentence that begins with `Decision:` counts as yours also when it stands in a code block or in a mail that you pasted into the chat; the brief marks it `unverified`. Save decisions with `ws remember`: a newest note in other words is cut after about 75 words, or after 25 when a rejected approach would lose its place, and beside an older note and a captured session a longer one can be missing from the brief, which then ends with `[truncated: see task record]`, as in 0.4.2.
- 0.4.x did not note the folder of a check. When it saved a failed check from a subfolder, the brief can name that failure also after the command passed there: delete its line under Evidence in the task file. The same helps when a check failed in one worktree and its branch is open in another one by now.
- After you rename a project, run `ws start` in the renamed folder before you run it in a new clone at the old place; otherwise the clone takes the notes. If you ran `ws start` in a project before its first commit, run `ws checkpoint` once after that commit. Until then the notes name no commit, and after a rename they stay with the old place when another project lies there by then, as in 0.4.2.
- `ws` finds the notes by the name of the branch. If you delete a branch and use its name again later, the notes of the earlier branch show. Use a new name for new work.
- After you delete or replace `.git`, run `ws start` before your next `git add`. Until then Git sees the setup files of `ws`: settings with folder names of your computer, no notes.
- When `.claude` is a Git repository or submodule of its own, or when you remove the `.git` of a connected project that lies inside another repository, that repository sees the setup files of `ws` (no notes), as in 0.4.2. Add them to its `.gitignore`.
- If you delete only `.git` and begin a new repository in the same folder, the notes of the old project still show there, also after `ws start`. Use a new folder for a new project.
- When you ran `ws start` in an old project before its first commit, and neither `ws checkpoint` nor `ws check` after it, its notes name no commit. `ws start` in a new repository in the same folder goes on with them, says "Notes from before are taken over" and prints the command for a folder of its own.
- Open and close each `<private>` part in the same section of the task file. When you write one by hand over several sections, or forget its end, the next save can make its rest readable, or hide your new next step and the notes below it, as in 0.4.2. A new text for `Next action`, `Blockers`, `Handoff`, `Findings` or `Evidence` also replaces what you wrote there in `<private>`: keep private notes under a heading of your own, for example `## My notes`.
- `ws remember --replaces` does not take a rule that you only said in the chat ("never ...", "do not ..."), although the brief shows it as `unverified`. When such a rule no longer holds, end that session, then delete the sentence from its block `### Captured ...` in the task file.
- An editor that still has a task file open writes its older text back when you save there, and newer saves of `ws` are gone. Load the file again first. Write your own lines above a block `### Captured ...`, not into it: the next compact or the end of an answer writes that block again.
- `ws check` shows and keeps nothing of a command's output after a `<private>` without its end. Apple system logs contain such marks: write that output to a file and read the file.
- After you rename a project folder, the brief says that it cannot tell whether the last check still counts ("it ran in another checkout"), while the line at session start compares only the files. Run the check once more.
- Without a task ID, `ws` picks none in a Git repository the workspace does not list, in a new clone or with a broken link where `ws start` ran, on a detached HEAD, or with several claims on the branch. This prevents mix-ups; it is not access control. A repository you listed by hand and never set up with `ws start` is recognised by its path alone.
- In a separate Git repository inside a connected project, `ws search`, `ws task list`, `ws next` and `ws recap` still list the tasks of the outer project.
- After `ws release`, `ws start` in a new folder does not mention the old task of a removed worktree. Find it with `ws task list` and read it with `ws task show <ID>`.
- In records from older versions, the second and later lines of a failed command stand as entries of their own, so they are still shown under `Do not redo`. Lines that you wrote indented below an entry of `ws check` stay in the record but are not shown there.
- The task is chosen once per command: if you switch branches during a long `ws check`, the result goes to the task from the start.
- `ws check` still saves a secret value that starts with `-`, and in a script that uses `redis-cli -a` or `curl -u` it also hides a later value of the same option of another command. Secret hiding is best-effort, and secrets that an older version saved stay in your notes.
- The Windows hooks have not been tried by a person on a real computer without Git Bash. The Claude Code plugin's own hooks still need Git for Windows, and its live check dates from beta.7 and was not repeated for 0.5.0.

## 0.4.2 (2026-12-23)

Without a task ID, `ws` now shows and saves a task only where the repository is clear. Git worktrees of one repository share one memory. The Windows hooks of Claude Code are now written so they also start without Git Bash. `ws start` no longer hides your `AGENTS.md`, and setup, repair and undo are safer.

### New

- Git worktrees of one repository share one private workspace: `ws` commands find the same memory in a linked worktree, one `ws start` there lets the assistant load it by itself, and a branch keeps its task when it moves to another worktree.
- `ws status` and `ws doctor` show per assistant when a session hook last handed over the brief and for which task. This records that it was printed, not that the model read it.
- `ws status --versions` reports local CLI, workspace and repo wiring versions without changing files or checking the network.
- `ws doctor` shows the Claude hook settings it observed, by file. It does not claim what a running session actually uses.
- Three short guides: [Git worktrees with one memory](https://github.com/Alenroyfeild/ai-dev-workspace/blob/main/docs/guides/git-worktrees-claude-code-one-memory.md), [which assistant reads AGENTS.md and CLAUDE.md](https://github.com/Alenroyfeild/ai-dev-workspace/blob/main/docs/guides/which-assistant-reads-agents-md.md), and [moving a half-done task when a limit hits](https://github.com/Alenroyfeild/ai-dev-workspace/blob/main/docs/guides/move-a-half-done-task-when-a-limit-hits.md). The worktree guide also says what to do in worktrees made by the Codex app, which start without a branch. The guide about briefs no longer has "fewer tokens" in its title, because we have not measured that.

### Improved

- Without a task ID, `ws` picks a task only where the repository is clear. In an unlisted repository, in a new clone or with a broken link of a started one, on a detached HEAD or with several claims on the branch, nothing is shown or saved: name the task or run `ws start`. One exception remains: a call from a Git hook, see Known limits. A task you name by its ID still works in another repository, with a note that it belongs elsewhere. If the task belongs to a repository, `ws check` does not start its command in a different Git repository. Outside Git and in the private workspace a named task still works.
- `ws start` previews setup changes as a short summary by default. The full masked diff is available before you approve.
- `ws start` now sets up memory in an existing empty workspace folder instead of refusing it. It now stops at a workspace path that links to a missing folder, where 0.4.1 created the target: restore or create that folder and retry, or choose another path with `--workspace`.
- 0.4.1 cannot read the new setup record. To go back, run `ws start --undo` before you install 0.4.1 ([Upgrade check](https://github.com/Alenroyfeild/ai-dev-workspace/blob/v0.4.2/docs/UPGRADE-CHECK.md#go-back-to-041)).
- After a partial `ws start`, the closing lines name the assistant that was not set up first. A warning in `ws doctor` about a missing or broken hook names `ws brief`. The recovery line asks you to paste only the lines you need.
- README and tutorial: the README opens with compaction and new sessions, shows the demo animation earlier, and says what automatic capture misses. It says before setup that hooks read local transcripts, and it asks for the task name at restart. README and tutorial use one first-handoff exercise, and other references hold feature, plugin and video details. The offline demo and the client install guide lead into the disposable tutorial and the setup preview before a real project.
- Other docs: the README names two limits (see Known limits). The docs ask for what was ruled out after a restart, offer `ws start --undo --delete-memory` instead of deleting memory by hand, and say "configured" for `ws doctor`. The Claude plugin text and the feedback form use plainer words. The Claude Code and Codex guide no longer promises that both receive the same brief.

### Fixed

- `ws start` no longer hides your `AGENTS.md` from Codex or Claude. It writes a Claude rules file, gives Codex its task-memory rules through the session-start hook, and removes the `CLAUDE.local.md` and `AGENTS.override.md` it wrote before. If your repo has its own `CLAUDE.md`, add the line `@AGENTS.md` there, because the old setup imported it.
- In a workspace that lists several repositories, `ws brief`, `remember`, `checkpoint`, `check`, `resume` and `nudge` in one of them no longer pick a task of another, except when a Git hook calls them (see Known limits).
- `ws brief` and the session-start text always say whether the last passing check still holds. With long decisions that line was missing, so an old "Check passed" could look current. In a very full session-start brief, "Do not redo" is shown whole or named with the place to read it, never silently left out.
- If `ws` is uninstalled before `ws start --undo`, the hooks left for Claude Code now warn instead of blocking prompts, tool calls and stops on macOS and Linux. On Windows, the Claude Code hooks are now written so they also start when Git Bash is not installed. Run `ws start` once in each repo to update older hooks.
- Automatic capture keeps working on session logs above 50 MB by taking text from the last 20 MB. It keeps what the session already saved, and tells you once (at Stop, in Claude Code and Codex) when it had to skip. Saving captured decisions at the end of a very long session now cleans only the assistant message it keeps: a 50 MB transcript took about 47 seconds, past the 10-second hook limit, and now takes about 3.
- A slow team pull at session start no longer loses the brief: the wait for Git is limited to a few seconds. If Git needs longer, the hook still gives the brief and leaves Git running until it finishes. The next successful pull rebuilds the index if needed. An automatic team pull that runs out of time no longer stops Git in the middle of updating the team folder, which left a lock file and half-written files and blocked every later team pull.
- `ws start --undo` no longer deletes a file that Git tracks: it takes out only its own part where that is safe, otherwise leaves the file as it is, and names it. It takes the `ws` hooks and MCP entry out of tracked JSON and Codex config files that only `ws` wrote. Where something of `ws` stays in a tracked file, the last line names it instead of saying all wiring was removed.
- `ws start --undo` finishes after you delete a file that `ws start` wrote. The file stays deleted and your earlier text is saved in a private backup.
- Repairing an interrupted `ws start` no longer imports memory on its own: it keeps `--no-import`, and asks separately when the first setup was going to import. It shows its plan, with `--dry-run` and `--diff` too, before it asks or changes anything. It imports only the memory sources its preview showed; if one is changed, added or removed while it asks, it stops and changes nothing.
- Setup recovery keeps the recorded workspace and assistants, previews the risks of replacing files, and labels version observations without assuming that hooks are active.
- First-run messages in `ws start`: a tracked `.mcp.json` or Claude settings file and a taken workspace folder now print a command you can run. Declining the setup question says that nothing was set up (and how to skip the import). Ctrl-C at the setup and delete-memory questions no longer prints a traceback. `--undo` says when private memory is already gone, and `--dry-run` no longer says "Already set up" while a refresh is pending.
- First-time setup explains how to retry when the workspace path is unwritable, its metadata is invalid, or its link is broken. An unknown `~user` or a link loop in `--workspace` is reported as one line with a next step instead of a traceback.
- `ws doctor` now says "Needs attention", with the command that repairs it, when an instruction or Codex rules file that `ws start` wrote is gone or cannot load. The wiring hint for missing connected files now says to run `ws start --undo`, then `ws start`, instead of saying `ws start` recreates them.
- `ws status --versions --text` prints each recovery command alone on its line. `ws start` warns about replaced edits only when you changed its own entry in a merged file, and names what will be replaced.
- `ws check` no longer saves or prints the value of secret options such as `--password VALUE`, `--token VALUE` or `curl -u name:VALUE`. Free text in `--next` and `--note`, and the output of your command, are not covered by this.
- Many provider tokens followed directly by `_` or other word characters are now hidden, and PyPI upload tokens (`pypi-AgE...`) are hidden without a label. Not covered: an AWS key ID followed by a capital or a digit, a GitHub or npm name without a digit that is not a token's length, a Hugging Face name that is not exactly a token's length, and a Stripe-like name inside a longer word (`task_test_...`).
- The Claude Code paste guard no longer blocks large subagent reports, reminders or messages from other sessions. `Stop` no longer asks for a checkpoint while background work or a one-time wakeup is pending and the task had a `ws checkpoint` or `ws remember` in the last 30 minutes (a claim alone does not count).
- When a `ws check` command fails, your own `--note "Failures=..."` is kept and the automatic entry is added below it; before, it was replaced.
- `ws check` no longer slows down with the square of the output while a `<private>` or private-key block is open, and stops redacting output it no longer prints after the 64 KiB limit. File scans are skipped for checks whose tested state was not recorded, file read and write failures are told apart from Git failures, and the reason saved at check time is still shown.
- Saving a decision the task already holds no longer adds the same line again; an older one moves to the newest place, so going back to it counts.
- `ws task new` always writes the new task's own ID, also when your workspace's task template has a fixed one, and one record with a wrong ID no longer stops `ws brief`.
- Saved dead ends use consistent Markdown bullets, and an unverified capture can no longer hide an earlier explicit dead end.
- The quick start of the Claude Code and Codex guide now works when pasted into zsh, the default Mac shell, and stops if the folder or branch step fails.
- Demo recipes use a disposable user profile in Git Bash as well as a disposable shell home. `scripts/demo.sh` runs to the end in Git Bash on Windows, where its stand-in for Codex was not found.
- The no-pipx instructions report failure if the new private environment has no executable `ws` command.
- Issue chooser links now open released documentation and tell local notes apart from optional network checks.
- Pilot scoring rejects a wrong task, repository or branch, checks the rejected approach as well as the decision and next step, and verifies that a declined setup leaves no changes.

### Known limits

- Without a task ID, `ws` picks none in a Git repository the workspace does not list, in a new clone or with a broken link where `ws start` ran, on a detached HEAD, or with several claims on the branch. This prevents mix-ups; it is not access control. A setup made with 0.4.1 keeps working, but a new clone in its place is noticed only after one `ws start` with 0.4.2. A repository you listed by hand and never set up with `ws start` is recognised by its path alone.
- After `ws release`, `ws start` in a new folder does not mention the old task of a removed worktree. Find it with `ws task list` and read it with `ws task show <ID>`.
- `ws` called from a Git hook in a linked worktree or a submodule, or by `git rebase --exec` in a worktree, can still take another project's task, as in 0.4.1: Git tells every command there that its own repository is the current one. Call it as `env -u GIT_DIR ws ...` there.
- The new Windows hooks have not been tried by a person on a real computer without Git Bash. The Claude Code plugin's own hooks still need Git for Windows.
- In a script that uses `redis-cli -a`, `ws check` also hides a later `-a` value of another command; the same goes for `curl -u` and a later `-u name:value`.
- `ws check` still saves a secret value that starts with `-`, and secrets that an older version saved stay in your notes.
- The task is chosen once per command: if you switch branches during a long `ws check`, the result goes to the task from the start.
- Secret hiding is best-effort. The gaps of this release's redaction fixes are listed under Fixed.
- The Claude Code plugin's live check dates from beta.7 and was not repeated for 0.4.2.

## 0.4.1 (2026-12-22)

This release makes the tutorial safer to run and says more plainly what `ws` does. The tutorial now builds its demo in a fresh temporary folder instead of an existing one, and its first step clears every inherited `GIT_` variable and `WS_ROOT` and stops unless Git is using the new demo repo. On Windows, readers retry briefly while another `ws` process saves the same task. Two first-run errors, from `ws check` with no claimed task and `ws start` with a taken default workspace folder, now say more clearly how to retry. The README, install guide and listing copy are clearer: see the [install-by-client guide](https://github.com/Alenroyfeild/ai-dev-workspace/blob/main/docs/INSTALL-BY-CLIENT.md).

### Fixed

- The tutorial now creates its demo repo in a fresh temporary folder instead of an existing one. The README opening, plugin and package descriptions and a new [install-by-client guide](https://github.com/Alenroyfeild/ai-dev-workspace/blob/main/docs/INSTALL-BY-CLIENT.md) say more plainly what `ws` does and where it is verified.
- The tutorial's first step and the try-it blocks in two guides clear every inherited `GIT_` variable and `WS_ROOT`, and stop unless Git is using the new demo repo; the guides and the framework example stop if a temp folder cannot be made.
- The no-pipx install stops without changing anything if `~/.ws` already exists.
- The tutorial explains what to do when `ws start` reports `configured (CLI not found)` for an assistant.
- On Windows, `ws remember` and other workspace readers retry briefly while another `ws` process saves the same task.
- The first `ws check` with no claimed task shows a retry command that works, including the next action a new task needs.
- When the default workspace folder already belongs to something else, `ws start` says to leave it unchanged and how to retry with a new path.

### Previews

- Nothing new. The Claude Code, Codex and Cursor plugins and the Antigravity hooks are still previews: see [client verification](https://github.com/Alenroyfeild/ai-dev-workspace/blob/main/docs/CLIENT-VERIFICATION.md).

### Known limits

- Signed-in client checks were not repeated for 0.4.1. The Claude Code plugin's live check dates from beta.7, and the Codex rules file and Gemini CLI guard hook are fixture-tested only.
- The demo recipes need a POSIX shell. Tests run them on macOS in bash, sh, dash and zsh, and on Linux in whichever of those are installed. They are not run on Windows, and other shells, such as fish, are not tested.
- On Windows, the try-it blocks in two guides do not isolate `ws` in Git Bash: it reads `USERPROFILE`, not `HOME`, so the demo workspace is saved in your real `~/.ai-dev-workspace`. Use WSL for them.
- The demo recipes clear inherited `GIT_` variables and `WS_ROOT` only. In the tutorial, your Git config files still apply, including hooks set through `core.hooksPath`.
- The no-pipx install can finish without a `ws` command if pip already finds the package elsewhere on Python's search path. Check that `~/.ws/bin/ws` exists afterwards.
- No signed-in client check is on record for Linux or Windows; both are covered by automated tests.

## 0.4.0 (2026-12-21)

This release makes saved checks, handoffs and lesson suggestions easier to trust across sessions: `ws check` keeps passing evidence and says when it has gone stale, and `ws lesson suggest` proposes lessons without saving anything. Guards now also cover Gemini CLI and Codex rules, `ws validate` warns about outdated model ids, and many redaction, hook and error-message problems are fixed.

### New

- `ws check` saves passing evidence, records a fingerprint of the files it tested, so briefs and `ws resume` call the newest passing check "still current" only when the raw bytes of the tracked and untracked files (files ignored by `.gitignore` excluded) match it, in the same checkout, even for files hidden from `git status` (`assume-unchanged`, `skip-worktree`) or rewritten under a line-ending filter; if the files changed, or ws cannot tell (an older record, another checkout, a submodule or nested repo, a repo over 100,000 files or 256 MB, files edited while the check ran, a git error), the line says so and asks you to rerun, and a failing check after the pass is named. A symlink is compared by its link text, not by the files it points to, and reading never writes to the repo. `ws check` also supports `--tail N` with full redacted output retained in bounded task logs; `ws checkpoint --status done` also warns, without blocking the save, when the newest passing check no longer matches the repo (new commits or edits since).
- `ws lesson suggest [--json]` lists repeated dead ends, near-duplicate lessons and lessons with stale paths; it is read-only and also available through the `ws.lesson_suggest` module.
- `ws validate` warns (never fails) when `routing.json` `models_checked` is missing or older than this ws's model list date, or a managed model id is not one the kit lists; `ws upgrade` refreshes the date.
- With the guards pack enabled, Codex and Gemini receive client-native safeguards for risky shell commands, secret writes and edits that weaken their guard configuration.
- `status_aliases` in `workspace.json` maps vault-specific statuses for `ws validate`, `ws stats`, `ws checkpoint` and `ws task fix-status`, retaining the original as `old_status`.
- Experimental `ws stage-hunk <file> --match <text>` stages the one matching tracked-file hunk without touching the working tree.
- The iOS pack tells agents how to bind Swift code intelligence to an Xcode project (`xcode-build-server config`, `buildServer.json` in `.gitignore`) and how to use Xcode's documented `xcrun mcpbridge` and `xcrun agent skills export`.
- [Long runs with ralph-loop](https://github.com/Alenroyfeild/ai-dev-workspace/blob/main/docs/LONG-RUNS.md) shows how to pair Anthropic's `ralph-loop` plugin with `ws resume` and `ws checkpoint`.
- `docs/ADVANCED.md` covers opt-in Claude Code cost settings and long output; `ws` does not write those settings or trim tool output.
- `docs/CLIENT-PARITY.md` documents Claude Code and Codex mechanisms, hook behavior, trust and coverage gaps.
- `docs/OTHER-CLIENTS.md` tables what the kit installs for Grok Build, Copilot (VS Code), Gemini CLI and Antigravity (fixture-tested), and records Kiro, Devin and Copilot CLI as not wired.
- `docs/AGENT-TEAM.md` describes Claude Code's optional, experimental advisor model; the kit does not configure it.
- An offline-tested cross-client rollout harness scores stale state across clients.
- Bench result JSON records a `host` block (CPU count, RAM, load before and after, running Codex processes) and warns when the host is overloaded.
- The eval suite measures whether handoff, pickup, lesson and thinkbeforeact skills trigger on realistic prompts and stay quiet on near misses.
- `docs/COMMANDS.md` documents more options, while retaining the internal hook and scheduler options as unlisted.
- `ws doctor` lists user-level allow rules that apply to every project (Codex always-allow lines and Claude permissions for git push, git clone, every git or shell command, or a one-off command), so a one-project approval does not silently stay global.
- The managed `AGENTS.md` rules block ends with a pointer to a plain-words page, [docs/AGENT-RULES.md](https://github.com/Alenroyfeild/ai-dev-workspace/blob/main/docs/AGENT-RULES.md), that spells out each shorthand line.
- The digest pack hints when Claude re-reads an unchanged file in one session.
- A guide, "Get better results with fewer tokens", with brief, review and end-of-session templates and a way to measure your own token use.

### Improved

- Client docs note the Cursor to Grok Build rename and Codex hook trust, tool coverage and unused events.
- Guards count denials in a row per session; on the third, the denial message tells the assistant to stop trying variants, say what it was doing and ask the user (any allowed call resets the count, and what is denied is unchanged).
- The read-only `ws-explorer` agent now runs on Haiku instead of Sonnet; on a small 5-question search bench of this repository (5/5 for each model) Haiku matched Sonnet at about 1/13 of the cost.
- MCP and recall errors now name their fix (bad status, unknown note section, private or hidden notes, oversize text, short lesson, a task claimed by someone else, missing or unknown arguments, recall detail IDs, call and item limits, the resume size limit), and every shortened result says how to narrow it, with a `more` hint for a truncated recall detail.
- `ws validate` now warns, instead of failing, on a relative `[[../X]]` link whose path is wrong but whose note exists elsewhere in the vault, and names where it resolves; truly missing targets still fail.
- The brief shows how long a claim made elsewhere has been idle (for example "idle 3d") once it is a day old, so you can tell a stale claim from a live one; age still never releases a claim.
- Contributors: CI fails a pull request whose commits carry a `Co-Authored-By` trailer; check locally with `scripts/commit-trailers`.
- `ws brief` Memory check now says "Re-read <file> before acting; if it contradicts this handoff, stop and ask", shows the saved claim beside a value-free summary of what changed, ranks higher in the brief, accepts workspace-relative paths, skips non-matching files faster, and watches files named anywhere in the saved Handoff and the latest captured lines.
- `docs/OVERVIEW.md` now gives the stale-memory sentence for a deleted or renamed file, and docs/COMMANDS.md lists `--client` for `ws guard --hook`.
- The docs now list Gemini CLI as a guards-pack client (`BeforeTool` hook in `.gemini/settings.json`, matcher `run_shell_command|write_file|replace`) and say the guard protects `.gemini/settings.json` like the other hook files.
- `json_loads` skips its pure-Python nesting-depth scan when the text has no more `[` and `{` characters than the depth limit (an exact bound, counted at C speed), which speeds up large hook payloads with few brackets; results and errors are unchanged.
- The README now opens with the problem it solves, a one-line list of supported clients, both headline results (handoff vs plain Markdown, decisions across sessions) and an honest caption for the offline demo animation; install alternatives and the privacy notes moved to their own lines.
- When watched files are both gone and changed, the stale-memory warning now says "Check what replaced <gone>" after "Re-read <changed>", instead of naming only the changed file.
- `ws doctor --json`, `ws validate`, `ws lesson search` and `list`, `ws status`, `ws task list`, `ws task find`, `ws next`, `ws audit` and `ws check` now hide secrets and <private> text and cap long values in the task titles, claims, link targets, lesson lines, update notes and routing arguments they print. `ws check show`s child output line by line; a partial line appears when it ends (a carriage return counts) or the command exits. JSON output keeps full values, with secrets hidden.
- `ws start` refusing `--workspace-root` now says the flag is the problem and to rerun without it, instead of telling you to run it inside the repo.
- README leads with the offline demo, adds a when-to-skip row and a neutral feedback link; the feedback template asks how it went.

### Fixed

- The brief's last-passing-check line says "1 commit" and "1 file" in the singular and shows git's own short sha; passing check evidence stays on one line and shows no-git when the task has no repository HEAD.
- A UTF-8 BOM at the start of a file `ws` reads (routing.json, a Codex config.toml, notes) no longer makes `ws upgrade` forget the routing preset or hides a line-1 `[mcp_servers...]` table, `ws start` keeps every leading BOM of a JSON client file it merges into (a doubled BOM keeps its exact bytes), and `ws task show` and the task sha (`ws task sha`, `--expected-sha`) ignore a BOM in a task file; the user's file is never rewritten just to drop it.
- The Cursor plugin stop hook finds bin/ws-python through CURSOR_PLUGIN_ROOT, because stop hooks run from the workspace root, not the plugin folder; it no longer relies on double-quoted `${CURSOR_PLUGIN_ROOT:-.}` expansion, which PowerShell on Windows does not perform (one single-quoted `sh -c` word that `sh` expands itself), and a plugin folder with spaces still works.
- A `ws` hook file whose `hooks` is text, or whose event is not a list, is now treated like any other damaged file: `ws start` stops with "Partial setup" (exit 2) and names it, `ws start --undo` keeps it byte-identical, and `ws doctor` reports it as "Hooks not wired" (new `unwired_hooks` field) instead of "Already set up" and OK.
- `ws doctor` now checks the repo-local hook files setup writes (`.claude/settings.local.json`, `.codex/hooks.json` and the other clients' hook files), not only the recorded setup: a missing, unreadable (including a symlink, which ws never writes through), partly removed or no-longer-wired file gives "Needs attention", names the client and file and the `ws start --yes --assistants ...` step that restores it (new `repo_hook_files` field with ok, missing, unreadable or unwired per client). Claude set up through the plugin is not flagged.
- Retrying an interrupted setup keeps the recorded workspace and rejects a conflicting `--workspace`. If setup cannot add an assistant, retrying creates its missing files. `ws doctor` flags a session-start brief missing `--hook`.
- Rerunning `ws start` repairs a setup instead of reporting it as done: a missing, partly removed or no-longer-wired hook file is rewritten with your own entries kept (`--dry-run` also reports a file it would leave untouched as not configured), an interrupted first setup is redone from the start, and adding Codex after a blocked step finishes like a clean run. A hook file that cannot be parsed is left untouched, the run exits 2, and the client is reported "NOT configured" rather than "configured".
- Parallel hook processes no longer lose updates in the per-session discipline state file (read counts, repeated-failure counts, denial streak); each update now holds a small lock on a sibling `.lock` file and is skipped if the lock cannot be taken in time.
- `docs/COMMANDS.md` now documents `ws start --diff` and `--assistants` and `ws check --expected-sha`, `--worker`, `--token` and `--note`. A test fails when a `ws` option is missing from the reference, unless it is listed as a known gap with a reason.
- `ws doctor` now shows the short SQLite error when the Codex goals file is unreadable, and says "CLI not on PATH" instead of "unavailable" for routes whose assistant CLI is not installed on PATH.
- `ws upgrade` no longer re-indents and reorders the managed `routing.json` block, so a `kit_version`-only change is a two-line diff, and the dry-run summary names the changed keys when only a few differ.
- `core.redact` now hides provider tokens (GitHub, OpenAI/Anthropic, Slack, AWS, GitLab, Google, npm, Hugging Face, Stripe) glued straight after letters, digits or `_`, so they no longer leak into task records, Evidence lines and check logs.
- Escaped JSON credentials are redacted, and MCP doctor, update and feedback error output is sanitized.
- Redaction hides dotted Anthropic-style keys (`sk.ant.api03.…`), Stripe publishable keys (`pk_live_…`, `pk_test_…`) and AWS temporary access key ids (`ASIA…`).
- Redaction hides short keyword values such as `password: lessonpw99` and `token=Zx81qq` (6 to 11 characters, at least one digit and one letter) after `api_key`, `token`, `secret` and `password`; words, type hints, placeholders and plain numbers, dates and versions stay readable, and text already stored is not rewritten.
- `ws check` hides a secret that a lone carriage return splits, including a first half that matches a secret pattern alone and an unclosed quote before the carriage return, in live output, `--tail` output and the saved log; progress frames are unchanged.
- Removing the guards, discipline or digest pack now removes the `ws`-owned hook entry from client configs on the next `ws start`, because `ws start --assistants ...` records the hook packs it applied; your own hook entries stay untouched.
- `ws start`, `ws connect` and `ws upgrade` only treat a user hook as already running our `ws brief|nudge|paste --hook` when it really invokes `ws` (or `python3 -m ws`, `ws-python -m ws`, `python3 <path>/bin/ws`) at a command position; an echoed string, `ws.py`, a trailing comment or a quoted mention no longer silently drops our reminder.
- `ws task fix-status` now maps `investigating` to in_progress and `superseded` to done, and for any other unknown status its `next` names the words and says to map each in workspace.json `status_aliases`; validation accepts known status aliases, supports diagnosis branch metadata, and suggests backticks for missing file links.
- `ws resume` on a done task prints only the done checkpoint command, not a contradicting "exact command unavailable" or "no next action saved yet" line.
- `ws status` says a repo declared in `workspace.json` but never wired is "not started" and to run `ws start` there, instead of "blocked_by: .ws-start.json".
- `ws doctor` strips terminal control codes before redacting allow rules.
- `ws upgrade` prints readable `Pending review:` and `Backups:` lines (none when empty) instead of a JSON block; the JSON stays behind `--json`.
- The stale benchmark scores pickups without a warning and uses a quiet contradictory fixture.
- `ws start` and `ws connect` (Codex, Cursor, VS Code, Antigravity) no longer add a second `ws nudge`, brief or paste reminder when your own hook is a wrapper (a command, or a script inside the repo) that already runs it; ws still adds its guard hook regardless, and `ws doctor` does not check wrappers.
- `ws start` and `ws start --undo` no longer end in a RecursionError traceback when a client JSON file is nested too deeply; they name the file, exit 2 and change nothing. `ws doctor` names the file that is unreadable (for example .codex/config.toml) instead of workspace.json.
- Stale-memory warnings no longer print a secret-shaped JSON key name (for example `sk_ant_api03_...`); it is shown as `[REDACTED]`.
- `ws start` and `ws doctor` now say a client is "configured" when only its config files were written, say when its CLI is not found, and no longer mention assistants you did not select.
- The tutorial shows the real `ws start` setup output ("configured", not "connected"), and the README lists the fewer-tokens guide.

## 0.3.0 (2026-12-12)

This release makes long-lived task memory easier to hand off and keep healthy. New commands show what is waiting on you (`ws needs-you`), report memory health (`ws stats`), check a saved session (`ws trace-check`), run a command and save its result in one step (`ws check`) and export a standalone handoff (`ws export --handoff`). Session briefs now keep whole sentences and show standing rules in full, and a start-here page (`ws task show <ID> --start-here`) summarizes a task from saved memory. `ws` also starts on Python 3.15 and runs there, which fixes the 0.2.0 failure on Homebrew's default `python3`.

### New

- `--resume PARTIAL.json` for paired rollout runs, so a cohort stopped by a usage limit continues without rerunning scored trials.
- pre-registered five-session long-task benchmark (`python3 -m bench.longtask_run`), not yet run, comparing baseline, a plain HANDOFF.md and explicit `ws` memory.
- CI now runs `compileall` on Python 3.9 and ruff 0.17.7 (default rules for Python 3.9, minus seven style rules the code follows on purpose) in a `lint` job; `scripts/lint` fails only on findings above `scripts/ruff-baseline.json`, and `scripts/lint --update` refreshes that baseline.
- `ws checkpoint --status done` now warns, without refusing, when the task still has unmet acceptance criteria, and names the first three.
- `ws export --handoff --goal "<text>"` puts your goal and the branch's changed files at the top, so the handoff can start a fresh session.
- a guide on using a Spec Kit, OpenSpec or beads id as the `ws` task id (same string, no sync).
- `ws needs-you` lists what is waiting on you (tasks in review, blocked tasks, conflicted tasks, worker runs to review) with the command to act on each: `ws worker discard` for a blocked worker run, `ws worker accept` for one that is already approved, and `ws worker review` otherwise. Read-only.
- `ws task fix-status [--yes]` renames status spellings from imported vaults to the standard ones (preview first, old value kept as `old_status`), and `ws validate` names the standard status for a known spelling. SETUP.md covers offline installs.
- A pilot script records README handoff timings and gives users a worksheet for checking pickup in two live assistant sessions; the worksheet now records one outcome (automatic, manual recovery, wrong task, abandoned) and `scripts/stranger-check.sh --score` passes activation only for an automatic answer within 5 minutes.
- `ws delegate` briefs state the worker's time limit (`timeout_seconds`) and ask it to report what it has and what blocks it before the run is stopped.
- `docs/GLOSSARY.md` explains agent terms (harness, subagent, skill, hook) and `docs/AGENT-TEAM.md` describes contributor subagents in `.claude/agents/`, local agent memory behind a write guard, a hook that keeps agents from editing benchmark graders, and a loop protocol template.
- Maintainer tooling: `scripts/release-prep <version> [--date YYYY-MM-DD]` folds changelog fragments, bumps the release versions and moves the published-version text, then prints the manual steps that remain; `--dry-run` runs every check, lists the files and version changes it would make and writes nothing, and its tests now run on a small fixed fixture tree instead of the live repository.
- `ws remember "<new>" --replaces <N|text>` (and the MCP `remember` `replaces` argument) retires an earlier decision so the brief shows only the new one, keeping the old text in the task record.
- `ws start` now ends with a recovery step naming the task: if a new session does not mention it, run `ws brief` there and paste the output. The share-memory guide now works on a named branch instead of `checkpoint main`.
- `ws lesson add "<rule>" --always` saves a standing rule that every brief shows in full near the top (at most 8 rules, 60 words in total), for instructions that must reach every session regardless of the task.
- `ws task show <ID> --start-here` prints a human start-here page (standing rules, next action, blockers, newest decisions, Do not redo, objective and evidence) from saved memory, read-only.
- `ws task criteria <ID>` keeps acceptance criteria as a fixed checklist (add an outcome once; pass or fail it with required evidence), and the brief shows how many are met and the next unmet one.
- `ws trace-check <transcript>` runs fast behavior checks on a saved Claude Code or Codex session (tests and checkpoint after the last edit, no edits to protected paths) and prints no command text.
- `ws stats [--text]` shows local health numbers for long-lived memory (largest tasks, checkpoints, Handoff size, capture outcome, versions, repo wiring) with warnings and the fix command; it prints no memory text.
- `ws check` runs a command and saves its result with one checkpoint.
- `ws assist` can propose a local, human-gated lesson after a repeated check failure.
- Large tasks now get a once-daily topic-splitting hint in the brief and stats.
- `ws export --handoff [TASK] [-o FILE]` prints the standalone handoff to stdout or writes it to a new file.
- `ws validate` warns when a task record is over 20 KB (`task_record_max_kb`) and names `ws task split-log <ID> --dry-run`, and `ws task split-log <ID>` moves old material to `Tasks/logs/<ID>.log.md` and says when the record is still over budget after the split.
- The rollout benchmark can compare a candidate verbatim handoff and an explicit workspace checkpoint as paired arms and records tool names without arguments or output.
- Opt-in synthetic Codex session retention and offline request inspection for rollout benchmarks.
- Index older task decisions and captured blocks in long briefs, with exact item reads through CLI and MCP.
- Preserve verified Claude session corrections after a task is marked done.
- Exercise long-lived synthetic beta.6 workspace upgrades and memory behavior.
- A bounded resume view with task state, recent context, notices, lessons, and checkpoint commands.
- Select assistant wiring with ws start --assistants.
- `ws doctor --support` prints a counts-only card (no paths, task text or errors) you can paste into feedback, and `ws feedback sync` says which release notes mention a closed issue, keeping that evidence in `.ws/feedback-closures.json`; feedback nudges use that closure and release-note evidence to say when a fix ships.
- Prepare a maintainer-dispatched PyPI Trusted Publishing workflow from a verified release tag.
- Local user standing rules that follow the user across workspaces within the shared brief budget; briefs stay quiet when no user rules exist and explain genuine read errors.
- Pause and resume checkpoint reminders for one assistant session for up to 24 hours; `ws nudge --pause --help` says the pause binds to the session whose nudge hook runs next, so run it when only that session is active.

### Improved

- stop instructions use repeatable tests, avoid rerunning one-shot commands, and mark done only when the task objective is met; stop reminders recognize `ws check` and give objective-aware checkpoint guidance.
- CI runs each test module in its own parallel process (`scripts/test-parallel`, stdlib only); the same tests run, about 3-4x faster.
- CONTRIBUTING.md starts with the steps for a first pull request, including that pull requests go to `dev`.
- Docs now list `ws doctor --support`, `ws export --output`, the `antigravity` client for `ws brief`/`ws nudge` and `copilot` for `ws connect`, and the `ws start` tutorial sample shows current output.
- README Privacy & safety says what each hook runs, that hooks act only in a repo set up with `ws start`, and that the MCP server runs locally.
- No-task hints say what the next save does: on a branch, the first `ws remember` or `ws checkpoint` now creates and claims its task instead of failing with "No single claimed task"; with capture off, or open work on the default branch, they point to picking a task. A done branch task shows its reopen command.
- The roadmap ticks the five toward-1.0 items already finished on `dev`: whole-sentence briefs, standing rules, the start-here page, wiring refresh, and imported-vault status spellings and relative wikilinks.
- The contributor agent guide makes subagents optional, reviews the finished diff once, and a test keeps all-caps emphasis words and "double-check" rituals out of shipped skills, rules and packs.
- README Results states the 2026-12-09 paired measurement (30 of 30 against 27 of 30 for a plain Markdown handoff, at 1.33x its tokens) with its limits, and Compared with covers Claude Code auto memory and Codex memories; a test keeps every README number backed by docs/MEASUREMENTS.md.
- README quickstart is one copy-paste block that works on a stock Mac (Linux is not yet live-tested) (venv install, PATH line) and shows the full loop: remember, checkpoint, then `ws brief` in a new session, with an excerpt of the `ws brief` output. It also says the branch is the task. The walkthrough is streamlined and advanced features moved to their guide, and the repo-start guide offers `ws demo` and `ws start --dry-run` for people who are not ready to wire a repo.
- `scripts/release-smoke` has a required "two worktrees" step: a save in each of two linked worktrees must land on that worktree's own task, in the brief and the first-save message.
- `scripts/release-verify` fails for a final version while main still reads as a pre-release (public beta, in the beta, --pre); MAINTAINING lists the post-tag docs step for dev and main.
- Template AGENTS.md says `ws run log` is for delegated worker steps only; `ws run log --help` shows a working example.
- `ws run log` accepts natural values: result aliases (pass, success, done, fail, error), `--files` as a count or a path list (only the count is stored), `--findings` as a count or free text (stored as a count plus a redacted note). A bare `--check cmd` now shows an example of the right form.
- release-verify also catches `--pip-args="--pre"` and unquoted `--pip-args=--pre` on main.
- `ws status`, the upgrade hint and migration reports name older repo wiring, show the refresh command, identify edited refresh blockers, and list a missing recorded wiring file as missing (`ws start` recreates it) instead of as a file to fix first.
- `ws doctor --mcp` reads its per-server timeout from `WS_MCP_DOCTOR_TIMEOUT` (default 10 seconds) and reports it on a timeout, and its JSON report no longer breaks when a timed-out MCP server leaves bytes on stderr.
- Benchmark tool traces now identify nested `ws` commands by subcommand.
- Pickup instructions trust a complete brief, skip redundant session-start and handoff calls, and reserve lookups for named gaps. The instruction block and the local-claim note no longer prompt extra tool calls: a local claim reads "claimed in this workspace: continue" (no command), `ws claim` is conditional, the workspace.json pointer is gone, the code gate applies to non-trivial code, and the stop rule chains one checkpoint to the last command after changes, with a full `pytest -q; ws checkpoint --status done` example. Safety pins are unchanged.
- Captured constraints now display chronologically and identify superseded statements.
- `ws setup --help` now explains how to create the workspace it requires.
- the Claude Code plugin no longer puts maintainer scripts (`publish-release`, `release-verify`, `release-smoke`, `make-video`, `test-parallel` and others) on the user PATH; they moved from `bin/` to `scripts/`, and a test keeps `bin/` to `ws`, `ws-plugin` and `ws-python`.
- Briefs prioritize saved action, blockers, retry constraints and latest evidence; oversized read results are capped with explicit drill-down pointers.
- Halved replayed workspace instruction text by shortening managed rules and skill descriptions while retaining safety and hook-aware startup rules.
- Daily, task and checkpoint help lead with short examples; complete parser help remains available through ws help all with an optional command path.
- Use stable installation commands (the shipped skills and the plugin's inactive-install message no longer tell users to install with `--pip-args='--pre'`) and pre-1.0 wording, and summarize the 0.2.0 release in the roadmap.
- Document backup-first upgrades, source branches without an upstream, repo wiring refresh and custom-hook verification.
- a no-ID `ws remember` or `ws checkpoint` now says which task it saved to and the explicit-ID form for another unfinished task; when several tasks are claimed on the current branch, a save without a task ID names them and says how to choose one, instead of only "No single claimed task".
- Warn when a task is marked done with a next action, while saving the requested checkpoint.
- error messages in the core and CLI paths now say what to do next (a command, flag or action), and a test keeps it that way for audited modules.
- Clarify daily brief, assistant setup preview and how to begin a branch task.
- Clarify skill activation descriptions and check offline trigger distinctions.
- Warn when remembered or handed-off text appears to have lost its spaces, while saving it unchanged, and surface a safe capture-health flag when transcript Handoff text may have lost its spaces.
- when a task has no saved next action, the start brief, hooks, `ws resume` and the MCP brief now offer `ws checkpoint ID --status in_progress --next "<exact next step>"` before the done command, the same placeholder `ws claim` shows. Tasks whose saved action cannot be rendered safely keep the done-only line.
- `ws start --yes` now prints a one-line summary per file (lines added and removed) and how to see the full diff, instead of about 11,000 characters of diff; `ws start --dry-run`, the confirm prompt and `ws start --yes --diff` still show the full diff. What is written is unchanged.
- MCP tool and parameter descriptions explain their purpose and when to use them.

### Fixed

- Correct benchmark trial read boundaries, scored totals and progress reporting.
- Isolate rollout benchmark trials (session homes, completion step log reset in place, no trial-home directory descriptor held during Codex benchmark calls) and score the paired handoff comparison with contamination checks; a trial that failed to start is no longer marked contaminated by Codex's own leftover launcher link, so `--resume` reruns it, while any other link outside the trial still contaminates.
- `ws check` re-reads the task after the command so a passing check is saved, exits 3 when a passing check could not be saved, keeps `done` tasks done, takes `--next` only before `--`, cuts capped output on a UTF-8 character boundary, and saves no failure checkpoint when the command cannot start; its error for a missing task ID shows `ws check --task <id> -- <command>` (the old hint used a positional ID, which `ws check` does not accept).
- a task now follows its git branch after `git branch -m`, so the first save or session start on the new name keeps the old task instead of creating a new one.
- when saved memory is longer than the brief allows, the brief keeps a short opening label, then the newest whole sentences, instead of a fragment that starts mid-sentence; the session-start brief no longer cuts the middle of a captured next step or drops its lane, receipt or path (the hook output limit is now 280 words, the brief 240); the newest next step and corrections get their words before lower-priority fields, clipped lines break only at spaces and outside backticks, and the truncation line appears only when something was dropped.
- `ws start` now also excludes `.claude/worktrees/` locally, so Claude Code's linked worktrees no longer show as `?? .claude/` in the main checkout's git status (`ws start --undo` removes the line with the rest of the block).
- the MCP brief names MCP tools (find_task, search_lessons, know_list) instead of ws shell commands and no longer names the hidden `claim_task` tool, so MCP-only clients can act on every hint.
- the built package no longer trips the release-smoke banned-text check (a code comment held a home-path example), and a packaging test now runs that check on every pull request.
- task metadata in files saved with Windows (CRLF) line endings is read correctly, so claims, status and capture keep working after a Windows editor saves a task.
- the guards test for removing the hook from settings passes when the suite runs from the repository root.
- the README hooks sentence no longer names `ws digest`, which made an 11th core command path and failed the 10-path docs check on dev.
- The README no longer says `ws brief` shows "No in-progress task" on `main`; `ws start` creates a task named `main`.
- The README and tutorial video links no longer list 0.1.0b6 and 0.1.0b7 editions that share the current explainer; `scripts/make-video --links` skips them.
- `ws remember --replaces` with a non-ASCII digit such as `²` now gives a clean error instead of a traceback, and `ws resume` no longer shows `Replaced` lines.
- After installing the same version from another place (for example pipx, then `uv tool`), `ws start` now moves the repo's hooks to the copy you are running. Before, it said "Already set up" and `ws doctor` kept reporting no assistant connected.
- `ws trace-check` names why it refused a file (a link or folder, or over 50 MB) instead of "could not be read". `ws stats` puts the task ID on the large-task warning, prints one line per task for many checkpoints, and suggests `ws task fix-status` only for spellings it can rename; other statuses get the `ws checkpoint <id> --status` command.
- `ws` printed output (text, errors and notices) no longer passes raw terminal control sequences (title changes, clipboard writes, hidden text) from saved or synced task text to your terminal.
- the upgrade report now names an unreadable workspace.json, an unreadable repo list and a failed config check instead of showing none, no repos or not checked.
- a `uv tool install` of ws now gets `uv tool upgrade ai-dev-workspace` from `ws update`, `ws update --check` and release notices instead of the pipx command; the README names `uv tool install` and why `uvx` does not fit.
- `ws checkpoint` (CLI and MCP) refuses an empty `expected_sha` instead of silently skipping the stale-write check; new `ws task sha <ID>` prints the current sha, and both refusal messages name it.
- In a git worktree of a started repo (for example `claude --worktree`, which uses `<repo>/.claude/worktrees/<name>`), the brief, no-ID saves, the no-task hint and the first-save message used the main checkout's claimed task and branch. They now use the task and branch of the worktree itself, and the main checkout no longer picks up a worktree's task. A worktree made outside the repo (`git worktree add ../app-fix fix`) now saves to its own branch task, because the declared repo's `git worktree list` vouches for it; unlisted directories are still refused.
- a declared repo's worktree list is now refused whole when it is cut off, or names an empty or relative path.
- after a task is closed and the user corrects it, the correction now stays visible in `ws brief`, the session hooks and `ws resume` when the agent creates and claims the untouched task named after its branch (for example `main`), not only for automatic BR- tasks. New closed-task follow-ups store only the user's words, not the assistant's paraphrase that could change an exact identifier; older records that still hold a summary render without it. Briefs of recently closed tasks prefer the user's correction when assistant summaries differ. A long closed-task follow-up keeps its newest corrections when it is saved as well as when it is shown, and every cut is marked: `[…]` for dropped words, `[…cut]` for one huge unbroken token that is shortened to its start, or an explicit "too long" pointer instead of a silent partial text. A save that cannot fit never overwrites the earlier record. `ws resume` drops the follow-up for a short pointer to the closed task instead of failing with "Resume result exceeds its safety limit".
- Repo start and setup errors now name a concise recovery action.
- Resolve relative wiki links from the note that contains them and report links that escape the vault.
- Unrelated large, numerous or unreadable Claude transcripts no longer block verified post-done corrections; nonce matches still require full verification.
- Verified closing Codex sessions can retain bounded quoted follow-ups for 24 hours without reopening done tasks, and idle pickup shows one recent closed follow-up with evidence.
- Keep SessionStart on the established local task and quote its latest captured correction before older context.
- Checkpoints accept common status aliases, allow done without a next action, and suppress remaining-work warnings for completion phrases.
- Claimed-elsewhere notes abbreviate long worker names while keeping the complete ask-before-takeover warning within the brief budget.
- Recent closed follow-ups no longer suppress new branch memory, remain visible over untouched branch placeholders, and skip task reads when local closed-session state is absent.
- Default-branch sessions point to open branchless tasks instead of empty branch memory, and session-start routing resumes a single locally claimed branchless task for the current repo, with explicit claim and checkpoint commands that work with multiple local claims.
- Briefs keep local claim proof immediately after status, including indexed long-task briefs, before optional context can consume the budget.
- Validation and tracked-note secret warnings share reference and short-word placeholder exemptions while retaining literal credential warnings and unchanged stored-text redaction.
- Start hints suggest widening only for an implicit narrow selection, and empty-selection errors omit assistants without repo wiring.
- Repo refresh previews show wiring diffs (with env values, secret-named keys, auth headers and URL passwords masked) and edited hook files, patch recorded Codex server blocks without replacing other servers, and label symlink-only path changes.
- Task creation now shows claim and explicit-ID checkpoint commands so new users can save to the task they just created.
- Tests no longer fail under load: the branch-hint brief test no longer fails when a loaded runner makes the 2 s git probe time out, FIFO security checks tolerate subprocess scheduling delays, and test modules with wall-clock limits mark themselves `# test-parallel: serial` and run alone after the parallel pool, so CPU contention cannot fail them.
- Avoid flagging ordinary workspace directories as benchmark session stores.
- Replay workspace session-start catch-up before the rollout memory snapshot while keeping completion isolated.
- Pin release-test Python and cover Python 3.14 without invalid escape warnings or incomplete stat fixtures.
- Add assistants on repeat start and explain an empty selection.
- Windows task output and same-tick feedback sync races; added a preflight for Windows-only CI hazards.
- `ws checkpoint` and `ws check` (CLI and MCP) now refuse a next action that is only the hint placeholder `<exact next step>` or `<exact next action>`, with a one-line message to write the real next step; `ws check` refuses before running the command and nothing is saved. Text that merely contains the phrase is still allowed.
- Reviewer and delegation contracts align on scope, evidence and bounded context.
- Claude PreCompact nudges now reach the compaction summary as plain text.
- `ws` starts on Python 3.15 (it imported the removed `sre_parse` module), and a mistyped command keeps its short "did you mean" hint under Python 3.15's new argparse wording. CI now also tests Python 3.15.

## 0.2.0 (2026-11-20)

0.2.0 adds a guided update and upgrade route, lets you remove a repo's private workspace on request, hardens guards and redaction, and states plainly that automatic capture is not yet a reliable handoff, so save one with `ws checkpoint` and `ws remember`.

### New

- `ws update --check` (Experimental) reports the installation type, local Git state and manual choices without pulling or changing branches; offline checks use local refs only. To upgrade from beta.7, run `ws update` (a package install prints `pipx upgrade ai-dev-workspace` instead), then `ws upgrade --dry-run`, then `ws upgrade --yes`, then `ws start` in each repo to refresh its wiring.
- `ws upgrade` (Experimental) prints a migration result block on stderr after applying changes (versions, the repo wiring `kit_version`, files changed or kept, pending proposals, backup directory, rollback text and an offline config check), and `ws doctor` flags half-migrated stores. `ws update` and `ws upgrade --yes` also say that running assistant sessions and MCP servers need a new session or a reload after a real change, and `ws --help`, the README and the setup guide show an "Updating?" route.
- `ws start --undo --delete-memory` previews and, after confirmation, removes the private workspace recorded for the repo. It refuses workspaces that another repo still uses or that contain symlinks, and a plain `ws start --undo` still keeps memory.
- `ws task next` selects and claims the next eligible unclaimed task atomically, also as the MCP tool `claim_next_task`. It is Experimental; see [the Experimental page](https://github.com/Alenroyfeild/ai-dev-workspace/blob/v0.2.0/docs/EXPERIMENTAL.md).

### Improved

- Session briefs preserve saved handoff Markdown, next actions and retry notes within the brief budget, and show the saved task status.
- The core handoff commands are documented first, and the remaining command reference is labelled Experimental.
- The README results add the November 18 four-arm cohort and no longer present automatic capture as reliable memory.
- Lesson consent, memory limits and optional GitHub checks are described more clearly, and the docs say which clients and operating systems have live-session evidence.
- Maintainers: `bin/release-verify <version>` checks the published release surfaces for one version and reports stale entries, including the case-sensitive MCP registry name and the main branch's video list. Video release checks require an explicit source edition when an explainer is reused. GitHub releases are prepared as drafts until the PyPI artifact hashes are verified.
- `setup.py` drops the deprecated `License :: OSI Approved :: MIT License` classifier and keeps `license='MIT'`.

### Fixed

- Guards deny `git reset --h`, `git clean` force abbreviations, `clean.requireForce` and `remote.*` config bypasses, GNU `rm -r` abbreviations, and `git push` opposing flags or dry-run cancellations.
- Guards deny git `--config-env`, `GIT_CONFIG_*` environment settings and same-command `-c alias.*` aliases that hide `clean`, `reset --hard` or force/delete pushes, and `git clean -e` patterns no longer count as `-n`.
- `ws start` no longer reports a partial setup (exit 2) when your customized `.codex/config.toml` still holds the current ai-dev-workspace entry, and the recorded repo version now advances; a changed entry gets a file-specific message instead of the generic undo advice.
- Delegate and worker briefs omit private spans and shorten home paths before sharing task context.
- Feedback issue previews and submissions filter checksum-valid cards in common groupings, checksum-valid IBANs, account-like numbers and more bare tokens. Names and amounts still require manual review.
- Knowledge list and search fall back to the original note when its index card is unsafe or unreadable.
- MCP recall excludes local-only notes and run logs regardless of filename or directory casing.

### Previews

- **Plugin listing metadata**: marketplace metadata and logos for the Claude Code, Codex and Cursor plugins and `server.json`. *Limit:* the plugins remain previews and are not listed in Anthropic's official directory; see the beta.7 section for install and verification limits.

### Measured

- November 18 paired cohort (Codex `gpt-6-luna`, high effort; 29 of 40 scheduled trials, stopped after two consecutive transport failures): fresh baseline 0/8, workspace with the automatic brief 2/7, workspace with the handoff injected as written 0/7, plain Markdown `HANDOFF.md` 6/7. The handoff-as-written arm used 1.6x the plain Markdown arm's input tokens (339,168 against 208,720 per trial, inconclusive trials excluded). Small samples, no significance claim. [Raw results](https://github.com/Alenroyfeild/ai-dev-workspace/blob/v0.2.0/bench/results/2026-11-18-ARM4-n10-codex.json).

### Known limits

- Automatic transcript capture is not reliable: the workspace arm passed 2 of 7 on November 18. Explicit `ws checkpoint` and `ws remember` remain deterministic.
- Guards are a regex-based safety net, not an unbypassable security boundary.
- Claude Code and Codex have live macOS checks; Linux and Windows are CI-tested. Cursor, Copilot, Gemini CLI and Antigravity are fixture-tested.
- `ws start --undo --delete-memory` deletes the whole workspace folder, including any notes you added to its vault; the Windows path is tested only in CI.
- Memory remains plain Markdown outside git at `~/.ai-dev-workspace/<repo-name>`; there is no centralized database or daemon.

## 0.1.0-beta.7 (2026-11-04)

Beta.7 improves session continuity, error resilience and memory privacy, and adds read-only lesson date review.

### New

- `ws lesson review [--days N]` lists old lesson date stamps for manual review without changing or deleting saved lessons.
- MCP plugin servers can discover a ws-started repository from client roots while remaining inactive for unlinked or invalid roots.

### Improved

- Expand handoff and pickup skills with working-tree, process, check, and drift checklists inspired by steipete/agent-scripts (MIT).
- Document exact claude-mem privacy exclusions; since beta.7 the `/private` prefix is checked in each field.
- Discipline retry nudges keep commands with different shell quoting, escapes or line breaks in separate counters.
- Expand `thinkbeforeact` planning checks for verified evidence, outward effects, failure paths and adversarial review.

### Fixed

- Codex SessionStart catches up changed transcripts from the last captured session for the locally claimed task, including resumed turns with no callback; ambiguous or unsafe sources are skipped.
- Codex SessionStart catch-up reuses its verified transcript snapshot instead of discovering and reading it twice.
- `ws audit` tolerates non-UTF-8 Codex config comments without changing the file or losing readable MCP server headers.
- Redact source filenames as well as contents when importing local memory, including previews and saved provenance.
- MCP recall uses a saved note date when the created field is empty.
- `ws sync` includes removed team notes in its pull summary.
- Team pulls and daily scheduling reject non-object `team_workspace` values with a clear error before backend access.
- Interrupted chunked gateway replies are recorded as failed attempts so configured provider fallback can continue.
- Claude-mem imports exclude observations when any text field begins with /private, even when a public title precedes it.
- Resolve relative repositories from the workspace during native memory imports, avoiding memories from an unrelated current directory.
- Windows UNC paths are localized in shared notes and rejected by publication privacy checks when unredacted.
- Preserve the specific diagnostic error message when Codeburn export exits with a nonzero code.
- Shared notes hide forward-slash UNC paths and the full line of UNC paths containing spaces, rather than leaking path suffixes.
- Guards deny root/home destructive find, remote branch deletion and module-launched attempts to undo their own hooks; local cleanup, Git dry runs and literal command text stay allowed.
- Refreshing repo setup preserves user hooks that print or inspect a ws command instead of executing it.
- Handle non-dictionary JSON payloads in status files gracefully during team sync formatting without raising AttributeError.
- Guards parse git push options and attached values without falsely denying legitimate push commands; remote deletion flags stay blocked.
- Diagnose hook commands with trailing --workspace-root without an argument as malformed without crashing or claiming mutation ownership.
- Guards deny git push remote deletion via unique-prefix abbreviations of --delete, --prune and --mirror while allowing ambiguous prefixes and dry runs.

### Previews

- **Codex SessionStart catch-up**: recovers changed transcript content for the locally claimed task, including resumed turns without a callback. *Limit:* unsafe and ambiguous transcript sources are skipped; live resume behavior has not been verified.
- **Worker provider fallback**: `ws delegate --run` can try the next declared headless provider after an error, timeout, quota rejection or interrupted gateway reply. *Limit:* only declared providers and read-only roles run; a timeout counts as a failed attempt.
- **OpenAI-compatible gateway**: configure a `providers` entry with `kind: openai-compatible`, `base_url` and a model, then route a read-only role. *Limit:* the gateway receives a redacted brief only, with no tools or file access.
- **claude-mem import**: fixture-tested import of checkpointed SQLite copies, with per-field private-path exclusions. *Limit:* newer upstream schemas may not import.
- **Antigravity session hooks**: configures `.agents/hooks.json`. *Limit:* CI fixture-tested; not verified with a live signed-in account and does not capture transcripts.
- **Claude Code, Codex and Cursor plugins** remain previews; see the beta.6 section for install and verification limits.

### Known limits

- Automatic transcript capture is best-effort; explicit `ws remember` and `ws checkpoint` commands remain deterministic.
- Guards are a regex-based safety net, not an unbypassable security boundary.
- Claude Code and Codex have live macOS checks; Linux and Windows are CI-tested. Cursor, Copilot, Gemini CLI and Antigravity are fixture-tested.
- Memory remains plain Markdown outside git at `~/.ai-dev-workspace/<repo-name>`; there is no centralized database or daemon.

## 0.1.0-beta.6 (2026-10-26)

### Highlights

Beta.6 expands cross-client memory support with preview plugins for Claude Code, Codex, and Cursor; adds eight video lesson scripts with a validator and renderer, plus three cross-client guides; and introduces opt-in behavior and digest packs alongside MCP search, hook-safety, and error-resilience improvements.

### Stable

- **Compact MCP Recall**: MCP `search_vault` returns compact IDs, titles, and dates first; pass a selected ID as `detail` for full bounded content without enlarging the seven-tool core catalog.
- **Opt-in Behavior Pack**: `ws pack add behavior` installs concise cross-client engineering guidelines (think first, minimal changes, surgical edits, verify work) into `AGENTS.md`; cleanly removable with `ws pack remove behavior`.
- **Lesson Promotion Drafts**: `ws lesson promote <id>` suggests explicit, inactive rule drafts from repeated lessons or dead ends without altering active project rules.
- **Stack-Aware Audit Recommendations**: `ws audit` suggests concrete cross-client assistant wiring and test commands from local project configuration without executing external scripts.
- **Video Lesson Tooling**: `bin/make-video --check` validates the eight lesson scripts without external tools; rendering uses VHS/FFmpeg and has not been verified in CI (#317, #322).
- **Assist Checkpoint Resilience**: `ws assist` suggestions remain available when a hand-edited task contains an invalid checkpoint count; valid tasks still contribute their checkpoints (#318).
- **Plugin Manifest Version Parity**: Release packaging tests verify that every plugin manifest (`.claude-plugin`, `.codex-plugin`, `.cursor-plugin`) and marketplace version strictly matches `kit.json` (#323).
- **Inactive Plugin Guidance**: MCP `NO_WORKSPACE` responses and skill prerequisites clearly instruct users how to install and activate workspace memory via `pipx install ai-dev-workspace --pip-args='--pre'` and `ws start` (#320).
- **Skills Distribution Discovery**: Workspace skills (`handoff`, `pickup`, `lesson`, `thinkbeforeact`) declare runtime prerequisites (`ws on PATH`, `ws start`) and conform to the Agent Skills format; documented for repository installation; not tested with third-party installers.
- **Private Span Stripping**: Briefs strip hand-edited private spans (`<private>...</private>`) before ranking decisions, dead ends, or session-start context.
- **BOM and CRLF Guard Robustness**: Hook guards detect removal or disabling even when configuration files contain UTF-8 BOM prefixes and Windows CRLF line endings.
- **Release and Video Tooling**: `bin/release-smoke` builds with `python -m build` when available and retains a `setup.py` fallback; `bin/make-video --links` keeps README and tutorial video links synchronized with release metadata.
- **Documentation and Discovery**: The README and guides organize workflows and client setup; tutorial install guidance includes the pipx-less path, and repository metadata plus `llms.txt` improve project discovery. Client status labels identify beta.5 support and beta.6 previews.

### Changed

- Align release documentation with beta.6 Stable features and Preview limits for plugins, gateways, imports and Antigravity hooks.
- The MCP registry entry (server.json) names 0.1.0b6, and a packaging test keeps it equal to the package version.

### Previews

- **Claude Code Plugin**: Preview; not yet in Anthropic's official directory; install from our GitHub marketplace:
  ```bash
  /plugin marketplace add Alenroyfeild/ai-dev-workspace
  /plugin install ai-dev-workspace@ai-dev-workspace
  ```
  *Limit:* Verified in live check (2026-10-22): inactive until `ws start` is run in the repository; requires Python 3 on `PATH`. Custom `CLAUDE_CONFIG_DIR` is detected so non-default profiles maintain plugin mode.
- **Codex Plugin**: Preview (`.codex-plugin/plugin.json`, `hooks/codex-hooks.json`) (#313).
  *Limit:* Hooks need a trusted manual desktop install in the Codex desktop app; no MCP server in the plugin manifest (`codex-cli 0.155.1` does not expand `${PLUGIN_ROOT}` in MCP arguments); not yet fired in a live signed-in session; keep existing repo-local connections until packaging is complete.
- **Cursor Plugin**: Preview (`.cursor-plugin/plugin.json`, `hooks/cursor-hooks.json`, generated rules `.mdc`) (#315).
  *Limit:* Fixture-tested only; not yet loaded in Cursor; not submitted to Cursor's marketplace; preToolUse hook answers allow on skip or error.
- **Worker Provider Fallback**: Preview. For `ws delegate --run`, retries the next declared headless provider if a CLI errors, times out, or returns a quota rejection. Prints each attempt and records outcomes per attempt in the task run log.
  *Limit:* Retries only the providers you declare in routing preferences; a timeout counts as a failed attempt; only read-only roles run.
- **OpenAI-Compatible Gateway Provider**: Preview. Configure a `providers` entry with `"kind": "openai-compatible"`, `base_url`, `model` and optional `api_key_env`, route a read-only role to it (such as `explorer`), then run `ws delegate TASK --role explorer --run`.
  *Limit:* Sends one chat request with the redacted brief (at most 400 words); the gateway gets no tools or file access; the key is read only from the environment variable you name and never stored; a non-loopback URL prints a warning, and a key is refused over HTTP.
- **claude-mem Import**: Preview. `ws import claude-mem --db <file> --project <name>` previews checkpointed claude-mem SQLite copies read-only with safety allowlists and caps; saving asks for confirmation and creates private, unverified records.
  *Limit:* Tested on fixture copies of the claude-mem SQLite schema; a newer claude-mem schema may not import.
- **Antigravity Session Hooks**: Preview. Configures `.agents/hooks.json` with `SessionStart` brief injection and `PreToolUse` safety guards.
  *Limit:* Fixture-tested on macOS, Linux, and Windows CI; not yet verified with a live signed-in Antigravity account.
- **Still in Preview (unchanged): Cursor, GitHub Copilot (VS Code), and Gemini CLI**. Configuration and hooks are generated by `ws start`.
  *Limit:* Fixture-tested in CI; live user reports welcome.
- **Opt-in Digest Pack**: Preview. Advertises `digest_file` over MCP and emits an advisory size hint for tool outputs exceeding 40 KB (40,000 bytes).
  *Limit:* Emits an advisory hint only; tool output is never truncated, modified, or stored automatically.
- **Still in Preview (unchanged): Team Sharing**. Share approved decisions and lessons via `ws team init <private-repo>` and `ws sync`.
  *Limit:* Requires git repository syncing; no hosted server or live multi-user concurrency.

### Known limits

- **Benchmark**: In two controlled Codex cohorts (n=5 each), plain Markdown handoff beat the workspace (5/5 and 4/5 vs 2/5 and 1/5 pass rate); the automatic-capture release gate is still unmet. See `bench/README.md`.
- **Local Markdown Files, Not a Database**: Memory is stored as plain Markdown files in a local directory outside git (`~/.ai-dev-workspace/<repo-name>`). There is no vector database, background AI daemon, or cloud sync service.
- **Best-Effort Decision Capture**: Automatic extraction of decisions from session transcripts is best-effort. Explicit CLI commands (`ws remember`, `ws task new`, `ws checkpoint`) are deterministic.
- **Guards are a Safety Net, Not a Security Boundary**: PreToolUse guards block dangerous shell commands (`rm -rf`, `git reset --hard`) and secret writes via deterministic regex rules, but cannot judge semantic intent.
- **Client Verification Levels**: Claude Code and Codex are tested live on macOS and verified in CI on Linux and Windows. Cursor, Copilot, Gemini CLI, and Antigravity are fixture-tested.

## 0.1.0-beta.5 (2026-10-22)

Team workspaces can now receive approved shared updates automatically or be read from a synced folder, while personal work stays private.

### Added
- Antigravity users can connect with `ws connect antigravity`; `ws start` detects the app/`agy` and previews local rules plus MCP wiring. Fixture-tested only; automatic hooks/capture are not wired, and global Gemini/Antigravity settings are untouched.
- Per-PR changelog fragments have a documented format, a format check and a release folding step.
- Start with team context: a new teammate's brief shows recent product, domain and repo knowledge cards before task-specific memory exists, within the usual brief budget and labelled untrusted. [Command guide](https://github.com/Alenroyfeild/ai-dev-workspace/blob/dev/docs/COMMANDS.md#team-sharing).
- Try remembered decisions with `ws demo`: an offline, disposable walkthrough that saves a decision and reads it back in a fresh process, without starting an assistant. [Command guide](https://github.com/Alenroyfeild/ai-dev-workspace/blob/dev/docs/COMMANDS.md#daily-use).
- Team previews at a terminal are a short summary (`+ category text`, destination, `[y/N]`) instead of raw JSON; `ws sync` prints a one-line pulled/published count; `ws know add` keeps a private note's `#private` text and paths as written (sharing it later still strips them) and says clearly when a `--team` note is entirely private; the team docs show the real quick-start order, the `#private`/`<private>` markers and a "rotate pushed secrets" warning.
- `ws start` previews existing project memory and copies approved text into private knowledge. The first brief includes imported context; originals stay untouched. Use `--no-import` to skip or `--memory-dir` for a custom Claude auto-memory directory.
- Consent to read-only team pulls at session start and after local shares or checkpoints. Publishing still uses the existing preview and approval flow.
- Schedule a confirmed daily team pull on macOS. Other platforms show setup suggestions without installing a scheduler.
- `ws pr-notes` prints the task's saved decisions, reasons, tried-and-rejected approaches, acceptance criteria and checks as a pull request description, so reviewers see why the code changed. Example: `gh pr create --body "$(ws pr-notes)"`.
- `ws recap` lists the tasks you changed this week with their decisions, tried-and-rejected approaches and next steps, plus teammates' shared notes, ready to paste into a standup or handoff. `--since 14d` or a date changes the period.
- Link an attested folder in a synced service and read a validated local snapshot offline. Publishing to the folder goes through `ws sync` preview and approval.
- Team notes can show a chosen author alias and short label, so teammates can recognize who shared them.
- `ws audit` scores a repo's AI assistant setup (instructions and their size, broken file references, memory, hooks, MCP server count, stale tasks) and lists the top 3 fixes. Read-only and offline; the text output is safe to paste.
- Opt-in `guards` pack: `ws pack add guards`, then `ws start` again in your repo. Claude Code and Codex are then stopped (Windows PowerShell commands included) before `rm -rf` or `Remove-Item -Recurse -Force` on your home or the filesystem root, `git reset --hard`, force push, `git clean -f`, commands or file edits containing what looks like a secret, and edits that newly skip or narrow tests. Start the assistant with `WS_GUARDS=off` to turn it off for one session; `ws pack remove guards` and `ws start` remove the hook.
- Opt-in `discipline` pack (advisory, never blocks): after the same shell command fails 3 times in a session (on Codex, which sends no exit code: returns the same output 3 times), the assistant is told to stop retrying, form one hypothesis and save the dead end with `--note "Do not redo=…"`. `ws pack add discipline`, then `ws start` again in your repo.
- Starter packs for common repo types: `web`, `library` and `ml` (alongside `ios`) add a few rules each, such as using the repo's own scripts, keeping a public API stable, or never committing datasets. The first `ws start` suggests the one that fits the repo; nothing is added unless you run `ws pack add`.
- Claude Code plugin (preview): `/plugin marketplace add Alenroyfeild/ai-dev-workspace`, then `/plugin install ai-dev-workspace@ai-dev-workspace`. It brings the session-start brief, capture, the MCP tools and the handoff/pickup/lesson skills, and stays inactive outside repos where `ws start` has run.
- The brief now ends with `+N more team notes: ws know list --layer team` when the team has more notes than the cards it shows (`+N or more` once the 100-note catalog cap stops the count, or `More team notes:` when the cap was hit but every counted note is shown); it is the first line dropped when the brief is full.
- Friendlier first-run errors: `ws undo`, `ws uninstall` and `ws remove` point to `ws start --undo`, "no task" errors name `ws task list` and `ws task new`, `ws checkpoint` defaults to your only claimed task like `ws remember`, and the start, checkpoint, task and lesson help show examples. `ws demo` is in the short `ws --help` list, and the tutorial has a "Remove it" section.
- `bin/release-smoke` runs the release smoke in one command: it builds the artifacts offline, installs the wheel in a temp venv and drives `ws` end to end in a toy repo with a throwaway HOME (`--wheel PATH`, `--source`, `--json`). See [Cutting a release](https://github.com/Alenroyfeild/ai-dev-workspace/blob/dev/docs/MAINTAINING.md#cutting-a-release).
- Task records carry `format: 1` and new lesson metadata carries `"format": 1`. A record written by a newer kit opens read-only: `ws brief`, `ws task find` and `ws recap` show it with a warning, and claim, checkpoint and remember refuse with "written by a newer ai-dev-workspace (format N); update the kit". Old records without the marker work unchanged. The record-corpus test now also covers this (EXIT-04).

### Changed
- Recent topic memories are imported first; Claude's `MEMORY.md` index is excluded from topic selection.
- Clearer messages: a mistyped command suggests close matches instead of listing every command; `ws doctor --text` drops empty parentheses, says "Last capture: not run yet" and labels connections "Workspace-level connections"; `ws digest <directory>` and `ws team init`/`link` without a remote say what to pass.
- `ws start` asks "Apply this setup?" and mentions private memory imports only when it previewed some, and its preview notes existing untracked files (such as your own `.mcp.json`) that stay hidden from `git status` until `ws start --undo`. The tutorial and setup guide now match real output and point newcomers to `ws start` first.
- A confirmation prompt with no input (for example when an assistant runs `ws sync` or `ws know add --team` without `--yes`) now stops with "No confirmation; use --yes or --dry-run." instead of a Python traceback, and repeating `ws know add`, `ws remember` or `ws lesson add` with `--team` after declining reuses the saved record instead of creating a duplicate.
- The brief now carries dead ends: approaches saved as "Do not redo" or "Failures" in the task appear on one line, so the next session in any assistant skips them. `/handoff` asks for them.
- Each session starts lighter: the MCP server lists 7 core memory tools by default instead of 28, about 1,360 fewer tokens of tool descriptions per session. Set `"mcp_tools": "all"` in workspace.json to list everything; other tools still work when called by name.
- Decisions you state in chat (not only corrections) are now saved by the assistant with `remember`, so they reach the next session as saved decisions rather than unverified captures. In a repo set up earlier, run `ws start` again to pick up the new instruction; saved memory is kept.
- After an upgrade, run `ws start` again in your repo: it refreshes the setup files it wrote (instructions, hooks, MCP config) for the new version, after showing them and asking. Files you edited are left alone and reported; saved memory is kept.
- The first-run preview is shorter: it lists the files to be created and asks once before setup.
- The session brief now says when a file named in the saved next action or decisions was deleted or renamed since the checkpoint (`gone since: export.py (now publish.py)`), including deletions not yet committed, so the next session does not chase a file that is no longer there.
- The brief also warns when uncommitted edits that existed at the last checkpoint are gone (`uncommitted edits gone: export.py (stashed or reset?)`), so a session does not build on work that was stashed or reset away.
- `ws doctor` reports repo hooks that point to a missing kit, Python or workspace (after a pipx reinstall, deleted checkout or Python upgrade), so a silently memory-less session is caught; running `ws start` again in that repo refreshes them.
- `ws --help` now says how to see every command (`ws help all`, `ws <command> --help`), `ws help` alone prints the short help, and about 60 options and subcommands of the daily commands have one-line help.
- The PyPI page's documentation links now point to GitHub instead of breaking, and the sidebar lists Documentation, Changelog, Issues and Source links.
- The MCP server started outside a ws workspace (as MCP directory sites do to list tools) no longer exits with a Python traceback: it answers `initialize` and `tools/list`, and each tool call returns "No ai-dev-workspace here: run `ws start` in your repo (or pass --workspace-root)." `--workspace-root` is now accepted as an alias of `--root`.
- Hooks start faster: the per-prompt hook drops from about 87 ms to 70 ms and SessionStart from about 310 ms to 240 ms (20,000-file repo), because rarely used modules load only when their command runs and the session brief asks git each question once.

### Fixed
- The source archive no longer ships the test suite.
- `ws doctor` still checks your workspace when its optional update cache is damaged.
- File digests hide multiline private-key bodies in focused matches, problem lines and tails, while keeping source line numbers.
- `ws start` refresh keeps edits to multiple assistant settings files made during its confirmation prompt.
- Repo-local `workspace.json` cannot override an existing memory link; invalid links stop with a repair hint. [Repo start](https://github.com/Alenroyfeild/ai-dev-workspace/blob/dev/docs/REPO-START.md).
- Native Claude memory with a UTF-8 BOM now imports its description correctly; BOM-only files are skipped as empty.
- Team sync no longer stops when two teammates publish at once: the derived `INDEX.md` is rebuilt after the pull, so both entries are listed, and any remaining pull conflict names the file and the recovery command. A corrupt `team.json` now reports its path, shows in `ws doctor`, and no longer blocks `ws sync --pull-only` from pulling a teammate's fix.
- Source builds and installed CLI/MCP entry points work from the packaged kit, including builds through pip.
- `ws doctor` reports your saved automatic team-pull consent instead of saying pulls are not active yet. [Team setup](https://github.com/Alenroyfeild/ai-dev-workspace/blob/dev/docs/TEAM-WORKSPACE.md).
- Assistant hooks (`ws brief`, `ws nudge`, `ws paste`, and the opt-in guard and discipline hooks) no longer exit 2, print a traceback or block a prompt or session end when their input is malformed, the workspace is missing or corrupt, or a transcript is unreadable; they allow the action and print `{}`. A bad `cwd` no longer hides the session brief. A large prompt is still saved and blocked.
- Redaction (used for team sharing, captures and PR notes) now also hides bare provider tokens recognisable by prefix: GitHub (`ghp_`, `github_pat_`), OpenAI-style `sk-`, Slack `xox*-` (all prefixes, including `xoxc-` and `xoxd-`), AWS `AKIA` key IDs, GitLab `glpat-`, Google API keys `AIza`, npm `npm_`, Hugging Face `hf_` and Stripe `sk_`/`rk_` `live_`/`test_` keys (Anthropic `sk-ant-` is covered by `sk-`).
- `ws validate` and `ws doctor` no longer call a fresh `ws start` setup invalid: a task that has never been checkpointed may have no next action yet.
- Two memory updates at the same moment (for example a Stop hook capturing while the assistant saves a decision) no longer reject one of them: a save now waits up to 4 seconds for the other to finish instead of failing at once, so the hook is not reported as an error and the capture is not skipped.
- A later `Do not redo` or `Failures` note no longer erases the dead ends saved earlier; new ones are added and repeats are not duplicated. Edit the task file to drop one.
- `ws pack add <name>` now takes the workspace lock and writes `workspace.json` atomically, so an interrupted add cannot leave it truncated.
- `ws pack add --from` and `ws pack remove` no longer garble non-ASCII text in your `AGENTS.md` on systems whose default text encoding is not UTF-8 (for example Windows).
- On Windows, non-ASCII text (accented names in paths, notes, `AGENTS.md`, git output) is read and written as UTF-8, the pip/pipx `ws` command prints it correctly, Codeburn runs when installed as a `.cmd` shim, `ws upgrade` recognises its own quoted hooks, and the guards pack blocks a home-folder delete written with `/` or different capitalisation.
- MCP tools now reject odd or hostile arguments with a clear error instead of crashing the server or corrupting the task record: deeply nested or non-UTF-8 requests, huge numbers, text over 100,000 characters, unknown task IDs, and text that tried to start a new section, add task metadata, forge `ws` markers or carry `<private>` spans. `search_sessions` also hides `<private>` text and `#private` messages.
- An unclosed `<private>` marker now hides the rest of the text everywhere (capture, `ws remember`, export, session search), not only in saved notes.
- A team folder file that is not valid UTF-8 now stops `ws team link --folder` and `ws sync --pull-only` with a message naming the file instead of a Python traceback; the local mirror is left unchanged. A new branch's first brief now shows team onboarding like any fresh task, and with more than 100 team entries it shows the newest product, domain and repo notes without a false "unreadable entries" warning.
- `ws remember "Decision: x"` (and the MCP `remember` tool) no longer saves `Decision: Decision: x`; a typed leading `Decision:` is dropped before the prefix is added.
- `ws checkpoint`, `claim` and `release` with an unknown task now say `No task X. Create it with ws task new X "<title>".` instead of a raw file error; a `--note` without `SECTION=TEXT` and an empty or invalid `ws brief --hook` input give a clear message instead of a traceback. On Windows, `ws claim` takes the worker name from `USERNAME` when `USER` is not set.
- Team briefs keep the capped-catalog hint with newest-first knowledge lists, and trailing whitespace no longer exposes hidden lesson metadata in searches or brief text.
- Slack Workflow Builder `/triggers/` webhook URLs and Slack/Discord webhook URLs with mixed-case hostnames are redacted too.
- Slack and Discord webhook URLs are now redacted like other secrets, `ws brief` no longer stalls (about 7 s on a 60,000-space line) on a Learnings.md line with a long run of spaces, and two docs nits are fixed (pack `kind` list, internal gate names in the parallel-workers note).
- A relinked (moved) repo keeps its tasks: their `repo:` path follows the move, so `ws brief` and the hooks find the branch task instead of suggesting a duplicate. A non-UTF-8 byte in a task file or Learnings.md no longer crashes read commands, an unwritable file gives a one-line `ws:` error (exit 2) instead of a traceback, and `ws pack add` before `ws start` says to run `ws start` first.
- Redaction hides the whole JWT after a recognized header/payload prefix, including oversized payloads, and private spans stay hidden with long opening-tag attributes.
- PGP private key blocks (`BEGIN PGP PRIVATE KEY BLOCK`) are redacted; `redact()` is linear on repeated `eyJ-` (JWT segments are bounded); a multi-line `<private>` span in a Handoff no longer leaks into `ws pr-notes` or `ws recap`; `<private x=1>`, `<private >`, `< private>` and `</ private>` count as private tags everywhere.
- `ws feedback submit` localizes home paths in the issue title and body like recap and pr-notes do, and reports a clear error (with the `ws feedback link` command) when `gh issue create` succeeds but prints no URL.
- Hand-edited or foreign lines in `vault/Runs/*.jsonl` are skipped with one warning naming the file instead of crashing `status`, `trace`, `brief`, `nudge` and `assist`; `ws trace` rounds seconds to two decimals.
- `ws assist` and `ws notices` ignore Codeburn output of an unexpected shape instead of crashing.
- `ws paste` and `ws digest` on extremely deeply nested JSON fall back to the text summary instead of crashing after saving the paste.
- `ws sync --dry-run` (or declining the preview) says how many files are pending instead of "nothing to publish."
- `ws recap` no longer shows `&#x27;` for apostrophes in the team section.
- `ws team link|init --folder PATH` now works (`PATH --folder` still does).
- A damaged `.ws/shares.json`, `.ws/folder-base.json` or `.ws/assist.json` names the file and the recovery instead of a bare JSON decoder message.
- `ws pr-notes` parses captured blocks in one pass, so many unterminated capture markers no longer take seconds.
- Shared notes and summaries no longer turn closing tags such as `</form>` or `</div>` into `<[local path]>`; real local paths are still replaced, including ones in angle brackets such as `</opt/x/file.txt>`.
- One hand-edited private Knowledge note (wrong category, for example) no longer blocks every `ws know add` and team share: it is skipped with a warning that names the file. Categories are accepted in any letter case, and a UTF-8 byte-order mark at the start of a note is tolerated.
- `ws search --category` now looks at every note, not the first 100 by random ID; `ws know list` caps at the newest 100 per layer and says "newest N of M" when it does.
- A lesson is no longer ranked as relevant to a task just because both contain words like "the" or "for"; `ws lesson search` ignores the hidden paths/area metadata and rejects a query without a 3+ letter word.
- Team folder pulls ignore `desktop.ini`, `Thumbs.db`, `._*`, `.localized`, `.Spotlight-V100`, `.fseventsd`, `.Trashes`, `.TemporaryItems`, `~$*`, `.dropbox.cache`, `*.tmp.drivedownload` and `.~lock.*#` files instead of stopping, and never publish them.
- `ws assist decide <id> snoozed --until` accepts only `YYYY-MM-DD` and refuses a date that is not in the future (Python 3.11+ used to accept `20261001` and snooze to the end of the year).
- A stray non-UTF-8 byte in `Learnings.md`, `Feedback.md`, a task or a `Runs/*.jsonl` file no longer crashes `ws brief`, `status`, `notices`, `assist`, `recap`, `pr-notes`, `doctor` or `task show` (and so no longer silently drops the SessionStart brief): reads show the bad byte as a replacement character. Commands that would rewrite such a file stop with "<file> is not valid UTF-8 (byte offset N)" instead of a traceback, and `ws validate` lists every undecodable file with its byte offset.
- Obsidian's `.trash/` and `.obsidian/` (any dot-directory in the vault) are no longer searched or validated, so deleted notes stop resurfacing in `ws search`.
- `ws validate` no longer flags valid Obsidian links (`![[image.png]]` embeds of existing files, case-insensitive names, `[[Note.md]]`, `[[Tasks/../Note]]`) or links inside code fences and inline code. It now warns about duplicate frontmatter keys, `depends_on` naming a missing task, and dependency cycles.
- A task's `repo:` (relative or `~/...`) now resolves the same way in every command: `~` expands, then relative paths are taken from the workspace root, not the current directory. `ws search` finds a configured repo's Graphify report the same way (`../repo1` works from any directory).
- `ws recap --since Nd` counts days in UTC, matching task `updated:` stamps, so tasks touched early in a local day are no longer dropped east of UTC.
- `ws scope lesson:<id>` / `decision:<id>` on a missing record says "No lesson record <id>; kinds are ..." instead of "File cannot be read safely".
- Delegation selftests refuse an unwritable cache directory before starting a worker, even when its existing lock file is writable.
- `ws delegate --run` no longer runs workers when `delegation_mode` in `routing.json` is misspelled or unknown (`off`, `Prepare-Only`, ...). Only `read-only` allows runs; `prepare-only` and anything else stay preparation-only, and the error names the bad value.
- `ws delegate --run` now stops the worker on Ctrl-C or any error after it starts, instead of leaving a paid worker running. A `timeout_seconds` that is not a whole number from 1 to 86400 is refused with a clear error before anything starts (a huge value used to crash after the worker was spawned).
- `ws delegate --diff` no longer runs the repository's `core.fsmonitor` command or hooks; it uses the same hardened Git calls as `ws worker`.
- A damaged `.ws/delegate-selftests.json` is rebuilt before `ws delegate --selftest --run` spends a paid run, instead of failing afterwards. A worker answer such as `token: ...` is no longer redacted into a false INCONCLUSIVE.
- `ws delegate --selftest` now re-reads `.ws/delegate-selftests.json` under the lock before saving, so a result another provider saved while the worker ran is kept, and it refuses before starting the (paid) worker when that file is a directory or `.ws` (and its lock file) cannot be created or written, including when `.ws` is absent under a read-only root.
- Worker output saved as delegate Evidence has `<!--` markers and `<private>` spans neutralised, like other saved text.
- `ws worker prepare --scope` refuses `.Claude`, `.GIT` and other case variants of protected paths.
- `ws task new --branch/--repo` (and the automatic task from `ws start`) refuse branch or repo values containing `<private>` or `#private` instead of saving them into the task file; use the real branch name or path.
- Imported memory stays unverified and private-aware: `ws import native` text appears in the brief as imported context (not as your decisions, and it no longer switches off team onboarding), honours `#private`, `<private>` and `/private`, and drops control characters; `ws start` import skips now name the file and the real reason, and the 16-file cap counts only usable files.
- `ws start` now merges only its own hooks and MCP entry into JSON files such as `.claude/settings.local.json`, so a Claude Code "always allow" edit no longer freezes hook refreshes. `ws start --undo` removes only ws's entries, keeps your keys, and always leaves a state where the next `ws start` sets up again. An edit made to such a file while the confirmation prompt is open is kept: ws rebuilds its merge from the new bytes, and refuses only if the file is no longer a JSON object.
- `ws start` after `git clean -fdx` removes only its own leftover block from `.git/info/exclude`. A damaged block (missing end marker or foreign lines inside) is refused with a message naming that file, instead of deleting your own exclude lines.
- `ws doctor` no longer reports Claude as not configured in a repo set up by `ws start` (the Claude files live in the repo, not the private workspace). Its text summary now opens with an `OK:` or `Needs attention:` line and no longer prints empty parentheses after `Setup preset`; `ws doctor --json` forces JSON in a terminal (piped output is still JSON). It also says `Needs attention` with `ws upgrade` as the next step when the workspace was written by an older kit; [SETUP.md](https://github.com/Alenroyfeild/ai-dev-workspace/blob/dev/docs/SETUP.md) has an Upgrading section.
- `ws init` refuses the filesystem root, your home folder and the system temp folder (subfolders are fine), `ws trace` and `ws run report` stop with `No task <ID>` for an unknown task, and `ws task show --section` lists the valid sections for an unknown one.
- Imported brief excerpts keep whole items and source IDs together.
- `ws upgrade --dry-run` now prints one line per file (new or changed, and why a new hook file is added) instead of hundreds of diff lines; `--diff` shows the full diff.
- `ws upgrade` now shows the summary and asks `Apply this upgrade? [y/N]` before writing, like `ws start`; `--yes` skips the question; no answer (closed input) refuses, so scripts must pass `--yes`. If files change while the question is open, it refuses ("Workspace changed during confirmation; run ws upgrade again") instead of applying a different plan.
- Nested `<private>` markers no longer leak their tail into saved decisions, `ws pr-notes` or `ws recap`: everything after an opener stays hidden until its matching close (an unclosed one hides the rest).
- Tasks already named like Windows device names (`aux`, `con`, `nul`, `com1`...) work again for brief, checkpoint, claim and hooks; the reserved-name refusal now applies only when creating a task.
- `redact()` is linear: long dash/dot runs, repeated `sk-` and repeated unterminated `-----BEGIN PRIVATE KEY-----` markers no longer take seconds. A private-key block is hidden through its matching `END` even when another `-----BEGIN ...` line appears inside it; with no `END` the rest of the text is hidden.
- A task file saved with a UTF-8 BOM keeps its frontmatter instead of being treated as a new task.
- Invalid UTF-8 or a lone surrogate in a command-line text argument gives a clear error instead of a traceback.
- `ws start` run from a repo subdirectory now refuses tracked local files exactly like the root (all its Git checks are anchored to the repo root).
- A moved or copied repo folder no longer bricks `ws`: `ws start` (with its usual preview) relinks the repo to its workspace, and `ws start --undo` works from the new location using this repo's own Git exclude file. A symlinked Git exclude file is refused (it can never redirect undo to another repo), and a relink interrupted midway is finished by rerunning `ws start`.
- A branch name containing a line separator or control character is refused by `ws start` before anything is written, so a failed start never leaves a half-wired repo that a rerun reports as set up.
- `ws doctor` now reports a broken repo link (`.ws-start.json`) or unreadable `workspace.json` as "Needs attention" with the fix, instead of printing a healthy report; the SessionStart hook no longer blames a team pull for an unreadable or deeply nested `workspace.json`.
- The guards pack now catches `rm -rf` on home or root spelled `${HOME}/*`, `~//`, `~/.`, `$HOME/.`, `//` or `/.` (and the same PowerShell forms); real subfolders such as `~/project/build` are still allowed.
- `bin/ws-plugin` fails open (one stderr note, `{}`, exit 0) on deeply nested JSON like the other hooks; `ws digest` and `ws paste` no longer crash on it.
- `ws help <command>` shows that command's options.
- `ws brief` with no claimed task in a started repo now names the current branch's task and the exact `ws claim` or `ws task new` command to use. `ws start` and the SessionStart hook already resolve the same task for one repo and branch; a test now guards that.
- Windows: a team folder on a mapped or `subst` drive is accepted (stored under its real path); a symlink or junction in the path is still refused.
- Windows: workers started through an npm `.cmd` shim (`codex.cmd`) now refuse `& | < > ^ % !` in the repo path or prompt instead of letting cmd.exe cut or alter the command.
- Windows: deep paths no longer fail on the 260-character limit when ws writes backups under `.ws/backups` (`\\?\` form) or creates worker checkouts (`core.longpaths=true`).
- Windows: junctions (`mklink /J`) are now detected by the checks that refuse symlinks (private packs, setup, upgrade, repo start, memory import, worker runs and collection, team folders).
- Tests: twelve symlink tests that were skipped on Windows now run wherever symlinks can be created, as on `windows-latest`.
- Windows guards: the guards pack now also blocks `rm -rf` on a drive root or home spelled `/c/*`, `C:/`, `C:/*`, `/c/Users/<you>`, `$USERPROFILE` or `%USERPROFILE%`, and looks inside `powershell`/`pwsh -Command` (also `-EncodedCommand` and its abbreviations such as `-enc`, and quoted paths to the executable) and `cmd /c` run from the Bash tool, so `Remove-Item -Recurse -Force $HOME`, `rd /s /q %USERPROFILE%`, `git push --force` and `git reset --hard` are caught there too; subfolders such as `C:/Users/you/project/build` are still allowed.
- On Windows, saving a file retries for about a second and a half while a sync client, antivirus or editor holds it, instead of failing with "Access is denied".
- Config files saved with a UTF-8 BOM (Windows PowerShell 5.1, some editors) are read: `workspace.json`, `.mcp.json`, `.claude/settings.json` hooks and hook input on stdin; `ws upgrade` no longer parks the hooks of a BOM file in `.ws-new`.
- `ws connect --skills` falls back to a directory junction and then to a copy when Windows refuses symlinks, says which skills were copied, and no longer exits 2 after the MCP config and hooks were written. A rerun refreshes copies that are still unedited after a kit upgrade and keeps (and names) edited ones.
- The Claude plugin hooks start through `bin/ws-python`, which uses the first working `python3`, `python` or `py -3` (python.org installs on Windows have no `python3`). The plugin MCP entry still calls `python3`; see docs/ADVANCED.md.
- `ws worker accept` no longer warns about "later edits" on a checkout with CRLF line endings (`eol=crlf` or autocrlf). Line-ending conversion is turned off only for files whose `filter` attribute names a configured driver.
- The quick git probes behind the brief and `ws start` wait 6 s instead of 2 s on Windows, so a slow first `git.exe` start no longer drops the branch hint.
- Windows workspace paths containing `$`, a backtick or `!` use the encoded hook launcher like `%` paths, so Git Bash and PowerShell no longer expand them.
- Guards pack hardening from a bypass hunt, so the rules see the real command: leading `NAME=value`, wrappers and their options (`env -i`, `sudo -u x`/`-E`, `timeout 30`, `nice -n 5`, `xargs -n1`, `busybox`, `nohup`, `command -p`, `exec`, `time`, `setsid`, `stdbuf`, `doas`, `wsl`), `( )`, `{ }`, `$( )`, backticks, `then`/`do`/`else`, `!`, a single `&`, `|&` and backslash-newline continuations no longer hide `rm -rf ~`, `git reset --hard`, force pushes or `git clean -f`. `echo '<cmd>' | sh`, `sh <<< '<cmd>'`, `bash <<EOF`, `eval` and `su -c` are read too; `git --config-env a=B reset --hard` and a bare `--exec-path` are no longer misread.
- The guards pack now runs the PowerShell rules (`Remove-Item -Recurse -Force`, `iex`, `-Path:~`, `${env:USERPROFILE}`, `$env:SystemDrive`, `*.*`) for every tool, so Codex on Windows (`shell_command`, `exec_command`) is covered; it reads `command`, `cmd` and a patch in `input`; `pwsh 'Remove-Item ...'` and `powershell Remove-Item ...` (positional command), commands inside `{ }`/`( )` blocks and Git Bash `cmd //c` are caught. `Monitor` and `NotebookEdit` are in the Claude hook matcher (run `ws start` again to refresh it).
- The guards pack no longer takes seconds on large inputs: the PowerShell/cmd wrapper regexes were quadratic, so a 20 KB path-like token could pass the 10 s hook timeout and let a destructive command in the same call run. The command is now read in one linear pass (200 KB decides in well under a second); nested wrapper text is capped and over the cap the answer is deny, never allow.
- The guards pack no longer denies quoted text or heredoc bodies that mention `git push -f`, `rm -rf ~` or `Remove-Item -Recurse -Force` (commit messages, docs written with `cat <<'EOF'`), `git clean -n -f` / `git push -f --dry-run` and `-WhatIf` dry runs, code such as `token = self.refresh_token_v2()` or `api_key = config.api_key_v1`, `df.xit(1)`, `rm -rf /a` on macOS or Linux, and `task-sk-...` ids.
- The guards pack also denies `rm -r`/`Remove-Item -Recurse -Force` on the parent of home (`~/..`, `/Users`, `C:/Users`), `/mnt/c` and `/cygdrive/c`, `rm -r ~` without `-f`, and `rm -rf *` after `cd ~` or `cd /` in the same command.
- The guards pack treats `password`, `passwd`, `pwd`, `secret` and `token` values of 8+ characters as secrets even without a digit (`DB_PASSWORD=Sup3rS3cret`, `password=correcthorsebatterystaple`), still skipping placeholders, `$VAR`, calls and identifiers; PGP key blocks count. It also denies more ways to mute tests (`pytest.skip(`, `self.skipTest(`, `xfail`, `fit(`/`fdescribe(`, `it.skip.each`, `t.Skipf(`, `@Disabled`, `@Ignore`, `#[ignore]`, RSpec `xit "x"`) in edits and in `sed -i`, `perl -pi`, `tee` and heredoc writes to test files.
- The guards pack denies the assistant removing the guard hook from `.claude/settings*.json` or `.codex/hooks.json`, adding `WS_GUARDS` to them, deleting or overwriting those files from the shell, and running `ws pack remove guards`; the message is "Ask the user to remove the guards pack themselves."
- MCP calls are also bounded in total size (200,000 characters across all arguments), so many near-limit strings in one array can no longer bypass the per-string limit.
- A failed team pull keeps your local `INDEX.md`, and a pull that succeeded but could not regenerate the index now warns instead of failing.
- A bad `team.json` no longer blocks private reads: `ws know list` and category search skip the team layer with a warning that names the fix.
- `ws validate` reports task files whose names are not valid task IDs (they are hidden from lists and briefs) instead of staying silent.
- `ws start` names the file and says JSON comments are not supported when a local settings file is not valid JSON.

### Known limits
- The `uncommitted edits gone` warning covers tracked files only: a new untracked file deleted after the checkpoint, or a file edited again with different uncommitted changes, is not reported.
- The Claude Code plugin (preview) and the repo connection from `ws start` both add hooks; with the plugin enabled, `ws start` skips its own Claude brief and capture hooks (opt-in guards and discipline hooks stay); repos started earlier get a warning from `ws doctor` until you rerun `ws start`, which follows the plugin and the packs: it takes out ws's Claude brief hooks and MCP entry when the plugin is enabled, puts them back when it is disabled, and creates or removes the Claude settings file when you add or remove guards or discipline later (the preview lists each file); `ws doctor` also warns when a repo was set up for the plugin and the plugin is no longer enabled.
- Folder snapshots are read-only and do not provide realtime sync or protection from concurrent external edits.
- Automatic team pulls require a Git remote and consent; only macOS gets the built-in daily scheduler.

## 0.1.0-beta.4 (2026-10-15)

Start memory from inside your own repo with one command, keep a decision with `ws remember`, and see at session start what was remembered. A private team workspace arrives as a preview.

### Highlight: your team's knowledge in every session (preview)
Share a fact once and every teammate's assistant starts with it. Your notes stay private until you approve a preview; teammates see shared notes in their brief, labelled as team context, after their own decisions.

```bash
ws team init <private-repo>
ws know add "Payments API rejects floats; send integer cents" --category domain --team
ws sync
# a teammate: ws team link <private-repo>, then their next brief shows it
```
Product, feature, domain and repo knowledge, plus runbooks from finished tasks. [Team quick start](https://github.com/Alenroyfeild/ai-dev-workspace/blob/v0.1.0-beta.4/docs/TEAM-WORKSPACE.md#quick-start).

### New
- Link a personal workspace to a private team workspace. New notes stay private; preview what will be shared, then choose what to share or remove. `ws sync` shows incoming changes and publishes only the copies you approved.
- Add categorized team knowledge, generated index cards, and turn a finished task into a shareable runbook. [Team workspace guide](https://github.com/Alenroyfeild/ai-dev-workspace/blob/dev/docs/TEAM-WORKSPACE.md).
- Team knowledge in your brief: relevant shared cards appear after your own decisions and next action, labelled untrusted with author and date. A shared note that largely repeats one of your private decisions is left out, so your decision wins. Search lists your own results first.
- Optional team status: `ws team status "Checking receipts" --author sam --publish-status` previews a short "working on" line (alias, task title, date) before saving it. Off by default; teammates see it marked as last reported, not live.
- Install and start without `pipx`: the quick start includes a virtual-environment path.

### Improved
- `ws remember "use Postgres, not SQLite"` saves one decision in your current task, and the next session's brief shows it ahead of automatically captured notes. Assistants can save one too through the new MCP `remember` tool, so a decision you state in chat holds in later sessions.
- At session start, Claude Code and Codex now show you one line such as `Remembered: 3 decisions · next: write the migration`, so you can see the saved memory was loaded. With nothing saved, it tells you how to save something.
- Team sync checks the exact approved text before publishing; on Windows it preserves CRLF line endings. It never pushes unrelated local commits.

### Fixed
- `ws start` gives new tasks readable branch IDs and leaves Next action unsaved until you supply it. Existing tasks and decisions are preserved. [Repo setup](https://github.com/Alenroyfeild/ai-dev-workspace/blob/dev/docs/REPO-START.md).
- Codex session-start memory survives a missing transcript and read-only usage metadata. Plain brief and MCP memory reads need no write access. [Setup and hook trust](https://github.com/Alenroyfeild/ai-dev-workspace/blob/dev/docs/SETUP.md).
- `ws connect claude` and `ws connect codex` no longer add skills to your global `~/.claude` or `~/.agents` folders without asking. Project skills work as before; add `--skills` to link the extra ones globally. Skills you already linked are left alone.
- `ws doctor` and `ws update --check` never reported new versions, because GitHub hides beta releases from its "latest release" lookup. They now see beta releases and show the release summary.

### Measured
- Release check on macOS at the release candidate, in a throwaway home and sample repo: `ws start`, `ws remember`, a checkpoint, then a new real session in Claude Code and in Codex CLI 0.155.1. Both answered the remembered decision and next action from startup memory; `ws start --undo` left `git status` empty.
- CI passes on macOS, Linux and Windows at the release candidate; the release dry run passed in normal, offline and shallow-clone modes.

### Known limits
- Team workspace is a preview: sharing and sync are tested with local bare repositories only. Automatic and scheduled pulls are not in this release.
- Corrections spoken only in chat are not reliably saved yet. Use `ws remember` to keep a decision; see the beta.3 measured result for the current correction-capture limits.

## 0.1.0-beta.3 (2026-10-12)

Your saved decisions now survive long handoffs, the MCP server works with clients on the newest protocol, and Google ADK and LangGraph agents can share the same task memory.

### Improved
- Session-start hooks create local tasks for new git branches and switch the brief with the branch. Existing decisions and claims are preserved; `capture:false` disables automatic task creation. [Branch memory](https://github.com/Alenroyfeild/ai-dev-workspace/blob/dev/docs/REPO-START.md).
- Start inside your code repo with `ws start`: preview local files, confirm once, connect detected assistants and claim a task for the branch. Existing files are preserved; running it again only shows status. [Quick start](https://github.com/Alenroyfeild/ai-dev-workspace/blob/dev/README.md#quick-start).
- **Decisions come first in the session brief.** A long checkpoint (blockers plus a handoff) used to push saved decisions past the 200-word limit, so the next session never saw them. Each section now has its own budget, decisions and corrections are kept first, and the brief points to the task file when it has to cut.
- **Works with new and old MCP clients.** Clients on the 2026-07-28 MCP spec (no handshake, version on every request) connect directly; clients on 2025-11-25 and 2025-06-18 work as before. Tested with the official Python MCP SDK in both modes.
- **Google ADK and LangGraph recipes.** Opt-in examples connect agents to your workspace over MCP with only four tools exposed (find task, brief, checkpoint, add lesson). A decision saved by one framework was picked up by a fresh agent in the other, both ways. See [docs/examples/frameworks](https://github.com/Alenroyfeild/ai-dev-workspace/blob/v0.1.0-beta.3/docs/examples/frameworks/README.md).
- **Safer setup.** `ws setup` shows which assistants and project connections it will change before it changes them, and tells you what to do if a step fails.
- **Team work.** Shared workspaces show the tasks and claims for your current branch and flag task files that conflict.
- **Clearer health check.** `ws doctor --mcp` checks every configured client; `ws doctor` separates "configured" from "last proven working".

### Fixed
- Task files edited on Windows keep their line endings.
- Team claims and conflicts stay readable when several people share a workspace.
- Command examples in the README, TEAM and SETUP guides now match the real commands and are tested on every change.

### Measured
- Handing decisions from Claude Code to Codex: 5/5 with the workspace, 0/5 without (unchanged from beta.2).
- Hard rollout test, where the user corrects the assistant mid-task: workspace 2/5, a plain Markdown notes file 5/5, nothing 0/5. Corrections said only in chat are not yet captured into the task, so the brief cannot carry them. This is the main fix planned for beta.4. Details: [bench/README.md](https://github.com/Alenroyfeild/ai-dev-workspace/blob/v0.1.0-beta.3/bench/README.md).

### Known limits
- The new MCP protocol was tested with the Python SDK, not yet with a live assistant.
- The ADK and LangGraph recipes were tested with stub models, not hosted ones.

## 0.1.0-beta.2 (2026-10-09)

### Proven
- Decisions given in Claude Code were followed by Codex in 5/5 runs with the workspace and 0/5 without (benchmark `--resume-provider`); Claude Code to Claude Code also 5/5 vs 0/5. See docs/MEASUREMENTS.md.

### New
- Stale-memory check: the brief warns when files named in the next action changed since the checkpoint, or when the code was rolled back past it; lessons whose files are gone are marked.
- `ws next`, `ws task depend` and `ws task import` (Spec Kit `tasks.md`, Task Master `tasks.json`).
- Copilot and Cursor get the current task in their own instruction files.
- `ws import native` reads Claude, Codex and Gemini built-in memories into a task (read-only, preview first); `ws status` shows Codex goal status.
- Privacy: `<private>` text and `#private` messages are never captured, home paths become `~`, more secrets are redacted, and `"capture": false` turns capture off.
- `ws paste` and `ws digest --focus` keep big logs out of the conversation.
- A session that changed files without updating its task is asked once to checkpoint.
- Plain, readable output in a terminal (JSON when piped or with `WS_JSON=1`).

### Fixed
- The session-start brief now keeps every numbered decision (a regression that hid them from non-Claude clients).
- First-run: `ws init` no longer prints a Codex config block to everyone; new workspaces are not offered selftest or install suggestions.

## 0.1.0-beta.1

This beta gives you a small, local workspace for carrying task context between coding sessions.

### What you can do

- Keep tasks, claims, checkpoints, lessons and session notes in plain files. Claude Code and Codex can load workspace rules, skills and MCP tools.
- Capture decisions from supported session transcripts; every capture is unverified and can be reviewed in the task record.
- Map a code checkout and search its map, notes and local session history. `ws map` can link an existing Graphify report; it never runs Graphify.
- Route work with `ws route` and run a bounded, read-only explorer with `ws delegate`. Run `ws delegate --selftest --provider codex` to check the current sandbox before using it.
- Browse the toolbox, see estimated tool load with `ws tools --cost`, and review `ws assist` suggestions before applying them. Upgrade existing workspaces with `ws upgrade`; user content is preserved and conflicts are staged as `.ws-new`.
- Use MCP prompts in clients without native skills, keep private packs locally, or delegate a read-only review of a diff. Security checks protect workspace paths and client configuration.
- Search Cursor and Gemini CLI session history, run the `bench/` continuity benchmark, and use grouped help or `--text` output in scripts. Cursor and Gemini session search are fixture-tested; client sessions remain untested live.
- Install the CLI with `pipx install git+https://github.com/Alenroyfeild/ai-dev-workspace`.

In a measured test where Claude captured decisions automatically, the next session met all six hidden checks in 5/5 runs, versus 0/5 without the workspace. See [the method and limitations](docs/MEASUREMENTS.md).

### Client support

| Client | Status |
|---|---|
| Claude Code | Proven: rules, MCP tools, hooks, skills and automatic capture. |
| Codex | Proven: rules, MCP tools, hooks, skills and automatic capture. |
| Cursor | Rules, MCP tools, hooks and capture set up by `ws connect cursor`; untested live. |
| GitHub Copilot in VS Code | Rules and MCP tools set up by `ws connect vscode`; untested live. |
| Gemini CLI | Rules, MCP tools, hooks and capture set up by `ws connect gemini`; untested live. |

### Known limits

- Windows is supported; see [Windows notes](docs/WINDOWS.md).
- Captures are unverified and need review.
- Cursor, Copilot and Gemini CLI connections are documented but have not been tested in live client sessions.
