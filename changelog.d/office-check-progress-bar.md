Fixed: `ws check` is no longer slow when a command prints a progress bar. One megabyte of it could take minutes with `--tail`, now it takes a few seconds; what is shown and saved stays the same.
