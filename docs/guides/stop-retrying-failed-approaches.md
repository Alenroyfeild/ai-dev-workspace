# Claude Code keeps trying the same failed fix: how to stop it

With ws set up and hooks approved, ask your assistant to save what failed and why, the decision and your next step with ws. Check what it saved. The manual checkpoint below is an alternative if the assistant did not save the dead end.

In the same session, say what failed and why, and ask for a different approach. A new session does not know that unless it is written down, so it can try the dead end again. A line in a notes file that you ask it to read is enough. `ai-dev-workspace` keeps such lines in the task record and shows them in the start-up brief; when not all fit, it says how many more there are.

## Record a dead end

Save it with a checkpoint, using the `Do not redo` note section ([Commands](../COMMANDS.md)):

```sh
ws checkpoint fix-login --status in_progress \
  --next "Add the rate limit to /login" \
  --note "Do not redo=Session cookies were tried; they break the mobile app"
```

Replace `fix-login` with your task id (`ws task list`). Omit the id when you have one claimed task. Say what was tried and why it failed, in one line.

## See it in the next session

`ws brief` prints what hooks inject at session start in Claude Code, Codex and other connected assistants:

```text
Next action: Add the rate limit to /login
Do not redo: Session cookies were tried; they break the mobile app
```

`ws pr-notes` also lists tried-and-rejected approaches in PR text. The brief is context, not an order: an assistant can still ignore it, and hooks do not warn before it runs a command that failed before.

## Optional packs

Both are off by default. First set up the repository with `ws start` and review its preview. Turn on the optional pack you want, then run `ws start` again in each repo; it previews the hook change first:

```sh
ws pack add discipline
ws pack add guards
ws start
```

- **discipline** is advisory. After the same shell command fails 3 times in one session, the assistant is told once to stop, form one hypothesis and save the dead end with the command above. Counts are per command and per session; it stores a hash of the command, not the text.
- **guards** also count denials in a row per session (state in `.ws/discipline/<session hash>.json` under the workspace root, shared with discipline, created on the first denial). On the third, the denial message adds a line telling the assistant to stop trying variants, say what it was trying to do and ask you. Any allowed tool call resets the count.
- **guards** denies a few risky commands before they run: `rm -rf` on home or root, `git reset --hard`, force push, `git clean -f`, secrets in commands or files, and newly skipped tests. Start the assistant with `WS_GUARDS=off` to turn it off for one session.

Guards are a safety net for common mistakes, not a security boundary. A determined or creative command can get around pattern matching, so keep your normal permissions and review in place.

Remove a pack with `ws pack remove <name>`, or everything with `ws start --undo`.

## Try it safely

On Windows, use Git Bash or WSL with `ws` available in that shell. This block sets both `HOME` and `USERPROFILE` to a throwaway location.

```sh
sh -c 'unset WS_ROOT $(command env | LC_ALL=C command sed -n "s/^\(GIT_[A-Za-z0-9_]*\)=.*/\1/p") &&
h=$(mktemp -d) && r=$(mktemp -d) && cd "$r" && git init -q --template= &&
{ [ "$(git rev-parse --git-dir)" = .git ] || { echo "Stop: Git is not using the new demo folder; open a new terminal and retry." >&2; false; }; } &&
HOME="$h" && USERPROFILE="$h" &&
{ if command -v cygpath >/dev/null 2>&1; then
    USERPROFILE=$(command cygpath -w "$h")
  fi; } &&
export HOME USERPROFILE &&
ws start --yes &&
ws checkpoint --status in_progress --next "Retry later" --note "Do not redo=Tried X; it fails" && ws brief'
```

The output should include `Do not redo: Tried X; it fails`.

## Limits

- Only dead ends someone saved show up. The discipline nudge reminds the assistant, but the assistant still has to run the command.
- Codex hooks do not report an exit code, so discipline counts repeated identical output there instead; it is a loose match.
- Claude Code and Codex hooks are proven in real sessions; other clients are fixture-tested ([Client verification](../CLIENT-VERIFICATION.md)).
