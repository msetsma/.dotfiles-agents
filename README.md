<p><img src="docs/icon.png" alt="Dotfiles Agents icon" width="96" /></p>

# Agent configs: MCP servers, skills, plugins, hooks, instructions

[![License: Apache-2.0](https://img.shields.io/github/license/msetsma/.dotfiles-agents?style=flat-square)](https://github.com/msetsma/.dotfiles-agents/blob/main/LICENSE) [![Last commit](https://img.shields.io/github/last-commit/msetsma/.dotfiles-agents?style=flat-square)](https://github.com/msetsma/.dotfiles-agents/commits/main)

This repo sets up my coding agents from one place. Each MCP server, skill,
plugin, hook, and instruction is written down once in
[`catalog/`](catalog/). One command copies all of it into every agent.

---

## Usage

```sh
git clone git@github.com:msetsma/.dotfiles-agents.git ~/.dotfiles-agents
cd ~/.dotfiles-agents
mise trust

mise tasks          # list all tasks
# the server repos are private: clone them with the personal key (see below)
export GIT_SSH_COMMAND="ssh -F /dev/null -i ~/.ssh/id_ed25519_personal -o IdentitiesOnly=yes -o HostName=ssh.github.com -p 443"
mise run update     # clone/update MCP server repos into vendor/, refresh skill packs, and sync
mise run check      # dry-run: show what sync would change
mise run sync       # write the catalog into every agent

# entra-mcp runs as an editable uv tool, which also gives you the `entra` CLI;
# mise run update installs it with the build step in catalog/mcp/entra-mcp.toml
```

My own MCP servers and Claude Code mods each live in their own repo under
[github.com/msetsma](https://github.com/msetsma). Each server's catalog entry
names its repo. `mise run update` clones any missing repo into `vendor/`,
which git ignores. A machine whose profile leaves a server out never clones it.

The repos are private. On this machine, plain `git@github.com` logs in as the
work account. `~/.gitconfig-personal` only works inside a clone that already
exists, so the first `mise run update` needs the personal key in
`GIT_SSH_COMMAND`. After that, pulls pick up the personal key on their own.

## Layout

```
.dotfiles-agents/
├── mise.toml               # task runner (check, sync, outdated, update, githooks, serve:restart)
├── catalog/                # the one place every resource is defined
│   ├── mcp/*.toml          # MCP servers (mine and third-party)
│   ├── skills/<name>.toml  # skills (text in <name>/SKILL.md)
│   ├── skillpacks/*.toml   # whole repos of skills, copied from a cached git clone
│   ├── plugins/<name>.toml # Claude Code plugins
│   ├── hooks/<name>.toml   # Claude Code and Codex hooks
│   ├── settings/<name>.toml # Claude Code settings
│   ├── instructions/*.toml # per-agent prompts (text in <name>.md)
│   ├── clients.toml        # where each agent keeps each kind of resource
│   ├── paths.toml          # command paths and ${VARS} for the Mac
│   ├── external.toml       # reference inventory of items other apps install
│   └── local.toml          # this machine's settings and secrets (not in git)
├── bin/
│   ├── skill_sync.py       # skills and skill packs (over bin/skillsync/ and bin/agentkit/)
│   ├── config_sync.py      # serve, instructions, mcp, hooks and marketplace plugins
│   ├── agentkit/           # shared catalog, context, atomic I/O, ownership record and per-kind modules
│   ├── serve_host.py       # Windows: keeps one shared MCP server running
│   ├── mcp_bridge.py       # Windows: connects Claude Desktop to a shared server
│   ├── mcp_share.py        # Windows: shares a stdio-only MCP server over HTTP
│   ├── agent_update.py     # npm, uv, git vendor repos and databricks updates
│   └── clean-python        # Python quality gate (ruff + ty + pygate)
├── githooks/               # global git hooks: the Python check on commit, then the repo's own hooks
├── mods/                   # the msetsma-mods marketplace: lists each mod's GitHub repo
├── docs/                   # design notes (sync does not read them)
├── mcp/
│   └── databricks-mcp/     # pins the Databricks MCP from ai-dev-kit
└── vendor/                 # not in git; server repos cloned by `mise run update`
    ├── notes-mcp/
    ├── sharepoint-mcp/
    ├── teams-mcp/
    └── entra-mcp/          # also gives you the `entra` CLI
```

## How it works

```mermaid
flowchart LR
  C[catalog/] --> CS[bin/config_sync.py]
  C --> SS[bin/skill_sync.py]
  CS -- merge --> M[MCP, hooks & plugins in shared client configs]
  CS -- block --> I[global AGENTS.md / CLAUDE.md]
  CS -- launchd / Task Scheduler --> L[one shared copy of each served server]
  SS -- symlink / copy --> P[skills/ folders]
```

`mise run sync` runs two small Python tools (`bin/skill_sync.py` and
`bin/config_sync.py`) that read the catalog and write into each agent in one of
four ways, recording what they wrote in `~/.local/state/dotfiles-agents/`
(`skills-owned.json` and `config-owned.json`) so removed or profile-excluded
entries are cleaned up without touching hand-made entries:

| Way         | Used for           | What it does                                                       |
|-------------|--------------------|--------------------------------------------------------------------|
| **merge**   | MCP servers, hooks, settings, Claude Code plugins | Rewrites only the entries owned by the catalog. Hand-made entries and Codex `tools` approvals stay untouched. |
| **symlink** | skills             | Links each catalog skill into the agent's folder.                  |
| **copy**    | skill packs        | Clones each pack once into the state cache and copies its skills into each client (Antigravity skips linked skills). |
| **block**   | instructions       | Replaces one marked section of the agent's global file.            |

`catalog/clients.toml` has one `[<client>.<kind>]` block for each kind an agent
supports. Sync skips a kind with no block, and warns if a catalog item lists an
agent that can't take it. Sync never rewrites a JSON or JSONC config that has
comments in it, and never logs rendered entries or tokens.

## Clients

| Client         | Kind         | Location                                                          | Handling |
|----------------|--------------|-------------------------------------------------------------------|----------|
| Claude Code    | mcp          | `~/.claude.json` → `mcpServers`                                   | merge    |
| Claude Code    | skills       | `~/.claude/skills/`                                               | symlink  |
| Claude Code    | skill packs  | `~/.claude/skills/`                                               | install  |
| Claude Code    | plugins      | `~/.claude/settings.json` → `enabledPlugins` + `extraKnownMarketplaces` + `pluginConfigs` | merge    |
| Claude Code    | hooks        | `~/.claude/settings.json` → `hooks`                               | merge    |
| Claude Code    | settings     | `~/.claude/settings.json` → the keys the catalog sets             | merge    |
| Claude Code    | instructions | `~/.claude/CLAUDE.md`                                             | block    |
| Claude Desktop | mcp          | `~/Library/Application Support/Claude/claude_desktop_config.json` | merge    |
| Codex          | mcp          | `~/.codex/config.toml` → `[mcp_servers]`                          | merge    |
| Codex          | skill packs  | `~/.agents/skills/`                                               | install  |
| Codex          | hooks        | `~/.codex/hooks.json` → `hooks`                                   | merge    |
| Codex          | instructions | `~/.codex/AGENTS.md`                                              | block    |
| Antigravity    | mcp          | `~/.gemini/config/mcp_config.json` → `mcpServers`                 | merge    |
| Antigravity    | skill packs  | `~/.gemini/config/skills/`                                        | install  |


## Resource kinds

```
catalog/skills/<name>.toml       # + <name>/SKILL.md
catalog/skillpacks/<name>.toml   # a GitHub repo and branch full of skills
catalog/plugins/<name>.toml      # a [marketplace] block + plugin id
catalog/hooks/<name>.toml        # event + matcher + command
catalog/settings/<name>.toml     # keys for a client's settings file
catalog/instructions/<name>.toml # + <name>.md
```

- **Skills** are linked one by one.
- **Skill packs** name a GitHub `repo` and a branch (`ref`) that holds many
  skills. `mise run outdated` compares a temporary clone against the client
  folders. `mise run update` refreshes the cache and applies the changes.
- **Claude Code plugins** need `plugin = "<name>@<marketplace>"` and a
  `[marketplace]` block. The block is `source = "github"` with `repo`, `"git"`
  with `url`, or `"directory"` with `path`. Sync turns the plugin on, adds its
  marketplace to `~/.claude/settings.json`, and runs `claude plugin install`.
  - An `[options]` table becomes the plugin's settings (what `/config` edits).
    If you change a setting in `/config`, copy it back into the TOML.
  - An `order` number puts the plugin first in `enabledPlugins`, lowest number
    first. Claude Code stacks mods in that order.
  - Install plugins here, never with `claude plugin install`.
- **Hooks** are added next to any hooks you already have.
- **Settings** set top-level keys in Claude Code's `settings.json` from a
  `[values]` table. Every other key stays as it is.
- **Instructions** are written per agent (Claude Code, Codex) inside a
  `<!-- dotfiles-agents:begin/end -->` block.
`hooks/example-hook.toml` is a template to copy.

## Removing things

Delete the item's catalog entry, then run `mise run sync` on each machine. Each
machine has a record of what sync wrote there, so sync takes out whatever the
catalog no longer has:

- MCP servers, hooks and settings are taken out of each agent's config.
- Skill symlinks and skill pack copies are deleted.
- Claude Code plugins are turned off and uninstalled. If no other plugin uses
  that plugin's marketplace, sync removes the marketplace too.

Sync never removes anything it didn't write: entries, plugins or hooks added by
hand or by another app, pi extensions and Codex plugins. Remove those by hand.

## Unmanaged items

Sync tracks its own writes. It leaves unrelated items alone. The historical
inventory in `catalog/external.toml` is for reference only.

## Project-only servers

The catalog is global, so a server needed by only a few projects doesn't go
there. Add it to those projects in T3 Code instead, and T3 passes it to every
agent in their threads.

`solidcraft` works this way, on the CAD projects of the Windows machine. Don't
run `solidcraft-cli mcp setup`: it writes global entries, which sync leaves
alone.

To add it, ask the agent in a thread of the project: "Add SolidCraft to this T3
project, as the README of `~/.dotfiles-agents` describes." The agent calls
`t3_mcp_server_update` with:

```json
{
  "command": "C:/Program Files/SolidCraft/solidcraft-cli.exe",
  "args": ["mcp", "--connect", "127.0.0.1:27878", "--allow-path", "<project folder>"]
}
```

New threads of the project get the tools. The tools control the app, so start
it first with `solidcraft --control 27878`. To use it from plain `claude` in a
terminal, run this in the project folder:

```sh
claude mcp add --scope local solidcraft -- "C:/Program Files/SolidCraft/solidcraft-cli.exe" mcp --connect 127.0.0.1:27878 --allow-path "<project folder>"
```

## Shared servers

Normally, every agent session starts its own copy of every local MCP server.
A server with a `[serve]` block runs once instead, and every session shares it:

```toml
[serve]
platforms = ["darwin", "win32"]                   # default: ["darwin"]
port = 8103                                       # 8101-8199, unique, not 8181 (qmd)
args = ["--transport", "http", "--port", "8103"]  # added to the launch args
# path = "/mcp"                                   # default
# clients = ["claude-code"]                       # default: the server's clients

[serve.win32]                                     # needed to serve on Windows
cwd    = "${AGENT_HOME}/vendor/notes-mcp"
launch = ["${AGENT_HOME}/vendor/notes-mcp/.venv/Scripts/python.exe", "-m", "notes_mcp.server"]
setup  = [["uv", "sync", "--frozen", "--quiet", "--directory", "${AGENT_HOME}/vendor/notes-mcp"]]
```

`launch` starts the server without the mise and uv launchers (default: the
`[launch]` command). `setup` runs before each start that sync makes.

`mise run sync` starts new and changed servers, waits until they answer, and
then points the clients at them. It leaves an unchanged server running, and
stops one whose `[serve]` is gone. `mise run check` only shows the plan.

| | macOS | Windows |
|---|---|---|
| Runs as | LaunchAgent `local.mcp.<name>` | Scheduled task `\agentkit\<name>`, which runs the hidden [`bin/serve_host.py`](bin/serve_host.py) |
| Starts | At login | At logon. It checks again every minute and does nothing while a copy runs |
| After a crash | launchd restarts it | The host restarts it in about 1 s (up to 30 s if it keeps crashing). If the host itself ends, the task is back within a minute |
| Claude Code, Codex, Antigravity | Connect to `http://127.0.0.1:<port>/mcp` | Same |
| Claude Desktop | Starts its own copy | Starts [`bin/mcp_bridge.py`](bin/mcp_bridge.py), a small process that only connects |
| Files | `~/Library/LaunchAgents/` | `~/.local/state/dotfiles-agents/serve/` |
| Status | `launchctl print gui/$UID/local.mcp.<name>` | `schtasks /Query /TN \agentkit\<name>` |

A program that only speaks stdio, like Argus, is put on its port by
[`bin/mcp_share.py`](bin/mcp_share.py), which checks the token and passes every
session's calls to one copy. See [`catalog/mcp/argus.toml`](catalog/mcp/argus.toml). Use it only for
servers that keep no session state.

Claude Desktop needs the bridge because it accepts only servers it launches
itself. No client starts its own copy when a shared server is down: Claude Code,
Codex and Antigravity report it as not connected, and the bridge waits up to a
minute.

Logs are in `~/.cache/mcp/`. After you pull new server code, run
`mise run serve:restart`, or the old code keeps running. To stop one on Windows,
disable its task first (`schtasks /Change /TN \agentkit\<name> /DISABLE`, then
`schtasks /End /TN \agentkit\<name>`).

The token is `MCP_SERVE_TOKEN` under `[vars]` in `catalog/local.toml`, one per
machine. Sync hands it to each server as `MCP_BEARER_TOKEN`, and the server
rejects any request without it (401). The server must support
`--transport http --port N`. Windows also needs `SERVE_PYTHON` there, the
`pythonw.exe` that runs the host and the bridge.

## Inventory

Everything this repo manages, one table per kind. Every catalog entry has a row
here.

### MCP servers

- **custom** means I wrote it. Its code is in its own repo under
  github.com/msetsma, cloned into `vendor/`.
- **external** means someone else wrote it (npx, uv tool, app or git source).
- **Port** means the server is [shared](#shared-servers).

Short command names like `uv`, `npx` and `entra-mcp` are looked up in
`[commands]` in `catalog/paths.toml` and `catalog/local.toml`.

<details>
<summary>Show the table</summary>

| Server                                       | Origin   | Launch                                                                  | Clients                                      | Port |
|----------------------------------------------|----------|-------------------------------------------------------------------------|----------------------------------------------|------|
| [`sharepoint-mcp`](https://github.com/msetsma/sharepoint-mcp) | custom   | `uv run --directory ~/.dotfiles-agents/vendor/sharepoint-mcp server.py` | Claude Code, Claude Desktop        | 8102 (macOS) |
| [`notes`](https://github.com/msetsma/notes-mcp) | custom   | `uv run --directory ~/.dotfiles-agents/vendor/notes-mcp notes-mcp`      | Claude Code, Claude Desktop, Codex, Antigravity | 8103 (macOS, Windows) |
| [`teams-browser`](https://github.com/msetsma/teams-mcp) | custom   | `uv run --directory ~/.dotfiles-agents/vendor/teams-mcp --extra mcp teams-browser-mcp` | Claude Code, Claude Desktop        | 8101 (macOS) |
| [`entra-mcp`](https://github.com/msetsma/entra-mcp) | custom   | `entra-mcp` (uv tool)                                                   | Claude Code, Claude Desktop, Codex |      |
| [`browser`](https://github.com/msetsma/obscura-facade) | custom   | `uv run --directory ~/.dotfiles-agents/vendor/obscura-facade obscura-facade --stealth --allow-private-network --obscura-path ${OBSCURA}` (wraps the obscura binary, which is not registered itself) | Claude Code, Claude Desktop, Codex, Antigravity | 8104 (Windows) |
| `apple-mail`                                 | external | `apple-mail-mcp` (uv tool)                                              | Claude Code, Claude Desktop        |      |
| `databricks`                                 | external | `uv run --quiet --project ~/.dotfiles-agents/mcp/databricks-mcp databricks-mcp` | Claude Code, Claude Desktop, Codex |      |
| `azure`                                      | external | `npx @azure/mcp@latest server start`                                    | Claude Code, Claude Desktop        |      |
| `azure-devops`                               | external | `npx @azure-devops/mcp@latest ${ADO_ORG} -a azcli`                      | Claude Code, Claude Desktop        |      |
| `github`                                     | external | remote `api.githubcopilot.com/mcp/`                                     | Claude Code                        |      |
| `context7`                                   | external | remote `mcp.context7.com/mcp`                                           | Claude Code, Codex, Antigravity |      |
| `tldraw`                                     | external | remote `mcp.tldraw.com/mcp` (OAuth sign-in)                             | Claude Code, Codex, Antigravity |      |
| `argus`                                      | external | `C:\Program Files\Argus\argus.exe --mcp` (Windows app), shared through [`bin/mcp_share.py`](bin/mcp_share.py) | Claude Code, Claude Desktop, Codex, Antigravity | 8105 (Windows) |
| `qmd`                                        | external | `qmd mcp` (mise)                                                        | none: `notes` searches through it            | 8181 (Windows) |

</details>

### Skills

| Skill | Clients | Tags | What it does |
|---|---|---|---|
| `github-glowup` | Claude Code | | **Needs work.** Reviews a GitHub repo and suggests or makes small improvements: README layout, badges, `.github/` files and automation, repo settings, signed commits |
| `argus-diagnostics` | Claude Code | `personal` | Finds out why the Windows PC was slow from Argus task manager history: when CPU was heavy, which programs ran, and what the agents were doing. Asks Argus's read-only MCP server first (needs **Settings > AI access** on), then reads a copy of the history files (needs `cargo`) |
| `watch-capture` | Claude Code | `personal` | Adds or updates a watch in my Obsidian watch collection: exact model number, specs with sources, dated prices, a clean image, and links to brand and movement notes |
| `mstack-mode` | Claude Code | | My working style for T3 Code rounds: a visible thread for each big piece of work, subagents inside it where they help, investigators, independent reviewers, status icons in thread titles, plain reports, and a lighter path for small jobs. Type `/mstack-mode`. Needs the `pstack-t3` pack |
| `t3-project-icons` | Claude Code | | Makes small square icons for T3 Code projects on this and linked machines. Asks about repos, style, model and previews, and can add the icon to `README.md` |
| `mstack-map-roadmap` | Claude Code | | Renders an interactive, left-to-right visual dependency graph of remaining work (features, tasks, milestones, or bugs) showing done prerequisites, ready-to-start items, blocked downstream chains, and optional/gated work |
| `mstack-map-docs` | Claude Code | | Draws an interactive map of how the docs, agent instructions and skills of any repo point to each other, from the real links in the files. Hover a box to see its links. Also finds broken links and docs that nothing points to |
| `mstack-plain-language` | Claude Code | | Writes, rewrites or reviews a document in plain language, so its readers can find what they need, understand it and use it. Rewrites keep the original meaning, and gaps and ambiguities are flagged, not guessed |
| `mstack-model-eval` | Claude Code | | Compares LLMs, or settings of one LLM, on my own work: a scored and costed trial against the current setup, or outputs side by side. Finds the models and settings the environment can reach, agrees what matters, plans, stops for approval before paid calls, then runs, captures and reports. Never changes a default model |

### Skill packs

| Pack | Source | Clients | What it does |
|---|---|---|---|
| `pstack-t3` | [msetsma/pstack-t3](https://github.com/msetsma/pstack-t3) `dist` branch | Claude Code, Codex, Antigravity | pstack packaged for T3 Code: `/poteto-mode`, the principle skills, and the playbooks for delegating, PRs and planning. Run `/setup-pstack` once per machine to write `~/.pstack/models.md` |

### Hooks

| Hook | Clients | Event | What it does |
|---|---|---|---|
| `python-clean` | Claude Code | `PostToolUse` (`Write\|Edit\|MultiEdit`) | Runs `bin/clean-python` on Python an agent writes: fixes and formats it with ruff (unless that would rewrite old code), runs the quick [Python gate](#python-gate) checks, and reports the new problems |
| `python-clean-stop` | Claude Code | `Stop` | Won't let the turn end while Python written this session still fails the full gate (including vulture and ty) |
| `example-hook` | none | `SessionStart` | Template: a hook that does nothing, to copy |

### Settings

| Setting | Agents | What it does |
|---|---|---|
| `no-attribution` | Claude Code | Keeps the Claude line and session link out of commit messages and pull requests |

Codex reads this choice from the OpenAI account, not from a local file.
Antigravity has no known setting for it.

### Instructions

None right now. To add one, create `catalog/instructions/<name>.toml` and
`<name>.md`, and run `mise run sync`.

### Claude Code plugins

| Plugin | Marketplace | What it does |
|---|---|---|
| `style` | [`mods/`](mods/) (msetsma-mods) | Restyles Claude Code from a `/style` pane. Keep it first among mods in `enabledPlugins` |
| `sidebar` | [`mods/`](mods/) (msetsma-mods) | A `/sidebar` pane: usage, cost, git, todos, subagents, MCP servers, tool activity |

Pi packages are managed outside this repo. No pi packages are cataloged.

## Python gate

Tools check Python, not instructions. `bin/clean-python` runs on every Python
file an agent writes (through the `python-clean` hooks). It
also runs on every staged Python file when you commit (through
`githooks/pre-commit`), so code you write by hand gets the same check.

![The Python gate cycle: every edit, end of turn, commit](docs/python-gate.svg)

To redraw the diagram, run this from `docs/`:
`d2 --layout elk --pad 20 python-gate.d2 python-gate.svg`.

**What it checks**

1. **ruff**, with the project's config: a `ruff.toml` or `.ruff.toml` at the git
   root, or `[tool.ruff]` in `pyproject.toml`. With none of those, it uses the
   global config (`~/.config/ruff`, or `%APPDATA%\ruff` on Windows), which lives
   in the `.dotfiles` repo. The global config requires:
   - type hints on functions (`ANN`) and no `print` (`T20`), except in tests,
     `scripts/` and `bin/`
   - no bare or blind `except` (`E722`, `BLE`), and `raise ... from` (`B904`)
   - `X | None` (`UP045`)
   - limits on function size and argument count (`C901`, `PLR0913`, `PLR0915`, `PLR0917`)
   - no commented-out code (`ERA`)

   `# noqa` comments are ignored.

   The Python version comes from the project's `requires-python`, unless the
   ruff config sets `target-version`.
2. **`bin/python_gate.py`** (code in `bin/pygate/`) checks what ruff can't:

   | Code | Check |
   |---|---|
   | `GATE001` | File longer than 800 lines |
   | `GATE002` | `@dataclass` without `frozen=True`. Mark one you mean with `# gate: mutable: <why>` |
   | `GATE003` | Dead code. vulture scans the whole git project, without tests, for functions, methods, classes, properties and module constants nothing uses. These count as used: decorated functions, overrides of imported base classes, `pyproject.toml` entry points, `pytest_*` hooks, and files like `conf.py`, settings and migrations. List anything else a framework calls in `vulture_whitelist.py` |
   | `GATE004` | Type errors from ty, run from the package folder so it finds the package's `.venv` (unresolved imports are ignored) |
   | `GATE005` | Comments that silence the type checker (`# type: ignore`, `# ty: ignore`, `# pyright: ignore`) |
   | `GATE006` | A broad `except` (or `suppress(Exception)`) that doesn't re-raise. Mark one you mean with `# gate: catch-all: <why>` |
   | `GATE007` | Not formatted (only checked at commit) |

   vulture and ty come from your PATH or `uvx`. The gate needs Python 3.14 or
   newer (through uv). If a tool or Python is missing, or the gate crashes, it
   skips these checks with a warning. It never blocks you for that.

**Only new problems count.** The gate compares the file with its last committed
version (git HEAD), so editing an old file doesn't make you fix all of it:

- ruff and the quick checks run on both versions. A problem counts as new if the
  file has more copies of it than HEAD had. So removing the last use of an
  import still reports the now-unused import.
- `GATE001` only fires when a file crosses 800 lines, not when it was already over.
- Line numbers and counts in messages are ignored when comparing. Moving old
  code, or growing a function that was already too long, is not reported.
- vulture and ty problems only count on lines changed since HEAD.
- A file renamed with `git mv` is compared with its old path.
- A file with no committed version (new, untracked, or outside git) must be
  fully clean.

**When it runs**

- **After each edit:** fixes and formats the file, then runs the quick checks
  (ruff, `GATE001`, `GATE002`, `GATE005`, `GATE006`). This takes under a
  second. It only auto-fixes when that won't rewrite old code: `ruff check --fix`
  runs when HEAD's version had no ruff problems, and `ruff format` runs when
  HEAD's version was already formatted. A file that doesn't parse is left alone,
  and the syntax error is reported.
- **At the end of a turn:** the Stop hook adds `GATE003` (vulture) and
  `GATE004` (ty), which read the whole project. It checks every file the edit
  hook saw, plus every changed Python file in the repo modified since the
  session started (edits made through the shell never reach the edit hook).
- **At commit** (`clean-python --staged`): nothing is rewritten. An unformatted
  file fails (`GATE007`, with the same rule for old code). A staged file with
  more unstaged changes is refused, because the check reads the working copy.
  `git commit --no-verify` skips the check when you really need to.

Install the commit hook once per machine with `mise run githooks`. It sets the
global `core.hooksPath` to `githooks/`. Every other hook there passes through to
the repo's own `.git/hooks/<name>`, so tools like pre-commit and git-lfs keep
working. A repo with its own `core.hooksPath` skips the global hooks.

## Secrets

**No secrets live in this repo.** `github` uses `${GITHUB_TOKEN}`. Values for
one machine live in `catalog/local.toml`, which git ignores. See
`catalog/local.toml.example`.

## Per-machine profiles

Each machine can have a `[profile]` in its `catalog/local.toml` to pick what it
gets. With no profile, everything in the catalog goes to every agent.

The Mac's profile syncs only to Claude Code and Claude Desktop, and skips
`personal` items:

```toml
[profile]
clients      = ["claude-code", "claude-desktop", "pi"]
exclude_tags = ["personal"]
```

A Windows machine might use more of the options:

```toml
[profile]
clients      = ["claude-code", "claude-desktop"]   # or "auto"
exclude_tags = ["work", "macos"]
exclude      = ["databricks"]                      # by name, any kind

[commands]
npx = ["cmd", "/c", "npx"]                         # a list = command + extra args

[clients.claude-desktop.mcp]                       # changes catalog/clients.toml
path        = "~/AppData/Roaming/Claude/claude_desktop_config.json"
inject_path = ""

[mcp.notes]                                        # changes catalog/mcp/notes.toml
clients = ["claude-code", "claude-desktop"]
```

Catalog entries carry `tags`:

| Tag | Entries |
|---|---|
| `work` | azure, azure-devops, databricks, entra-mcp, teams-browser, sharepoint-mcp |
| `macos` | apple-mail |
| `personal` | watch-capture |

What happens to an item a profile leaves out:

- Once a kind is managed by `bin/skill_sync.py` or `bin/config_sync.py`, its
  ownership record tracks every item it wrote, so an item removed from the
  catalog or excluded by the profile is removed cleanly on the next sync.
  Hand-made entries are never touched.

Sync runs all supported kinds by default. Older local handoff flags are ignored.
The optional `[kinds]` setting `update = false` disables package checks and
installs. Skill refresh and config sync are separate tasks.

`clients = "auto"` keeps each agent in `catalog/clients.toml` whose config

folder exists (it checks the parent folder of each configured `path`). Claude
Code always counts, because the parent of `~/.claude.json` is your home folder.
The code is in [`bin/agentkit/source.py`](bin/agentkit/source.py), and the full
example is in `catalog/local.toml.example`.

`${AGENT_HOME}` and other `~` paths use forward slashes on Windows too, because
they end up in bash hook commands.

On Windows: install uv (`irm https://astral.sh/uv/install.ps1 | iex`), turn on
Developer Mode (for skill symlinks), set `MCP_SERVE_TOKEN` and
`SERVE_PYTHON` in `catalog/local.toml` ([shared servers](#shared-servers)), and run
`mise run sync`. Claude Code
runs the `python-clean` hooks through Git Bash. ruff's global config is in
`%APPDATA%\ruff\ruff.toml` there, and `bin/clean-python` reads it too.

## Keeping up to date

Servers have a `[package]` block. npm launch args use a `{{package}}`
placeholder that sync fills in.

```sh
mise run outdated   # show what has updates
mise run update     # apply package updates, refresh skill packs, then sync
```

| manager      | How it updates                                                    |
|--------------|-------------------------------------------------------------------|
| `npm`        | Bumps the pinned `ref`. Floating tags like `@latest` are left alone. |
| `uv-tool`    | `uv tool upgrade <tool>`                                          |
| `uv-project` | Bumps the pinned git tag and re-locks                             |
| `git`        | `git pull --ff-only`. Clones the `repo` into `path` if missing. A repo pinned to a tag or with no upstream is reported as manual. |
| `skills`     | Skill packs: fetched by `mise run skills:update` into the state cache and copied into each client |
| `source`     | Always current (runs from a working copy)                         |
| `manual`     | A binary or app you update by hand. Not tracked (`name` can label it). |
| `remote`     | A hosted server. Nothing to do.                                   |

A `git` package can list `build` steps, run in `path` after each clone or pull,
for example `build = [["npm", "ci"], ["npm", "run", "build"]]`. The first word
of each step goes through `[commands]`, so `local.toml` can point `npm` at a
specific Node. A build that works saves HEAD in `.git/agent-update-build`. Until
that matches the current HEAD, the report shows `(build pending)` and
`mise run update` tries the build again.

Other report messages:

- `fetch failed: ...`: the remote couldn't be reached.
- `(not checked: --no-fetch)`
- `on <branch>, not <default>`: the clone isn't on its default branch.
- `manual (not tracked)`

## Adding or changing a resource

1. **Server:** add or edit `catalog/mcp/<name>.toml`. Set `clients = [...]`, and
   add `tags = ["work"]` or `["macos"]` if it shouldn't go to every machine. For
   my own server, make its repo under github.com/msetsma, point `[package]` at
   it (`manager = "git"`, `repo`, `path = "${AGENT_HOME}/vendor/<repo>"`), and
   run `mise run update` to clone it.
2. **Skill:** add `catalog/skills/<name>.toml` and
   `catalog/skills/<name>/SKILL.md`. Tag it `macos` if it needs Mac-only tools.
3. **Skill pack:** add `catalog/skillpacks/<name>.toml` (`repo`, `ref`,
   `clients`). Don't run `npx skills add` yourself.
4. **Hook or setting:** add `catalog/hooks/<name>.toml` or
   `catalog/settings/<name>.toml`.
5. **Plugin:** add `catalog/plugins/<name>.toml` with `plugin` and a
   `[marketplace]` block for Claude Code.
6. **Instruction:** add `catalog/instructions/<name>.toml` and `<name>.md`.
7. **Removing something:** delete its catalog entry ([details](#removing-things)).
8. Run `mise run check`, then `mise run sync`.
9. Add, update or delete its row in the [Inventory](#inventory). Every server,
   skill, skill pack, plugin, hook, setting, and instruction has one.
