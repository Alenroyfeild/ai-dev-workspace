# Let Claude Code or Codex try ideas overnight, and see in the morning what it tried

You have a number to improve: a slow query, a big download, a long test run. Your assistant can work on it alone: change one thing, measure, keep it or undo it, then try the next idea. Andrej Karpathy's [autoresearch](https://github.com/karpathy/autoresearch) made this loop known.

The weak point is the morning. Undone work is gone from the code, so nobody sees what was tried, and the next session tries it again. `ws` keeps one line for each try outside the code: what was tried, the number, and whether it was kept.

You need `ws` 0.7.0 or later, a Git project with `ws start` done once, and one command that prints the number.

## What you say in the evening

You type no `ws` commands. Paste this into Claude Code or Codex and change the parts in brackets:

```text
Work on a new branch. Goal: make [the route in plan.py] shorter. Edit only [plan.py].
Measure the start first: ws check --try "baseline" --result route_km -- [python3 measure.py]
Then repeat up to [10] times, or until I stop you:
1. Look at ws task tries. Do not try an idea again without a new reason.
2. Change one thing and make exactly one commit of it, new files too.
3. Measure it in the same way, with --try "<what you changed, in a few words>".
4. Better than the last kept number: leave the commit. Not better, or it failed: undo it with git revert --no-edit HEAD.
```

`--result route_km` saves the last printed line that has `route_km` in it. Without it, `ws` saves the last line.

## What you see in the morning

Ask "what did you try last night?", or run `ws task tries`. This is from a real run on a small practice project, a delivery van with 60 stops. Claude chose the ideas. It took minutes, not a whole night:

```text
15 tries on night-dec28: 7 kept, 7 undone, 1 failed

 1  kept    route_km: 758.43                         323e636  baseline: west to east
 2  kept    route_km: 304.73                         659251b  always drive to the nearest stop left
 3  undone  route_km: 387.64                         d4c25cc  sweep around the depot like a clock hand
 4  kept    route_km: 250.87                         a4b79f2  farthest stops first, each put in where it costs least
 ...
10  kept    route_km: 233.94                         9659039  try every stop as the first one and keep the shortest  <- last kept
 ...
12  undone  route_km: 234.13                         73f7553  swap two stretches at random, repair, keep it when shorter; 60 times
14  undone  route_km: 234.13                         eb9dcd5  200 random swaps instead of 60
```

The undone lines are worth as much as the kept ones. Here 200 random swaps gave the same route as 60 and took three times as long, so nobody has to try 500.

With the hooks approved, a new session in Claude Code or Codex starts with the short form, when the brief has room for it:

> Tries: 15 measured, 7 kept, 7 undone, 1 failed. Last kept: try every stop as the first one and keep the shortest (route_km: 233.94); the one before: route_km: 234.30. Do not try again without a new reason: ...

## Before you go to bed

- **Permissions:** keep the permission checks of your assistant on. Allow only what the loop needs, for example `git commit`, `git revert` and your measure command. The loop waits when it needs anything else.
- **Let it measure one thing.** An assistant improves exactly the number you gave it. Say in the prompt what must not get worse, and let the measure command fail when it does.
- **Usage:** the loop uses your plan. Say how many tries you want, and start with a few. When you stop it or a limit ends it, the tries saved until then stay.

## How ws knows what was kept

It asks Git each time you look. A try whose command passed counts as kept while its commit is on the branch and no line that it took out is seen there again, and as undone after `git revert`. After `git reset`, or when you clean up in the morning with a rebase, an amend or a squash, `ws` compares the files of the branch with the state before the try: the same change at the same place is kept, the old lines at that place are undone. Where neither is proved, it says `not known`, and the next session is not told to avoid that idea. One whose command failed stays `failed`. The list shows the commit from the time of the measurement. So the assistant has nothing to remember.

## Limits

- One commit for each idea. `ws` judges only the commit that was measured: of an idea in two commits, it can say `kept` or `undone` wrongly when only one of them is taken back.
- `kept` says that the commit still stands. A later idea can have replaced its value; then both read `kept`.
- Commit first, with new files, then measure. For a try that was measured before its commit, `ws` says `not committed` and does not guess. `git commit -am` leaves new files out; `ws` names them when it measures, but it cannot tell whether the try needed them.
- Undo with `git revert`: such an idea reads `undone`, also when the next one changes the same lines. Taken out by hand, it mostly reads `not known`, but it can read `kept`. After `git reset`, an idea whose lines the next idea changes again reads `not known`.
- A number belongs to the moment when it was measured. Later commits on the branch can change it, so measure once more before you rely on the last one.
- It also says `not known` after a squash merge with the branch deleted, when a later idea changed the same lines and both were squashed, when the lines were moved, when Git threw an undone commit away after some weeks, and for an idea that is only a setting of the command. Measure the start first, as in the text above: an idea of that kind reads `kept` when it is the first one measured on its commit. An idea that was moved and rewritten before a squash can read `undone`.
- `ws` saves the number. It does not know whether lower or higher is better, and it undoes nothing.
- The optional guards pack refuses `git reset --hard`. `git revert` works with it.
- The list stays on this computer, beside the check logs of the task. `ws export` does not include it. To hide a line from the brief and the list, add `#private` to it in the file.
