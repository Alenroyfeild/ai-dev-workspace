# Install AI Dev Workspace for your assistant

Install ws, run `ws start` in your project, and review and approve the selected assistant’s hooks yourself. Then your assistant is instructed to use ws to save your work. No commands to learn for everyday saves: say “save this with ws” and ask what was saved. A fresh session can receive the saved context, but neither setup nor a plugin install proves recovery.

**Try the demo first; it leaves no permanent installation of `ws`.** You need macOS or Linux, Python 3.9+, Git and [uv](https://docs.astral.sh/uv/getting-started/installation/). The first download needs internet:

```bash
uvx --from ai-dev-workspace ws demo
```

You have [pipx](https://pipx.pypa.io/stable/how-to/install-pipx.html) instead? `pipx run --spec ai-dev-workspace ws demo`.

Already installed? Run `ws demo`. The demo itself runs offline and opens no assistant. For other systems or install methods, see [Setup](SETUP.md). When ready, use the [throwaway repo exercise](TUTORIAL.md#1-install-and-make-a-demo-repo) and review the setup preview before approving it. The `ws` CLI and per-repo setup are still required for a real handoff. An installed plugin is no proof that the handoff works: approve its hooks, then check it in a fresh session.

| Client | Best route today | What is verified or missing |
|---|---|---|
| **Claude Code** | Repo setup, or optional [repo marketplace plugin](ADVANCED.md#claude-code-plugin-preview). | Plugin Preview live-checked on beta.7 on Mac. It offers hooks, skills and MCP; requires the CLI and `ws start`. Not in Anthropic’s official directory; plugin untested on Windows. Use one wiring path to avoid double briefs. |
| **Codex** | Repo setup for MCP and hooks; optional [repo marketplace plugin](ADVANCED.md#codex-plugin-preview) for local Preview. | Plugin installation, skills and discovery of untrusted hooks were checked in a signed-out CLI environment. No live recovery through this plugin or bundled MCP. **The repo setup is checked live:** in 10 of 10 live Codex sessions on macOS, a new session named the saved decision, the ruled-out approach and the next step (Codex CLI 0.167.0, 2026-12-23, an earlier build of 0.5.0; the folder and the hooks were trusted by hand). Review and trust the exact hooks in the supported client. The local plug-in is not a public directory listing. |
| **Grok Build (formerly Cursor)** | [Repo wiring](OTHER-CLIENTS.md#grok-build-formerly-cursor) using the existing `cursor` adapter. | Fixture-tested only. A plugin manifest exists, but this project has no verified live install or official listing. |
| **Google Antigravity** | [Repo wiring](SETUP.md) using the `antigravity` adapter. | Fixture-tested only. No native Workspace plugin or marketplace listing verified. |
| **Gemini CLI** | [Client setup](SETUP.md#client-compatibility), not a Workspace marketplace plugin. | Fixture-tested only. Since 18 June 2026 Google keeps it only for company licenses and paid API keys; with another account use Antigravity ([details](OTHER-CLIENTS.md#gemini-cli)). |
| **VS Code Copilot** | [Client setup](SETUP.md#client-compatibility), not a Workspace marketplace plugin. | Fixture-tested only, for the older Local sessions, which VS Code removes in February 2027. The Copilot runtime is not verified ([details](OTHER-CLIENTS.md#github-copilot-vs-code)). |
| **Other MCP clients** | [Self-managed local stdio server](MCP.md). | MCP tools are not session-start hooks and do not implement automatic handoff. Review server access before enabling. |

## Repo marketplace commands (optional)

In **Claude Code**:

```text
/plugin marketplace add Alenroyfeild/ai-dev-workspace
/plugin install ai-dev-workspace@ai-dev-workspace
```

In a terminal for **Codex**:

```bash
codex plugin marketplace add Alenroyfeild/ai-dev-workspace
codex plugin add ai-dev-workspace@ai-dev-workspace
```

These commands add the project's own marketplace. They do not replace installing `ws`, starting it in your repo, or approving client hooks. For Codex MCP, use the existing repo setup rather than the plugin.

## First real restart

1. Follow the [tutorial’s throwaway-repo example](TUTORIAL.md#1-install-and-make-a-demo-repo). Preview repo changes first and leave import off for your first try. Read what the client wants to run before trusting a hook.
2. In a session after hook approval, ask “Save this decision and my next step with ws, and what did not work. Then tell me what you saved.” For tests, ask “Run my tests through ws check.” Or use the manual save commands in the tutorial. Open a fresh session on that same branch and ask what to do next without pasting the answer.
3. If the client doesn’t pick up the saved decision, ask it to run `ws brief`, or run it yourself and share only relevant lines. Codex receives startup notes and instructions only after hook approval. Do not treat the manual fallback as proof of automatic setup.
4. [Tell us what happened](https://github.com/Alenroyfeild/ai-dev-workspace/issues/new?template=feedback.yml), even if it worked. It’s a public issue; do not include session text or private repo names.

## Why the public routes differ

- [Claude Code plugin installation](https://code.claude.com/docs/en/plugins/install): adding a third-party repo is not an official-directory listing. Use the linked Workspace preview steps; see version and Windows limits.
- [OpenAI plugin packaging](https://developers.openai.com/plugins/build/plugins) and [public submission](https://developers.openai.com/plugins/deploy/submission): the local marketplace can support trusted hooks. The public submission rules require removing lifecycle hooks. If demand justifies it, a separate, clearly labeled skills-only companion could point to the local setup. It must not advertise automatic recovery.
- [Grok Build plugin submission](https://docs.grok.com/build/agents-window/reference/plugins#submitting-a-plugin) and [Antigravity plugin docs](https://antigravity.google/docs/plugins/?tab=cli): provider intake or direct-install capability does not establish that Workspace has passed review or loaded in a real session.

See the [client verification matrix](CLIENT-VERIFICATION.md) for dated evidence. Prefer the existing repo setup over new packaging until a user needs a particular route and a maintainer can reproduce a fresh-session handoff.

## Parked plugin experiments

- PLG3: a common Agent Plugins manifest is parked until Codex can load it without losing the plugin hooks.
- PLG5: bundled Codex MCP through roots is parked. The earlier codex-cli 0.155.1 observation did not expose the needed roots/path expansion; use repo setup for MCP and check current compatibility before claiming this preview works.

These are unavailable paths, not installation steps.
