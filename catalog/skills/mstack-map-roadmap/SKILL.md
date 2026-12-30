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

## 2. Organize into 3–4 left-to-right columns

Adapt column titles to the project's vocabulary, keeping a strict left-to-right flow so arrows rarely cross backward:

| Column | Purpose | Style class |
| --- | --- | --- |
| **1. Done Prereqs** | Only completed items that directly feed remaining work (omit column if none) | `done` (green) |
| **2. Ready Now** | Remaining items whose prerequisites are all satisfied; highlight the immediate next wave/sprint | `next` (primary) for immediate priority, `later` (info) for later waves |
| **3. Blocked / Downstream** | Remaining items waiting on Column 2, plus optional/maybe items | `later` (info) or `maybe` (dashed muted) |
| **4. Gated / Deferred** *(optional)* | Items behind a shared external decision or gate, enclosed in a dashed gate box | `gated` (dashed warning) |

**Layout hygiene:**
- Group related chains into the same horizontal band (matching `y` coordinates across columns) to minimize edge crossings.
- Keep node labels concise (ID + short tag on top row, 2–4 word title on bottom row).
- Set `viewBox` width to `720` (for desktop reply width `728px`) and compute `viewBox` height dynamically from the lowest node (`maxY + 60`).

## 3. Build, preview, and render

1. Read [references/template.html](./references/template.html) and populate `COLUMNS`, `GATES`, `NODES`, and `EDGES` with the project's data.
2. **Self-contained & theme-aware:** Keep all CSS/JS inline, use the T3 theme CSS variables (`--foreground`, `--muted-foreground`, `--card`, `--border`, `--primary`, `--success`, `--info`, `--warning`, `--font-sans`, `--font-mono`), and leave `html`/`body` with no background color, border, outer card, or banner title.
3. Call `html_preview` (`width: 728`).
4. **Verify the preview:** Open the returned screenshot with `read_file` and check for:
   - Overlapping text or clipped labels
   - Crossed or tangled edges that can be cleaned up by reordering rows
   - Console errors (must be empty)
   - Exact `contentHeight`
5. Call `html_render` with `height: contentHeight + 4` and a concise `title` (e.g. `"Remaining Work Dependency Graph"`).

### Fallback when `html_render` is unavailable

If the current environment does not provide `html_preview` / `html_render`, output a Mermaid `flowchart LR` grouped into the same subgraphs (`Done Prereqs`, `Ready Now`, `Blocked / Downstream`, `Gated / Deferred`).

## 4. Follow-up summary

Do not restate or describe the rendered diagram. Below it, give a brief, scannable note covering only what adds value beyond the visual:
- Link to the canonical source file(s) used.
- **Ready now:** items with zero unmet blockers.
- **Active chains:** the unshipped `A -> B` blockers that dictate ordering.
- **Constraints / open decisions:** parallelism limits, soft links, or unresolved decisions affecting upcoming work.
