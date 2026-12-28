# Questions before you install ws

**What problem does it solve?** Save decisions, next steps and failed approaches for a Git branch. Read a short brief when returning to that work.

**Do I need it?** Not if native resume or a maintained HANDOFF.md already works. The [comparison](../../README.md#compared-with) explains why a plain file can be enough; there is no established token-saving advantage.

**Can I try it first?** On macOS or Linux, follow [Quick start](../../README.md#quick-start) for the temporary demo. It saves and removes an example, not a real assistant session.

**Which computers and assistants?** Git and Python 3.9+ are required for the repository workflow. pipx itself needs Python 3.11+. Choose Claude Code, Codex or both. See [Windows support](../WINDOWS.md) and [compatibility](../../README.md#compatibility); configuration and CI tests are not proof of a live session. An absent assistant does not prevent manual notes.

**Where do my notes go? What is shared?** Defaults are local Markdown outside your checkout. Hooks read local session transcripts; your assistant provider receives the brief. Review the preview before accepting, keep secrets out and read [privacy](../../README.md#privacy--safety). Back up your notes.

**Does it restore the old conversation?** No. It gives another session saved task notes, not your chat history or a live transfer. Automatic capture is best-effort: important information can be missed.

**When and how should I save?** Before pausing or switching, save an actual decision with `ws remember`, then the exact next step with `ws checkpoint`. Include what failed and why. To correct a decision, use explicit `--replaces`; verify with `ws brief`. See the [Tutorial](../TUTORIAL.md).

**What if the new session does not know?** In the intended repository on the intended branch, run `ws brief`. Check the task ID; if a fact is missing, save it. Read the [two-assistant guide](two-assistants-one-project.md). Do not assume configuration means an assistant read the note.

**Does it check my tests?** Record the actual test using `ws check`. A later file comparison can indicate the last pass may be outdated; rerunning verifies the result today, not complete coverage. Run again after dependency or environment changes too.

**Can I give another assistant an independent review?** Yes, choose the context deliberately. For a blind review, give the original requirement and diff rather than an earlier verdict; don't imply ws automatically separates reviewers' contexts.

**How do I remove it?** In each connected project run `ws start --undo` first; ordinary undo retains saved notes. Then remove the program with the installer you used. Review the [Tutorial](../TUTORIAL.md) for details.

Ready? Follow [Quick start](../../README.md#quick-start) and verify the first saved decision and next step.
