# A good HANDOFF.md or Workspace?

Both can help you recover a task. Try the same tiny refund example twice.

On Linux/macOS, install `ws` first using the [quick start](../README.md#quick-start). You need Python 3 and Git. This block makes two disposable repositories and a separate home in a fresh temporary folder; it sets up only the disposable Workspace repo without asking, runs no real assistant, makes no background model calls, and does not touch your own project. Read the block before running it. It simulates an interruption and an edit, not elapsed time.

```sh
set -eu
unset WS_ROOT $(command env | LC_ALL=C command sed -n "s/^\(GIT_[A-Za-z0-9_]*\)=.*/\1/p")
root=$(mktemp -d "${TMPDIR:-/tmp}/ws-handoff-compare.XXXXXXXX")
export HOME="$root/home" USERPROFILE="$root/home" GIT_CONFIG_GLOBAL="$root/gitconfig" GIT_CONFIG_NOSYSTEM=1 WS_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1
export CODEX_HOME="$HOME/codex" CLAUDE_CONFIG_DIR="$HOME/claude" TMPDIR="$root/tmp"
mkdir "$HOME" "$TMPDIR"
make_demo() {
  mkdir "$root/$1"; cd "$root/$1"
  git init -q --template= -b main
  cat > total.py <<'PY'
def refund_total(amounts):
    return sum(amounts)
PY
  cat > test_total.py <<'PY'
import unittest
from total import refund_total
class TestRefund(unittest.TestCase):
    def test_sum(self): self.assertEqual(refund_total([10, 20]), 30)
PY
  git add total.py test_total.py
  git -c user.name=Demo -c user.email=demo@example.invalid -c commit.gpgSign=false commit -qm "Refund example"
}
make_demo markdown
python3 -m unittest -q
cat > HANDOFF.md <<EOF
# Refund work
Decision: Store refund amounts as integer cents.
Do not redo: Rounded floats lose cents.
Next: Add an empty-refund test.
Check: python3 -m unittest -q passed at $(git rev-parse --short HEAD); tree was clean.
EOF
make_demo workspace
ws start --yes --assistants codex --no-import
ws remember "Store refund amounts as integer cents."
ws checkpoint --status in_progress --next "Add an empty-refund test." --note "Do not redo=Rounded floats lose cents."
ws check -- python3 -m unittest -q
# Simulate an interruption and one ordinary edit in each separate example.
for mode in markdown workspace; do
    cd "$root/$mode"
    printf '\n# Explain refund total\n' >> total.py
done
cd "$root/markdown"
printf '\n--- Manual notes ---\n'; cat HANDOFF.md
printf '\n--- Git changes ---\n'; git diff --stat -- total.py
cd "$root/workspace"
printf '\n--- Workspace brief ---\n'; ws brief
printf '\n--- Actual rerun (both) ---\n'
for mode in markdown workspace; do
    cd "$root/$mode"
    python3 -m unittest -q
done
printf '\nDisposable folder: %s\n' "$root"
```

## What I saw

| | Well-kept HANDOFF.md | Workspace |
|---|---|---|
| Before stopping | Saved decision, rejected approach, next action, exact passing command and commit manually. | Saved decision, rejected approach and next with explicit commands; used the test wrapper to record the result. |
| After returning | File retained all facts. Git diff showed two added lines. The file did not automatically change its recorded check. | Brief retained the same facts and reported that code changed after the recorded pass, naming the rerun. |
| After actually rerunning | One test passed. | One test passed. |

The manual file is more concise, easy to edit, and needs no extra tool. If you keep it current and inspect Git changes before relying on a check, it may be all you need. Workspace adds repeatable recorded-check state and an on-demand task brief, at the cost of setup, explicit saves and additional context. The brief's warning does not mean the test failed; only the actual rerun establishes its result. To record a new pass in Workspace, use its check command rather than running the test directly.

This is a reproducible ordinary example, not measured time, token savings, user adoption or signed-in assistant handoff evidence. The displayed disposable folder is yours to inspect and remove.
