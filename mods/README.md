# Claude Code mods

Mods are Claude Code plugins built from a hooks module: panes, bands above the
prompt, status line entries, toasts, slash commands, tool-call guards. Each mod
lives in its own repo under [github.com/msetsma](https://github.com/msetsma).
This folder holds only the `msetsma-mods` marketplace, which lists every mod by
GitHub source, the same way third-party plugins come in.

## Mods

None right now.

### Hook order

Mods in the same tier nest in `enabledPlugins` order in `~/.claude/settings.json`,
first outermost. A band hook that answers without calling `next` hides
everything beneath it. To put a mod first, set `order` in its catalog entry:
sync puts plugins with an `order` first, lowest first.

### Installing from the private repos

The mod repos are private, and plain `git@github.com` SSH here logs in as the
work account (`~/.gitconfig-personal` only applies inside an existing clone).
Claude Code clones each mod into its plugin cache on install and on each
update, so run sync with the personal key. `mise run sync` registers the
marketplace, then installs and enables every mod in the catalog:

```sh
export GIT_SSH_COMMAND="ssh -F /dev/null -i ~/.ssh/id_ed25519_personal -o IdentitiesOnly=yes -o HostName=ssh.github.com -p 443"
mise run sync
```

Fallback, for pulling a pushed change into a mod that is already installed, or
for recovering a failed install (same `GIT_SSH_COMMAND`):

```sh
claude plugin marketplace update msetsma-mods
claude plugin update <mod>@msetsma-mods    # refresh an installed mod
claude plugin install <mod>@msetsma-mods   # retry a failed install
```

## Layout

```
mods/
└── .claude-plugin/marketplace.json   # lists every mod by GitHub source
```

A mod repo has this shape:

```
<mod-repo>/
├── .claude-plugin/plugin.json     # { "name", "version", "description" }
├── hooks/hooks.json               # { "modules": ["./register.tsx"] }
├── hooks/register.tsx             # export const register: Register = (on, options) => { ... }
├── types/index.d.ts               # only if the mod keeps values in $.state
└── tests/*.test.ts                # run with `claude plugin test <clone>`
```

## Adding a mod

1. Create a repo under github.com/msetsma with the files above.
2. Add an entry to `plugins` in `.claude-plugin/marketplace.json`:
   `{ "name": "<mod-name>", "source": { "source": "github", "repo": "msetsma/<repo>" } }`.
3. Check the manifest: `claude plugin validate mods`.
4. Add `catalog/plugins/<mod-name>.toml`:

   ```toml
   name    = "<mod-name>"
   clients = ["claude-code"]
   plugin  = "<mod-name>@msetsma-mods"

   [marketplace]
   source = "directory"
   path   = "${AGENT_HOME}/mods"
   ```

5. `mise run sync` (with the personal-key `GIT_SSH_COMMAND` above) registers the
   marketplace and installs and enables the mod. If the install fails because
   the marketplace listing is stale, run
   `claude plugin marketplace update msetsma-mods` and sync again.
6. List it under Mods above and under Claude Code plugins in
   the root [`README.md`](../README.md).

## Editing a mod

Clone the mod's repo anywhere and start a session with
`claude --plugin-dir <clone>`. That loads the working tree and reloads on every
save. Check it with `claude plugin validate <clone>` and
`claude plugin test <clone>`. Push the change, then on each machine refresh the
installed copy with the fallback commands above
(`claude plugin marketplace update msetsma-mods`, then
`claude plugin update <mod-name>@msetsma-mods`).
