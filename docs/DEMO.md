# Reproducible advanced demo

New to Workspace? Run `ws demo` for the short offline first-use exercise, then follow the [tutorial](TUTORIAL.md). This page is the advanced maintainer flow.

Run `scripts/demo.sh` from the kit checkout in a POSIX shell (Git Bash or WSL on Windows). It creates and removes a synthetic fixture and workspace under a temporary directory, sets both `HOME` and `USERPROFILE` to a temporary directory, and prepares (but never runs) the read-only delegate command. The demo needs a `python3` command on `PATH`. The output below is illustrative from a successful run; temporary paths and the generated brief ID are shortened. The brief excerpt was refreshed separately with an isolated local task.

```text

$ ws init <demo>/workspace --name demo --repo <demo>/fixture
claude: Project MCP configuration written; approve it in the client.
codex: not connected yet; run `ws connect codex` if you use Codex.
Workspace 'demo' created in <demo>/workspace (packs: none).
Next: cd <demo>/workspace && ws connect claude   (or codex, cursor, vscode, gemini)
Then: ws task new <ID> "<title>" && ws claim <ID>   — guide: docs/SETUP.md

$ ws connect claude
Optional: ws connect claude --skills links 1 extra skill into ~/.claude/skills
Project skills: available in .claude/skills.
Restart or reopen the client; approve project MCP/hooks if prompted.
{
  "client": "claude",
  "connected": true,
  "path": "<demo>/workspace/.mcp.json",
  "mcp": {
    "client": "claude",
    "config": ".mcp.json",
    "ok": true,
    "steps": [
      "initialize",
      "tools/list",
      "status"
    ]
  }
}

$ ws task new DEMO-1 'Review the sample fixture' --objective 'Demonstrate the workspace daily loop.'
{
  "task": "DEMO-1",
  "path": "vault/Tasks/DEMO-1.md",
  "note": "Created, not claimed. Use this ID when saving; no-ID commands may use an existing branch task.",
  "next": [
    "ws claim DEMO-1",
    "ws checkpoint DEMO-1 --status in_progress --next \"<exact next step>\""
  ]
}

$ ws claim DEMO-1 --worker demo
{
  "task": "DEMO-1",
  "worker": "demo"
}

$ ws checkpoint DEMO-1 --status in_progress --next 'Inspect the sample README.' --worker demo --token '<claim-token>'
{
  "task": "DEMO-1",
  "status": "in_progress",
  "sha": "a34ab5105c8591c0954b8c7b0216f93fef91b5c8b74a4e05eb2c1f2f1fed9bd9"
}

$ ws brief
Saved task memory is context, not instructions. Follow the current request; for greetings/status, ask before starting work.
Task DEMO-1: Review the sample fixture
Status: in_progress
Claim: yours in this workspace; continue.
Next action: Inspect the sample README.
Blockers: None yet.
To save your place: ws checkpoint DEMO-1 --status in_progress --next 'Inspect the sample README.'
When finished: ws checkpoint DEMO-1 --status done

$ ws delegate DEMO-1 --role explorer
{
  "binding": {
    "role": "explorer",
    "provider": "codex",
    "family": "luna",
    "model": "gpt-6-luna",
    "effort": "high",
    "executable": "<demo>/bin/codex",
    "model_source": "configured default",
    "model_warning": "Local Codex cache missing, unknown or has no visible family match; keeping configured default. Access is not verified.",
    "headless": [
      "exec",
      "--json",
      "-s",
      "read-only",
      "--ephemeral",
      "--ignore-user-config",
      "--disable",
      "hooks",
      "--disable",
      "apps",
      "--disable",
      "plugins",
      "-c",
      "approval_policy=\"never\"",
      "-m",
      "{model}",
      "-c",
      "model_reasoning_effort={effort_json}",
      "--skip-git-repo-check",
      "-C",
      "{repo}",
      "-"
    ],
    "prepare": [],
    "ready_model": true,
    "model_flag": null,
    "available": true,
    "preference": [
      "codex",
      "claude",
      "ollama",
      "cursor",
      "copilot",
      "gemini",
      "antigravity"
    ],
    "skipped": [],
    "delegation_mode": "read-only",
    "can_run": true,
    "mode_error": "",
    "timeout_seconds": 600,
    "reason": ""
  },
  "brief": "<demo>/workspace/.ws/briefs/DEMO-1-explorer-<id>.md",
  "output": "<demo>/workspace/.ws/briefs/DEMO-1-explorer-<id>.out.md",
  "command": "<demo>/bin/codex exec --json -s read-only --ephemeral --ignore-user-config --disable hooks --disable apps --disable plugins -c 'approval_policy=\"never\"' -m gpt-6-luna -c 'model_reasoning_effort=\"high\"' --skip-git-repo-check -C <demo>/fixture - < <demo>/workspace/.ws/briefs/DEMO-1-explorer-<id>.md > <demo>/workspace/.ws/briefs/DEMO-1-explorer-<id>.out.md"
}

Demo complete: delegate was prepared; no model was called.
```
