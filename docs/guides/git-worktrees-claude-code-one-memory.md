# Claude Code with Git worktrees: how to share memory between them

Connect and approve hooks in each checkout yourself. Afterwards ask the assistant to save the decision and next step with ws, and verify the branch and task it actually saved. The command examples below are the manual alternative; startup recovery is best-effort.

Claude Code's own auto memory is already shared by all worktrees of a repository ([Claude memory docs](https://code.claude.com/docs/en/memory)).
If you also want the decisions and next step you save, per branch, in Markdown you own and readable by Codex,
use `ws` (AI Dev Workspace): run `ws start` in the main checkout and once in each worktree.

Install `ws` as in the [quick start](../../README.md#quick-start). The steps are for 0.4.2 or newer;
an older install may behave differently.

## Steps

In your main checkout, on a task branch (`app` here), set up, answer `y`, and save a decision:

```sh
ws start --assistants claude
ws remember "Store totals as integer cents."
```

Add a worktree and set it up too. The `&&` stops at the first command that fails:

```sh
git worktree add -b search ../app-search &&
cd ../app-search &&
ws start --assistants claude
```

Check that the setup names the new worktree. If you answer no to the preview, nothing is set up. Then save:

```sh
ws remember "Search uses the existing index." &&
ws checkpoint --status in_progress --next "Add the index test." &&
ws brief
```

`ws brief` shows the task for this branch: the `search` decision and next step, not the main checkout's.
Both are kept in one private workspace outside the repository. While you hold its claim, a branch keeps its task in another worktree.

Save what matters yourself. Automatic capture misses most decisions said in everyday words,
and it reads the assistant only from its last message.

## Limits

**Hook files.** `ws start` writes its hook and rule files into the folder where you run it, and Git does not copy them to a new worktree.
Claude Code can read `.claude/settings.local.json` from the main checkout while in a worktree, with exceptions such as Windows
([settings docs](https://code.claude.com/docs/en/settings)), and Codex can read hooks from the main checkout
([Codex hooks](https://learn.chatgpt.com/docs/hooks)). We did not check either in a live session, so run `ws start` in each worktree.

**Worktrees made by the Codex app.** They start without a branch, and files that Git ignores are not copied by default
([Codex worktrees](https://learn.chatgpt.com/docs/environments/git-worktrees)). So `ws` has no task to show and its hooks may be missing.
Create the branch in that worktree first (in the app or as below), then set it up:

```sh
git switch -c my-task &&
ws start --assistants codex
```

Answer `y`. If you press Enter instead, nothing is set up and `ws` says so. After the setup, `ws brief` shows the task of this branch.

Do not copy `.ws-start.json` from the main checkout. We tried the commands with plain Git, not in the Codex app.

**A moved worktree.** If it had run `ws start`, `ws brief` there stops and asks you to run `ws start` again:

```sh
cd ../app &&
git worktree move ../app-search ../app-find &&
cd ../app-find &&
ws start --assistants claude &&
ws brief
```

The task comes back because your claim on it was still open (`ws release` ends a claim).

**After `ws release`.** A moved or removed worktree that had run `ws start` does not find its old task by itself. Look up the ID:

```sh
ws task list
ws release search &&
cd ../app &&
git worktree remove ../app-find &&
git worktree add ../app-again search &&
cd ../app-again &&
ws brief &&
ws resume search
```

Here the ID is `search`, the branch name. A task first created by a save has an ID that starts with `BR-`; `ws task list` shows it.
`ws resume <ID>` shows the old task; it does not move it to the new folder. Your next save there begins a new, empty task.

## When you do not need this tool

- Claude Code's auto memory already carries what you need between worktrees.
- Your rules are in a committed `CLAUDE.md` or `AGENTS.md`, which every worktree has.
- A committed notes file on each branch is enough for the next step.
- You use Claude Code's own worktree support for short, separate jobs ([worktree docs](https://code.claude.com/docs/en/worktrees)).
