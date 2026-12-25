# Feedback, issues and releases

## The loop

Users normally never type these: the assistant reads `ws notices` (MCP `notices`) at session start and offers the next step, and offers `feedback add` when the user hits friction. The commands below are what it runs on the user's yes.


```text
user        ws feedback add "..." --kind bug|idea|friction|praise     (stays local, redacted)
user        ws feedback submit N            preview: nothing leaves the machine
user        ws feedback submit N --yes      creates a GitHub issue (gh CLI) or prints a prefilled issue URL
            ws feedback link N <url>        only needed after the URL route
maintainer  triage the issue → fix in a PR with "Fixes #N" → add a changelog.d fragment
maintainer  release (below)
user        ws doctor / ws update --check   shows the new version and its notes
user        ws update                       fast-forwards the kit clone (refuses if it has local changes)
user        ws feedback sync                ticks the local item when its issue is closed
```

Feedback is redacted before it is shown or sent, and `submit` always previews first: company names or details in feedback text should be removed by the user before `--yes`.

## Weekly feedback look

Once a week, read the new feedback. A wrong task, or lost or leaked data: act at once. Otherwise take the problem that two people hit, and look again after the fix.

## Triage labels

`feedback` (all user reports) plus the kind: `bug`, `idea`, `friction`, `praise`. Add `pack:<name>` when a report is about one pack, and `good first issue` for small ones. Close an issue only by a merged fix or a reasoned "won't do" comment, so `ws feedback sync` reflects real outcomes.

## Versions

Semantic versioning in `kit.json`:
- patch `0.1.1` – fixes, docs, pack content
- minor `0.2.0` – new commands, packs or MCP tools (backward compatible)
- major `1.0.0` – breaking changes to `workspace.json`, task format or commands; ship a migration in `ws/upgrade.py` keyed on `schema_version`

## Cutting a release

The release workflow uses two promotion steps and tags the merge commit on `main`, keeping `dev` as the integration branch:

1. **Release Candidate (RC) PR to `dev`:**
   - Run `scripts/release-prep <version>` for the mechanical edits; it prints the steps that remain. Add `--dry-run` (either mode) to run every check and list the files and changes it would make without writing anything.
   - First run `python3 -m unittest discover -s tests -p test_changelog_fragments.py`.
   - Fold [changelog fragments](../changelog.d/README.md) into `CHANGELOG.md` under `## <version> (Unreleased)`. Turn each fragment into a bullet: `Added:` goes under New, `Changed:` under Improved and `Fixed:` under Fixed. Allowed subsections are `New`, `Improved`, `Fixed`, `Previews`, `Known limits`, and `Measured`. Preserve existing entries and combine duplicate bullets. Write a one-sentence summary first (the update notice shows it), and retain Measured and Known limits where applicable. Use absolute links in release notes; relative ones break on the release page. Delete the folded fragment files; keep `changelog.d/README.md`.
   - Bump version in `kit.json`, `server.json` (2 fields), the five plugin manifests (`.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.codex-plugin/plugin.json`, `.cursor-plugin/plugin.json`, `.cursor-plugin/marketplace.json`), and `tests/test_packaging.py`.
   - Save this release's record corpus under `tests/fixtures/records/v<version>/` (see `docs/UPGRADE-CHECK.md`).
   - Add a video script per `### New` feature under `docs/video/`; make README name every backticked `ws` command from New, enforced by `tests/test_release_sync.py`.
   - `scripts/release-prep <version>` makes the version bumps and fragment folding above, moves the `docs/CLIENT-VERIFICATION.md` coverage heading and its "not repeated for" version, and writes the new sections of `docs/ROADMAP.md` (`## X.Y.Z (in release candidate)`), `llms.txt` and `llms-full.txt` (`## Released in X.Y.Z`) from the first sentence of each `Added:` and `Changed:` fragment. Read and shorten these lines. It then prints what is left to a person, with file names.
   - Update documentation: check the text under `## beta.N release coverage` (`## X.Y.Z release coverage` for a final release) in `docs/CLIENT-VERIFICATION.md`, and update preview labels in `docs/SETUP.md` and `docs/DISCOVERY.md` to `Preview in beta.N` (`Preview in X.Y.Z`). For a final version only the last beta's labels (the highest `## X.Y.Z-beta.N` heading in `CHANGELOG.md`) stay valid as the previous release; older or newer beta labels are errors.
   - Run the full test suite in a temp HOME and `scripts/release-smoke` on the built wheel. Open the RC PR to `dev` and merge once peer-reviewed and CI is green.

2. **Dating PR to `dev`:**
   - Run `scripts/release-prep <version> --date YYYY-MM-DD` for the mechanical edits; it prints the steps that remain. It refuses while the summary in `CHANGELOG.md` is not written, marks the version as released in `docs/ROADMAP.md`, and lists the lines of the guides that still name the version before; a person reads those ("since X.Y.Z" stays, "newer than X.Y.Z" does not).
   - Freeze `dev`.
   - Open a PR that replaces `## <version> (Unreleased)` with `## <version> (<YYYY-MM-DD>)` in `CHANGELOG.md` and moves the published-version text (next bullet).
   - In the same PR, move all published-version text to the new version: README `v<version> on PyPI`, `llms.txt` and `llms-full.txt` `published <canonical-version>`, the `docs/DISCOVERY.md` PyPI link and `PUBLISHED_VERSION` in `tests/test_published_docs.py`, plus the README version badge. The tagged tree is what PyPI and GitHub show, so this cannot wait until after the upload.
   - Verify `changelog.d/` contains only `README.md`.
   - Merge to `dev` after review and green CI.

3. **`dev` → `main` promotion PR:**
   - Open a PR from `dev` to `main`.
   - The diff against `main` should reflect only the tested release commits.
   - Run TAG-CHECK verification: confirm byte-equal wheel members against candidate and verify `scripts/release-smoke` passes.
   - On the exact promotion PR head, run `WS_RELEASE_CHECK=1 python3 -m unittest discover -s tests -p test_release_sync.py`. Require it to pass before the tag, and rerun it if the head changes.
   - Maintainer reviews and merges `dev` → `main`.

4. **Tag on the `main` merge commit:**
   - The annotated tag `v<version>` is placed on the merge commit on `main` (never directly on `dev`).
   - The maintainer tags and pushes: `git tag -a v<version> -m "v<version>" <main-merge-sha> && git push origin v<version>`. Do not create the GitHub Release by hand.
   - *Without a computer:* on the Actions page open "release", press "Run workflow", keep the branch `main` and type `v<version>`. It tests the newest commit of `main`, sets the annotated tag on it and prepares the same draft. It never moves a tag that exists. A release made with "Draft a new release" is no replacement: it is public before PyPI has the version, and step 5 then refuses it.

5. **Automated GitHub Release (with fallback):**
   - `.github/workflows/release.yml` checks that the tag matches `kit.json`, runs the tests, and creates a draft GitHub Release with that CHANGELOG section plus upgrade steps. The draft is not visible to update checks.
   - Within 10 minutes of pushing the tag, `gh run list --workflow release.yml --limit 1` must show a run for the tag; if not, use the fallback. Then `gh release view v<version> --json isDraft` must show `true`.
   - *Fallback:* If `release.yml` does not start (e.g. GitHub Actions outage), run `scripts/publish-release v<version> notes.md` with notes built by `release.yml`'s own awk and printf commands; the script is idempotent with a late workflow run.

6. **PyPI publication:**
   - One-time maintainer setup: in PyPI, register a trusted publisher for project `ai-dev-workspace` with owner `Alenroyfeild`, repository `ai-dev-workspace`, workflow filename `pypi-publish.yml`, and environment `pypi`. In the GitHub repository create the `pypi` environment with a required reviewer. Complete both before using the workflow. The workflow must be present on the default branch; a draft PR alone cannot publish.
   - After the maintainer creates the tag in step 4 and approves publication, run `gh workflow run pypi-publish.yml --ref main -f tag=v<version>`. The workflow refuses a tag whose commit is not reachable from `origin/main`, validates the tagged archive's `kit.json` and dated CHANGELOG heading, builds in an unprivileged job, and asks the `pypi` environment reviewer before the OIDC upload job. The workflow takes no upload credential.
   - Before the approval the run compares both built files with PyPI and offers only the missing ones for upload; its summary names them with their SHA-256. After the upload its last job waits until PyPI holds both files with the same SHA-256 and writes the receipt. Green means: complete. The next lines are the same comparison by hand.
   - Download the run's `pypi-dist` artifact, for example `gh run download <run-id> -n pypi-dist -D <dist-dir>`. Compare the sha256 values in the PyPI JSON (`https://pypi.org/pypi/ai-dev-workspace/<canonical-version>/json`) with `shasum -a 256 <dist-dir>/*`. The artifact files are exactly those uploaded by the workflow.
   - Manual build fallback and independent comparison: on Ubuntu 24.04 with Python 3.12.8, create a clean release venv with `build==1.2.2.post1`, `setuptools==75.8.2`, `wheel==0.45.1` and Twine. Extract `git archive v<version> | tar -x -C <tmp>`, set `SOURCE_DATE_EPOCH` to `git show -s --format=%ct v<version>^{commit}`, run `python -m build --no-isolation` from `<tmp>`, then run `<checkout>/scripts/normalize-sdist <tmp>/dist/*.tar.gz "$SOURCE_DATE_EPOCH"` and `twine check <tmp>/dist/*`. The normalization makes the source archive's metadata repeatable; use the same pinned tools and platform for an independent hash comparison. **Emergency-only fallback**, second to the workflow: if OIDC or Actions is unavailable, the maintainer may create a project-scoped token for this upload. Run `env -u TWINE_PASSWORD -u TWINE_NON_INTERACTIVE -u TWINE_REPOSITORY -u TWINE_REPOSITORY_URL PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring twine upload --repository-url https://upload.pypi.org/legacy/ --config-file /dev/null --username __token__ <tmp>/dist/*`. The token must be typed into the terminal at the password prompt, never stored in a file, keyring, environment variable, shell history or workflow. Revoke the project-scoped token immediately after the upload attempt. Compare hashes as above.
   - Only after the PyPI hashes match, the maintainer publishes the GitHub Release: `gh release edit v<version> --draft=false --prerelease=false --latest`. Check `gh release view v<version>` shows Latest, not draft. Update checks can now point to the published version.

7. **MCP registry publication:**
   - `server.json` already carries the version (step 1). After step 6 run `gh workflow run mcp-registry.yml --ref main -f tag=v<version>`, or start "Publish to the MCP registry" on the Actions page, and approve the `pypi` environment. The workflow refuses a tag that is not on `main`, a `server.json` with another name or version, and a version that is not on PyPI. It signs in with GitHub's own identity token; no secret is stored.
   - *Fallback on the maintainer's computer:* `mcp-publisher login github`, `mcp-publisher validate`, then `mcp-publisher publish` (name `io.github.Alenroyfeild/ai-dev-workspace`).
   - To move to a newer `mcp-publisher`, change its version and its SHA-256 in the workflow together; both stand on the registry's release page.
   - Verify: `curl -s "https://registry.modelcontextprotocol.io/v0.1/servers/io.github.Alenroyfeild%2Fai-dev-workspace/versions/latest"` shows the new version.
   - The namespace is case-sensitive and each version can be published only once; a 400 duplicate-version means it is already published.

8. **Release-surface verification:**
   - Run `scripts/release-verify <canonical-version>` (`0.1.0b7` for a beta, `0.2.0` for a final release) after publication surfaces have been updated. Without a version it checks the latest GitHub release and says which one. This read-only check compares the latest PyPI release, latest non-draft GitHub Release, latest MCP Registry version, all package/plugin manifests on `main`, and README/LLMS version text on `main`, including the README version badge.
   - Right after a release, `scripts/release-verify --wait 30m` checks again every 5 minutes until everything is current or the time is over.
   - The README PyPI badge is a static `badge/pypi-v<version>-blue` address that `release-prep` moves: a badge that asks PyPI stays at the old version for up to six hours (shields.io CDN), a new address cannot.
   - A stale surface exits nonzero and prints one line naming each mismatch. Plugin `Live-checked on beta.N` (or `X.Y.Z`) labels are informational; do not change them without a live plugin check.
   - The video release check is included. A release without videos of its own passes while the newest edition is older, and prints `newest videos: X` as information.

9. **Videos after PyPI:**
   - Owner: maintainer. Complete this post-tag follow-up within 3 days of the tag.
   - Record and upload a short per `### New` feature (scripts in `docs/video/`, written in the RC PR), add the edition to `docs/video/videos.json`, then run `scripts/make-video --links`.
   - `scripts/make-video --release-check <canonical-version>` must exit 0. It also exits 0 when `videos.json` `latest` is older than the release, so check that it no longer prints `newest videos:`.

10. **Plugin live check:**
   - Owner: maintainer. Complete this post-tag follow-up within 3 days of the tag.
   - Live-install the Claude Code plugin from the marketplace on the released version, then update the `Live-checked on beta.N (date)` (or `X.Y.Z (date)`) labels (README, `llms.txt`, `llms-full.txt`, `docs/CLIENT-VERIFICATION.md`). If this was not done, leave the labels as they are.

11. **Post-tag docs on `dev` and `main`:**
   - Owner: Claude, within 3 days of the tag. On `dev`: drop pre-release install flags and "beta" wording for a final version, move shipped items under the release heading in `docs/ROADMAP.md`, and make its "Next" list only open work.
   - Copy those docs to `main` byte for byte (README, `llms.txt`, `llms-full.txt`, ROADMAP, SETUP, TUTORIAL, guides), since PyPI and GitHub visitors read `main`. `scripts/release-verify` fails for a final version while `main` still reads as a pre-release.
   - The full pre/release/post list lives in the coordination repo's release checklist; tick every item with evidence.

12. **If PyPI failed or was delayed:** verify the target release and both expected artifact hashes on PyPI first. If publication is not complete, keep the GitHub Release draft and do not publish to the MCP Registry. If main already contains the dating changes, open a reviewed documentation correction that restores the last verified published version and removes every claim that the candidate shipped:
   - In `README.md` and `docs/DISCOVERY.md`, restore current-version copy, the version badge, installation links and PyPI metadata references to the last verified release. Restore the matching `PUBLISHED_VERSION` baseline in `tests/test_published_docs.py`.
   - In both `llms.txt` and `llms-full.txt`, restore the Stable published-version labels and remove or move the candidate's “Released in” section out of the published history.
   - In `docs/ROADMAP.md`, move the candidate back to “in release candidate” and use the matching changelog link. In `CHANGELOG.md`, restore the candidate's “Unreleased” heading and keep its notes. In `docs/CLIENT-VERIFICATION.md`, remove the implication that candidate coverage describes a live release; retain the actual verification evidence.
   - Run the release recovery docs test to catch other recognized publication claims; search for the candidate version and review every remaining public reference. Keep the code and version manifests at the candidate version. Do not move or reuse a tag, delete uploaded artifacts, or mark any distribution as live during recovery. Fix or retry publication through the owner-approved release procedure, and restore publication copy only after the expected artifacts are verified.

### When a release run stopped halfway

Look at the receipts first: "release" and "Publish to PyPI" each write one in the summary of the run (version, commit, run, draft, files with SHA-256). Then find the row. "Start again" means "Run workflow" on `main` with the same tag: it looks at what exists and does only the rest.

| What you see | What to do |
|---|---|
| A second start of the same version waits | Nothing. One run per version works at a time, the others wait and none is cancelled. An upload that waits for its approval holds the next one back too: approve or reject the first one. |
| "release" is red or was cancelled, and there is no tag | Nothing is public. Repair the cause and start again. |
| "release" is red or was cancelled after the tag | Start again. If `main` has not moved, it keeps the tag and makes the draft. If `main` has moved, it refuses: open the first run and press "Re-run all jobs", which uses the old commit. |
| "release" is green, but its job was skipped | It was not started on `main`. Nothing was prepared; a skipped job is no proof. |
| A tag was set by "release" itself | Do not wait for a second run: GitHub starts none for a tag that a workflow sets. |
| "Publish to PyPI" is red or was cancelled before the approval | Nothing was uploaded. Start again. |
| PyPI holds only one of the two files | Keep the GitHub release a draft and leave the registry alone. Start again and approve: only the missing file is uploaded. |
| PyPI holds both files | Start again if there is no receipt. It uploads nothing, asks nobody and writes the receipt. |
| The run says that PyPI holds other content, or a file that is not from this build | Stop. Change nothing and ask the owner. Only after half an upload, when the run of the first half still exists: "Re-run failed jobs" in that run uses its own files. If that is refused too, the next version is the way out. |
| The GitHub release is public, the registry is not | Start "Publish to the MCP registry" again. A duplicate version there means that it is published. |

A tag is never moved and a file name on PyPI is never used twice.
Two builds of one tag have the same bytes: 0.4.2, built again on a Mac with another Python, matched both files on PyPI. Only other file permissions (`umask`) changed them. So "other content" is a real difference, not chance.

### Release watch

`.github/workflows/release-watch.yml` runs `scripts/release-verify` when a release is published (waiting up to 30 minutes), once a day and by hand (`gh workflow run release-watch.yml`), both waiting up to 10 minutes. It only reads, has no secrets and does not run in forks. The schedule and the manual run start working once the file is on `main`; the release trigger uses the file in the tagged commit.

When a run fails, GitHub mails the owner. Open the run log and take each `stale:` line:

- PyPI, GitHub Release or MCP Registry: finish steps 5-7. A release run fails if the MCP Registry is not published within the 30 minutes.
- A manifest or a file on `main`: fix it in a PR and land it on `main` (steps 2, 3 and 11). Between the dating promotion and the published release, the daily run fails because `main` already names the next version; no action is needed then.
- Videos: run `scripts/make-video --links` and land the change.
- `unable to verify` or `could not check`: a network or rate-limit problem; run the workflow again.

Then run `scripts/release-verify` again, or the workflow by hand, until it passes.

**Landing:** merge a PR only at 7/7 checks, with `gh pr merge <n> --merge --match-head-commit <reviewed sha>`. Land one PR at a time and wait for each post-merge CI before the next.

Run `scripts/release-smoke` (stdlib, offline, throwaway HOME) on the final candidate before merging: it builds the sdist and wheel, installs the wheel in a temp venv and runs version, demo, start, remember, checkpoint, brief, token redaction, doctor, recap, pr-notes, MCP, a save in each of two linked worktrees and `ws start --undo` against a toy repo, then checks the artifacts for tests, `.ws` files and stray paths. Exit 0 means every required step passed. Rebuild and repeat if the candidate changes.
`--wheel PATH` tests an existing wheel, `--source` runs `bin/ws` from the checkout without building (fast, used by the tests) and `--json` prints machine-readable results.

### Files each release touches

| File | What changes | When | Enforcing test |
| --- | --- | --- | --- |
| `kit.json` | Version string bump | RC PR | `tests/test_packaging.py` |
| `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json` | Version string bump | RC PR | `tests/test_packaging.py` |
| `.codex-plugin/plugin.json` | Version string bump | RC PR | `tests/test_packaging.py` |
| `.cursor-plugin/plugin.json`, `.cursor-plugin/marketplace.json` | Version string bump | RC PR | `tests/test_packaging.py` |
| `server.json` | Version strings (2 fields) | RC PR | `tests/test_packaging.py` |
| `tests/test_packaging.py` | Version string assertion | RC PR | `tests/test_packaging.py` |
| `CHANGELOG.md` | Fold fragments into New/Improved/Fixed/Previews/Known limits/Measured, write summary | RC PR | `tests/test_release_sync.py` |
| `CHANGELOG.md` | Date `(YYYY-MM-DD)` replaces `(Unreleased)` | Dating PR | `tests/test_release_sync.py` |
| `changelog.d/*` | Fragment files deleted, keeping only `README.md` | RC PR / Dating PR | `tests/test_release_sync.py` |
| `tests/fixtures/records/v<version>/` | Record corpus generated for release version | RC PR | `tests/test_release_sync.py`, `tests/test_record_corpus.py` |
| `docs/ROADMAP.md` | Section for the version, `(in release candidate)`, then `(released)` with the date in its link; `release-prep` writes both, a person shortens the lines | RC PR, Dating PR | `tests/test_release_sync.py` |
| `docs/CLIENT-VERIFICATION.md` | Release coverage heading updated to `beta.N release coverage` (`X.Y.Z release coverage` for a final release); `release-prep` moves it, a person checks the text under it | RC PR | `tests/test_release_sync.py` |
| `docs/SETUP.md`, `docs/DISCOVERY.md` | Preview labels updated to `Preview in beta.N` (`Preview in X.Y.Z`) | RC PR | `tests/test_release_sync.py` |
| `README.md` | Update PyPI version string `v<version> on PyPI` and the `pypi-v<canonical-version>-blue` badge; name each new `ws` command and feature | Dating PR (features: RC PR) | `tests/test_published_docs.py`, `tests/test_release_sync.py` |
| `llms.txt`, `llms-full.txt` | Update `published <canonical-version>`; add `## Released in beta.N` (`## Released in X.Y.Z` for a final release), written by `release-prep`, shortened by a person | Dating PR (section: RC PR) | `tests/test_published_docs.py`, `tests/test_release_sync.py` |
| `docs/DISCOVERY.md` | Update PyPI link to release version | Dating PR | `tests/test_published_docs.py` |
| `tests/test_published_docs.py` | Bump `PUBLISHED_VERSION` constant | Dating PR | `tests/test_release_sync.py` (release mode) |
| `server.json` | Publish to MCP registry (`io.github.Alenroyfeild/ai-dev-workspace`) | After PyPI publish (step 7) | `tests/test_packaging.py` |
| `docs/video/videos.json` | Add the release edition after recording | After PyPI publish (step 9) | `tests/test_make_video.py`, `scripts/make-video --release-check` |
| README, `llms.txt`, `llms-full.txt`, `docs/CLIENT-VERIFICATION.md` | `Live-checked on beta.N (date)` (`X.Y.Z (date)`) labels | After plugin live check (step 10) | none; leave unchanged if not checked |

## Repository setting

`repo` in `kit.json` is the `owner/name` that update checks and issue submission use; the `WS_REPO` environment variable overrides it. If it still starts with `OWNER/`, those commands say no GitHub repo is set.
