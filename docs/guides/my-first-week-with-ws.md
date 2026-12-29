# My first week with ws

Set up ws and approve the selected hooks yourself once per checkout. In daily work ask your assistant to save your decision and next step, run tests through ws check, and say what was saved. Below are the equivalent manual commands for an offline demonstration, not a required daily routine.

You are working on a shop. On Monday you decide cart totals use integer cents.
Tuesday you move to refunds. When you return to the cart, don't reconstruct
the decision from yesterday's chat: ask the local task record.

These examples were exercised in isolated Linux Git repositories, including a
seven-workday sequence simulated in one sitting. They are not a claim that a
person used the tool for a week or that a signed-in assistant recovered the
context automatically.

## Monday: connect once, then save what matters

From your Git checkout, on your cart feature branch, preview and review setup.
This example selects Codex; connect the assistant you actually use.

```sh
ws start --dry-run --assistants codex
ws start --assistants codex
```

Review the preview and approve only this demo. Continue below only after the
setup succeeds. Each save in a terminal ends with the command that shows it:
`See saved notes: ws brief`; piped JSON omits that line.

```sh
ws remember "Store cart totals in cents." &&
ws checkpoint --status in_progress --next "Add cart subtotal check." --note "Do not redo=Do not use rounded floats for cart totals." &&
ws check -- python3 -m unittest -q
```

The check command above is for an example Python project with unit tests;
use your project's real test command. A decision is not a passing check.
The checkpoint names the next step; the separate check records what ran. Passing a check does not replace your previously saved next step. If it has changed, save the real new step with the checkpoint command the check prints.

## Tuesday: work on another task

Switch to your refund branch (these are fictional branch names; use yours).

```sh
git switch feature/refunds &&
ws remember "Refunds use positive cents." &&
ws checkpoint --status in_progress --next "Check refund amount." &&
ws check -- python3 -m unittest -q
```

## Wednesday: return to the cart

```sh
git switch feature/cart &&
ws brief
```

Look for the cart decision, next step, rejected approach and last recorded
check. In the isolated trial it recovered integer cents, the saved subtotal
step and the rounded-floats approach to avoid. A manual brief reads the local
record; it does not prove that a live assistant loaded it.

## Thursday through Sunday: keep the loop small

| Day | Work | What to save |
| --- | --- | --- |
| Thursday | Invoice feature | Decision: invoice totals include tax; next: add invoice tax check. |
| Friday | Refund feature | Decision: keep refund status separate; next: add refund status test. |
| Saturday | Invoice feature | Decision: print invoice ID first; next: check invoice label. |
| Sunday | Cart feature | Decision: keep subtotal separate from tax; next: check combined cart total. |

Use the same remember, checkpoint and check commands with your own actual
facts. If the refund task is waiting for product input, save that explicitly:

```sh
git switch feature/refunds &&
ws checkpoint --status blocked --next "Confirm expected refund amount." --note "Blockers=Waiting for product answer." &&
ws brief
```

The brief's save-place command keeps a blocked task blocked. Change to
in progress only when you can continue. At the end, inspect the current task
and the list:

```sh
ws brief &&
ws task list
```

In the isolated seven-cycle trial, three tasks held seven decisions, three
next steps, six passing checks and one deliberately failing example.
A later pass did not mean the earlier different failed command was rerun.
The ordinary downgrade trial preserved the saved records; the older display
was different.

If you never explicitly save anything, a captured conversation may contain
some useful context but may omit a decision, next action or check. Five
synthetic captured sessions showed that limitation. Save the important fact
yourself rather than relying on capture. No recorded check is not a pass.

Read your brief first, save the shortest useful decision and next step, and
run the real check. That's the habit.

More: [Is this test result still valid?](is-this-test-result-still-valid.md) · [Keep a long task short](keep-a-long-task-short.md) · [When you do not need ws](when-you-do-not-need-ws.md)
