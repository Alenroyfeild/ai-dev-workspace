# Is this test result still valid?

A passing test belongs to the files the test actually ran against. Read the saved result before you rely on it.

## Save and read a real check

Imagine that you finish work in the evening and come back the next morning. In your connected project, save what you decided, what failed and the next step, then run the test:

```sh
ws remember "Keep prices in integer cents"
ws checkpoint --status in_progress --next "Add tax rounding test." \
  --note "Do not redo: decimal strings made rounding ambiguous"
ws check -- python3 -m unittest -q
ws brief
```

Replace the example unittest command with your project's actual test command. In our fictional invoice project, one test passed and the brief showed:

> Last passing check: python3 -m unittest -q at 02c3f3f, still current.

The command and commit identify a recorded run. The saved next step stayed the same. A passing check can move work to review; it is not proof the task is done.

## When you change the files

After editing the invoice source, the same brief said:

> First: run the last check again, the code changed since: ws check -- python3 -m unittest -q

Where ws cannot name a command that is safe to repeat, for example on another computer, the line begins with "Last passing check (possibly outdated)" instead.

When only documents changed, the brief names them, so that you or your assistant can decide:

> Last passing check (possibly outdated): python3 -m unittest -q at 02c3f3f, only README.md changed since; run it again with `ws check` if it uses that file.

The result still counts as out of date, because a test or a build can read a document. Documents are files that end in `.md`, `.markdown`, `.rst` or `.adoc`.

Run the test again, then read the brief:

```sh
ws check -- python3 -m unittest -q
ws brief
```

The one test passed again and the brief said "still current." No automatic rerun happened, and the saved next step stayed until a new one was saved. If you change a dependency, environment or ignored file, run the test again even if the brief says current. The check cannot account for everything outside the project.

This example used ordinary manual commands, one fictional repo and two actual passing runs. It does not prove all behavior is tested or that an assistant automatically checked the result.
