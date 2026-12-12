# Contributing

## Your first pull request

Issues labelled `good first issue` are sized for a first pull request: one file and a test.

1. Fork the repository, clone your fork, and branch from `dev`: `git switch dev && git switch -c fix-map-message`. Pull requests go to `dev`; `main` only receives release merges.
2. You need Python 3.9 or newer and git, nothing else: `ws/` and `mcp/` use only the standard library. Try your change from the checkout with `python3 bin/ws --help`.
3. While you work, run one test module: `python3 -m unittest discover -s tests -p test_error_hints.py`. Before you push, run the whole suite: `python3 -m unittest discover -s tests`, or `scripts/test-parallel -j 4` for a faster run.
4. Add one changelog fragment, as [changelog.d/README.md](changelog.d/README.md) describes.
5. Open the pull request against `dev`, fill in the template, and name the test command you ran.

## What goes where

- **Feedback and bugs** – `ws feedback add "..." --kind idea|bug|friction|praise` records the text and kind locally. `ws feedback submit <n>` previews a GitHub issue with the text, kind, recorded date, kit version and enabled packs; check it for private details before `--yes`. The bug, feedback and pack-request issue forms use these same fields. See [docs/MAINTAINING.md](docs/MAINTAINING.md).
- **Public packs** – see [docs/PACKS.md](docs/PACKS.md). Keep them generic: no company or customer details. Worker packs need a self-test.
- **Private packs** – use `ws pack add --from <dir>`; the source stays local and is not copied into the public kit. Read [docs/PRIVATE-PACKS.md](docs/PRIVATE-PACKS.md), and never commit private pack content or workspace paths.
- **Benchmark scenarios** – read [bench/README.md](bench/README.md). Add scenario data under `bench/scenarios/`, with hidden checks and references outside the worker fixture. Add a test that the fixture fails the intended checks and the reference passes. Tests must never invoke a model.
- **Code** – standard library only in `ws/` and `mcp/`. One implementation in `ws/core.py`; front doors call it. Add a test for every invariant and a regression test for every bug; run `scripts/windows-preflight`, `scripts/lint` (needs `pip install ruff==0.17.7`) and `python3 -m unittest discover -s tests`.
- **Packaging tests** – `test_pip_builds_a_wheel_from_the_sdist` and `test_sdist_and_wheel_include_pep440_metadata_and_runtime_files` in `tests/test_packaging.py` write build metadata (`build/`, `*.egg-info`) into the source checkout, so they need write access to it. A sandboxed assistant should run them with write access, or from a temporary copy of the checkout. A permission error there is an environment limit, not a packaging defect.
- **Docs** – short sentences, exact commands, no claims without a way to check them.

## Review flow

Each pull request gets a read-only Codex first-pass review with findings in `file:line: problem. fix.` form. Claude verifies those findings and runs any required client or integration proof; the maintainer decides whether to merge. Codex reviewers do not push, approve or merge.
