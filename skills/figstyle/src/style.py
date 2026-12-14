"""Build the series style and the asset map from what the case and figures give.

The style is a closed set of tokens (palette roles, a font stack, two stroke widths,
four text sizes). A figure is "in style" when every paint in it is one of the palette
colours, the font is the stack, and the stroke is one of the two widths. New figures
and restyled figures are held to the same object.

The asset map says which object class uses which asset; when a class has no supplied
asset, a small vector glyph is registered for it so the map is still complete and the
new figure is drawn consistently.
"""
from __future__ import annotations

import hashlib
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import svgtools

DEFAULT_PALETTE = [
    ("primary", "#0072B2"), ("secondary", "#E69F00"), ("accent", "#009E73"),
    ("ink", "#333333"), ("muted", "#BDBDBD"),
]

GLYPHS = {
    "default": "roundrect",
    "process": "roundrect",
    "step": "roundrect",
    "data": "rect",
    "object": "circle",
    "molecule": "hexagon",
    "cell": "circle",
    "node": "circle",
    "decision": "diamond",
    "input": "parallelogram",
    "output": "parallelogram",
}


def _hex(value) -> str | None:
    color = svgtools.parse_color(str(value)) if value else None
    return color


def load_style(case: dict, figure_texts: dict[str, str]) -> dict:
    spec = {}
    for key in ("style", "style_rules", "style_config", "figure_style"):
        if isinstance(case.get(key), dict):
            spec = case[key]
            break
    if isinstance(case.get("palette"), list):
        spec.setdefault("palette", case["palette"])

    # palette
    tokens: dict[str, dict] = {}
    palette_spec = spec.get("palette")
    if isinstance(palette_spec, dict):
        for role, value in palette_spec.items():
            color = _hex(value.get("hex") if isinstance(value, dict) else value)
            if color:
                tokens[role] = {"hex": color, "role": role}
    elif isinstance(palette_spec, list):
        roles = ["primary", "secondary", "accent", "ink", "muted", "extra1", "extra2", "extra3"]
        for index, value in enumerate(palette_spec):
            color = _hex(value)
            if color:
                tokens[roles[index] if index < len(roles) else f"color{index}"] = {
                    "hex": color, "role": roles[index] if index < len(roles) else f"color{index}"}
    if not tokens and figure_texts:
        # take the most frequent non-neutral colours across the given figures
        counts: dict[str, int] = {}
        for text in figure_texts.values():
            for color, count in svgtools.stats(text)["fills"].items():
                if color not in {"#ffffff", "#000000"}:
                    counts[color] = counts.get(color, 0) + count
        top = svgtools.dominant(counts)[:4]
        roles = ["primary", "secondary", "accent", "extra"]
        for index, (color, _count) in enumerate(top):
            tokens[roles[index]] = {"hex": color, "role": roles[index]}
    if not tokens:
        for role, color in DEFAULT_PALETTE:
            tokens[role] = {"hex": color, "role": role}
    for role, color in DEFAULT_PALETTE:
        tokens.setdefault(role, {"hex": color, "role": role})

    # fonts and sizes
    families: dict[str, int] = {}
    for text in figure_texts.values():
        for family, count in svgtools.stats(text)["fonts"].items():
            families[family] = families.get(family, 0) + count
    family = spec.get("font_family") or spec.get("font") or (
        svgtools.dominant(families)[0][0] if families else "Noto Sans SC, DejaVu Sans, Arial, sans-serif")
    if isinstance(family, list):
        family = ", ".join(family)
    sizes = {"title": 18, "label": 13, "body": 12, "caption": 10}
    if isinstance(spec.get("font_sizes"), dict):
        sizes.update({str(k): v for k, v in spec["font_sizes"].items()})

    stroke_spec = spec.get("stroke") if isinstance(spec.get("stroke"), dict) else {}
    stroke = {"shape": float(stroke_spec.get("shape", 2.0)),
              "connector": float(stroke_spec.get("connector", 1.5))}

    style = {
        "style_id": str(spec.get("style_id") or "figstyle-1.0"),
        "palette": tokens,
        "palette_order": [tokens[k]["hex"] for k in tokens],
        "fonts": {"family": family, "sizes": sizes},
        "stroke": stroke,
        "corner_radius": float(spec.get("corner_radius", 8)),
        "canvas": spec.get("canvas") or {"width": 720, "height": 440, "margin": 28},
        "rules": {
            "palette": "所有 fill/stroke 取调色板中的颜色（#ffffff 背景与 #000000 文字除外）",
            "font": f"所有文字使用同一字体栈：{family}",
            "stroke": f"形状描边 {stroke['shape']}，连接线 {stroke['connector']}",
            "size": "字号就近归到 title/label/body/caption 四档",
        },
    }
    payload = json.dumps({k: style[k] for k in ("palette", "fonts", "stroke", "style_id")},
                         sort_keys=True, ensure_ascii=False)
    style["hash"] = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]
    return style


def build_assets(case: dict, input_dir: Path, figure_texts: dict[str, str]) -> dict:
    """Map object class -> asset; supplied files are kept, missing classes get a glyph."""
    assets_in = case.get("assets") or case.get("asset_map") or case.get("materials") or []
    mapping: dict[str, dict] = {}
    if isinstance(assets_in, dict):
        assets_in = [{"class": k, "asset": v} for k, v in assets_in.items()]
    for item in assets_in if isinstance(assets_in, list) else []:
        if not isinstance(item, dict):
            continue
        cls = item.get("class") or item.get("object") or item.get("type") or item.get("id")
        asset = item.get("asset") or item.get("file") or item.get("path") or item.get("name")
        if not cls:
            continue
        path = Path(asset) if asset else None
        if path and not path.is_absolute():
            path = input_dir / path
        mapping[str(cls)] = {
            "class": str(cls), "asset_id": item.get("asset_id") or item.get("id") or str(cls),
            "source": "file" if path and path.is_file() else "glyph",
            "file": asset if path and path.is_file() else None,
            "glyph": GLYPHS.get(str(cls).lower(), "roundrect"),
        }
    # classes that appear in the figures but have no asset
    used_classes = set()
    for text in figure_texts.values():
        for element in svgtools.parse(text).iter():
            for attr in ("data-class", "data-type"):
                if element.get(attr):
                    used_classes.add(element.get(attr))
            cls = element.get("class") or ""
            for token in cls.split():
                if token and token not in {"node", "shape", "text", "label", "edge"}:
                    used_classes.add(token)
    for cls in sorted(used_classes):
        if cls not in mapping:
            mapping[cls] = {"class": cls, "asset_id": cls, "source": "glyph",
                            "file": None, "glyph": GLYPHS.get(cls.lower(), "roundrect")}
    for cls in ("default", "node"):
        if cls not in mapping:
            mapping[cls] = {"class": cls, "asset_id": cls, "source": "glyph",
                            "file": None, "glyph": "roundrect"}
    return {"classes": mapping,
            "note": "同一 object class 在所有图中使用同一 asset/glyph；新增图直接查表复用"}


def glyph_svg(glyph: str, color: str, size: float = 56, stroke=2.0) -> str:
    """A tiny vector glyph in the series palette, used when no asset file is given."""
    c = size / 2
    half = size * 0.32
    stroke_text = str(int(float(stroke))) if float(stroke).is_integer() else str(stroke)
    common = f'fill="{color}" fill-opacity="0.18" stroke="{color}" stroke-width="{stroke_text}"'
    if glyph == "circle":
        return f'<circle cx="{c}" cy="{c}" r="{half}" {common}/>'
    if glyph == "diamond":
        return (f'<polygon points="{c},{c - half} {c + half},{c} {c},{c + half} {c - half},{c}" '
                f'{common}/>')
    if glyph == "hexagon":
        pts = " ".join(f"{c + half * __import__('math').cos(__import__('math').radians(a))},"
                       f"{c + half * __import__('math').sin(__import__('math').radians(a))}"
                       for a in range(0, 360, 60))
        return f'<polygon points="{pts}" {common}/>'
    if glyph == "parallelogram":
        return (f'<polygon points="{c - half + 6},{c - half} {c + half + 6},{c - half} '
                f'{c + half - 6},{c + half} {c - half - 6},{c + half}" {common}/>')
    if glyph == "rect":
        return f'<rect x="{c - half}" y="{c - half * 0.7}" width="{half * 2}" height="{half * 1.4}" {common}/>'
    return (f'<rect x="{c - half}" y="{c - half * 0.7}" width="{half * 2}" height="{half * 1.4}" '
            f'rx="6" {common}/>')
