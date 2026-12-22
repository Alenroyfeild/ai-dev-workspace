# Video lessons

## Watch published videos

These recordings are labelled by their edition; older examples are not evidence of a new release or a new signed-in assistant run.

<!-- videos:start -->
### Watch

A version in a video title is the release it was recorded with; titles without one are from earlier releases.

- [Watch the 2-minute explainer](https://youtu.be/sfcBNSELq-8)
- [Under the hood: real commands, real output](https://youtu.be/ZmwwgYzZUJY)
- Feature shorts: [Two branches, the right note for each](https://youtu.be/-ARPb5tfL9I) · [Switch assistants](https://youtu.be/GAX8Jbl4KqY) · [Resume the next step](https://youtu.be/d4iicMtNq0o) · [Dead ends](https://youtu.be/Pf5JuXsKz98) · [Skills](https://youtu.be/NI69JfxGR_s) · [Team workspace (Preview)](https://youtu.be/-BlKcnaS6yM) · [Guards](https://youtu.be/_jmPEb2wSj4) · [Assistants](https://youtu.be/R6-hfqvz1YA) · [Install as a plugin (Preview)](https://youtu.be/BnbVLSl1vVs) · [Review old lessons](https://youtu.be/mcec1EtTi0A) · [Guards read git's grammar](https://youtu.be/GSZikn9b9qE) · [Check before updating](https://youtu.be/VbDFCLC5qPY) · [Read the upgrade result](https://youtu.be/m7JLC4pFLmg) · [Delete private memory](https://youtu.be/vacxo_HHfpc) · [Claim the next task](https://youtu.be/2O4C0JhMaxw) · [See what needs you](https://youtu.be/Ii9zBbFFBS8) · [Run a check and save it](https://youtu.be/9Wp22CgH5IY) · [Export a handoff](https://youtu.be/EenKB7BJENI) · [Start-here page](https://youtu.be/Xf6upyDVaiI) · [A passing check that stays current](https://youtu.be/gzEVs0RMAXk) · [Lessons from repeated dead ends](https://youtu.be/JZ7Ll8gbWdo) · [Guards for Codex and Gemini (Preview)](https://youtu.be/2qKz1ef8rKM)
- Earlier editions: [0.1.0b5](https://youtu.be/w5EwQNO8Lz0)
<!-- videos:end -->

## Rendering

Before recording, the maintainer supplies an isolated venv with the released version being recorded (replace VERSION, for example 0.4.1):
`python3 -m venv /tmp/video-venv`, then
`/tmp/video-venv/bin/python -m pip install ai-dev-workspace==VERSION`.
The renderer never installs anything. Use `--ws-python /tmp/video-venv/bin/python`:

```sh
python3 scripts/make-video --check
python3 scripts/make-video --ws-python /tmp/video-venv/bin/python
```

Clips are not rendered yet: the VHS browser failed to start in the sandbox.
The maintainer renders locally after landing; encoding and visual layout remain unverified.

## Publishing videos (every release)
Rules:
- Each release has one edition in `docs/video/videos.json`, keyed by the package version (`"latest"` names the newest). It holds an explainer, an under-the-hood tour and feature shorts.
- Only YouTube links (`https://www.youtube.com/watch?v=…` or `https://youtu.be/…`) or `null` are allowed. Nothing is linked before it is uploaded, so the published video guide never shows a dead link.
- Videos follow the same claim rules as the docs: illustrations are labelled, terminal text is real output, each feature carries its limit, and unreleased features are marked "Coming in" their release.

Steps:
1. Re-render after the release is tagged, so the videos match the published package.
2. Upload (maintainer), then paste the URLs into a new `videos.json` entry for the version and set `"latest"`.
3. Run `scripts/make-video --links`. It rewrites the marked video blocks in docs/video/README.md and docs/TUTORIAL.md (a test fails if they drift).
4. Run `scripts/make-video --release-check <version>`. It exits 1 and lists what is missing until the newest edition, its explainer and the video guide links are all in place. A release without its own videos passes and is reported as `newest videos: X`.
5. Earlier editions stay in `videos.json` and appear under "Earlier editions".
