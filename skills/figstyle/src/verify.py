"""Check that the series really is in one style and that no content moved.

  * ``palette_open`` — a paint in an output figure is not a palette colour;
  * ``font_open`` — a text uses a font other than the series stack;
  * ``stroke_open`` — a stroke width is outside the two allowed widths;
  * ``content_changed`` — element counts or labels differ from the input figure
    (restyling must be attribute-only) or from the object spec (new figure);
  * ``asset_unresolved`` — an object class used in a figure has no asset mapping,
    or a mapped asset file is missing;
  * ``style_id_mismatch`` — a figure carries a different style id/hash;
  * ``preview_missing`` — no PNG preview was produced for an output SVG (recorded,
    not hidden).
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

import svgtools


def verify(figures: list[dict], style: dict, assets: dict, out_dir: Path) -> dict:
    errors: list[dict] = []
    checks = {key: True for key in ("svg_wellformed", "palette_closed", "fonts_closed",
                                    "stroke_closed", "content_preserved", "labels_preserved",
                                    "assets_resolved", "style_consistent", "previews")}
    palette = style["palette"]
    family = style["fonts"]["family"]
    widths = [style["stroke"]["shape"], style["stroke"]["connector"]]
    classes = assets.get("classes", {})
    allowed_asset_ids = {item.get("asset_id") for item in classes.values()} | set(classes)

    for figure in figures:
        fid = figure.get("id")
        svg_path = Path(figure["svg_path"])
        try:
            text = svg_path.read_text(encoding="utf-8")
            root = svgtools.parse(text)
        except Exception as exc:
            checks["svg_wellformed"] = False
            errors.append({"kind": "svg_wellformed", "owner": fid, "detail": str(exc)})
            continue
        stats_after = svgtools.stats(text)

        bad_colors = svgtools.color_violations(text, palette)
        if bad_colors:
            checks["palette_closed"] = False
            errors.append({"kind": "palette_open", "owner": fid,
                           "detail": "不在调色板内的颜色：" + ", ".join(sorted(set(bad_colors))[:6])})
        bad_fonts = svgtools.font_violations(text, family)
        if bad_fonts:
            checks["fonts_closed"] = False
            errors.append({"kind": "font_open", "owner": fid,
                           "detail": "非统一字体：" + ", ".join(sorted(set(bad_fonts))[:4])})
        bad_strokes = svgtools.stroke_violations(text, widths)
        if bad_strokes:
            checks["stroke_closed"] = False
            errors.append({"kind": "stroke_open", "owner": fid,
                           "detail": "描边宽度不在允许集合：" + ", ".join(sorted(set(bad_strokes))[:4])})

        if root.get("data-style") != style["style_id"] or root.get("data-style-hash") != style["hash"]:
            checks["style_consistent"] = False
            errors.append({"kind": "style_id_mismatch", "owner": fid,
                           "detail": f"data-style={root.get('data-style')} hash={root.get('data-style-hash')}"})

        before = figure.get("input_stats")
        if figure.get("kind") == "restyled" and before:
            for key in ("elements", "shapes", "nodes"):
                if stats_after[key] != before[key]:
                    checks["content_preserved"] = False
                    errors.append({"kind": "content_changed", "owner": fid,
                                   "detail": f"{key} 从 {before[key]} 变为 {stats_after[key]}"})
            if Counter(stats_after["texts"]) != Counter(before["texts"]):
                checks["labels_preserved"] = False
                errors.append({"kind": "content_changed", "owner": fid,
                               "detail": "文字标签与输入不一致"})
        elif figure.get("kind") == "generated":
            expected_nodes = figure.get("expected_nodes")
            if expected_nodes is not None and stats_after["nodes"] != expected_nodes:
                checks["content_preserved"] = False
                errors.append({"kind": "content_changed", "owner": fid,
                               "detail": f"节点数 {stats_after['nodes']} != 规格 {expected_nodes}"})
            if figure.get("expected_labels") is not None:
                if Counter(stats_after["texts"]) != Counter(figure["expected_labels"]):
                    checks["labels_preserved"] = False
                    errors.append({"kind": "content_changed", "owner": fid,
                                   "detail": "文字标签与规格不一致"})

        used = set()
        for element in root.iter():
            for attr in ("data-class", "data-type"):
                if element.get(attr):
                    used.add(element.get(attr))
            raw = element.get("data-asset")
            if raw:
                used.add(raw)
        missing = []
        for cls in used:
            item = classes.get(cls)
            if item is None and cls not in allowed_asset_ids:
                missing.append(cls)
            elif item and item.get("source") == "file" and not item.get("file"):
                missing.append(cls)
        if missing:
            checks["assets_resolved"] = False
            errors.append({"kind": "asset_unresolved", "owner": fid,
                           "detail": "未映射的 object class：" + ", ".join(sorted(missing))})

        png = figure.get("png_path")
        if not png or not Path(png).is_file() or Path(png).stat().st_size == 0:
            checks["previews"] = False
            errors.append({"kind": "preview_missing", "owner": fid,
                           "detail": "缺少 PNG 预览（或渲染失败，见 render 说明）"})

    counts: dict[str, int] = {}
    for error in errors:
        counts[error["kind"]] = counts.get(error["kind"], 0) + 1
    return {"status": "pass" if not errors else "needs_fix", "figures": len(figures),
            "checks": checks, "errors": errors,
            "counts": {"errors": len(errors), "by_kind": counts}}
