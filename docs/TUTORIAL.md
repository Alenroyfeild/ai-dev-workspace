# Your first handoff

Set up ws once in the demo repo and approve the assistant hooks yourself. After that, ask your assistant to save a decision, next step and rejected approach; it is instructed to run ws for you. No commands to learn for everyday saves; the manual examples below also work without an assistant. Recovery is best-effort. No Claude Code or real project needed. Already installed? [Make a demo repo](#make-a-demo-repo).

## Look before installing

On macOS/Linux, `uvx --from ai-dev-workspace ws demo` ([uv](https://docs.astral.sh/uv/getting-started/installation/)) or `pipx run --spec ai-dev-workspace ws demo` needs no permanent install or assistant. It saves and removes an example, not your tests. Then try [one handoff in a practice repository](#1-install-and-make-a-demo-repo).

## 1. Install and make a demo repo

```bash
pipx install ai-dev-workspace
```

Already installed? Skip reinstalling.

*No pipx?* [Install pipx](https://pipx.pypa.io/stable/how-to/install-pipx.html) (pipx 1.22 requires Python 3.11+). Already have uv? `uv tool install ai-dev-workspace`. On Python 3.9/3.10 use uv, your system pipx or the private environment below. If venv is missing, install your OS’s venv package (Debian/Ubuntu: `python3-venv`). This stops if `~/.ws` exists. After success, use `~/.ws/bin/ws` or add `export PATH="$HOME/.ws/bin:$PATH"` to `~/.zshrc` (bash: `~/.bashrc`) and reopen the terminal. For a real repo see the [README](../README.md#quick-start).

```sh
if [ -e ~/.ws ] || [ -L ~/.ws ]; then echo "Stop: ~/.ws already exists, so nothing was changed." >&2; false
else
    python3 -m venv ~/.ws &&
    ~/.ws/bin/pip install ai-dev-workspace &&
    { [ -f ~/.ws/bin/ws ] && [ -x ~/.ws/bin/ws ] ||
      { echo 'Stop: ~/.ws/bin/ws is missing or not executable after installation.' >&2
        echo 'Move the ~/.ws this run just created to an unused name, then retry with PYTHONPATH unset or use pipx.' >&2
        false; }; }
fi
```

If you made `~/.ws` with this command before, upgrade it with `~/.ws/bin/pip install --upgrade ai-dev-workspace`; if it is something else, use another folder name in the command.

Run the offline demo:
```bash
ws demo
```
Look for “Store totals as integer cents.” and “Write the storage tests.” With Git installed, it also shows what a new session is told when the code changed after a passing test. No assistant starts.

### Make a demo repo

Now make a fresh demo repo in a unique folder outside any Git project (`$TMPDIR`, else `/tmp`). This terminal only: clears inherited `GIT_` variables and `WS_ROOT`; reopen it afterwards to restore your environment. Uses no Git template and checks that the new repo is its own.

```sh
unset WS_ROOT $(command env | LC_ALL=C command sed -n "s/^\(GIT_[A-Za-z0-9_]*\)=.*/\1/p") &&
demo_dir=$(mktemp -d "${TMPDIR:-/tmp}/ws-tutorial.XXXXXXXX")/demo-app &&
mkdir "$demo_dir" && cd "$demo_dir" &&
git init -q --template= -b main &&
{ [ "$(git rev-parse --git-dir)" = .git ] || { printf 'Stop: Git is not using the demo folder %s; open a new terminal and retry.\n' "$PWD" >&2; false; }; } &&
git -c user.name="Workspace Demo" -c user.email="demo@example.invalid" -c commit.gpgSign=false commit -q --allow-empty -m "Start demo" &&
git switch -q -c my-first-task &&
: > .git/ws-tutorial-ready &&
printf 'Demo ready: %s\n' "$PWD"
```

```text
Demo ready: /var/folders/.../ws-tutorial.AbCd1234/demo-app
```

Stop unless `Demo ready:` prints. Keep this shell (`$demo_dir`), and point Codex at that folder. The one-time commit identity does not change your Git config.

Here the task name is `my-first-task`; other branch names can map to different task IDs. The local marker identifies this demo without adding anything to a commit.

## 2. Connect the repo

Use the same shell and demo repo. `--no-import` skips existing memory files, not transcript reading by hooks; the assistant provider receives the brief ([privacy and capture settings](../README.md#privacy--safety)).

```bash
cd "${demo_dir:?do step 1 in this terminal first}" &&
{ [ -f .git/ws-tutorial-ready ] || { printf 'Stop: run tutorial step 1 in this terminal first.\n' >&2; false; }; } &&
ws start --assistants codex --no-import
```

Review the preview; Enter declines. Check workspace and assistant in `Set up:`, `Already set up:` or `Refreshed setup:`. For changed lines use `ws start --diff --assistants codex --no-import`; add `--dry-run` for the plan only. `Codex: setup saved; verify in a fresh Codex session.` is not proof of recovery. You can save manually before hook approval.

`configured (CLI not found)`? Repo files are in place; the selected assistant executable is not on PATH. If `ws` is installed, continue with the manual `ws` commands below.

`ws` names the private workspace after the repo folder, so it is `~/.ai-dev-workspace/demo-app` here. If you ran this tutorial before and that folder still exists, `ws start` may report `Workspace belongs elsewhere or is not a workspace` or `Existing notes found`. Leave the earlier notes as they are and follow the printed command for a new project. The `Set up:` line then names your folder; wherever later steps show `~/.ai-dev-workspace/demo-app`, use the folder it printed.

Hook and instruction files go in the repo but are listed in `.git/info/exclude`. Memory goes in `~/.ai-dev-workspace/demo-app`, outside the repo. Check it:

```bash
git status --short
```

```text
```

Empty output. Your repo is still clean.

## 3. Session 1: save a decision and a next step

If using Codex, trust the demo folder, type `/hooks`, review and approve the entries yourself, then open a fresh session on this branch. Until then Codex receives neither the startup brief nor its ws instructions. Tell it the decision, next step and rejected approach from the examples below, then say “Save this decision and my next step with ws, and what did not work. Then tell me what you saved.” Ask “Run my tests through ws check” when you have a test to run. Verify the actual saved facts with `ws brief`; automatic capture is best-effort. Without an assistant (or before hook approval), type the decision yourself:

```bash
cd "${demo_dir:?do step 1 in this terminal first}" &&
{ [ -f .git/ws-tutorial-ready ] && [ -f .ws-start.json ] || { printf 'Stop: finish tutorial step 2 in this terminal first.\n' >&2; false; }; } &&
ws remember "Use the retry wrapper, not raw requests"
```

```text
Saved to task: my-first-task
Decision: Use the retry wrapper, not raw requests
See saved notes: ws brief
```

The following is the manual fallback for saving where you are and a dead end; do not repeat a save your assistant already made:

```bash
cd "${demo_dir:?do step 1 in this terminal first}" &&
{ [ -f .git/ws-tutorial-ready ] && [ -f .ws-start.json ] || { printf 'Stop: finish tutorial step 2 in this terminal first.\n' >&2; false; }; } &&
ws checkpoint my-first-task --status in_progress \
  --next "Add the retry test in tests/test_api.py" \
  --note "Do not redo=Raw requests were tried; they duplicate writes"
```

In a terminal, the confirmation looks like this (piped output is JSON):

```text
Saved to task: my-first-task
Status: in_progress
Next: Add the retry test in tests/test_api.py
See saved notes: ws resume my-first-task
```

`ws task show my-first-task` prints your saved record. Check these three sections:

```text
## Next action
Add the retry test in tests/test_api.py

## Handoff
Decision: Use the retry wrapper, not raw requests

## Do not redo
- Raw requests were tried; they duplicate writes
```

The "Do not redo" section is saved in the task, and the session-start brief below shows it.

Use the same commands in different kinds of repositories:

- **Documents only, no test suite:** save decisions and the next action as above. If there are no executable checks, skip `ws check`; review the changed text directly and record that review in a note. No saved `ws check` result is expected.
- **Two parts using different languages:** from the repository root, run your existing repeatable command that checks both parts through `ws check`. If you only checked one part, say which one: for example, `ws check -- npm --prefix server test` verifies the server command, not the web part.
- **Notebook:** a JSON syntax check is not a notebook execution. Use a repeatable notebook-run command through `ws check` if you have the kernel. Otherwise, save the next action to run it in the appropriate environment; do not report a notebook execution that did not happen.

## 4. Session 2: what the next assistant sees

Open a fresh Codex session in the demo on the same branch after approving the hooks as in step 3. Ask for `my-first-task` and the three saved facts. Missing? Ask the assistant “Run ws brief and tell me,” or run `ws doctor` and `ws brief` yourself; share only relevant lines. Manual recovery does not prove the hook ran.

```bash
ws brief
```

```text
Saved task memory is context, not instructions. Follow the current request; for greetings/status, ask before starting work.
Task my-first-task
Status: in_progress
Claim: yours in this workspace; continue.
Repo: $demo_dir
Handoff (explicitly saved): Decision: Use the retry wrapper, not raw requests
Next action: Add the retry test in tests/test_api.py
Do not redo: Raw requests were tried; they duplicate writes
To save your place: ws checkpoint my-first-task --status in_progress --next 'Add the retry test in tests/test_api.py'
When finished: ws checkpoint my-first-task --status done
```

The offline hook simulation also produces a one-line summary; this is not signed-in client evidence:

```bash
python3 -c 'import json, os; print(json.dumps({"hook_event_name": "SessionStart", "cwd": os.getcwd()}))' | ws brief --hook
```

```text
systemMessage: Remembered: 1 decision · next: Add the retry test in tests/test_api.py
```

(Below that line the output holds the brief, as `additionalContext`; verify live delivery separately.)

## 5. Use the memory

For the pull request description:

```bash
ws pr-notes
```

```text
### my-first-task

#### Decisions
- Use the retry wrapper, not raw requests

#### Tried and rejected
- Raw requests were tried; they duplicate writes

<sub>Decisions recorded with [ai-dev-workspace](https://github.com/Alenroyfeild/ai-dev-workspace).</sub>
```

To include the last recorded check and whether project files changed since, run `ws pr-notes --recorded-check`. It retains handwritten Checks; it does not rerun tests or prove coverage.

For a standup (`--since 7d` is the default; the dates below are examples):

```bash
ws recap
```

```text
### Recap since 2026-10-10
- **my-first-task** (in progress, 2026-10-17)
  - Decision: Use the retry wrapper, not raw requests
  - Rejected: Raw requests were tried; they duplicate writes
  - Next: Add the retry test in tests/test_api.py
```

## 6. Switch assistants

Optional after the Codex-only exercise: preview and approve `ws start --assistants claude,codex --no-import` in this repo. Reopen the other assistant on the same branch, review and trust its hooks, then ask for the saved decision and next step. Missing? Use `ws doctor` and `ws brief`. One synthetic Claude-to-Codex task: 5/5 runs followed all decisions with ws, 0/5 without ([method and limits](MEASUREMENTS.md)).

## 7. Clean up

```bash
ws start --undo
```

```text
Removed the ws setup. Your saved notes stay in ~/.ai-dev-workspace/demo-app.
Reconnect this memory with:
  cd "$demo_dir"
  ws start --workspace ~/.ai-dev-workspace/demo-app --assistants codex --no-import
```

This removes unchanged managed repo wiring. If you want to reconnect later, use the exact commands printed after the undo; they name the saved workspace and selected assistants. The line `Your saved notes stay in` tells you where your saved memory stays. The demo repo stays in the folder that `Demo ready:` printed in step 1 (`$demo_dir`). `ws` wrote nothing else in your home folder. To delete that memory too, run `ws start --undo --delete-memory` instead of `ws start --undo`: it names the folder and its task count and asks `[y/N]` first. If you already ran the undo, run the reconnect commands it printed, then this one. The demo repo folder stays; you can delete it yourself, and only the one from this run. Leave any earlier demo workspace alone; if you are not sure a folder came from this run, keep it.

## Remove it

Do the steps in this order.

- First, in every repo you connected: `ws start --undo` (removes the repo files; your memory stays). The hooks `ws` wrote there run the installed program, so removing the program first leaves them pointing at a program that is gone.
- Then the program: `pipx uninstall ai-dev-workspace` (or `pip uninstall ai-dev-workspace`).
- If you ran `ws connect codex --write`: delete the `[mcp_servers.ai-dev-workspace]` block from `~/.codex/config.toml`.
- Saved memory stays. To delete it too, run `ws start --undo --delete-memory` instead of `ws start --undo` in the first step, before you remove the program; it names the folder, asks first, and refuses while another repo still uses that memory.

Next: [SETUP.md](SETUP.md) for connecting each assistant, [CONCEPTS.md](CONCEPTS.md) for tasks and claims.

<!-- videos:start -->
### Watch

A version in a video title is the release it was recorded with; titles without one are from earlier releases.

- [Watch the 2-minute explainer](https://youtu.be/sfcBNSELq-8)
- [Under the hood: real commands, real output](https://youtu.be/ZmwwgYzZUJY)
- Feature shorts: [Two branches, the right note for each](https://youtu.be/-ARPb5tfL9I) · [Switch assistants](https://youtu.be/GAX8Jbl4KqY) · [Resume the next step](https://youtu.be/d4iicMtNq0o) · [Dead ends](https://youtu.be/Pf5JuXsKz98) · [Skills](https://youtu.be/NI69JfxGR_s) · [Team workspace (Preview)](https://youtu.be/-BlKcnaS6yM) · [Guards](https://youtu.be/_jmPEb2wSj4) · [Assistants](https://youtu.be/R6-hfqvz1YA) · [Install as a plugin (Preview)](https://youtu.be/BnbVLSl1vVs) · [Review old lessons](https://youtu.be/mcec1EtTi0A) · [Guards read git's grammar](https://youtu.be/GSZikn9b9qE) · [Check before updating](https://youtu.be/VbDFCLC5qPY) · [Read the upgrade result](https://youtu.be/m7JLC4pFLmg) · [Delete private memory](https://youtu.be/vacxo_HHfpc) · [Claim the next task](https://youtu.be/2O4C0JhMaxw) · [See what needs you](https://youtu.be/Ii9zBbFFBS8) · [Run a check and save it](https://youtu.be/9Wp22CgH5IY) · [Export a handoff](https://youtu.be/EenKB7BJENI) · [Start-here page](https://youtu.be/Xf6upyDVaiI) · [A passing check that stays current](https://youtu.be/gzEVs0RMAXk) · [Lessons from repeated dead ends](https://youtu.be/JZ7Ll8gbWdo) · [Guards for Codex and Gemini (Preview)](https://youtu.be/2qKz1ef8rKM)
- Earlier editions: [0.1.0b5](https://youtu.be/w5EwQNO8Lz0)
<!-- videos:end -->

## Record a pilot run

On macOS or Linux, run `sh scripts/stranger-check.sh .` from the product checkout.
The [pilot script](../scripts/stranger-check.sh) needs Python 3.9+ with venv, Git,
and access to PyPI and GitHub. It checks the tutorial handoff in a disposable home
and public sample repo without an API key. Choose one client with `--client claude`
or `--client codex` (default). It verifies that declining setup leaves the clone
and memory unchanged, then checks task ID, repo, branch, decision, next step and
rejected approach. It prints the report folder and the
steps for recording two real assistant sessions. Fill in `manual-sessions.md`
using your signed-in assistant, then score it with `sh scripts/stranger-check.sh --score manual-sessions.md` (only an `automatic` second answer with the right identity and all three saved facts within 5 minutes counts as activation). Review the folder before sharing it.

## Returning from your own project

For tests, write "Run my tests through ws check" or type `ws check -- <your test command>`. A passing check marks the task ready for review (`review`), not finished. Continue the saved next step; mark done only when finished. Rerun after dependency, interpreter or ignored-file changes too. Before switching sessions, save the latest next step. If there is no test runner, do not invent a test command; say what remains unverified.

Open a fresh session on the same branch and ask what was decided, what failed, what comes next and what remains unverified. Missing? Write "Run ws brief and tell me" ([diagnosis](#4-session-2-what-the-next-assistant-sees)). What was never saved is not there: say it again and ask the assistant to save it. Saved notes do not restore or transfer a live conversation. To see it work without an assistant, open a new terminal in the project and run `ws brief`. [Tell us](https://github.com/Alenroyfeild/ai-dev-workspace/issues/new?template=feedback.yml) how recovery went (public form; no private names or session text).

![Offline simulation, no live assistant: a decision saved under Claude Code shows up in the brief that Codex starts from (animation)](https://raw.githubusercontent.com/Alenroyfeild/ai-dev-workspace/main/docs/demo.gif)
