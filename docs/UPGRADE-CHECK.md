# Workspace upgrade check

## After an update

**Keep your notes, then check that the assistant can still find them.**

1. Before updating, save your work in each connected project and record `ws --version`, `ws doctor --text` and `ws brief`; the `Workspace:` line of the second one names the folder with your saved notes. Keep a separate verified backup as described below, including your repository and custom settings.
2. Close the sessions of your assistants first: a tool server of `ws` that still runs would mix the old and the new version, and a save through it can end with an error although the text was saved. Then update ws using the package manager you originally used. If Python itself changed, use that manager's normal reinstall for the new interpreter. A `ws` that works in the terminal does not prove that the hooks still find it.
3. **Do this in each connected project.** Preview `ws upgrade --dry-run`, review it and apply it with `ws upgrade --yes`; it updates the private workspace of this project, the folder that `ws status --versions --text` names on the `Workspace:` line. Then run `ws start`: preview with `ws start --dry-run` first and confirm only intended changes; review custom files. From 0.5.0 or 0.6.0 the hook lines stay as they are. From an older version the first run writes new hook lines for Codex (approve them as in step 4) and usually for Claude Code; later runs leave them as they are. Later Python changes need this only for some installations (see below).
4. Open a fresh Claude Code session and inspect its integration in the normal way. In Codex, changed hook definitions require approval again, and until then Codex skips them: type `/hooks`, review and approve the intended definitions, then [verify them in a fresh session](#verify-custom-hooks-in-a-fresh-session).
5. Quick check in each project: run `ws doctor --text`, `ws status --versions --text` and `ws brief`. Compare the task, decision and next action with your saved copy; compare the recorded check if you have one. Ask the fresh assistant about the task separately. If anything is missing or incorrect, stop affected work, keep both copies and follow the restore instructions below.

Configuration checks are not proof that a running assistant has received or read your notes.

## What looks different if you used 0.6.0

- `ws start` says that no setup file needed a change, and writes the new version into its own record. Nothing has to be approved again.
- Your assistant sees less of a long test output: the start, the lines that may name a failure and the end. The log with all of it is named there. In your own terminal `ws check` shows up to 64 KiB, as before.
- The brief can hold two new lines. `Check this note: ...` names saved decisions that contradict each other, or that name a file which is gone. `Tries: ...` stands there only after `ws check --try`.
- After a README edit alone, the brief names the changed document (`only README.md changed since`) and says to run the check again if it uses that file.

## What looks different if you used 0.5.0

- Terminal `ws start` can say `Refreshed setup` when it updates existing files.
- Terminal `ws search` shows five hits with one line each; `ws search "<words>" --full` shows all of them, as before. In a script the output is still complete.
- Terminal `ws remember` and `ws checkpoint` show the task, what was saved and how to see its notes.
- A possible correction can bring a hint to use `--replaces`; it does not replace a decision on its own.
- `ws brief` labels some older checks `(possibly outdated)` or `Earlier check passed`; only a new run shows whether the test passes now.
- The brief can say when a next step is older than a newer decision or check; the step can still be right.
- `ws help` puts everyday save, return and check commands first; `ws help all` still lists all commands.

## Upgrade an existing installation

Upgrade the CLI, private workspace and each repo's wiring separately. Before changes, record `ws --version`, `ws update --check`, `ws status --text` and `ws stats`. Status reports repo wiring versions and edited blockers. Stats reports local counts, record sizes and capture health; keep the output for comparison.

To recheck after closing the terminal, run `ws status --versions --text` (or `--json`). It compares local records only and notes pending proposals, missing recorded files and interrupted setup. It does not verify expected hook or guard activation; run `ws doctor` for wiring diagnostics. A matching version is not proof that a client has reloaded. This command does not fetch the latest release or change any files.

### Back up first

Replace the paths with your saved-notes folder and code repo. Keep backups outside both, one copy per repo. If installed from source, also copy the CLI checkout separately; otherwise record version and install method. On Windows, make equivalent complete copies in File Explorer.

```sh
umask 077
backup="$HOME/ws-backups/$(date +%Y%m%d-%H%M%S)"
mkdir -p "$backup"
cp -R "/path/to/private-workspace" "$backup/workspace"
cp -R "/path/to/code-repo" "$backup/code-repo"
```

Copy complete directories, including dotfiles, Git history, ignored client settings and uncommitted work. Record the original paths beside the backup and check the copied files. The upgrader's managed-file backups do not include every repo's custom wiring.

### Choose the CLI update route

Use your original install method: `pipx upgrade ai-dev-workspace`, `uv tool upgrade ai-dev-workspace`, or your venv's pip and original source. Unsure? Check before installing again. For a source checkout, inspect it first:

```sh
cd "/path/to/cli-source-checkout" &&
git status -sb &&
git remote -v &&
git branch -vv &&
ws update --check
```

The update check uses local refs and does not fetch. A local branch without a remote or upstream has no automatic pull target. Its local history is shown, but uniqueness against a remote is unknown. Keep local commits and custom integrations while choosing the intended upstream. Review its diff before manually merging or rebasing. You can instead use a separate checkout of the intended release while retaining the old one; verify which executable `command -v ws` selects.

### Upgrade memory and refresh each repo

Each connected project has a private workspace folder of its own, unless you gave several projects the same one. If several repos share a notes folder, upgrade that folder once, then review and refresh each connected repo separately. Do this for each folder: from the workspace folder or from its project, preview first:

```sh
ws upgrade --dry-run
```

If the preview shows only expected changes, apply:

```sh
ws upgrade --yes
ws status --text
ws stats
```

For older wiring, migration output and status print `Repo wiring for <repo>: <old version>` and below it the two commands for that repo, `cd <repo>` and `ws start`. From each code repo, run `ws start --dry-run`, inspect its preview, then run `ws start` and confirm. A workspace upgrade alone does not refresh repo hooks.

**If Python changes:** older hook commands may stop working. After this update, preview and run `ws start` once in each connected repo. With pipx, `uv tool` or a private environment, this version's hooks and tool server keep working if that environment is rebuilt with another Python at the same place. For other installs (such as `pip install --user`), repeat the refresh after each Python change. If a hook names a missing program, `ws brief` and `ws status` say so; saved notes remain.

**If Codex asks again:** when `ws start` changes the hook lines for Codex, review the changed entries and approve only the intended changes with `/hooks`; until approved, Codex skips them. Read your saved notes manually with `ws brief`.

If a message names an edited file, compare it with the backup before confirming. For `.codex/config.toml`, `ws connect codex` prints the expected ai-dev-workspace block; repair that block by hand while preserving other servers and settings, then preview again. Missing or edited files can keep setup pending.

### Verify custom hooks in a fresh session

Compare client settings and hook commands with the backup. Check both the interpreter and ws path, and retain unrelated hooks, server entries and permissions. Review changed hook definitions in the client again. Start a fresh assistant session or reload MCP connections, then run `ws doctor`, `ws status --text`, `ws stats` and `ws brief`.

Compare the saved decision and next action with the task record. Verify custom hooks through the client's normal hook inspection; a current version label alone does not prove execution.

If verification fails, stop affected sessions and keep the upgraded copies for comparison. Move them aside before restoring the matching CLI version and workspace/repo backups to their recorded original paths. Restart and repeat the checks. Avoid copying a backup into a nonempty destination, where files would be mixed.

### Go back to 0.6.0

Install it with your original manager (pipx: `pipx install --force ai-dev-workspace==0.6.0`) and open a new session. Leave your notes as they are: 0.6.0 reads them and the setup of this version, also what you saved since the update. It does not show the list of tries and the hints about contradicting decisions; both are there again after the next update. The `ws start` of 0.6.0 says that the setup is from a newer version and leaves it as it is. We tried this in small example projects on Linux and macOS, not in a signed-in assistant.

### Go back to 0.5.0

Install it with your original manager (pipx: `pipx install --force ai-dev-workspace==0.5.0`) and open a new session. Leave your notes as they are: 0.5.0 reads the notes and the setup of this version, also what you saved since the update. Do not put the backup from before the update back, because newer notes would be lost. The `ws start` of 0.5.0 says that the setup is from a newer version and leaves it as it is. Then compare your decisions and your next step in `ws brief`. We tried this in small example projects on Linux and macOS, not in a signed-in assistant. To remove `ws` from a project, first run `ws start --undo` there with the newer version, then downgrade.

### Go back to 0.4.2

To keep using 0.4.2, install it with your original manager (pipx: `pipx install --force ai-dev-workspace==0.4.2`) and open a new session. No undo is needed: 0.4.2 reads this version's notes and setup. Its `ws doctor` then says `no assistant connected`, and its `ws start` says that the setup is from a newer version and leaves it as it is; the brief and saving work. One thing looks different: a decision that you only said in a chat and replaced with this version stands in the brief of 0.4.2 again, marked unverified, beside the one that replaced it. To remove `ws` from a project, first run `ws start --undo` there with the newer version, then downgrade. 0.4.2 cannot remove the new Codex, Cursor and Gemini CLI hook lines.

### Go back to a version older than 0.4.2

0.4.0 and 0.4.1 cannot read the setup record of a newer version and stop with `Invalid start record`. Before you go back, run `ws start --undo` in each code repo with the newer version, then install the older version and run the `ws start --workspace ... --assistants ... --no-import` command that undo printed. Undo must finish first: if it stops with `Kept edited local files`, deal with those files and run it again, because the older version still rejects the record until then. Already went back and see the message? Install the newer version again and start with the undo. Saved memory stays in the private workspace, and undo restores the text you had in your own files.

## Disposable upgrade check

This check uses throwaway directories and a temporary `HOME`; no existing workspace or client config is read or changed.

The old copy comes from `tests/fixtures/template-0.1.0-beta.1`. Add only synthetic user content, an unmarked Claude settings file and a schema-1 workspace record, then run `ws upgrade --dry-run` and `ws upgrade --yes`.

- The dry-run leaves every file byte-for-byte unchanged and lists one line per proposed file change, then a summary count.
- Applying the upgrade stages two ambiguous user-owned files for review (`AGENTS.md` and `.claude/settings.json`) and backs up the old `workspace.json`.
- A second upgrade reports no changes.

For the current copy, run `ws init` in a fresh, separate folder outside every connected repository. Its dry-run also leaves every file unchanged, and applying the upgrade reports no changes, conflicts or backups.

The two proposals on the old copy are expected: the synthetic user edits are outside managed markers, so the upgrader preserves them and writes `.ws-new` proposals instead of overwriting them.

## Record format markers

Task records carry `format: 1` in their frontmatter and new lesson metadata (`<!-- ws:lesson {...} -->`) carries `"format": 1`. The constants are `TASK_FORMAT` and `LESSON_FORMAT` in `ws/core.py`.

- A missing marker means format 1. Existing files are never rewritten just to add it.
- **Bump a format only for a change an older reader cannot default**: a renamed or removed key, or a changed meaning. Additive keys never bump it, because readers already default a missing key.
- A task with a higher format than the kit supports stays read-only. `ws brief`, `ws task find` and `ws recap` still show it (best effort) with one warning; `ws claim`, `ws checkpoint`, `ws remember` and other writes refuse with "written by a newer ai-dev-workspace (format N); update the kit". Newer lesson metadata is shown and kept as written, and the same applies to `workspace.json` with a newer `schema_version`.
- `tests/test_record_corpus.py` proves every released record corpus under `tests/fixtures/records/<version>/` still loads, and `tests/fixtures/records-future/` holds a synthetic newer-format task and lesson that prove the read-only behaviour.
