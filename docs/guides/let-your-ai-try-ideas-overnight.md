# Let Claude Code or Codex try ideas overnight, and see in the morning what it tried

You have a number to improve: a slow query, a big download, a long test run. Your assistant can work on it alone: change one thing, measure, keep it or undo it, then try the next idea. Andrej Karpathy's [autoresearch](https://github.com/karpathy/autoresearch) made this loop known.

The weak point is the morning. Undone work is gone from the code, so nobody sees what was tried, and the next session tries it again. `ws` keeps one line for each try outside the code: what was tried, the number, and whether it was kept.

You need a `ws` newer than 0.6.0, a Git project with `ws start` done once, and one command that prints the number.

## What you say in the evening

You type no `ws` commands. Paste this into Claude Code or Codex and change the three marked parts:

```text
Work on a new branch. Goal: make [the route in plan.py] shorter. Edit only [plan.py].
Repeat until I stop you:
1. Change one thing and commit it.
2. Measure it with: ws check --try "<what you changed, in a few words>" --result route_km -- [python3 measure.py]
3. Better than the last kept number: leave the commit. Not better, or it failed: undo it with git revert --no-edit HEAD.
Before each new idea, look at ws task tries, so that nothing is tried twice.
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

A new session, in Claude Code or Codex, reads the short form by itself:

> Tries: 15 measured, 7 kept, 7 undone, 1 failed. Last kept: try every stop as the first one and keep the shortest (route_km: 233.94); the one before: route_km: 234.30. Do not try again without a new reason: ...

## Before you go to bed

- **Permissions:** keep the permission checks of your assistant on. Allow only what the loop needs, for example `git commit`, `git revert` and your measure command. The loop waits when it needs anything else.
- **Let it measure one thing.** An assistant improves exactly the number you gave it. Say in the prompt what must not get worse, and let the measure command fail when it does.
- **Usage:** the loop uses your plan until you stop it or a limit ends it. The tries saved until then stay.

## How ws knows what was kept

It asks Git each time you look. A try counts as kept while its commit is on the branch, also after a rebase. It counts as undone after `git revert` or `git reset`. So the assistant has nothing to remember, and later clean-ups are seen too.

## Limits

- Commit first, then measure. For a try that was measured before its commit, `ws` says `not committed` and does not guess.
- Undo with `git revert` or `git reset`. When the old code is put back by hand in a new commit, the try still counts as kept.
- A number belongs to the moment when it was measured. Later commits on the branch can change it, so measure once more before you rely on the last one.
- After a squash merge with the branch deleted, it says `not known`.
- `ws` saves the number. It does not know whether lower or higher is better, and it undoes nothing.
- The optional guards pack refuses `git reset --hard`. `git revert` works with it.
- The list stays on this computer, beside the check logs of the task. `ws export` does not include it. To hide a line from the brief and the list, add `#private` to it in the file.
