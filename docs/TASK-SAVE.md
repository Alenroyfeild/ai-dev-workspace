# Which task does my save go to?

In a connected Git repository, check your current branch with `git branch --show-current`, then run `ws brief`. Look for the task ID and next action before saving.

- **Return to a branch:** the saved task for that branch comes back. In the ordinary single-repository example, switching to main and back kept the two tasks separate.
- **New branch:** if the brief says there is no task, the first save creates and claims one. Its ID may differ from the branch name.
- **Two tasks on one branch:** do not guess. `ws task list` lists the IDs; `ws task find <branch-or-ID>` locates one. If you mean the second task rather than the one shown, name its ID in the save.
- **Finished task:** if the brief says done, the ordinary no-ID save stops. Follow the printed command to reopen it, or create a branch for new work.
- **Renamed branch:** read the brief; it may say the next save moves the existing task to the renamed branch.
- **Linked worktree:** after setting it up, check its branch and brief in that checkout.

If in doubt, save to the intended ID explicitly, then read it back with `ws task show <ID>`.

These are ordinary single-repository observations, not a promise about every project configuration or assistant's live session.
