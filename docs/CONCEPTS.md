# Workspace concepts

An AI Dev Workspace is a local folder that keeps useful project context between coding sessions. It is plain files plus the `ws` command; it does not host your code or make model calls by itself.

| Concept | In plain words | Example |
|---|---|---|
| Workspace | The folder holding project rules and memory. | `ws init ~/work/app-ws --repo ~/code/app` |
| Task record | A Markdown page for one piece of work. | `ws task new APP-1 "Fix login crash"` |
| Claim | A short lock showing who is working on a task. | `ws claim APP-1` |
| Checkpoint | The status and next step saved for another session. | `ws checkpoint APP-1 --status in_progress --next "Add the guard"` |
| Brief | A short summary of the active task and matching lessons. | `ws brief` |
| Capture | Claude Code and Codex hooks capture supported transcript decisions (live-tested); Cursor, Gemini CLI and VS Code Copilot hooks do too but are fixture-tested only. Capture looks for cue words, so it misses most decisions said in everyday words, and reads the assistant's own statements only from its last message; save important ones with `ws remember`. Captured notes are unverified. | `ws connect claude` |
| Lesson | A reusable rule saved after learning something. | `ws lesson add "Guard empty emails" --path "src/auth/*" --area auth` |
| Routing | The configured provider choice for a role. | `ws route explorer` |
| Delegate | Prepare a bounded, read-only worker request for review. | `ws delegate APP-1 --role explorer` |
| Assist | See local improvement suggestions and decide before applying. | `ws assist` |
| PR notes | A task's decisions, reasons, tried-and-rejected approaches and checks as a pull request description. | `ws pr-notes APP-1` |
| Audit | A read-only scorecard of a repo's AI assistant setup with the top fixes. | `ws audit` |
| Demo | An offline, disposable run that saves a decision, reads it back in a fresh process and shows why an earlier test result may be outdated. | `ws demo` |
| Dead ends | Approaches that failed, listed in the brief as `Do not redo:` so you and the next session know what not to retry. | `ws brief` |
| Hook packs | Opt-in `guards` (deny risky commands) and `discipline` (advise after repeated failures) hooks. | After initial `ws start`, use `ws pack add guards` and run `ws start` again to review the new setup. |
| Pack | An optional set of domain-specific files and tools. | `ws packs` |

Claims prevent overlapping edits to one task record. A checkpoint gives the next session a concrete next step. Delegation only prepares work unless you explicitly choose a supported run option; the lead still reviews any worker output.

Lesson paths are optional relative repo globs; repeat `--path` for multiple patterns. Briefs prefer lessons matching files changed from the task repo's commit at claim time (`git diff --name-only`), then title/area words, with at most three bounded lessons. The diff includes committed and tracked working changes, including any pre-existing edits; untracked files are not included. Old claims or unavailable Git fall back to title/area matching. Resuming a claim keeps its original commit.

Agent terms such as harness, subagent, skill and hook are in the [Glossary](GLOSSARY.md). How this repo's own Claude subagents work together is in [Agent team](AGENT-TEAM.md).

To find work, use `ws task list` for saved tasks and their status, and `ws task find <branch-or-ID>` to locate a particular task. `ws needs-you` lists reviews, blockers and pending worker requests, not every unfinished task.
