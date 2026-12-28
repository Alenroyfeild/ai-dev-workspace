# A first day with ws

This is a short walk through a fictional gallery project, using the development build on Linux. No live assistant session ran. Try the [Quick start](../../README.md#quick-start) in your own disposable repository first.

## 1. Install and check

I tried both install routes. pipx was unavailable here:

    /bin/sh: 1: pipx: not found

I used uv with an already built local wheel instead. The public install command is `uv tool install ai-dev-workspace`; my run was offline, so it did not check the public index. After installation:

    ws 0.5.0

That is the exact version text of the development build, not proof of a newly published package. See [install choices](../TUTORIAL.md#1-install-and-make-a-demo-repo).

## 2. Save one real decision

In the practice repository, `ws start --assistants codex` showed a preview. The simulated terminal answered yes to the preview. In your own project, review it before answering. The terminal reported:

    Codex: setup saved; verify in a fresh Codex session.

It did not establish that Codex had read the notes. I saved a decision and next step myself:

    ws remember "Keep the gallery label short"
    ws checkpoint --status in_progress --next "Add the caption fixture"
    ws brief

The brief showed these exact lines:

    Status: in_progress
    Handoff (explicitly saved): Decision: Keep the gallery label short
    Next action: Add the caption fixture

I recorded a rejected idea in the checkpoint using `--note "Do not redo=Long caption was hard to scan"`. The next brief also said:

    Do not redo: Long caption was hard to scan

## 3. Check the work

I ran `ws check -- python3 -m unittest -q`. One actual test passed, and the next brief said `Status: review`. That does not mean the task was finished. After a real code or input change, run the test again. See [check freshness](is-this-test-result-still-valid.md).

## 4. Return and correct

I ran `ws brief` from the project again. It showed the saved decision, next step and passing check. I recorded a more precise decision with an explicit replacement:

    ws remember "Keep the label to two words" --replaces "Keep the gallery label short"

I ran a second actual test with a new next action, then read the full notes with `ws task show main` (use the task ID your brief names).

The tool saved my notes; only a real fresh assistant session can demonstrate that it reads them. If it does not, ask it to run `ws brief` and verify what was saved.

## 5. Remove setup when finished

I ran `ws start --undo` in the disposable repository. The terminal said setup was removed and the notes stayed. Uninstall the CLI only after undoing the connected projects; keep a backup of the notes you want.

If this workflow does not help, keep your existing native resume or [plain handoff file](when-you-do-not-need-ws.md).
