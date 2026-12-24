# Workspace upgrade check

## After an update

**Keep your notes, then check that the assistant can still find them.**

1. Before updating, save your work and record `ws --version`, `ws status --versions --text` and `ws brief`. Keep a separate verified backup as described below, including your repository and custom settings.
2. Update ws using the package manager you originally used. If Python itself changed, use that manager's normal reinstall for the new interpreter. A `ws` that works in the terminal does not prove that the hooks still find it.
3. Preview with `ws upgrade --dry-run` in the private workspace. Review the changes before applying the upgrade. **Then run `ws start` once in each connected repository:** it renews the lines that start the hooks, and changes nothing where they are current. Run `ws start --dry-run` first and confirm only the intended changes; review any custom files that need attention. A later change of Python alone needs this only for some installations: see "A new Python under ws" below.
4. Open a fresh Claude Code session and inspect its integration in the normal way. In Codex, changed hook definitions require approval again, and until then Codex skips them: type `/hooks`, review and approve the intended definitions, then [verify them in a fresh session](#verify-custom-hooks-in-a-fresh-session).
5. Quick check: run `ws doctor --text`, `ws status --versions --text` and `ws brief`. Compare the task, decision and next action with your saved copy; compare the recorded check if you have one. Ask the fresh assistant about the task separately. If anything is missing or incorrect, stop affected work, keep both copies and follow the restore instructions below.

Configuration checks are not proof that a running assistant has received or read your notes.

## Upgrade an existing installation

Upgrade the CLI, private workspace and each repo's wiring separately. Before changes, record `ws --version`, `ws update --check`, `ws status --text` and `ws stats`. Status reports repo wiring versions and edited blockers. Stats reports local counts, record sizes and capture health; keep the output for comparison. These are configuration checks, not live assistant or hook proof.

To recheck after closing the terminal, run `ws status --versions --text` (or `--json`). It compares local records only and notes pending proposals, missing recorded files and interrupted setup. It does not verify expected hook or guard activation; run `ws doctor` for wiring diagnostics. A matching version is not proof that a client has reloaded. This command does not fetch the latest release or change any files.

### Back up first

Replace the paths below with your private workspace, CLI source checkout and code repo. Keep the backup outside all three. Copy each additional code repo to a separate directory. For a package installation, record the version and install method instead of copying a source checkout.

```sh
umask 077
backup="$HOME/ws-backups/$(date +%Y%m%d-%H%M%S)"
mkdir -p "$backup"
cp -R "/path/to/private-workspace" "$backup/workspace"
cp -R "/path/to/cli-source-checkout" "$backup/cli-source-checkout"
cp -R "/path/to/code-repo" "$backup/code-repo"
```

Copy complete directories, including dotfiles, Git history, ignored client settings and uncommitted work. Record the original paths beside the backup and check the copied files. The upgrader's managed-file backups do not include every repo's custom wiring.

### Choose the CLI update route

For pipx, run `pipx upgrade ai-dev-workspace`. For a venv, use that environment's pip and original install source. For a source installation, inspect the checkout first:

```sh
cd "/path/to/cli-source-checkout" &&
git status -sb &&
git remote -v &&
git branch -vv &&
ws update --check
```

The update check uses local refs and does not fetch. A local branch without a remote or upstream has no automatic pull target. Its local history is shown, but uniqueness against a remote is unknown. Keep local commits and custom integrations while choosing the intended upstream. Review its diff before manually merging or rebasing. You can instead use a separate checkout of the intended release while retaining the old one; verify which executable `command -v ws` selects.

### Upgrade memory and refresh each repo

From the private workspace:

```sh
ws upgrade --dry-run
ws upgrade --yes
ws status --text
ws stats
```

For older wiring, migration output and status print `Repo wiring for <repo>: <old> -> run: cd <repo> && ws start`. From each code repo, run `ws start --dry-run`, inspect its preview, then run `ws start` and confirm. A workspace upgrade alone does not refresh repo hooks.

**A new Python under ws:** with pipx, `uv tool` or a private environment, the hooks and the tool server that this version sets up keep working when the environment is rebuilt with another Python at the same place. Lines from an earlier version name a folder with the Python version in it and stop working then: run `ws start` once in each repo. The lines of any other installation still name that folder, for example after `pip install --user`, which puts `ws` in another folder than Python: run `ws start` once in each repo after each change of Python. When the hooks of a repo name a program that is gone, `ws brief` and `ws status` say so there; your notes stay as they are.

**Codex asks once more:** the first `ws start` with this version changes the hook lines for Codex. Review and approve them with `/hooks`; until then Codex skips them and loads no notes by itself.

If a message names an edited file, compare it with the backup before confirming. For `.codex/config.toml`, `ws connect codex` prints the expected ai-dev-workspace block; repair that block by hand while preserving other servers and settings, then preview again. Missing or edited files can keep setup pending.

### Verify custom hooks in a fresh session

Compare client settings and hook commands with the backup. Check both the interpreter and ws path, and retain unrelated hooks, server entries and permissions. Review changed hook definitions in the client again. Start a fresh assistant session or reload MCP connections, then run `ws doctor`, `ws status --text`, `ws stats` and `ws brief`.

Compare the saved decision and next action with the task record. Verify custom hooks through the client's normal hook inspection; a current version label alone does not prove execution.

If verification fails, stop affected sessions and keep the upgraded copies for comparison. Move them aside before restoring the matching CLI version and workspace/repo backups to their recorded original paths. Restart and repeat the checks. Avoid copying a backup into a nonempty destination, where files would be mixed.

### Go back to 0.4.2

Install 0.4.2 the way you installed `ws` (pipx: `pipx install --force ai-dev-workspace==0.4.2`) and open a new session. You can go on without an undo: 0.4.2 reads the notes and the setup of this version. To take `ws` out of a project, run `ws start --undo` there **before** you go back: 0.4.2 does not know the new hook lines of Codex, Cursor and Gemini CLI and leaves them in the project.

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
