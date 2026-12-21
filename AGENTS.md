# AGENTS.md

Instructions for anyone (human or agent) working in `~/.dotfiles-agents`. This directory
registers MCP servers and other resources with the local agent software. Custom
MCP servers each live in their own repo under
[github.com/msetsma](https://github.com/msetsma) and are cloned into `vendor/`.

## The one rule

**When you create or change a resource, update its catalog entry and its row
in the Inventory tables in [`README.md`](README.md).** The catalog is the single
source of truth for everything the agents load: MCP servers (custom *and*
third-party), skills, skill packs, plugins, hooks, instructions, and pi packages; the README
Inventory (one table per kind) is the human index. No catalog entry, no
resource.

Then run `mise run sync` to push the catalog into every
agent. See [README.md](README.md) for the merge-vs-symlink model and
[`mise.toml`](mise.toml), [`bin/skill_sync.py`](bin/skill_sync.py),
[`bin/config_sync.py`](bin/config_sync.py), and [`bin/agentkit/`](bin/agentkit/)
for the sync tools. Don't hand-edit the agent
config files (`~/.claude.json`, `~/.codex/config.toml`, the Claude Desktop
config); edit the catalog instead.

Tag resources that shouldn't reach every machine: `tags = ["work"]` (work
accounts), `["macos"]` (macOS-only apps or tools), `["personal"]` (personal
accounts and data). Each machine picks what it gets with a `[profile]` in its
untracked `catalog/local.toml` (see README "Per-machine profiles"). No profile =
sync everything. The Mac's profile syncs to Claude Code, Claude Desktop and pi,
and skips `personal`. With
`clients = "auto"`, a client counts as present when the parent directory of any
of its configured paths exists, so Claude Code always matches (the parent of
`~/.claude.json` is home).

Servers carry a `[package]` block; `mise run outdated` reports newer
npm/uv/git versions and uncloned server repos, `mise run update` applies them,
refreshes skill packs, and re-syncs. Prefer `ref = "latest"` (float) unless you need a specific
version. A `git` package may list `build` steps (argv lists, `argv[0]` mapped
through `[commands]`) that run after each clone or pull until one succeeds at
the current HEAD; `manager = "manual"` marks a binary or app updated by hand.

Also keep the server repo's own `README.md` (the deep docs) and
`pyproject.toml` `description` in sync: `README.md` at the root is the summary,
the server README is the detail.

## The per-kind switch

The engine syncs ten kinds, listed once in
[`bin/agentsync/kinds.py`](bin/agentsync/kinds.py): `mcp`, `skills`,
`skillpacks`, `plugins` (plugin files linked into a folder), `marketplace`
(Claude Code plugins), `hooks`, `instructions`, `packages`, `serve` (the
LaunchAgents of served servers) and `update` (all of `agent-update`). Every
kind is on unless a machine's untracked `catalog/local.toml` turns it off:

```toml
[kinds]
skills = false
```

With a kind off the engine neither writes nor removes anything of that kind:

- `make sync` skips the kind's block in every client, and so its retirement
  pass. `serve = false` leaves every `local.mcp.*` LaunchAgent as it is.
- The unmanaged report leaves the kind out. A skills folder is only reported
  while `skills` and `skillpacks` are both on, because the report needs both to
  tell a catalog link from a pack copy.
- `update = false` makes `agent-update` check and apply nothing.
  `skillpacks = false` keeps skill packs out of it. Its re-sync runs
  `agent-sync`, which reads the same switch.
- Each skipped block prints one line, `[<client>] <kind>: off in
  catalog/local.toml [kinds]; ...`, so a kind that is off never reads as
  "no changes".

An unknown kind name, or a value that is not `true` or `false`, stops the run
with an error. The catalog is still loaded and checked for a kind that is off,
and a served server still renders as a URL for Claude Code while `serve` is off:
the switch stops the engine acting, it does not change what the catalog says.
When adding a kind, add it to `KINDS` and gate it where it is synced.

## Repo conventions

- **One server = one repo** under github.com/msetsma, self-contained
  (`pyproject.toml`, `README.md`, `src/` or `server.py`, `tests/`). Its catalog
  entry names the repo, and `mise run update` clones it into
  `vendor/<repo>/` (gitignored). Commit server changes in the server repo, not
  here.
- **Python + `uv`.** `requires-python = ">=3.14"`. Run via
  `uv run --directory <dir> ...`, so no global install is needed. (Exception:
  `entra-mcp` is uv-tool-installed because it also ships a daily-use CLI; see
  the launch commands below.)
- **stdio transport by default.** Agents launch the process; nothing listens
  on a port. A server that many sessions should share gets a `[serve]` block
  instead: sync runs it once as a launchd LaunchAgent (`local.mcp.<name>`) on
  `127.0.0.1:<port>` over streamable HTTP, and Claude Code connects to the
  URL (Claude Desktop and Codex keep stdio). The server must
  accept `--transport http --port N`, bind 127.0.0.1 only, and reject any
  request without `Authorization: Bearer $MCP_BEARER_TOKEN`. Ports are
  8101-8199, minus 8181 (qmd). After pulling new server code, run
  `mise run serve:restart`.
- **Read-only by default.** Annotate tools with
  `ToolAnnotations(read_only_hint=True, ...)` so clients can skip confirmation.
  Any write tool must be called out explicitly in the server README.
- **Verify before registering.** Every server needs a way to prove it works
  offline (`test_*.py` / `test_server.py`) before it's wired into an agent.

## Inventory

The resource list lives in one place: the Inventory tables in
[`README.md`](README.md) (MCP servers, skills, hooks, plugins, instructions,
pi packages). Tool-level detail lives in each server repo's `README.md`. Don't
copy either here.

## Skills, skill packs, plugins, hooks, instructions & packages

Alongside servers, the catalog owns six more kinds:

- **Skills**: `catalog/skills/<name>.toml` (definition) plus
  `catalog/skills/<name>/SKILL.md` (content), symlinked into each listed client's
  skills directory. Never hand-edit a client's skills dir; edit the catalog.
- **Skill packs**: `catalog/skillpacks/<name>.toml` with a GitHub `repo`, a branch
  `ref` and `clients`. `mise run sync` copies each pack from a cached git clone;
  `mise run update` (or `mise run skills:update`) refreshes it. Add packs here,
  not with `npx skills add`. pstack comes from `msetsma/pstack-t3` (`dist`),
  never from upstream's plugin.
- **Plugins**: a Claude Code plugin is a `catalog/plugins/<name>.toml` with
  `plugin = "<name>@<marketplace>"` and a `[marketplace]` block; sync merges
  it into `~/.claude/settings.json` and runs `claude plugin install`. Every
  Claude Code plugin comes in this way, never by hand with
  `claude plugin install`. Retire one by listing it under `plugins` in
  `catalog/retired.toml`.
- **Hooks**: `catalog/hooks/<name>.toml`, merged additively into each listed
  client's hook map (Claude Code, Codex). See
  [`catalog/hooks/example-hook.toml`](catalog/hooks/) for the shape.
- **Instructions**: `catalog/instructions/<name>.toml` (definition) plus
  `<name>.md` (content), merged into a marked block in each listed client's
  global instruction file (`~/.claude/CLAUDE.md`, `~/.codex/AGENTS.md`). Only the marked block is rewritten; notes you write
  outside it survive. Instructions are deliberately per-client: each tool's
  vocabulary and agent names differ.

- **Packages** (pi only): `catalog/packages/<name>.toml` with a `source`
  (`npm:` / `git:` / local path) and optional resource filters, merged into
  `~/.pi/agent/settings.json` → `packages`. Add packages here, not with
  `pi install`; sync runs `pi update --extensions` to download them.

The `python-clean` gate is the worked example: two Claude Code hooks over
`bin/clean-python`.

`make agent-check` also lists items installed outside the catalog. Give each one a
catalog entry, retire it, or allow it with a reason in `catalog/external.toml`
(README "Unmanaged items"). A server for a few projects only is added to them in
T3 Code, not to the catalog (README "Project-only servers").

`catalog/clients.toml` declares a `[<client>.<kind>]` block for each kind a
client supports; a kind with no block is skipped for that client, and sync
warns when a catalog item lists such a client. A JSON/JSONC client config that
contains comments is never rewritten: sync warns and prints the entries to
apply by hand.

## Claude Code mods

Mods (hooks-module plugins: panes, bands, status line, toasts, tool-call
guards) keep their source outside this repo, each in its own repo under
github.com/msetsma (the sidebar is
[msetsma/claude-sidebar](https://github.com/msetsma/claude-sidebar)). `mods/`
holds only the `msetsma-mods` marketplace, which lists each mod by GitHub
source. To add one, create the repo, add a
`{"source": "github", "repo": "msetsma/<repo>"}` entry to
`mods/.claude-plugin/marketplace.json`, then add a catalog plugin entry with
`plugin = "<name>@msetsma-mods"` and a `[marketplace]` block of
`source = "directory"`, `path = "${AGENT_HOME}/mods"`, and `make sync`. To work
on a mod, clone it and run `claude --plugin-dir <clone>`. Details in
[`mods/README.md`](mods/README.md).

## Registering a server with the local agents

> The snippets below are a fallback for a machine without this repo; prefer the
> catalog.

Configured clients: **Claude Code**, **Claude Desktop**, **Codex** (MCP), plus
**pi** (packages only).

Always use an **absolute path to `uv`** (the mise shim) in GUI apps;
they don't inherit your shell `PATH`. Replace the command/args with the new
server's entry point.

Launch commands:

```sh
# sharepoint-mcp
/Users/msetsma/.local/share/mise/shims/uv run --directory /Users/msetsma/.dotfiles-agents/vendor/sharepoint-mcp server.py

# teams-browser
/Users/msetsma/.local/share/mise/shims/uv run --directory /Users/msetsma/.dotfiles-agents/vendor/teams-mcp --extra mcp teams-browser-mcp

# notes
/Users/msetsma/.local/share/mise/shims/uv run --directory /Users/msetsma/.dotfiles-agents/vendor/notes-mcp notes-mcp

# entra-mcp (uv-tool binary; see below)
/Users/msetsma/.local/bin/entra-mcp
```

Each path is a clone of the server's repo; `make agent-update` creates it.

`entra-mcp` also ships a daily-use `entra` CLI, so it's an editable uv tool
install. The `build` step in `catalog/mcp/entra-mcp.toml` owns it, and
`make agent-update` runs it after each clone or pull:

```sh
uv tool install --managed-python --reinstall --editable . --with fastmcp   # in vendor/entra-mcp; provides `entra` and `entra-mcp`
```

### Claude Code

User-scope servers land in `~/.claude.json`.

```sh
claude mcp add --scope user sharepoint-mcp -- \
  /Users/msetsma/.local/share/mise/shims/uv run --directory /Users/msetsma/.dotfiles-agents/vendor/sharepoint-mcp server.py
claude mcp list
```

### Claude Desktop

Config: `~/Library/Application Support/Claude/claude_desktop_config.json`.
Include `env.PATH`: the app launches without your shell environment.

```json
"mcpServers": {
  "sharepoint-mcp": {
    "command": "/Users/msetsma/.local/share/mise/shims/uv",
    "args": ["run", "--directory", "/Users/msetsma/.dotfiles-agents/vendor/sharepoint-mcp", "server.py"],
    "env": { "PATH": "/Users/msetsma/.local/share/mise/shims:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin" }
  }
}
```

### Codex

Config: `~/.codex/config.toml`.

```toml
[mcp_servers.sharepoint-mcp]
command = "/Users/msetsma/.local/share/mise/shims/uv"
args = ["run", "--directory", "/Users/msetsma/.dotfiles-agents/vendor/sharepoint-mcp", "server.py"]
```

### teams-browser has its own installer

```sh
uv run --directory ~/.dotfiles-agents/vendor/teams-mcp --extra mcp teams-browser mcp clients
uv run --directory ~/.dotfiles-agents/vendor/teams-mcp --extra mcp teams-browser mcp install claude-desktop
```

It supports `claude-desktop`, `claude-code`, `cursor`, `vscode`, `opencode`.
The `claude-code` / `vscode` / `opencode` targets write **project-local** files
in the current directory, so run it from the project you want, or use the manual
snippets above.

## Adding a new server: checklist

1. Create a repo `msetsma/<repo>` with `pyproject.toml`, `README.md`, entry point, tests.
2. Prove it offline (tests pass) in that repo.
3. Add `catalog/mcp/<name>.toml` with launch args pointing at
   `${AGENT_HOME}/vendor/<repo>` and a package block:
   `[package]`, `manager = "git"`, `repo = "msetsma/<repo>"`,
   `path = "${AGENT_HOME}/vendor/<repo>"`.
4. `mise run update` to clone it into `vendor/<repo>/`.
5. `mise run check`, then `mise run sync`, and confirm it connects
   (`claude mcp list`, or the client's MCP panel).

6. Add a row to the Inventory tables in `README.md`.
7. For anything with secrets or auth, document the one-time login step in the
   server's README.

## Path convention

Everything points at `~/.dotfiles-agents/...`.
