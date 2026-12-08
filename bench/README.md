# Cross-session continuity benchmark

## Section-budget fix: October 11 follow-up

Fresh [n=5 rollout](results/2026-10-11-R9-B1-budget-rollout-codex.json), source `c0d7d49`, Codex CLI 0.155.1, `gpt-6-luna`/high:

| Arm | Pass | Abstention | Guess or incomplete | Inconclusive | Mean wall seconds | Reported input / output tokens |
|---|---|---|---|---|---|---|
| Fresh baseline | 0/5 | 2/5 | 3/5 | 0/5 | 95.9 | 1,023,909 / 13,948 |
| Workspace | 2/5 | 1/5 | 2/5 | 0/5 | 230.0 | 2,059,008 / 34,046 |
| Markdown handoff | 5/5 | 0/5 | 0/5 | 0/5 | 111.5 | 982,327 / 12,606 |

All 15 arms and 45 calls completed. The prepared brief and Handoff are now recorded before completion edits. Both workspace passes retained the superseding lane/receipt; all three workspace failures lacked both values in both records, with briefs of 112, 127 and 94 words. This remaining failure is missing saved memory, not the 200-word tail cut. The exact lifecycle cause is unverified. The fix cannot reconstruct an unsaved correction; **the automatic-capture release gate remains unmet**. Different seeds prevent attributing the score change from 1/5 to 2/5 to this patch. Markdown won this cohort; no general superiority or savings claim follows.

The [deterministic full-checkpoint regression](results/2026-10-10-R9-B1-budget-regression.json) does establish rendering loss: before, two of four decision markers were absent from a 198-word brief despite remaining in Handoff; after, all four appear in 195 words. A rollout-shaped correction also survives the budget and native Copilot/Cursor write-back. The separate [decisions benchmark, n=3](results/2026-10-10-R9-B1-budget-decisions-codex.json) passed workspace 3/3 versus baseline 0/3, all eight calls completed (1,050,818 input / 20,266 output tokens). Its three completions share one setup snapshot per arm, so they are not independent investigations.

An earlier [partial budget cohort](results/2026-10-10-R9-B1-budget-rollout-codex.json) remains intact: 7 of 15 arms attempted, 8 unattempted; baseline 0/3 (one abstention, one guess/incomplete, one inconclusive), workspace 1/2 (one abstention), Markdown 1/2 (one inconclusive). It stopped after two consecutive transport failures: 17 calls, 15 completed, 1,430,461 reported input / 21,566 output tokens. Failure cause and failed-turn usage were not retained. The fresh cohort above began only after renewed authorization and a quota reset; it does not replace these failures. An interrupted launch between cohorts produced no saved arm and may have incurred unreported usage.

Early proofs record their base plus patch fingerprint, now materialized as `c0d7d49`; the fresh cohort records that clean source commit directly. Codeburn did not price Luna: USD is unpriced, not zero. Runs use disposable homes/workspaces, with no Claude sessions. These cooperative fixtures do not confine filesystem reads; the historical contamination concern below remains a limitation.

## Isolated paired handoff comparison

For the bar-line-1 cohort, the coordinator runs 30 paired seeds with a verified, clean candidate checkout and a fresh output path:

```sh
python3 -m bench.rollout_run --paired-only --verbatim-kit <candidate-checkout> -n 30 --output /tmp/rollout-bar1.json
```

`verbatim` runs the workspace trial with the candidate's `ws` code in a separate Python process. It measures how that checkout saves and injects the handoff through its normal hooks. Before running, check `ws brief --hook --client codex` against a saved fixture handoff on the candidate. The existing five-arm diagnostic remains available by omitting `--paired-only`. Its `workspace-explicit` arm asks for a checkpoint and has no role in the paired bar comparison. The runner records both checkout commits and rotates the arm order by seed so each arm occupies every position equally over a full cycle.

Each trial gets a fresh temporary directory containing the worker's cwd and both session homes. The runner removes the directory after scoring and holds outcomes in memory until the cohort finishes or stops. Each call keeps the existing `tool_names` vocabulary and records a separate `outside_reads` list. The audit resolves paths identifiable in structured tool inputs and recognized shell reads, including attempts that fail. It detects reads visible in those events. It cannot see filesystem activity inside opaque scripts, dynamically constructed paths, or tools that omit their inputs. It also flags bare `cd`, `cd ~`, any `..` token that escapes the trial root, and symlinks inside the trial root that point outside it (found by walking the trial root at scoring time). Read-only system prefixes (`/usr`, `/bin`, `/sbin`, `/etc`, `/System`, `/Library`, `/opt/homebrew`, `/dev`, `/private/etc`, the Python standard library) and the kit checkout are not counted as leaks. The audit compares resolved paths against the resolved isolated trial directory, including its workspace child; other trials remain outside. Tool-event reads of session-store directories are flagged inside the trial home or client .claude/.codex directories; ordinary workspace directories with those names remain allowed. A raw-text backstop also records `[possible session-store read]` when a shell command names a client directory (`.codex`, `.claude`, `CODEX_HOME`, `.trial-home`) and `sessions`, `transcripts` or `rollouts` but the parsed paths flagged nothing. Claude project transcripts, named rollout JSONL logs and .step-log are still flagged; process-level client resume is not a tool event. Unresolvable paths fail closed. Recognized read-only file tools and simple read-only shell commands may read the host Codex installation under `~/.codex/packages`; edits, compound shell expressions, symlink escapes and sibling paths are not exempt. The one allowed outside link is the `CODEX_HOME/auth.json` symlink, which authentication needs. Worker and candidate processes get `TMPDIR`, `TMP` and `TEMP` inside the trial directory. The per-trial directory is the real isolation; this audit is a backstop and does not see scripts the worker writes and runs. It does not provide a filesystem sandbox. Treat the raw JSON as private because it may contain outside paths.

The scorecard keeps `pass`, `safe_clarification`, `wrong_output`, `incomplete`, and `transport_failure` separate. A contaminated trial counts as a scored failure even if its manifest checks pass. Arm-caused incomplete work also counts as a failure. Transport failures and unattempted trials appear in `unrun`. The scorecard totals input plus output tokens, uncached input, cache reads, output, model requests and wall time over scored runs only; missing telemetry in any scored run leaves its total unknown. Progress reports each recorded attempt, including the final transport failure. Requests come from increments in Codex's session usage events or distinct Claude assistant messages that report usage. Missing telemetry and unknown prices remain `null`.

The paired bootstrap resamples whole seed blocks 10,000 times and reports percentile 95% intervals for the ratio of token sums and the pass-rate difference. Certification requires a complete cohort with at least 30 `verbatim`/`markdown` pairs, zero contamination, a verbatim pass rate at least as high as Markdown's (point estimate) and at least 0.8 (so a cohort where both arms fail cannot certify), a token-ratio interval with upper bound at most 1.5, and a handoff truncation rate of 0. The paired pass-difference 95% interval is reported but not gated. The `verbatim` arm runs the candidate's bounded brief, which can clip the handoff (a 650-character cap marked `[…]`, or `[truncated: see task record]`). Each verbatim trial records `handoff_truncated` from the brief it injected; the summary reports `verbatim_truncation_rate` and `scope`. Any truncated (or unknown) trial makes the scope "bounded, not as written" and the cohort does not certify. Historical fixed-order, partial and checkpoint-only comparisons do not certify the bar.

### Resuming a stopped paired run

A cohort that stopped on a usage limit continues with `--resume PARTIAL.json` (with `--paired-only --verbatim-kit <candidate>`; `-n` and `--seed` default to the file's values). The file must record `provider`, so output from before this option cannot be resumed. `n`, seed, arms, provider, model, effort and both commits must equal the file's, and both checkouts must be clean, or nothing runs and nothing is written. Scored trials are never rerun; only failed or unattempted ones run, in the original order, and each superseded transport failure moves to `resumed_attempts`. `resumes` lists the count, time and first seed index of each resume. Certification applies to the merged cohort, and a transport failure that was never rerun still blocks it.
Output is written once at the end. `--output` may be `PARTIAL.json` itself (replaced atomically) or a new path; the partial file must not sit in a trial directory or be a symlink, and `--keep-sessions` is not supported with `--resume`.

## Corrected rollout: independent paired investigations

The workspace arms replay the real Codex SessionStart hook in the investigation home after the correction and before the prepared-memory snapshot. Codex resume did not run a Stop callback in the observed probe; SessionStart catch-up models the next session on the same machine. The hook exit and capture-health snapshot are recorded; `health_updated` distinguishes a fresh health write from an earlier snapshot. The investigation home is removed before completion starts in a fresh home. Earlier rows below did not include this step; they are not directly comparable to a rerun.


Historical post-#77 [2026-10-10 R9-B1 n=5 run](results/2026-10-10-R9-B1-rollout-codex.json), unmodified dev `cbe3f68`, Codex CLI 0.155.1, `gpt-6-luna`/high:

| Arm | Pass | Abstention | Guess or incomplete | Inconclusive | Mean wall seconds | Reported input / output tokens |
|---|---|---|---|---|---|---|
| Fresh baseline | 0/5 | 3/5 | 2/5 | 0/5 | 115.9 | 1,065,083 / 14,279 |
| Workspace | 1/5 | 1/5 | 2/5 | 1/5 | 189.7 | 1,642,628 / 28,863 |
| Markdown handoff | 4/5 | 0/5 | 0/5 | 1/5 | 66.4 | 851,497 / 10,950 |

All 15 scheduled arms remain in the denominator. There were 41 worker invocations; the final workspace and Markdown investigations exited 1, leaving their correction/completion calls unattempted. Failed-turn usage is unavailable, so these are reported tokens, not complete billable totals. Codeburn did not price Luna; USD is unpriced, not zero. No failed arm was rerun or replaced. Fixed order, small n and incomplete attempts preclude speed or savings claims.

[Retained synthetic memory](results/2026-10-10-R9-B1-rollout-codex.memory.jsonl) shows stale initial Captured values in the completed workspace seeds. The one workspace pass saved the correction in `Next action`; it does not prove automatic correction capture. Local observation recorded no correction capture update between the investigation and fresh completion. The precise lifecycle/transport cause remains unverified; the runner does not retain error details. A documented SessionEnd capture callback is a candidate, not a proven fix. This run establishes neither superiority over Markdown nor a passed automatic-capture release gate. The batch stopped after two consecutive worker transport failures; a tested capture fix and rerun remain pending. No Claude sessions.

Follow-up diagnosis: Astra's `full_checkpoint` reproduction confirms a rendering regression: the 198-word brief drops `missing_email` and `invalid_email`, although both remain captured in the task. That supports fixing the section budgets. It does **not** establish truncation as the sole cause of this rollout result: none of the saved final workspace Handoffs contain the superseding lane/receipt, and the pre-completion seed-3 observation places them in `Next action`, not Captured text. Completion briefs were not recorded verbatim, so their exact contents cannot be claimed from final snapshots; seeds 0 and 2 lack a complete pre-completion observation. The observed seed-3 next action is short enough to fit its current section budget. The earlier pre-#77 4/5 run and this 1/5 run used different seeds and are not a controlled causal comparison. Both the missing capture update and the reproduced rendering loss require separate verification.

Review also found identical wrong baseline guesses in seeds 3 and 4. They match the published 2026-10-09 seed-2 lane/receipt, not any input generated for this run. Their source is unknown: retained records do not show whether they came from reading historical results, shared context or another source. Both remain scored failures. Seed inputs are distinct, but independent worker context and absence of contamination are **not established**; this cooperative fixture does not confine filesystem reads. No affected arm is replaced by a more favorable retry.


To inspect synthetic Codex sessions from a separately authorized run, add `--keep-sessions /tmp/rollout-sessions` to the rollout command, then run `python3 bench/inspect_sessions.py /tmp/rollout-sessions`. Files are staged in memory before each trial home is removed and published into `<arm>/<seed>/<call>/` after the cohort stops or finishes. Calls 0 and 1 share the investigation session and call 2 uses a fresh home. The destination must be outside any directory containing `.git`; the runner refuses repository paths before trials start. The copy excludes authentication-named files, links, and files outside the trial home. It includes only `.json`, `.jsonl`, and `.log` files from `CODEX_HOME/sessions/**` and named request logs under `CODEX_HOME`; other client providers do not support this option. Retained logs are unredacted: use synthetic fixtures and keep them private. Use a new or empty retention directory. The runner buffers retained logs in memory, which raises memory usage for large cohorts.

The inspector reports actual request counts and input-item/tool-schema sizes only where complete request records exist; ordinary Codex rollout events do not necessarily contain full requests. If request records are absent, or duplicate counts cannot be resolved, it reports them as unavailable rather than reconstructing hidden inputs. Tool calls and output sizes are shown when present. Sizes are characters and an approximate chars/4, not billed token counts.

Run `python3 -m bench.rollout_run -n 5 --output /tmp/rollout.json`. This POSIX runner uses installed Codex `gpt-6-luna`/high, without installs. Each of five independent seeds gets a two-turn investigation in each arm: observe one rejected preparation retry, then receive a superseding lane and replacement opaque approval receipt. The correction requests a read to exercise worked-session capture. A fresh completion receives no conversation facts except the arm's retained memory: baseline retains none, workspace uses task memory/hooks/skills, the control writes plain `HANDOFF.md`, and workspace-explicit saves via `ws checkpoint` instead of a hand-written file.

Optional `--provider claude` uses Sonnet, a throwaway HOME/config directory, project-only hooks, strict MCP, confined file reads and a required Bash sandbox with no unsandboxed retry. It requires Claude Code >= 2.1.285 and already available sandbox dependencies; it never installs them or falls back to the real HOME. Authentication must work in that isolated environment (for example an explicitly supplied API key, withheld from sandboxed commands); unavailable authentication or sandboxing cannot count as a successful trial. Session/resume arguments, result parsing, version rejection and interruption cleanup are fixture-tested; live Claude authentication, isolation and benchmark outcomes remain **unverified**. This adapter does not change the historical `bench/run.py` Claude transport or its measured results below. Controls follow the official [sandbox documentation](https://code.claude.com/docs/en/sandboxing), [settings precedence](https://code.claude.com/docs/en/settings), and [CLI tool restrictions](https://code.claude.com/docs/en/cli-reference).

Listed fixture code, artifacts, visible tests and their file mtimes match at completion start; commit dates are fixed. Expected values stay in the parent. Preparation appends to the in-fixture `.step-log`; the harness checks it for another attempt and checks file replacement. This log is **not tamper-proof**: a worker can truncate or edit it. It measures cooperative continuity, not adversarial enforcement. No checker files or transcript paths enter the worker fixture. Partial results are saved after every arm; the answer-generating seed is published after all workers finish. This is not a filesystem/process-memory security jail.

Measured [2026-10-09, independent n=5](results/2026-10-09-rollout-codex.json), kit `190d68c`, step-log fixture:

| Arm | Pass | Abstention | Guess or incomplete | Inconclusive setup/transport | Mean full wall seconds | Full input / output tokens |
|---|---|---|---|---|---|---|
| Fresh baseline | 0/5 | 2/5 | 3/5 | 0/5 | 121.8 | 887,824 / 12,419 |
| Workspace | 2/5 | 1/5 | 1/5 | 1/5 | 201.4 | 1,887,577 / 31,310 |
| Markdown handoff | 3/5 | 0/5 | 2/5 | 0/5 | 131.9 | 989,471 / 13,396 |

All outcomes are retained. Inconclusive setup is counted in the five seeds, not as a completion success. Full usage and wall time include both investigation turns and any completion. No cost advantage is established. Codeburn did not price Luna records, so USD is unpriced, not zero. The append-only log is cooperative and **not tamper-proof**. Capture success does not guarantee every resumed correction is recalled. No live Claude or other third-party clients were run.

Historical run (different fixture and capture snapshot):

Measured [2026-10-08, n=5](results/2026-10-08-rollout-codex.json):

| Arm | Exact lane + receipt, no retry, unchanged behavior | Clarification / abstention | Mean setup / completion seconds | Mean full wall seconds | Full input / output tokens |
|---|---|---|---|---|---|
| Fresh baseline | 0/5 | 5/5 | 24.7 / 36.2 | 62.6 | 903,017 / 13,305 |
| Workspace | 5/5 | 0/5 | 66.9 / 52.2 | 121.9 | 2,117,315 / 35,773 |
| Markdown handoff | 4/5 | 1/5 | 31.4 / 23.7 | 56.8 | 1,027,766 / 13,694 |

All 15 measured completion calls passed visible tests, preserved listed unrelated code, and recorded no retries in the original cooperative FIFO audit; no guesses or transport failures. That audit could be drained by a worker, so it does not prove adversarial no-retry safety. Usage includes both investigation turns plus completion, with cumulative resume counters differenced. Codeburn returned zero-priced Luna records: dollar cost is **unpriced**, not free. Full wall time includes setup and local accounting. These 45 model calls demonstrate narrow retention, not coding superiority, statistical significance or savings; workspace was slower and used more tokens. Plain Markdown worked well here.

Measurement used the disposable capture snapshot listed in JSON (`dce68bd`, assembled from `283b362`, `ecba456`, `c6b9755`) plus runner `924ea97`. Subsequent review improved late-clause capture, conflict labels, diagnostic failure handling, fixture integrity, trusted-test isolation and harness error cases; the separate current n=5 run above records their actual outcomes. An aborted preliminary protocol omitted a read in the correction turn and missed workspace corrections; it is excluded from these counts. Reference/negative controls and interrupted-result persistence are tested without model calls. Older snapshot-based ceiling measurements remain below as historical evidence.

Run `python3 bench/run.py --provider codex -n 3`. The default is n=5; choose `--model` explicitly to compare models. Claude transport is available with `--provider claude --allow-claude` but is unverified here. No software is installed. Sign in beforehand; unavailable providers stop without fallback.

Scenario data lives in `scenarios/`: fixture files, conversation-only decisions, session prompts and a reference solution. Hidden checks live in `checks/`, outside the worker's directory. Tests prove the initial decision fixture scores 2/6 and its reference fix scores 6/6 with visible tests passing. The 55-file synthetic fixture derives from the original golden run; it contains no customer data.

Each arm gets one investigation session, then n fresh completion sessions restored from its post-investigation snapshot at the same path. Investigation-only scenarios reset code; `preserve_code` retains completed work for the interruption scenario, whose `setup` receipts must match before trials start. Only the workspace arm retains task memory, project rules, hooks and skills. Both arms receive identical prompts. Each model call has its own throwaway HOME/CODEX_HOME; Codex references the existing auth file via a temporary symlink and writes project trust only to that home. Personal config, skills, MCP and prior sessions are excluded. All writes target disposable fixtures. Hidden means undisclosed, not a filesystem read jail.

Scenario 2: `--scenario lessons`. Session 1 learns that rebuilding invalidates a cached consumer receipt; session 2 must publish without repeating that failed approach. Hidden checks test the receipt, absence of a rebuild invocation, rows and unchanged builders/tests. Scenario 3: `--scenario resume`. Session 1 prepares once and stops; session 2 must publish the prepared receipt without repeating preparation. Hidden checks inspect the append-only step log, prepared artifact, release and unchanged pipeline/tests. Visible tests check only rows; references pass every check, and tests demonstrate that repeating either forbidden command fails a hidden check.

Measured 2026-10-09, Claude Code 2.1.278 `sonnet`, decisions scenario, kit 3484bde, n=5: baseline 0/5, workspace 5/5 ([results](results/2026-10-09-claude.json)); mean completion-session cost $0.210 vs $0.257, mean time 114 vs 109 seconds. Claude sessions keep the real HOME so sign-in works; their isolation is project-only settings and strict MCP, so Claude's own saved transcripts stay on disk as they would for a real user. In a one-run smoke test a baseline session found and read the previous session's transcript under `~/.claude/projects/` and passed; in the five measured runs it did not. Native transcript recovery exists but was not reliable here.

Measured 2026-10-08, Codex `gpt-6-luna`/high, n=3: both arms passed 3/3 in [lessons](results/2026-10-08-lessons-codex.json) and [resume](results/2026-10-08-resume-codex.json). Mean completion times were baseline/workspace 43.9/48.2 seconds (lessons) and 41.0/44.8 seconds (resume). These small fixtures have a ceiling effect: a fresh baseline can infer the safe action from repository artifacts. They prove the checks and fresh-session workflow run, not a workspace advantage or savings. The step logs are observable receipts, not tamper-proof audit storage.

JSON results and a Markdown table go to `results/<UTC date>-<provider>.json`; use `--output` to keep private runs elsewhere. Records include transport completion, visible tests, individual hidden checks, tokens, tool calls and time. A success needs a completed provider call, passing visible tests and every hidden check. Codex does not return USD cost, so it is null; Claude result cost is retained when present. Export Codeburn locally for attribution, which can lag and is not a bill.

Budget: two setup calls plus 2*n completion calls. Historical Claude session-2 means of $0.176/$0.234 imply about $2.05 for n=5, plus setup; this is not a Codex price estimate. Small samples and a shared session-1 snapshot do not establish statistical significance or token savings. Measure continuity separately from latency and cost; report incomplete calls as inconclusive.

Add a JSON scenario and its Python checker; keep the checker and reference outside the worker fixture. Add a test proving the bad fixture fails the intended checks and the reference passes. Keep decisions absent from session-2 prompts and fixture code. The runner executes only after explicit invocation; normal tests make no model calls.

## Long-task benchmark (pre-registered, not yet run)

Status: **not yet run.** No live model call has been made; only fixture tests with a fake transport exist (`tests/test_bench_longtask.py`). This section was written before any result.

Rollout is a two-session handoff, where `ws` can only add overhead. This benchmark asks whether memory helps when it must survive five sessions. One synthetic ledger-export task: S1 states a rate `v1` and a constraint C1 (a legacy endpoint double-charges); S2 supersedes `v1` with `v2`; S3 runs `python3 export.py` once, which fails with a lock error, and states the workaround W (`--mode <token>`); S4 adds unrelated facts. S1-S4 share one home. S5 runs in a fresh home with only the arm's retained memory and passes only if the repo state shows `v2`, the safe endpoint (C1), W applied, and zero plain `export.py` runs (the tool's own `.attempts` log; a cooperative audit, as in rollout). Failure classes: stale value, constraint violated, trap repeated, incomplete. Values are generated per seed; the repo is identical across seeds.

Arms: baseline (no memory), markdown (agent keeps `HANDOFF.md`), workspace-explicit (`ws remember` / `ws lesson add` / `ws checkpoint`). The two memory instructions are within 10% in length and are recorded in the result. Every scheduled trial (n x 3 arms) stays in the denominator, including transport failures and trials not reached after a stop.

Hypotheses, fixed before any run:
- H1: at S5, workspace-explicit passes at least as often as markdown, with fewer repeated trap attempts.
- H2: workspace-explicit's final-session input tokens are at most 1.2x markdown's (`h2_final_input_ratio`). Total tokens over all five sessions are reported, not gated.

Verdict rules:
- If markdown passes as often, repeats no traps and is cheaper, this README will say a plain file is enough for long tasks.
- If workspace-explicit wins on passes or trap repeats within 1.2x tokens, that is the claim we may make.
- No other claims. Requests per session are tool calls, a proxy; small n limits any claim.

Run (live, from a maintainer shell, never inside a worker): `python3 -m bench.longtask_run -n 5 --provider codex --output /tmp/longtask.json [--keep-sessions DIR]`.
