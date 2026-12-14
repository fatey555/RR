# Image-generation route (optional) — keeping a generated icon in the series style

Use this only when the environment provides an image model **and** the case needs a new
asset (icon/glyph) that is not supplied as a file. The editable deliverables stay SVG.

## Prompt template

```
Flat vector icon of {object_class} for a scientific figure series.
Single flat colour {palette_primary_hex} with a thin outline {ink_hex}.
Line weight {stroke_shape}px at 256px canvas, square canvas, transparent background,
centred, no text, no gradient, no shadow, no 3D, no texture, minimal geometric form.
Same visual language as: {short_description_of_existing_assets}.
```

Rules of thumb that actually matter for series consistency:

- one colour family per class; never introduce a new hue outside `style_config.palette`;
- same stroke weight as `style_config.stroke.shape`;
- square canvas, object centred, similar visual mass across classes;
- no embedded text (labels are set in the SVG, not baked into the icon).

## Acceptance check after generation (do this before using it)

- [ ] background is transparent or pure white; no gradient / drop shadow / 3D;
- [ ] the only colours are palette colours (compare with `svgtools.color_violations` once
      converted to SVG);
- [ ] the icon uses the same stroke width as the series;
- [ ] the file is named `<class>.svg` and added to `assets_map.json` with `source: "file"`;
- [ ] if any check fails, do **not** ship it — regenerate or fall back to the built-in glyph.

When the image model is not available, the deterministic glyph in `figstyle/style.py`
(`GLYPHS`, `glyph_svg`) is used instead and recorded as `source: "glyph"`.
