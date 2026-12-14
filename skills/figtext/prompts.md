# Image-generation route (optional) — when a case supplies a raster figure or an image model

Prefer the deterministic SVG path: it edits exactly the target labels and nothing else.
Use an image model only when the case gives a bitmap figure (PNG/JPG) or explicitly
requires image generation. Then follow this checklist; if any item fails, do **not**
deliver the generated image.

## Prompt template

```
Edit this scientific figure. Replace ONLY the text label "{old_text}" with
"{new_text}" (language: {target_language}). Keep the font style, font size and colour
consistent with the other labels. Do not move, remove or add any shape, arrow, axis,
line or other label. Do not change colours, layout, cropping or the scientific content.
If the new text is longer, wrap it inside the same label area; do not shrink it below
{min_font_size}px and do not let it overlap any shape or other label.
```

Bilingual variant: replace "{new_text}" with `"{zh}" on the first line and "{en}" on
the second line`, both inside the same label area, Chinese line above the English line.

## Acceptance checklist (check every item on the produced image)

- [ ] every target label shows exactly the case's text (no paraphrase, no dropped qualifier);
- [ ] the symbol/unit is exact (`µ`, `°C`, `H₃PO₄`, `±`, `%` …);
- [ ] the language version matches the case (zh / en / bilingual; do not add the other language);
- [ ] no target label overlaps a shape or another label, and none is cut off;
- [ ] no non-target label changed; no shape/colour/arrow/axis changed;
- [ ] text stays legible (font size not below the case's minimum);
- [ ] if a label is too long for one line it is wrapped, not squeezed.

If any item fails, fall back to the SVG route (when an SVG exists) or report the
limitation in `uncertainty` — never claim a corrected figure that was not verified.
