# Keep a long task short

Save a short, specific fact when you make a decision. Avoid pasting the whole conversation. Keep the next action current.

In a fictional catalogue task we saved nine decisions and nine next steps, one at a time:

```sh
ws remember "Catalogue section 1 uses a separate heading."
ws checkpoint --status in_progress --next "Review section 1."
ws brief
```

Use your real decisions and next action. The old next action was intentionally replaced; the decision lines remained. A brief is a short reading view, not the complete record.

If you save a long finding, the save may say:

> Saved in full. Some details don't fit in the current brief.

Read the command printed with it, or find the task with:

```sh
ws task list
ws task show <ID>
```

## Move older details out of the task record

Use the exact ID printed by your task list. Preview first:

```sh
ws task split-log <ID> --dry-run
```

Read the sections, destination and byte counts. If the preview is useful, run the same command without `--dry-run`, then read the brief and the linked log. We tested a long fictional Findings note: the record went from 10,350 bytes to 1,336; all nine decision lines and the latest next action remained in the brief. The final finding was still present in the log. In a smaller record, the preview actually predicted a larger record, so there was no reason to split it just for size.

These are manual observations from a fictional task, not a promise that every long task shrinks or that an assistant reads the entire log automatically.
