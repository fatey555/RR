"""Read the template's structure: size, theme fonts/colours, layouts, placeholders,
a type-scale ladder and the content box. Used for placement and for verification.

Nothing here changes the template. The report it produces (template_report.json)
records what was found and which layouts were chosen for title / content slides.
"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

from pptx import Presentation

DEFAULT_SIZES = [9, 10, 12, 14, 16, 18, 20, 24, 28, 32, 36, 40]


def _theme(path: Path) -> dict:
    theme = {"major_latin": None, "minor_latin": None, "major_ea": None, "minor_ea": None,
             "colors": {}}
    try:
        with zipfile.ZipFile(path) as archive:
            themes = [n for n in archive.namelist()
                      if n.startswith("ppt/theme/") and n.endswith(".xml")]
            if not themes:
                return theme
            xml = archive.read(themes[0]).decode("utf-8", "ignore")
        for key, tag in (("major_latin", "majorFont"), ("minor_latin", "minorFont")):
            match = re.search(r"<a:%s>.*?<a:latin typeface=\"([^\"]*)\"" % tag, xml, re.S)
            if match:
                theme[key] = match.group(1) or None
            match = re.search(r"<a:%s>.*?<a:ea typeface=\"([^\"]*)\"" % tag, xml, re.S)
            if match:
                theme[key.replace("latin", "ea")] = match.group(1) or None
        for name in ("dk1", "lt1", "dk2", "lt2", "accent1", "accent2", "accent3",
                     "accent4", "accent5", "accent6"):
            match = re.search(r"<a:%s>(.*?)</a:%s>" % (name, name), xml, re.S)
            if not match:
                continue
            body = match.group(1)
            srgb = re.search(r"<a:srgbClr\s+val=\"([0-9A-Fa-f]{6})\"", body)
            sysclr = re.search(r"<a:sysClr[^>]*lastClr=\"([0-9A-Fa-f]{6})\"", body)
            theme["colors"][name] = (srgb.group(1) if srgb else
                                     sysclr.group(1) if sysclr else None)
    except Exception:
        pass
    return theme


def _layout_sizes(path: Path) -> set[int]:
    sizes: set[int] = set()
    try:
        with zipfile.ZipFile(path) as archive:
            for name in archive.namelist():
                if name.startswith("ppt/slideLayouts/") and name.endswith(".xml"):
                    xml = archive.read(name).decode("utf-8", "ignore")
                    sizes |= {int(v) // 100 for v in re.findall(r'sz="(\d+)"', xml)}
    except Exception:
        pass
    return sizes


def _fonts_found(names: set[str]) -> dict:
    found: dict[str, bool] = {}
    try:
        from matplotlib import font_manager
        families = {f.name.lower() for f in font_manager.fontManager.ttflist}
        for name in sorted(n for n in names if n):
            found[name] = name.lower() in families
    except Exception:
        for name in sorted(n for n in names if n):
            found[name] = None
    return found


def profile(path: str | Path) -> dict:
    path = Path(path)
    prs = Presentation(str(path))
    width_in = prs.slide_width / 914400
    height_in = prs.slide_height / 914400
    layouts = []
    for layout in prs.slide_layouts:
        placeholders = []
        for ph in layout.placeholders:
            try:
                ptype = str(ph.placeholder_format.type)
            except Exception:
                ptype = "?"
            placeholders.append({
                "name": ph.name, "type": ptype, "idx": int(ph.placeholder_format.idx),
                "x": round(ph.left / 914400, 2), "y": round(ph.top / 914400, 2),
                "w": round(ph.width / 914400, 2), "h": round(ph.height / 914400, 2)})
        layouts.append({"name": layout.name, "placeholders": placeholders})

    sizes = _layout_sizes(path) | set(DEFAULT_SIZES)
    title_ladder = sorted({s for s in sizes if 20 <= s <= 44}, reverse=True) or [36, 32, 28, 24, 20]
    body_ladder = sorted({s for s in sizes if 12 <= s <= 32}, reverse=True) or [28, 24, 20, 18, 16, 14, 12]
    footer_size = next((s for s in sorted(sizes) if 8 <= s <= 12), 10)
    theme = _theme(path)

    # chosen content layout: title + body (same rule as the builder)
    content_layout = None
    title_layout = None
    for layout in layouts:
        kinds = [p["type"] for p in layout["placeholders"]]
        if title_layout is None and ("TITLE" in kinds or "CENTER_TITLE" in kinds) and \
                "SUBTITLE" in kinds:
            title_layout = layout
        if content_layout is None and ("TITLE" in kinds or "CENTER_TITLE" in kinds) and \
                any(kind in {"BODY", "OBJECT"} for kind in kinds) and "SUBTITLE" not in kinds:
            content_layout = layout
    content_layout = content_layout or next((l for l in layouts if l["name"]), None)
    content_box = {"x": 0.5, "y": 1.5, "w": round(width_in - 1.0, 2),
                   "h": round(height_in - 2.0, 2)}
    if content_layout:
        body = next((p for p in content_layout["placeholders"]
                     if p["type"] in {"BODY", "OBJECT"}), None)
        if body:
            content_box = {"x": body["x"], "y": body["y"], "w": body["w"], "h": body["h"]}
    theme_fonts = {name for name in (theme.get("major_latin"), theme.get("minor_latin"),
                                     theme.get("major_ea"), theme.get("minor_ea")) if name}
    return {
        "template": str(path), "size_in": {"width": round(width_in, 3),
                                           "height": round(height_in, 3)},
        "layouts": [l["name"] for l in layouts],
        "layout_details": layouts,
        "theme": theme,
        "fonts_found": _fonts_found(theme_fonts),
        "ladder": {"title": title_ladder, "body": body_ladder, "footer": footer_size,
                   "floor": min(body_ladder)},
        "content_box": content_box,
        "chosen": {"title_layout": title_layout["name"] if title_layout else None,
                   "content_layout": content_layout["name"] if content_layout else None},
    }


def load_report(out_dir: Path) -> dict:
    path = out_dir / "template_report.json"
    if path.is_file():
        import json
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}
