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

Port range: 8101 to 8199. 8181 belongs to `qmd mcp --http` (`local.qmd.notes` on macOS,
`catalog/mcp/qmd.toml` on Windows), so skip it.
`bin/agentkit/mcp.py` validates `[serve]` and fails `mise run check` on a duplicate or
taken port.

### 2. Sync: generate a LaunchAgent per served server

`bin/agentkit/serve.py` manages the jobs. For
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
- `mise run check` prints planned plist changes and does not touch launchd.
- Windows uses scheduled tasks instead: see section 8. On other platforms, skip `[serve]` and keep
  rendering stdio.

### 3. Render: point clients at the URL

In `bin/agentkit/mcp.py`, a served server renders the same way a `kind = "remote"` server
already does, with url `http://127.0.0.1:<port><path>`:

- `r_claude_code`: `{'type': 'http', 'url': ...}`
- `r_codex`: `{'url': ..., 'http_headers': ...}`
- `r_claude_desktop`: check first whether the current Claude Desktop accepts `type: http` in
  `claude_desktop_config.json`. If it does not, keep stdio for Desktop. That costs one extra
  copy per server, which is fine. (Checked on 2026-12-25, version 20.3715: it does not. "MCP servers
  in claude_desktop_config.json need a command, not a URL." It also starts each server twice.)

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
| databricks, apple-mail | proxy or native | Lower priority. Do these after the first batch works. |
| browser (obscura-facade) | native, Windows only | One facade; each MCP session gets its own obscura process, started on its first browser call. See section 8. macOS keeps stdio until someone tests it there. |
| argus | stdio, wrapped by `bin/mcp_share.py`, Windows only | Port 8105. Read-only and keeps no session state, so one copy serves everyone. See section 8. |
| context7 | remote | Hosted at `mcp.context7.com/mcp`, no account needed. The npm package only proxied to it. |
| iMCP, github | keep as is | iMCP is a thin client of the app, github is already remote. |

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
  `Authorization` header in client configs (Claude Code already supports headers
  for remote servers). Servers reject requests without it.

### 6. Rollout

Do one server at a time, starting with teams-browser, then sharepoint-mcp, then notes:

1. Add the server repo's HTTP transport and test it by hand:
   `curl -s -X POST http://127.0.0.1:<port>/mcp -H 'content-type: application/json' -H 'accept: application/json, text/event-stream' -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"t","version":"0"}}}'`
2. Add `[serve]`, run `mise run check`, then `mise run sync`.
3. Verify: `launchctl print gui/$UID/local.mcp.<name>` shows it running, `claude mcp list`
   shows it connected, a new session can call one tool, and `pgrep -fc <name>` returns 1
   (or a small fixed number) no matter how many sessions are open.
4. Kill the process and confirm launchd restarts it and the next tool call still works.

### 7. Repo hygiene

- Tests in `bin/tests/test_config_sync_mcp.py` for: served server renders as http per
  client, plist content (args, env, PATH, port), duplicate port rejected, unserve removes the
  plist.
- Update the AGENTS.md "stdio transport" convention: stdio by default, `[serve]` for servers
  shared over localhost HTTP.
- Update the README MCP Inventory with a column showing the port of each served server.

### 8. Windows

Measured on 2026-12-25, before: 4 client processes had 5 copies each of notes and browser and 3 of
context7, 86 processes in all. The cause was `if platform == 'darwin'` around `[serve]`: Windows
always rendered stdio, and every session starts its own stdio servers.

**Scheduled task, not a service or a Run key.** A normal user can register a logon task for
themselves without admin rights, it runs in their session (git credentials work), and
`IgnoreNew` allows one instance. What Task Scheduler cannot do is set an environment, write a log,
or restart a crashed program promptly, so the task runs `pythonw bin/serve_host.py <job.json>`:

- It has no window, and starts the server with `CREATE_NO_WINDOW`.
- It puts itself in a job object that Windows closes with it, so ending the task ends the server
  and everything the server started.
- It restarts the server after a crash (1 s, doubling to 30 s). The task also has an every-minute
  trigger, which starts nothing while the host runs and brings the host back if it ended.
- It moves a log over 5 MB to `<name>.old.log` while the server runs.
- The job file holds the token. The task's XML does not.

**Launch chain.** `[serve.win32] launch` runs the venv's Python directly. The stdio chain was
mise shim -> mise -> uv -> exe -> python -> python for each copy. `setup` does the `uv sync` that
`uv run` used to do, and only when sync (re)starts the server.

**Sync.** Installing disables the task, stops it, updates it and enables it again, also when the
install fails or is interrupted. A task found disabled counts as a change, so the next sync repairs
one that a killed sync left off. One `config-sync` runs at a time (`config-sync.lock` in the state
folder); a second waits. Sync takes any program on the port for the server, so if another
program holds it, look at the server's log.

**Browser sessions.** obscura has one page and one cookie jar per process, also in its own
`--http` mode (tested: session A saw session B's page and cookies). So the facade keeps one obscura
per MCP session, keyed on the session ID. MCP 2026-07-28 dropped sessions, and Claude Code prefers
it: every request then gets a new ID. The facade answers that version with
`UNSUPPORTED_PROTOCOL_VERSION`, and clients fall back to the handshake with a session ID. Claude
Code does not say goodbye when it exits, so its obscura stays for up to 10 idle minutes. The saved
login state (`state.json`) is one file for all sessions. Each session writes only the cookies it
changed, so one does not undo the login of another.

**notes.** It keeps no session state, so any protocol version works. Its vault lock had three
Windows bugs, fixed in notes-mcp: `os.kill(pid, 0)` sends Ctrl+C there instead of probing, a stale
lock could not be renamed away, and contention raised `PermissionError`. Tools also read a note
before taking the lock and wrote it back after, on every system, which dropped edits made in between;
they now read under the lock.
The shared copy also syncs the vault with GitHub (`NOTES_AUTO_SYNC`): before, it pulled only when an
agent wrote, so a machine where nobody wrote fell behind. A clash shows in `notes_status`.

**qmd.** Nothing served port 8181 on Windows, so each notes search ran the qmd CLI and loaded the
models again: 27 s and 1.8 GB, against 1-2 s from a warm daemon that idles at under 100 MB.

**argus.** `argus.exe --mcp` speaks only stdio and relays to the running app. `bin/mcp_share.py` serves
it: standard library only, so no extra package to pin, and it checks the bearer token. It starts the
relay on the first call and closes it after 10 idle minutes. Argus's relay and app must be the same
version, so one left running across an update would stop answering.

## Expected result

With 5 sessions open, about 2.5 GB less RAM and about 100 fewer processes, and new sessions
start faster because they no longer spawn a dozen servers each.
