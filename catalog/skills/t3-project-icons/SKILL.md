---
name: t3-project-icons
description: "Generate small square project icons for repositories in T3 Code (and optionally embed them in README.md): discovers local and linked-machine projects, asks which repos, visual style, image-generation model/backend, preview/sample workflow, and README updates to apply, inspects each repo's purpose before designing motifs, and updates T3 Code and Git remotes safely."
---

# t3-project-icons

Generate crisp 1:1 square project icons designed to read cleanly at 16-24px in
the T3 Code sidebar, apply `faviconPath` across local and linked machines, and
optionally add matching icons to repository `README.md` files.

## Contract

1. **Discover first, then ask** before generating images or modifying repos.
2. **Understand each repo before designing.** Read `README.md`, manifests, and
   top-level files first so the motif reflects real functionality rather than
   guessing from a folder name.
3. **Design for 16-24px legibility:** 1:1 square, full-bleed textured or solid
   background filling all 4 corners (no outer border, rounded-square frame, or
   sticker margin), one bold centered silhouette (~60-65% of canvas), distinct
   background hue per project, and strictly zero text, letters, or numbers.
4. **Never dirty active checkouts.** Run `README.md` edits in detached temp
   worktrees (or isolated linked-machine worktrees), follow repo `AGENTS.md` /
   `CLAUDE.md` rules, never use `--no-verify`, and never commit or push without
   user approval.

## Hard rules

- **Generic runtime discovery only.** Discover projects, linked machines, and
  available models dynamically via `t3_project_list`, `t3_environment_links`,
  and `orchestrator_capabilities`. Never hardcode user paths, environment IDs,
  project IDs, or machine names.
- **No em- or en-dash characters (U+2014 / U+2013)** in skill-generated commit
  messages or prose. Use colons, commas, parentheses, or plain hyphens (`-`).
- **Visually inspect every generated PNG** with the file-read / image-view tool
  before presenting or applying it. Regenerate at most once per icon if it fails
  a hard rule (text, outer border, wrong style, muddled silhouette).
- **Quota discipline:** instruct the generator to produce ONE clean image per
  brief on the first attempt; run generation in sequential waves of 2-3. If
  quota or rate limits stop a batch, offer to schedule remaining items with
  `schedule_task`.
- **Cache-bust regenerations** with versioned filenames (`<slug>-v2.png`,
  `<slug>-v3.png`) so T3 Code reloads the updated asset cleanly.
- **Show previews inline** using Markdown image syntax with absolute paths
  (`![Project](/abs/path/to/icon.png)`). Never use `html_render` or browser
  `preview_*` tools to present project icons.

## Workflow

### 0. Discover
- List local projects via `t3_project_list`.
- List online linked environments via `t3_environment_links`, then call
  `t3_project_list({ environmentId })` for each online linked machine.
- Inventory image-generation options available in this session: native image
  generator subagent/tool, cross-provider T3 models (`orchestrator_capabilities`),
  configured image MCP/CLI/API tools, and deterministic SVG-to-PNG fallback.
- Allow the user to name additional local or linked repo paths not yet registered
  in T3 Code.

### 1. Ask
Use the agent's structured question / multi-select tool (batched <=4 questions
per call; ask the 5th question in a brief follow-up, or print a single numbered
checklist if no structured question tool exists):

1. **Projects / repos** (multi-select): list discovered local and linked
   projects (marking which already have `faviconPath` vs missing) plus custom
   repo paths.
2. **Visual style** (single-select): curated presets (`Retro Risograph / Enamel Pin`,
   `Flat Swiss Geometric`, `Minimal Monochrome Ink`, `Technical Blueprint Line`,
   `16-bit Pixel Art`, `Soft Isometric Clay`) or a custom style / reference image.
3. **Image-generation model / backend** (single-select): present the real
   backends and models discovered in Step 0. If the user requests a provider or
   model that is unavailable, report that directly instead of switching quietly.
4. **Preview / examples mode** (single-select):
   - *Style examples first*: generate 3-5 different style samples on one
     representative repo, show them inline, and lock the winner first.
   - *Preview each icon before applying*: generate all icons, show inline for
     approval or redo notes, then apply.
   - *Generate and apply directly*: visually verify against the rubric, apply,
     and present finished results inline.
5. **README icons** (single-select): *T3 Code sidebar only*, *T3 Code + README.md
   for personal repos with remotes*, or *T3 Code + README.md for all repos with
   remotes (including org/work repos)*. If README updates are requested, confirm
   direct-push vs PR branch policy (and approval to push/open PRs) before editing.

### 2. Inspect repos and propose concepts
Read each selected repo's `README.md`, package manifests, and top-level layout
(on linked machines, run a short read-only `delegate_task`). Present a compact
concept table (`Project | What it does | Concrete motif | Background hue`) with
distinct silhouettes and sidebar colors; accept quick tweaks before generating.

### 3. Style examples (if selected)
Generate 3-5 style candidates for one representative repo in a single wave, save
PNGs under `<t3-data-dir>/project-icons/samples/`, inspect visually, embed
inline, and lock the chosen style sample as the visual anchor for the batch.

### 4. Generate, convert, and inspect
Generate icons in sequential waves of 2-3 using the chosen model/backend and the
prompt rules in [references/styles-and-prompts.md](references/styles-and-prompts.md).
Convert outputs to PNG under `<t3-data-dir>/project-icons/<style-slug>/<project-slug>.png`
using the cross-platform commands in [references/apply-and-readme.md](references/apply-and-readme.md),
visually inspect every PNG, and pause for confirmation if preview mode was picked.

### 5. Apply to T3 Code
- **Local projects:** call `t3_project_update({ projectId, faviconPath })`.
- **Linked-machine projects:** transfer compressed images reliably using the
  protocol in [references/apply-and-readme.md](references/apply-and-readme.md),
  convert to PNG on the target machine, and call
  `t3_project_update({ environmentId, projectId, faviconPath })`.
- Verify every updated `faviconPath` with `t3_project_list`.

### 6. Update `README.md` icons (if selected)
Follow [references/apply-and-readme.md](references/apply-and-readme.md): resize to
a crisp 256x256 PNG inside a clean detached temp worktree (or isolated linked
worktree) at `docs/images/icon.png` (or `docs/icon.png` / `assets/icon.png`),
prepend `<p><img src="<icon-path>" alt="<Project Title> icon" width="96" /></p>`
above the top `# ` heading, obey repo commit/branch/fork rules, link created PRs
with `link_pull_requests` (never `watch_pull_request` unless asked), and remove
plus prune temp worktrees.

### 7. Confirm
Embed all finished PNGs inline, report a summary table covering updated T3
projects (local and linked), README commits or PR URLs, and cite any delegated
remote threads using their verbatim `link`.

## References

| File | Use for |
|---|---|
| [references/styles-and-prompts.md](references/styles-and-prompts.md) | Icon legibility DNA, curated style presets, brief template, backend routing, inspection rubric |
| [references/apply-and-readme.md](references/apply-and-readme.md) | Storage layout, PNG resize/conversion, linked-machine transfer protocol, `README.md` commit/PR workflow |

Read only the references needed for the current step.
