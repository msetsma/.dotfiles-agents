<p><img src="docs/icon.png" alt="Dotfiles Agents icon" width="96" /></p>

# Agent configs: MCP servers, skills, plugins, hooks, instructions & pi packages

[![License: Apache-2.0](https://img.shields.io/github/license/msetsma/.dotfiles-agents?style=flat-square)](https://github.com/msetsma/.dotfiles-agents/blob/main/LICENSE) [![Last commit](https://img.shields.io/github/last-commit/msetsma/.dotfiles-agents?style=flat-square)](https://github.com/msetsma/.dotfiles-agents/commits/main)

This repo sets up my coding agents from one place. Each MCP server, skill,
plugin, hook, instruction and pi package is written down once in
[`catalog/`](catalog/). One command copies all of it into every agent.

---

## Usage

```sh
git clone git@github.com:msetsma/.dotfiles-agents.git
cd .dotfiles-agents

make               # list the commands (same as `make help`)
# the server repos are private: clone them with the personal key (see below)
export GIT_SSH_COMMAND="ssh -F /dev/null -i ~/.ssh/id_ed25519_personal -o IdentitiesOnly=yes -o HostName=ssh.github.com -p 443"
make agent-update  # clone my MCP server repos into vendor/
make agent-check   # show what sync would change, and what is installed outside the catalog
make sync          # write the catalog into every agent

# entra-mcp runs as an editable uv tool, which also gives you the `entra` CLI;
# agent-update installs it with the build step in catalog/mcp/entra-mcp.toml
```

My own MCP servers and Claude Code mods each live in their own repo under
[github.com/msetsma](https://github.com/msetsma). Each server's catalog entry
names its repo. `make agent-update` clones any missing repo into `vendor/`,
which git ignores. A machine whose profile leaves a server out never clones it.

The repos are private. On this machine, plain `git@github.com` logs in as the
work account. `~/.gitconfig-personal` only works inside a clone that already
exists, so the first `make agent-update` needs the personal key in
`GIT_SSH_COMMAND`. After that, pulls pick up the personal key on their own.

## Layout

```
.dotfiles-agents/
├── catalog/                # the one place every resource is defined
│   ├── mcp/*.toml          # MCP servers (mine and third-party)
│   ├── skills/<name>.toml  # skills (text in <name>/SKILL.md)
│   ├── skillpacks/*.toml   # whole repos of skills, installed with `npx skills`
│   ├── plugins/<name>.toml # Claude Code plugins
│   ├── hooks/<name>.toml   # Claude Code and Codex hooks
│   ├── instructions/*.toml # per-agent prompts (text in <name>.md)
│   ├── packages/*.toml     # pi packages (folder made with the first one)
│   ├── clients.toml        # where each agent keeps each kind of resource
│   ├── paths.toml          # command paths and ${VARS} for the Mac
│   ├── external.toml       # items other apps install, which sync should not report
│   ├── local.toml          # this machine's settings and secrets (not in git)
│   └── retired.toml        # resources sync removes from every agent
├── bin/                    # agent-sync, agent-update, clean-python (+ python_gate.py)
│   ├── agent_sync.py       # sync entry point (agent-sync runs it)
│   └── agentsync/          # sync code: one module per resource kind, plus common.py
├── githooks/               # global git hooks: the Python check on commit, then the repo's own hooks
├── mods/                   # the msetsma-mods marketplace: lists each mod's GitHub repo
├── docs/                   # design notes (sync does not read them)
├── mcp/
│   └── databricks-mcp/     # pins the Databricks MCP from ai-dev-kit
└── vendor/                 # not in git; server repos cloned by `make agent-update`
    ├── notes-mcp/
    ├── sharepoint-mcp/
    ├── teams-mcp/
    └── entra-mcp/          # also gives you the `entra` CLI
```

## How it works

```mermaid
flowchart LR
  C[catalog/] --> S[bin/agent-sync]
  S -- merge --> M[MCP + hooks in shared client configs]
  S -- symlink --> P[skills/ and plugins/ dirs]
  S -- block --> I[global AGENTS.md / CLAUDE.md]
```

`bin/agent-sync` reads the catalog and writes it into each agent in one of four
ways:

| Way         | Used for           | What it does                                                       |
|-------------|--------------------|--------------------------------------------------------------------|
| **merge**   | MCP servers, hooks, pi packages, Claude Code plugins | Rewrites only the part of the file sync owns. The rest of the file stays as it is. |
| **symlink** | skills             | Links each item into the agent's folder.                           |
| **block**   | instructions       | Replaces one marked section of the agent's global file.           |
| **install** | skill packs        | Runs `npx skills add --copy` for an agent that is missing any of the pack's skills. |

`catalog/clients.toml` has one `[<client>.<kind>]` block for each kind an agent
supports. Sync skips a kind with no block, and warns if a catalog item lists an
agent that can't take it. Sync never rewrites a JSON or JSONC config that has
comments in it. It prints the entries for you to add by hand instead.

## Clients

| Client         | Kind         | Location                                                          | Handling |
|----------------|--------------|-------------------------------------------------------------------|----------|
| Claude Code    | mcp          | `~/.claude.json` → `mcpServers`                                   | merge    |
| Claude Code    | skills       | `~/.claude/skills/`                                               | symlink  |
| Claude Code    | skill packs  | `~/.claude/skills/`                                               | install  |
| Claude Code    | plugins      | `~/.claude/settings.json` → `enabledPlugins` + `extraKnownMarketplaces` + `pluginConfigs` | merge    |
| Claude Code    | hooks        | `~/.claude/settings.json` → `hooks`                               | merge    |
| Claude Code    | instructions | `~/.claude/CLAUDE.md`                                             | block    |
| Claude Desktop | mcp          | `~/Library/Application Support/Claude/claude_desktop_config.json` | merge    |
| Codex          | mcp          | `~/.codex/config.toml` → `[mcp_servers]`                          | merge    |
| Codex          | skill packs  | `~/.agents/skills/`                                               | install  |
| Codex          | hooks        | `~/.codex/hooks.json` → `hooks`                                   | merge    |
| Codex          | instructions | `~/.codex/AGENTS.md`                                              | block    |
| Antigravity    | skill packs  | `~/.gemini/config/skills/`                                        | install  |
| pi             | packages     | `~/.pi/agent/settings.json` → `packages`                          | merge    |


## Resource kinds

```
catalog/skills/<name>.toml       # + <name>/SKILL.md
catalog/skillpacks/<name>.toml   # a GitHub repo and branch full of skills
catalog/plugins/<name>.toml      # a [marketplace] block + plugin id
catalog/hooks/<name>.toml        # event + matcher + command
catalog/instructions/<name>.toml # + <name>.md
catalog/packages/<name>.toml     # source + optional resource filters
```

- **Skills** are linked one by one.
- **Skill packs** name a GitHub `repo` and a branch (`ref`) that holds many
  skills. Sync installs the pack for any listed agent that is missing one of its
  skills. It never touches a pack that is complete. `make agent-update` compares
  the installed skills with the branch. If they differ, it reinstalls the pack
  and removes skills the branch dropped. The `skills` CLI keeps a record in
  `~/.agents/.skill-lock.json`. Leave that file alone.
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
- **Instructions** are written per agent (Claude Code, Codex) inside a
  `<!-- dotfiles-agents:begin/end -->` block.
- **pi packages** are matched by source, without the `@version`, so packages you
  `pi install` by hand stay put. Optional `extensions`, `skills`, `prompts` and
  `themes` lists filter what pi loads. Sync runs `pi update --extensions` when a
  package is added or changed. Changes made with `pi config` get overwritten on
  the next sync, so copy them into the TOML.

`hooks/example-hook.toml` is a template to copy.

## Removing things

Add the name to `catalog/retired.toml`. For a hook, add its command. For a pi
package, add its source. On every machine, sync then removes it:

- MCP servers and hooks are taken out of each agent's config.
- Skill symlinks are deleted.
- Claude Code plugins are turned off and uninstalled. If no other plugin uses
  that plugin's marketplace, sync removes the marketplace too.

Sync does not delete skill folders it didn't make, pi extensions or Codex
plugins. Remove those by hand.

## Unmanaged items

`make agent-check` ends with a list of things installed in an agent that don't
come from the catalog: MCP servers, skills, plugins, marketplaces, hooks, pi
packages and pi extensions. `make sync` only prints how many there are. Sync
never removes these by itself. For each one, pick one:

- **Manage it:** add a catalog entry.
- **Remove it:** see [Removing things](#removing-things).
- **Allow it:** add an `[[allow]]` table with a `reason` to
  [`catalog/external.toml`](catalog/external.toml). If it only applies to one
  machine, put it in that machine's `catalog/local.toml`.

## Project-only servers

The catalog is global, so a server needed by only a few projects doesn't go
there. Add it to those projects in T3 Code instead, and T3 passes it to every
agent in their threads.

`solidcraft` works this way, on the CAD projects of the Windows machine. It is
listed in `retired.toml`, so sync removes the global entries that
`solidcraft-cli mcp setup` writes.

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
On macOS, a server with a `[serve]` block runs once, and every session shares it:

```toml
[serve]
port = 8103                                       # 8101-8199, unique, not 8181 (qmd)
args = ["--transport", "http", "--port", "8103"]  # added to the [launch] args
# path = "/mcp"                                   # default
# clients = ["claude-code"]                       # default: the server's clients
```

What `make sync` does for it:

1. Writes `~/Library/LaunchAgents/local.mcp.<name>.plist` (only you can read
   it; logs go to `~/.cache/mcp/`) and starts it with `launchctl bootstrap`.
2. Points Claude Code at `http://127.0.0.1:<port>/mcp`, with an
   `Authorization: Bearer` header.
3. Reloads the plist when it changes. Removing `[serve]` stops it and deletes it.

Claude Desktop ignores URL entries, and the Codex merge skips remote servers, so
both still start their own copy. `make agent-check` only shows the plan.

The token is `MCP_SERVE_TOKEN` under `[vars]` in `catalog/local.toml`, one per
machine. Sync hands it to each server as `MCP_BEARER_TOKEN`, and the server
rejects any request without it (401). The server must support
`--transport http --port N`. After you pull new server code, run
`make serve-restart`, or launchd keeps running the old code.

To check a shared server, run `launchctl print gui/$UID/local.mcp.<name>` and
`claude mcp list`.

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
| [`sharepoint-mcp`](https://github.com/msetsma/sharepoint-mcp) | custom   | `uv run --directory ~/.dotfiles-agents/vendor/sharepoint-mcp server.py` | Claude Code, Claude Desktop        | 8102 |
| [`notes`](https://github.com/msetsma/notes-mcp) | custom   | `uv run --directory ~/.dotfiles-agents/vendor/notes-mcp notes-mcp`      | Claude Code, Claude Desktop        | 8103 |
| [`teams-browser`](https://github.com/msetsma/teams-mcp) | custom   | `uv run --directory ~/.dotfiles-agents/vendor/teams-mcp --extra mcp teams-browser-mcp` | Claude Code, Claude Desktop        | 8101 |
| [`entra-mcp`](https://github.com/msetsma/entra-mcp) | custom   | `entra-mcp` (uv tool)                                                   | Claude Code, Claude Desktop, Codex |      |
| [`browser`](https://github.com/msetsma/obscura-facade) | custom   | `uv run --directory ~/.dotfiles-agents/vendor/obscura-facade obscura-facade --stealth --allow-private-network --obscura-path ${OBSCURA}` (wraps the obscura binary, which is not registered itself) | Claude Code, Claude Desktop |      |
| `apple-mail`                                 | external | `apple-mail-mcp` (uv tool)                                              | Claude Code, Claude Desktop        |      |
| `databricks`                                 | external | `uv run --quiet --project ~/.dotfiles-agents/mcp/databricks-mcp databricks-mcp` | Claude Code, Claude Desktop, Codex |      |
| `azure`                                      | external | `npx @azure/mcp@latest server start`                                    | Claude Code, Claude Desktop        |      |
| `azure-devops`                               | external | `npx @azure-devops/mcp@latest ${ADO_ORG} -a azcli`                      | Claude Code, Claude Desktop        |      |
| `github`                                     | external | remote `api.githubcopilot.com/mcp/`                                     | Claude Code                        |      |
| `context7`                                   | external | `npx @upstash/context7-mcp@latest`                                      | Claude Code, Codex                           |      |

</details>

### Skills

| Skill | Clients | Tags | What it does |
|---|---|---|---|
| `github-glowup` | Claude Code | | **Needs work.** Reviews a GitHub repo and suggests or makes small improvements: README layout, badges, `.github/` files and automation, repo settings, signed commits |
| `watch-capture` | Claude Code | `personal` | Adds or updates a watch in my Obsidian watch collection: exact model number, specs with sources, dated prices, a clean image, and links to brand and movement notes |
| `python-review` | Claude Code | | Checklist for the Python choices the gate can't check: avoid mutation, prefer composition, use records instead of passing many values around, compare output before and after a refactor, check for dead code before deleting |
| `t3-project-icons` | Claude Code | | Makes small square icons for T3 Code projects on this and linked machines. Asks about repos, style, model and previews, and can add the icon to `README.md` |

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

### Instructions

None right now. To add one, create `catalog/instructions/<name>.toml` and
`<name>.md`, and run `make sync`.

### Claude Code plugins

| Plugin | Marketplace | What it does |
|---|---|---|
| `style` | [`mods/`](mods/) (msetsma-mods) | Restyles Claude Code from a `/style` pane. Keep it first among mods in `enabledPlugins` |
| `sidebar` | [`mods/`](mods/) (msetsma-mods) | A `/sidebar` pane: usage, cost, git, todos, subagents, MCP servers, tool activity |

### pi packages

None right now. [`catalog/retired.toml`](catalog/retired.toml) lists the old
sources sync removes from pi. To add a package, create
`catalog/packages/<name>.toml`, take its source out of `retired.toml` if it is
listed there, and run `make sync`.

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

Install the commit hook once per machine with `make githooks`. It sets the
global `core.hooksPath` to `githooks/`. Every other hook there passes through to
the repo's own `.git/hooks/<name>`, so tools like pre-commit and git-lfs keep
working. A repo with its own `core.hooksPath` skips the global hooks.

What no tool can check lives in the `python-review` skill.

## Secrets

**No secrets live in this repo.** `github` uses `${GITHUB_TOKEN}`. Values for
one machine live in `catalog/local.toml`, which git ignores. See
`catalog/local.toml.example`.

## Per-machine profiles

Each machine can have a `[profile]` in its `catalog/local.toml` to pick what it
gets. With no profile, everything in the catalog goes to every agent.

The Mac's profile syncs only to Claude Code, Claude Desktop and pi, and skips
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

- An MCP server, hook, Claude Code plugin or pi package stays in the agent's
  config. Only `retired.toml` removes those.
- Skill symlinks are removed, and the instruction block is rewritten without
  it.

A `[kinds]` table in `catalog/local.toml` turns a whole kind off on that
machine (`skills = false`, `serve = false`, `update = false`, ...). Sync and
`agent-update` then neither write nor remove anything of that kind, and
`make agent-check` prints one "off" line for it. The kinds and the details are
in [AGENTS.md](AGENTS.md#the-per-kind-switch).

`clients = "auto"` keeps each agent in `catalog/clients.toml` whose config

folder exists (it checks the parent folder of each configured `path`). Claude
Code always counts, because the parent of `~/.claude.json` is your home folder.
The code is in [`bin/agent_profile.py`](bin/agent_profile.py), and the full
example is in `catalog/local.toml.example`.

`${AGENT_HOME}` and other `~` paths use forward slashes on Windows too, because
they end up in bash hook commands.

On Windows: install uv (`irm https://astral.sh/uv/install.ps1 | iex`), turn on
Developer Mode (for skill symlinks), and run `make` from Git Bash. Claude Code
runs the `python-clean` hooks through Git Bash. ruff's global config is in
`%APPDATA%\ruff\ruff.toml` there, and `bin/clean-python` reads it too.

## Keeping up to date

Servers have a `[package]` block. npm launch args use a `{{package}}`
placeholder that sync fills in.

```sh
make agent-outdated   # show what has updates
make agent-update     # apply them, then sync every agent
```

| manager      | How it updates                                                    |
|--------------|-------------------------------------------------------------------|
| `npm`        | Bumps the pinned `ref`. Floating tags like `@latest` are left alone. |
| `uv-tool`    | `uv tool upgrade <tool>`                                          |
| `uv-project` | Bumps the pinned git tag and re-locks                             |
| `git`        | `git pull --ff-only`. Clones the `repo` into `path` if missing. A repo pinned to a tag or with no upstream is reported as manual. |
| `skills`     | Skill packs: reinstalls when the branch's skills differ, then removes dropped ones |
| `source`     | Always current (runs from a working copy)                         |
| `manual`     | A binary or app you update by hand. Not tracked (`name` can label it). |
| `remote`     | A hosted server. Nothing to do.                                   |

A `git` package can list `build` steps, run in `path` after each clone or pull,
for example `build = [["npm", "ci"], ["npm", "run", "build"]]`. The first word
of each step goes through `[commands]`, so `local.toml` can point `npm` at a
specific Node. A build that works saves HEAD in `.git/agent-update-build`. Until
that matches the current HEAD, the report shows `(build pending)` and
`make agent-update` tries the build again.

Other report messages:

- `fetch failed: ...`: the remote couldn't be reached.
- `(not checked: --no-fetch)`
- `on <branch>, not <default>`: the clone isn't on its default branch.
- `manual (not tracked)`

## skill-sync (built, not live)

`bin/skill_sync.py` is the replacement for the `skills` and `skillpacks` kinds of
`agent-sync`, built beside the engine for step 9 of the dotfiles migration. It
reads the same catalog and the same `catalog/local.toml`, links each catalog
skill into its clients, and copies each skill pack into its clients from one
shallow git clone kept in `~/.local/state/dotfiles-agents/packs/`. No Node and
no `skills` CLI. What it wrote is listed in
`~/.local/state/dotfiles-agents/skills-owned.json`, so it removes a skill that
left the catalog, the profile or the pack's branch, and nothing else.

```sh
mise run skills:check    # dry run
mise run skills:apply    # link and copy
mise run skills:update   # fetch each pack's branch again, then apply
```

mise only runs these tasks. Its own `[skills]` support is not used: on Windows
it cannot store the live pack (path length), it links where Antigravity needs
copies, and it does not adopt or repair links it did not record.

It acts on a kind only after `catalog/local.toml` hands that kind over; until
then `skills:apply` skips it and `skills:check` previews it:

```toml
[kinds]
skills     = false
skillpacks = false
```

To cut over on one machine: `make agent-update` (so the installed pack matches
its branch), `mise trust`, `mise run skills:check` (expect "no changes" for every
folder), add the two `[kinds]` lines, `mise run skills:apply`, then
`make agent-check` (both kinds read "off"). The first apply adopts the engine's
links and copies as they are. The way back: remove the two lines and run
`make sync`; the engine keeps the links and installs the pack again over the
copies. `bin/tests/test_skill_sync_*.py` hold the fixtures that compare the two.

## Adding or changing a resource

1. **Server:** add or edit `catalog/mcp/<name>.toml`. Set `clients = [...]`, and
   add `tags = ["work"]` or `["macos"]` if it shouldn't go to every machine. For
   my own server, make its repo under github.com/msetsma, point `[package]` at
   it (`manager = "git"`, `repo`, `path = "${AGENT_HOME}/vendor/<repo>"`), and
   run `make agent-update` to clone it.
2. **Skill:** add `catalog/skills/<name>.toml` and
   `catalog/skills/<name>/SKILL.md`. Tag it `macos` if it needs Mac-only tools.
3. **Skill pack:** add `catalog/skillpacks/<name>.toml` (`repo`, `ref`,
   `clients`). Don't run `npx skills add` yourself.
4. **Hook:** add `catalog/hooks/<name>.toml`.
5. **Plugin:** add `catalog/plugins/<name>.toml` with `plugin` and a
   `[marketplace]` block for Claude Code.

6. **Instruction:** add `catalog/instructions/<name>.toml` and `<name>.md`.
7. **pi package:** add `catalog/packages/<name>.toml` (`source = "npm:..."`,
   `clients = ["pi"]`). Don't run `pi install` yourself.
8. **Something another app installs:** see [Unmanaged items](#unmanaged-items).
9. **Removing something:** see [Removing things](#removing-things).
10. Run `make agent-check`, then `make sync`.
11. Add or update its row in the [Inventory](#inventory). Every server, skill,
    skill pack, plugin, hook, instruction and package has one.
