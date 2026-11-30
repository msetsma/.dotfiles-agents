# Styles, Briefs, and Generation Backends

Detailed prompting rules, curated style presets, backend routing, and visual
inspection criteria for `t3-project-icons`.

## Universal Icon DNA

Every icon brief must enforce these baseline constraints:

- **Canvas:** 1:1 square, full-bleed background extending edge-to-edge into all
  four corners (NO outer border, NO rounded-square app-icon frame, NO white or
  beige sticker margin).
- **Legibility at 16-24px:** ONE clear centered focal silhouette (~60-65% of the
  canvas width/height). Avoid busy collages, tiny floating particles, or thin
  hairline details that vanish when downscaled.
- **No text:** strictly ZERO words, letters, monograms, numbers, or badges.
- **Distinctness:** pick a distinct silhouette and background hue for each repo
  so neighboring T3 Code sidebar entries read cleanly at a glance.
- **One-shot quota discipline:** instruct the generator to produce ONE clean
  final image on the first attempt rather than generating multi-panel grids or
  speculative variations.

## Curated Style Presets

### 1. Retro Risograph / Enamel Pin (`retro-risograph`)
- **Look:** Handcrafted vintage Risograph / mid-century screenprint / enamel-pin
  emblem with subtle tactile paper grain, thick uniform deep-espresso (`#1A1412`)
  ink outlines on foreground shapes, flat warm retro ink fills (at most 1 simple
  flat cel shadow), matte texture, NO 3D plastic gloss, NO neon glow.
- **Palette guidance:** Rich matte ink grounds (slate-navy, charcoal-espresso,
  olive-forest, plum-burgundy, burnt-rust, denim-steel) paired with warm-cream
  (`#F7EFE2`), mustard-gold (`#F2B705`), burnt-coral (`#E85D3F`), and sage-mint
  (`#66C2A5`) foreground accents.

### 2. Flat Swiss Geometric (`flat-swiss`)
- **Look:** Crisp modernist mid-century Swiss graphic symbol built from bold,
  balanced geometric primitives, high figure-ground contrast, razor-clean edges,
  flat matte spot colors (2-3 colors total), no gradients, no drop shadows.

### 3. Minimal Monochrome Ink (`minimal-mono`)
- **Look:** Bold duotone or monochrome woodcut / clean heavy-line glyph with
  generous negative space, strong silhouette weight, either dark ink on warm
  off-white paper or crisp bone-white glyph on deep charcoal-slate.

### 4. Technical Blueprint Line (`technical-blueprint`)
- **Look:** Architectural/engineering drafting emblem on a subtle matte
  Prussian-blue (`#17324D`) blueprint paper background with a faint subtle grid
  and crisp off-white/cyan technical linework of uniform thick stroke weight.

### 5. 16-bit Pixel Art (`pixel-16bit`)
- **Look:** Deliberate coarse-grid retro 16-bit sprite emblem (large crisp square
  pixels, strict 16-color indexed palette, dark pixel outline, no blurry
  anti-aliasing) centered on a solid matte textured background.

### 6. Soft Isometric Clay (`soft-isometric`)
- **Look:** Clean low-detail matte clay isometric icon with soft diffused studio
  lighting, rounded chunky proportions, pastel or muted jewel-tone background,
  subtle ambient occlusion, no specular plastic highlights or glass reflections.

### 7. Custom / Reference Image (`custom`)
- Ask the user for either style keywords or an absolute path to a reference
  image. When a reference image exists, include its path as the primary style
  anchor in every brief.

## Generic Brief Template

Adapt this template for each repo after inspecting what the project does:

```text
Generate ONE clean 1:1 square project icon emblem (single image only).

Subject: <concrete physical/technical metaphor derived from reading the repo>,
rendered as a single bold centered silhouette (~60-65% of the canvas) clearly
readable when scaled down to 16x16 and 24x24 pixels.

Background: Full-bleed matte <background hue and texture> extending into all
four corners edge-to-edge. NO rounded square container, NO outer border, NO
sticker margin.

Style: <selected style preset description>.
If style-anchor path is set: Strictly match the outline thickness, surface
texture, flatness, and finish of <style-anchor-path>.

Hard exclusions: Strictly ZERO text, letters, numbers, monograms, watermarks,
glossy 3D plastic highlights, or tiny scattered details.
```

## Model / Backend Routing

Use whichever image-generation backend the user selected in Step 1:

1. **Native image-generation subagent / tool:** invoke 2-3 parallel calls per
   wave and wait reactively (never poll). Tell each subagent to save/return its
   output path and obey the 1-image quota rule.
2. **Cross-provider T3 delegation:** call `orchestrator_capabilities` once per
   environment first to verify the requested `providerInstanceId` and `model`.
   Invoke `delegate_task` with explicit `target.providerInstanceId` and
   `target.model`. If the requested model or provider is unavailable, tell the
   user directly instead of falling back silently.
3. **External MCP server, CLI, or API tool:** pass the same structured brief
   with explicit `1:1` / square aspect ratio and save directly into the target
   PNG/JPG path.
4. **Deterministic SVG-to-PNG fallback:** when no generative model is available
   or requested, craft a clean `viewBox="0 0 256 256"` geometric SVG using simple
   thick-stroked `<rect>`, `<circle>`, and `<path>` primitives on a full-bleed
   `<rect width="256" height="256" />`, then rasterize cleanly to 256x256 PNG via
   `rsvg-convert`, `resvg`, ImageMagick (`magick`), or Python (`cairosvg` /
   `pillow`).

## Visual Inspection Rubric (16-24px Checklist)

Open every generated PNG with the file-read / image-view tool before applying:

1. Does the background reach all 4 edges with no border, rounded frame, or
   checkerboard transparency?
2. Is the main motif immediately recognizable conceptually at a small thumbnail
   size?
3. Are there zero stray letters, numbers, or garbled pseudo-text glyphs?
4. Does it match the chosen style preset (or approved sample) without drifting
   into glossy 3D renders or mismatched outlines?

If an icon clearly fails any check, regenerate that icon at most once with a
targeted correction; otherwise save and apply.
