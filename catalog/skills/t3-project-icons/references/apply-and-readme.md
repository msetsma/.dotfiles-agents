# Applying Icons to T3 Code and README.md

Cross-platform file storage, PNG conversion/resizing, linked-machine transfer,
and safe `README.md` update procedures for `t3-project-icons`.

## 1. Storage Layout and Cache-Busting

- Store final local sidebar icons under T3 Code's user data directory:
  - Samples (when previewing styles): `~/.t3/project-icons/samples/<style-slug>.png`
  - Final icons: `~/.t3/project-icons/<style-slug>/<project-slug>.png`
- On macOS/Linux, `~` resolves to `$HOME`; on Windows, `%USERPROFILE%`.
- When regenerating an existing icon, bump a version suffix (`<project-slug>-v2.png`,
  `<project-slug>-v3.png`) and update `faviconPath` to the new path so T3 Code
  invalidates any cached thumbnail.

## 2. Generic PNG Conversion and Resize Commands

Normalize raw generator outputs (`.jpg`, `.webp`, oversized `.png`) to clean
PNG files (`256x256` works cleanly for both T3 Code sidebar and `README.md` use).

### Cross-platform (Python + Pillow via `uv`)
```bash
uv run --no-project --with pillow python -c "
from PIL import Image
im = Image.open('<src>').convert('RGBA').resize((<size>, <size>), Image.Resampling.LANCZOS)
im.save('<dst>', format='PNG', optimize=True)
"
```

### macOS (`sips`)
```bash
sips -s format png -z <size> <size> "<src>" --out "<dst>"
```

### Windows (PowerShell + `System.Drawing`)
```powershell
Add-Type -AssemblyName System.Drawing
$src = [System.Drawing.Image]::FromFile("<src>")
$bmp = New-Object System.Drawing.Bitmap(<size>, <size>)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
$g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::HighQuality
$g.DrawImage($src, 0, 0, <size>, <size>)
$g.Dispose()
$src.Dispose()
$bmp.Save("<dst>", [System.Drawing.Imaging.ImageFormat]::Png)
$bmp.Dispose()
```

For compact JPEG transfer payloads, save with quality encoding (`<quality>` =
`80` at `80x80` for T3 sidebar icons, or `75` at `128x128` for crisp README
icons):

```powershell
$enc = [System.Drawing.Imaging.ImageCodecInfo]::GetImageEncoders() |
  Where-Object { $_.MimeType -eq 'image/jpeg' }
$ep = New-Object System.Drawing.Imaging.EncoderParameters(1)
$ep.Param[0] = New-Object System.Drawing.Imaging.EncoderParameter(
  [System.Drawing.Imaging.Encoder]::Quality, [long]<quality>
)
$bmp.Save("<dst-jpg>", $enc, $ep)
```

## 3. Applying `faviconPath` Locally and on Linked Machines

### Local projects
Call `t3_project_update({ projectId: "<id>", faviconPath: "<abs-png-path>" })`,
then verify with `t3_project_list` that `faviconPath` reflects the new path.

### Linked machines (`t3_environment_links`)
1. Call `t3_environment_links` and check which linked environments are online.
2. Inspect target projects with `t3_project_list({ environmentId: "<env-id>" })`
   and available models/providers with `orchestrator_capabilities({ environmentId: "<env-id>" })`.
3. Note two platform rules when delegating to a linked environment:
   - Pass `target.projectId` if the parent conversation has no bound project.
   - Omit `isolation` on linked-environment `delegate_task` calls.
4. Apply the PNG path returned by the remote target with
   `t3_project_update({ environmentId: "<env-id>", projectId: "<remote-project-id>", faviconPath: "<remote-abs-png-path>" })`
   and verify via `t3_project_list({ environmentId: "<env-id>" })`.

### Reliable Image Transfer Protocol (Across Machines Without Shared Storage)
Inline LLM base64 copying often corrupts long payloads. Keep each payload compact
and checksummed:

1. Downscale to a compact square JPEG keeping the base64 payload under ~55 lines
   (`80x80` q=80 for sidebar-only icons; `128x128` q=75 for README icons).
2. Split base64 into 76-character lines and tag each line with a 2-digit index
   plus 4-character SHA-256 prefix: `NN:hhhh:<76-char-payload>`. Also compute the
   full lowercase SHA-256 hex digest of the JPEG bytes.
3. Generate the delegate JSON payload programmatically via script (stdin pipe to
   `acp-mcp-call` or `delegate_task`) instead of transcribing base64 by hand.
4. Instruct the remote child agent to:
   - Write ALL tagged lines in ONE single file write to a `/tmp/<slug>.b64lines`
     file (avoid multi-chunk partial appends).
   - Run a short Python check verifying every line's `hashlib.sha256(payload.encode('ascii')).hexdigest()[:4] == hhhh`
     (if any line fails, copy that exact line verbatim from the prompt rather
     than brute-forcing).
   - Decode the concatenated payloads to `/tmp/<slug>.jpg` and verify full
     `shasum -a 256` / `sha256sum` matches before converting to PNG (`sips` on
     macOS or Pillow/`magick` on Linux).
   - Delete temporary `/tmp/<slug>.*` files after verified PNG creation.

## 4. Optional `README.md` Icon Workflow

Run only for repositories the user opted into and approved for commit/PR creation.

### Pre-flight checks
1. Confirm the repository has a `origin` remote (`git -C <repo> remote get-url origin`).
   Skip repos with no remote and report them clearly.
2. Read any `AGENTS.md`, `CLAUDE.md`, or `CONTRIBUTING.md` at the repo root to
   catch commit-style rules, fork remote rules (never push to `upstream` when
   targeting `origin`), pre-push test hooks, or banned punctuation rules.
3. If opening a PR, verify the active `gh` account can access the repository
   (`gh auth status` / `gh repo view <owner>/<repo>`). Report account/org
   mismatches clearly instead of failing blindly.
4. Determine whether the repo uses direct pushes to its default branch or Pull
   Requests (prefer PRs for team/org/fork/CI-gated repos unless the user directs
   otherwise).

### Worktree isolation (never touch active checkouts)
Create a detached temporary worktree off the latest default remote branch:

```bash
git -C "<repo>" fetch origin
git -c core.longpaths=true -C "<repo>" worktree add --detach "<tmp-worktree>" "origin/<default-branch>"
```

Keep `<tmp-worktree>` at a short path on Windows (such as `~/.t3/wt-<slug>`)
to avoid path-length failures on deep asset directories.

### Icon placement and `README.md` markup
1. Resize the verified icon to `256x256` PNG and write it to the repo's
   existing asset convention:
   - `docs/images/icon.png` if `docs/images/` already exists
   - else `docs/icon.png` if `docs/` exists
   - else `assets/icon.png`
2. Inspect the top of `README.md` (preserving existing CRLF vs LF line
   endings). If a logo/icon is not already present above the title, prepend
   directly above the top `# <Project Title>` heading:

```html
<p><img src="<icon-rel-path>" alt="<Project Title> icon" width="96" /></p>

```

   Keep the rest of `README.md` untouched unless replacing an earlier draft icon
   added in the same session.

### Commit, push, PR, and cleanup
1. Stage ONLY `<icon-rel-path>` and `README.md`.
2. Commit with `docs: add project icon to README` (never pass `--no-verify`; let
   repo pre-commit and pre-push hooks run cleanly).
3. Direct mode: `git -C "<tmp-worktree>" push origin "HEAD:refs/heads/<default-branch>"`.
4. PR mode: create a branch `docs/readme-icon` (if already checked out in
   another worktree, use `docs/readme-icon-1` etc.), push to `origin` only, and
   run `gh pr create --base "<default-branch>" --head "<branch>"`.
5. Link all created PR URLs to the active thread with `link_pull_requests`. Do
   NOT call `watch_pull_request` unless the user asks to monitor checks/reviews.
6. Remove and prune temporary worktrees once pushed:

```bash
git -C "<repo>" worktree remove --force "<tmp-worktree>"
git -C "<repo>" worktree prune
```
