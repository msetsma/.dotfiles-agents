# Shared MCP servers: one process per server

## Problem

Every agent session starts its own stdio copy of every MCP server. On 2026-12-08, 5 Claude Code
sessions were running 137 node/python processes using 3.1 GB. teams-browser, sharepoint-mcp and
notes each had 16 processes, and azure, azure-devops and entra each had 7 or 8.

## Goal

Each eligible server runs once, as a launchd LaunchAgent listening on `127.0.0.1:<port>` over
streamable HTTP. The catalog renders clients as `type: http` with that URL, so sessions connect to
the running server instead of spawning their own. The catalog stays the single source of truth,
and nobody hand-edits plists or client configs.

## Design

### 1. Catalog: add a `[serve]` block

A server opts in by adding `[serve]` to its `catalog/mcp/<name>.toml`. Leave `[launch]` alone.
It still describes how to start the process.

```toml
[serve]
port = 8101            # unique, 127.0.0.1 only
mode = "native"        # "native": the server speaks HTTP itself
                       # "proxy": wrap the [launch] stdio command in a stdio->HTTP bridge
args = ["--transport", "http", "--port", "8101"]   # native only: appended to [launch].args
path = "/mcp"          # default "/mcp"
```

Port range: 8101 to 8199. 8181 is taken by `qmd mcp --http` (`local.qmd.notes`), so skip it.
`bin/agentsync/catalog.py` validates `[serve]` and fails `make agent-check` on a duplicate or
taken port.

### 2. Sync: generate a LaunchAgent per served server

Add `bin/agentsync/serve.py`, wired into `agent_sync.py` the same way as the other kinds. For
each server with `[serve]` that passes the machine profile:

- Write `~/Library/LaunchAgents/local.mcp.<name>.plist`. Copy the shape of the existing
  `local.qmd.notes.plist`: `RunAtLoad`, `KeepAlive`, `ThrottleInterval` 30, logs in
  `~/.cache/mcp/<name>.log` and `.err.log`, and `HOME` plus a full `PATH` in
  `EnvironmentVariables` (launchd starts with an almost empty PATH, so bare `uv`, `npx` and
  `node` fail without it). Merge the server's `[env]` in as well, after `${VAR}` expansion.
- `ProgramArguments`: `[launch].command` + `[launch].args` + `[serve].args` for native.
  For proxy, the bridge command followed by the launch command (see section 4).
- Load it with `launchctl bootstrap gui/$UID <plist>` when new. When it changed,
  `bootout` first, then `bootstrap`. When unchanged, do nothing.
- When `[serve]` is removed or the server is retired, `bootout` and delete the plist.
- `make agent-check` prints planned plist changes and does not touch launchd.
- macOS only. On other platforms, skip `[serve]` and keep rendering stdio.

### 3. Render: point clients at the URL

In `bin/agentsync/mcp.py`, a served server renders the same way a `kind = "remote"` server
already does, with url `http://127.0.0.1:<port><path>`:

- `r_claude_code`: `{'type': 'http', 'url': ...}`
- `r_opencode`: `{'type': 'remote', 'url': ...}`
- `r_codex`: `{'url': ...}`
- `r_claude_desktop`: check first whether the current Claude Desktop accepts `type: http` in
  `claude_desktop_config.json`. If it does not, keep stdio for Desktop. That costs one extra
  copy per server, which is fine.

Let `[serve] clients = [...]` limit which clients get the URL. The rest keep stdio.

### 4. Per-server plan

Check each server with `--help` before choosing a mode. Do not guess flags.

| Server | Mode | Notes |
|---|---|---|
| teams-browser | native | FastMCP. Add an HTTP transport option in the `msetsma/teams-mcp` repo. Confirm Safari sign-in still works from a LaunchAgent (it runs in the GUI session, so it should). SQLite archive: confirm concurrent tool calls are safe (WAL, or one writer during `sync_archive`). |
| sharepoint-mcp | native | FastMCP, change in `msetsma/sharepoint-mcp`. Uses an `az` token, so `HOME` must be set. Writes are on (`SHAREPOINT_ENABLE_WRITES`). See Security. |
| notes | native | Change in `msetsma/notes-mcp`. It makes git commits per write, so check that two sessions writing at once cannot interleave (add a process lock around the snapshot + write + commit sequence if there isn't one). |
| entra-mcp | native | uv tool, change in `msetsma/entra-mcp`. |
| azure | check | `@azure/mcp server start --help` for an HTTP transport. Otherwise proxy. Needs `HOME` for `AzureCliCredential`. |
| azure-devops | check | `@azure-devops/mcp --help`. Otherwise proxy. `-a azcli` needs `HOME`. Replace `npx -y` in the plist with a pinned install so launchd restarts don't hit npm every time. |
| databricks, apple-mail, spotify | proxy or native | Lower priority. Do these after the first batch works. |
| browser (obscura-facade) | keep stdio | Holds one browser and a storage state per session. Sharing it means sessions fight over tabs. |
| iMCP, solidcraft, github | keep as is | iMCP is a thin client of the app, solidcraft is off on this Mac, github is already remote. |

Native servers: in each server repo, add a `--transport {stdio,http}` and `--port` option
(FastMCP: `mcp.run(transport="streamable-http", host="127.0.0.1", port=...)`). Keep stdio
as the default so unserved machines keep working. Commit in the server repo, not here (per
AGENTS.md).

Proxy servers: pick one bridge and pin it in the catalog as a `[package]` (for example
`mcp-proxy` as a uv tool). Confirm its current CLI from its docs before writing the plist
template.

### 5. Security

A localhost port is reachable by any process on the machine, unlike stdio. Before serving
sharepoint-mcp or notes, which can write:

- Bind `127.0.0.1` only, never `0.0.0.0`.
- Require a bearer token. Generate one per machine and store it in the untracked
  `catalog/local.toml`. Have sync inject it into the plist env and render it as an
  `Authorization` header in client configs (opencode and Claude Code already support headers
  for remote servers). Servers reject requests without it.

### 6. Rollout

Do one server at a time, starting with teams-browser, then sharepoint-mcp, then notes:

1. Add the server repo's HTTP transport and test it by hand:
   `curl -s -X POST http://127.0.0.1:<port>/mcp -H 'content-type: application/json' -H 'accept: application/json, text/event-stream' -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"t","version":"0"}}}'`
2. Add `[serve]`, run `make agent-check`, then `make sync`.
3. Verify: `launchctl print gui/$UID/local.mcp.<name>` shows it running, `claude mcp list`
   shows it connected, a new session can call one tool, and `pgrep -fc <name>` returns 1
   (or a small fixed number) no matter how many sessions are open.
4. Kill the process and confirm launchd restarts it and the next tool call still works.

### 7. Repo hygiene

- Tests in `bin/tests/test_agent_sync_engine.py` for: served server renders as http per
  client, plist content (args, env, PATH, port), duplicate port rejected, unserve removes the
  plist.
- Update the AGENTS.md "stdio transport" convention: stdio by default, `[serve]` for servers
  shared over localhost HTTP.
- Update the README MCP Inventory with a column showing the port of each served server.

## Expected result

With 5 sessions open, about 2.5 GB less RAM and about 100 fewer processes, and new sessions
start faster because they no longer spawn a dozen servers each.
