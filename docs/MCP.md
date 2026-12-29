# MCP protocol compatibility

Run `python3 mcp/server.py --root /path/to/workspace` over newline-delimited stdio. Only protocol messages go to stdout. CLI and MCP share the same task files, path checks and write safeguards.

Registering the MCP server alone does not set up a repository: follow the [Quick start](../README.md#quick-start), check the brief, and verify it in a new session.

| Era | Connection | Result behavior |
|---|---|---|
| 2025-11-25, 2025-06-18 | `initialize`, then ordinary requests; notifications receive no reply | Legacy envelopes and `ping`; unknown proposed versions negotiate 2025-11-25 |
| 2026-07-28 | No initialize; metadata on **every** request; optional `server/discover` | `resultType: complete`; cacheable discovery/list/resource reads use `ttlMs: 0`, `cacheScope: private` |

Modern example (a fresh process can also call a tool directly):

```json
{"jsonrpc":"2.0","id":1,"method":"server/discover","params":{"_meta":{"io.modelcontextprotocol/protocolVersion":"2026-07-28","io.modelcontextprotocol/clientCapabilities":{}}}}
```

Missing/malformed metadata is rejected before tool dispatch. An unsupported modern version returns `-32022` with `data.requested` and `data.supported`; old versions inside modern metadata must use legacy initialize instead. Modern requests never inherit metadata from a prior request. Modern `ping` and legacy subscription methods are unavailable, and missing resources use `-32602` (legacy `-32002`). No subscriptions, client-input capabilities, HTTP or OAuth are advertised. `ws doctor --mcp` remains a legacy compatibility check.

Proof on 2026-10-11: seven protocol tests use real stdio subprocesses, including cross-era writes/reads and rejected metadata leaving records unchanged. The already-installed Python MCP SDK **2.3.0**, Python **3.14.7**, connected in auto-discovery, direct-modern and legacy modes; fresh processes recovered a saved decision, and tool/prompt/resource calls validated. [Recorded result](examples/mcp-protocol-proof.json). This is SDK protocol interoperability, **not** a live assistant/model or every client version. No install, credentials or model calls were needed; network connections were denied. Core remains Python 3.9+ standard library only.

Contract sources: [base fields and errors](https://modelcontextprotocol.io/specification/2026-07-28/basic), [discovery](https://modelcontextprotocol.io/specification/2026-07-28/server/discover), [versioning](https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning), [schema](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/schema/2026-07-28/schema.ts). Actual assistant wire versions must be checked separately; an SDK dependency or transport listing is not proof.

## Everyday task tools

Use the server's `tools/list` result as the current input reference. These are the ordinary task tools in a connected workspace.

| Tool | What it does | Required input; common options |
|---|---|---|
| `brief` | Read the short saved task summary, next action and lessons. | None; optional `id`. |
| `find_task` | Find a task by title, branch or ticket. | `ref` |
| `read_task` | Read selected saved sections or a numbered item. | `id`; optional `sections` or `item`. |
| `remember` | Save an explicit user decision. Name the old decision when correcting it. | `text`; optional `task`, `replaces`. |
| `checkpoint` | Save status, next action and notes. | `status`; common options `id`, `next`, `notes`. |

A correction hint is not a replacement. Use `replaces` explicitly and read the saved notes to verify the result.

## Workflows through MCP

Clients without workspace skills can discover `handoff`, `pickup` and `lesson`
with `prompts/list` and retrieve one with `prompts/get` and its `name`. Each
returns the exact shipped skill steps as a user message; no arguments are needed.
Selecting a prompt supplies instructions; it does not execute them.

`resources/list` offers `workspace://brief` and `workspace://tasks/<ID>` for
tasks claimed in this workspace. `resources/read` returns the current brief or
task Markdown, redacted. Released or foreign claims are not task resources.
Clients should list again after claim changes and read again after checkpoints;
subscriptions and change notifications are not advertised.

Protocol contracts: official MCP [prompts specification](https://modelcontextprotocol.io/specification/2025-11-25/server/prompts)
and [resources specification](https://modelcontextprotocol.io/specification/2025-11-25/server/resources).
