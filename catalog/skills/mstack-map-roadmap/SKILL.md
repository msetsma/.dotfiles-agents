---
name: mstack-map-roadmap
description: >-
  Render an interactive, left-to-right visual dependency graph of remaining work
  (features, tasks, milestones, or bugs) showing shipped prerequisites, ready-to-start
  items, blocked downstream chains, and optional/gated work. Use when the user asks
  for a dependency graph, roadmap visualization, what is left to do, what blocks what,
  or a visual overview of upcoming work in any project.
---

# Roadmap & Dependency Graph

Build a clean, interactive left-to-right SVG dependency graph focused on **what is left to do** and **what waits on what**, rendered inline via `html_preview` and `html_render`.

## 1. Gather remaining work & dependencies

Inspect whatever planning sources exist in the current project (check only what is present):
- Project docs: `PLAN.md`, `FEATURES.md`, `ROADMAP.md`, `TASKS.md`, `TODO.md`, `BUGS.md`, `DECISIONS.md`, or `docs/`
- Issue / PR trackers (if asked or relevant): GitHub Issues, milestones, PRs, Linear, etc.
- Codebase specs or architecture docs (for refactors/migrations)

Extract:
1. **Remaining items** (ID/short key, concise 2–4 word title, wave/milestone/priority tag, and status).
2. **Direct prerequisites** that are already shipped/done. Omit completed items that do not feed into any remaining item so the graph stays focused on what is left.
3. **Directed dependency edges** (`prerequisite -> dependent`), distinguishing:
   - **Satisfied edges** (from shipped/done prereqs to ready items)
   - **Active blocker edges** (between two unshipped items)
4. **External gates or deferred buckets** (e.g. "Only if online", "Needs decision", "Maybe / Stretch").
5. **One component per node.** A component is the package, subsystem or workstream the item belongs to, named in the project's own vocabulary (e.g. `validate/ gate and rules`, `LLM prompts and model`, `ingest/ fractions`). Give every node, done prereqs included, exactly one. An item that touches several goes to the component where most of its work lands.

## 2. Organize into 3–4 left-to-right columns

Adapt column titles to the project's vocabulary, keeping a strict left-to-right flow so arrows rarely cross backward:

| Column | Purpose | Style class |
| --- | --- | --- |
| **1. Done Prereqs** | Only completed items that directly feed remaining work (omit column if none) | `done` (green) |
| **2. Ready Now** | Remaining items whose prerequisites are all satisfied; highlight the immediate next wave/sprint | `next` (primary) for immediate priority, `later` (info) for later waves |
| **3. Blocked / Downstream** | Remaining items waiting on Column 2, plus optional/maybe items | `later` (info) or `maybe` (dashed muted) |
| **4. Gated / Deferred** *(optional)* | Items behind a shared external decision or gate, enclosed in a dashed gate box | `gated` (dashed warning) |

**Layout hygiene:**
- Put a chain on the same row (matching `y` coordinates across columns) to minimize edge crossings.
- Keep node labels concise (ID + short tag on top row, 2–4 word title on bottom row).
- Keep the `viewBox` width at `720` (for desktop reply width `728px`). The template computes the height from the lowest node, gate box or band.

## 3. Group the rows into component bands

Columns give the x axis (status); components give the y axis. Each component is a horizontal band: a rounded rectangle across all columns with the component name at its top left.

- **One band per component**, labelled with the component name. Add one `BANDS` entry (`{ label, y, h }`) for each.
- **A node keeps its status column and sits in a row of its band.** `x` comes from the column, `y` from the band: rows are at `band.y + 24`, then every `54` below. A band with `n` rows has `h = 18 + 54 * n`; leave `8` between bands. The first band starts at `y: 28`, under the column headers.
- **Order the bands** so the one with the most active work (most `next` items and active blocker edges) is at the top, and bands that depend on each other are adjacent.
- **Keep a row empty in any column an edge passes through.** An edge that skips a column needs that column free on its row, in every band it crosses, or the line runs behind a node.
- **Edges may cross bands.** A dependency between components is drawn as it is; don't move a node out of its band to shorten an edge.
- **Same-column dependencies** (both nodes blocked, say) are drawn as a vertical line, so put the dependent on the row directly below its prerequisite.
- **Compute the height from the last band**: its `y + h` is the lowest point of the graph, and the template takes it from there.

**Skip the bands** (leave `BANDS` empty and lay rows out by chain alone) when the project has only one component or the graph has fewer than about eight nodes. A band around everything, or a band per node, adds nothing.

## 4. Build, preview, and render

1. Read [references/template.html](./references/template.html) and populate `COLUMNS`, `BANDS`, `GATES`, `NODES`, and `EDGES` with the project's data.
2. **Self-contained & theme-aware:** Keep all CSS/JS inline, use the T3 theme CSS variables (`--foreground`, `--muted-foreground`, `--card`, `--border`, `--primary`, `--success`, `--info`, `--warning`, `--font-sans`, `--font-mono`), and leave `html`/`body` with no background color, border, outer card, or banner title.
3. Call `html_preview` (`width: 728`).
4. **Verify the preview:** Open the returned screenshot with `read_file` and check for:
   - Overlapping text or clipped labels
   - Every node inside its own band, and no band label under a node or an edge
   - Crossed or tangled edges that can be cleaned up by reordering rows
   - Console errors (must be empty)
   - Exact `contentHeight`
5. Call `html_render` with `height: contentHeight + 4` and a concise `title` (e.g. `"Remaining Work Dependency Graph"`).

### Fallback when `html_render` is unavailable

If the current environment does not provide `html_preview` / `html_render`, output a Mermaid `flowchart LR` grouped into the same subgraphs (`Done Prereqs`, `Ready Now`, `Blocked / Downstream`, `Gated / Deferred`).

With bands, Mermaid cannot hold both groupings, so the bands win: make one subgraph per component, in band order, titled with the component name. Show status with a `classDef` per style class (`done`, `next`, `later`, `maybe`, `gated`) and the tag in each node's label, instead of status subgraphs. Edges between subgraphs are fine.

## 5. Follow-up summary

Do not restate or describe the rendered diagram. Below it, give a brief, scannable note covering only what adds value beyond the visual:
- Link to the canonical source file(s) used.
- **Ready now:** items with zero unmet blockers.
- **Active chains:** the unshipped `A -> B` blockers that dictate ordering.
- **Constraints / open decisions:** parallelism limits, soft links, or unresolved decisions affecting upcoming work.
