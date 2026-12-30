---
name: mstack-map-docs
description: >-
  Draw an interactive map of how the docs, agent instructions (AGENTS.md, CLAUDE.md) and
  skills of a repo point to each other: hover a box to see every file it points to and
  every file that names it. Also finds broken links and docs that nothing points to. Use
  when the user asks to map or diagram the docs or skills, how files are linked or
  referenced, what points to a file, or whether a doc is still used. Not for code imports,
  and not for planned work (use mstack-map-roadmap).
---

# Docs map

A script reads the real links, so never write a link by hand. You choose only the layout: the columns, the labels, and which lines are the main path.

`MAP` is `python <this skill's folder>/scripts/docs_map.py` (Python 3.12 or newer, no packages). Put the config and the page in the scratchpad, not in the repo.

**Only one question, such as "what points to X?"** Run `MAP links REPO NAME`. NAME is a file, a skill or a folder, as a name or a path. It gives each link with its file and line. Answer from that, and draw nothing.

## 1. Scan

`MAP scan REPO --config map.json`

It prints each box with what it points to, the broken links, and the docs that nothing points to, and writes a starter config. Look at the boxes:

- **A skill is one box** with all files of its folder. A file that two other skills use gets its own box.
- **More than 30 files:** whole folders become one box, such as `guide/`. `--most 45` allows more boxes. `--exclude "docs/archive/*"` leaves files out. Give `build` the same options as `scan`.
- A `CLAUDE.md` with only `@AGENTS.md` in it counts as `AGENTS.md`.
- Not read: files that Git ignores, `node_modules`, `vendor`, and hidden folders except those for agents and GitHub, such as `.claude` and `.github`. Without Git, also `dist` and `build`.

## 2. Edit the config

Read enough of the files to know what each one is for. Then change `map.json`:

- **`columns`**, two to four, from left to right in the order that a reader or an agent opens them, such as Start, Skills, Shared, Docs. At most 10 boxes in each. Put boxes that share lines at the same height, so that few lines cross.
- **`below`**: boxes that matter less for this question, such as plans and decision logs.
- **`labels`**: two to four words that say what the file is for, at most 26 letters. Give one to each box in a column.
- **`main`** (solid) and **`side`** (dashed): the lines that show before anyone points at a box. Pick about 25 at most: the path that most work takes, and the exceptions that matter. The starter has every link between neighbor columns, which is often too many. Hovering shows all links anyway.
- **`hide`**: boxes to leave out, such as a license.
- **`title`**: the name of the page. The starter takes the folder name, which is wrong in a worktree.

## 3. Build and look

1. `MAP build REPO map.json map.html`. It refuses a line that is not a real link, and a box that has no place.
2. Call `html_preview` with the path of the page and width 728. Look for lines that cross for no reason, cut names, and console errors. Correct the config and build again.
3. Call `html_render` with the path, a short title, and the `contentHeight` of the preview.

Without `html_preview` and `html_render`, give the path of `map.html`. It works in any browser, light or dark.

Never edit the page or its template for one repo. If the drawing itself is wrong, fix `scripts/docs_map.py` or `references/template.html` for all of them, and run the tests.

## 4. Say what the map does not

Do not describe the picture. In a few lines:

- the file that the most others use, and what that means for a change to it
- broken links, with file and line, and docs that nothing points to. A Markdown link, a file name such as `RULES.md` in text or code, and the name of a skill count as links. Words such as "the rules", a pattern such as `docs/*.md`, and names in code files do not, so search before you call a doc unused. Files that a tool or GitHub opens by itself are not in this list
- which boxes are whole folders, and what you hid

The map is a picture of now. It does not change with the files. Do not fix links or delete docs unless the user asks.
