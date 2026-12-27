# Is this test result still valid?

A passing test belongs to the files the test actually ran against. Read the saved result before you rely on it.

## Save and read a real check

In your connected project, save the next step if you have one:

```sh
ws checkpoint --status in_progress --next "Add tax rounding test."
ws check -- python3 -m unittest -q
ws brief
```

Replace the example unittest command with your project's actual test command. In our fictional invoice project, one test passed and the brief showed:

> Last passing check: python3 -m unittest -q at 02c3f3f, still current.

The command and commit identify a recorded run. The saved next step stayed the same. A passing check can move work to review; it is not proof the task is done.

## When you change the files

After editing the invoice source, the same brief said:

> Last passing check (possibly outdated): python3 -m unittest -q at 02c3f3f, the files now differ from the ones it tested; not verified now.

Run the test again, then read the brief:

```sh
ws check -- python3 -m unittest -q
ws brief
```

The one test passed again and the brief said "still current." No automatic rerun happened. If you change a dependency, environment or ignored file, run the test again even if the brief says current. The check cannot account for everything outside the project.

This example used ordinary manual commands, one fictional repo and two actual passing runs. It does not prove all behavior is tested or that an assistant automatically checked the result.
