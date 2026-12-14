"""Draw a new or replacement figure from a short object spec, in the series style.

Input is only what the case states: objects with an id, a label and a class, and
optional edges. Layout is deterministic (a grid, rows of three) so a rerun produces
the same figure byte for byte. Nothing scientific is invented: the labels come from
the spec, the classes choose the glyph/shape, the colours come from the style.
"""
from __future__ import annotations

import math
import xml.etree.ElementTree as ET

import svgtools
from style import glyph_svg

SVG_HEADER = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
              'width="{w}" height="{h}">')


def _w(value) -> str:
    """Format a width the way the style checker expects: 2 not 2.0."""
    number = float(value)
    return str(int(number)) if number.is_integer() else str(number)


def _esc(text: str) -> str:    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def _shape(x: float, y: float, w: float, h: float, glyph: str, color: str,
           stroke_width: float) -> str:
    fill = f'fill="{color}" fill-opacity="0.18" stroke="{color}" stroke-width="{stroke_width}"'
    if glyph == "circle":
        return (f'<ellipse cx="{x + w / 2}" cy="{y + h / 2}" rx="{min(w, h) / 2}" '
                f'ry="{min(w, h) / 2}" {fill}/>')
    if glyph == "diamond":
        return (f'<polygon points="{x + w / 2},{y} {x + w},{y + h / 2} '
                f'{x + w / 2},{y + h} {x},{y + h / 2}" {fill}/>')
    if glyph == "hexagon":
        pts = " ".join(f"{x + w / 2 + (w / 2) * math.cos(math.radians(a))},"
                       f"{y + h / 2 + (h / 2) * math.sin(math.radians(a))}"
                       for a in range(0, 360, 60))
        return f'<polygon points="{pts}" {fill}/>'
    if glyph == "parallelogram":
        return (f'<polygon points="{x + 10},{y} {x + w},{y} {x + w - 10},{y + h} '
                f'{x},{y + h}" {fill}/>')
    if glyph == "rect":
        return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" {fill}/>'
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" {fill}/>'


def new_figure(spec: dict, style: dict, assets: dict) -> tuple[str, dict]:
    """spec: {id, title?, objects:[{id,label,class?}], edges:[[a,b],...], keep:[...] }"""
    canvas = style["canvas"]
    width, height, margin = float(canvas["width"]), float(canvas["height"]), float(canvas["margin"])
    objects = spec.get("objects") or spec.get("nodes") or []
    edges = spec.get("edges") or []
    classes = assets["classes"]
    palette = style["palette"]
    order = [tokens["hex"] for tokens in palette.values()]
    font = style["fonts"]["family"]
    stroke_w = _w(style["stroke"]["shape"])
    conn_w = _w(style["stroke"]["connector"])

    parts = [SVG_HEADER.format(w=int(width), h=int(height))]
    parts.append(f'<rect x="0" y="0" width="{int(width)}" height="{int(height)}" fill="#ffffff"/>')
    if spec.get("title"):
        parts.append(f'<text x="{margin}" y="{margin + 6}" font-family="{_esc(font)}" '
                     f'font-size="{style["fonts"]["sizes"]["title"]}" fill="#000000">'
                     f'{_esc(spec["title"])}</text>')

    cols = 3 if len(objects) > 4 else max(1, len(objects))
    cell_w = (width - 2 * margin) / cols
    rows = max(1, math.ceil(len(objects) / cols))
    cell_h = (height - 2 * margin - 30) / rows
    box_w, box_h = cell_w * 0.62, min(cell_h * 0.5, 64)
    positions = {}
    for index, obj in enumerate(objects):
        row, col = divmod(index, cols)
        x = margin + col * cell_w + (cell_w - box_w) / 2
        y = margin + 30 + row * cell_h + (cell_h - box_h) / 2
        positions[str(obj.get("id"))] = (x, y, box_w, box_h)

    # connectors first, under the boxes
    for edge in edges:
        a, b = (edge[0], edge[1]) if isinstance(edge, (list, tuple)) else (edge.get("from"), edge.get("to"))
        if a not in positions or b not in positions:
            continue
        ax, ay, aw, ah = positions[a]
        bx, by, bw, bh = positions[b]
        x1, y1 = ax + aw / 2, ay + (ah if by > ay else 0)
        x2, y2 = bx + bw / 2, by + (0 if by > ay else bh)
        parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                     f'stroke="{order[3]}" stroke-width="{conn_w}" data-edge="1"/>')

    for index, obj in enumerate(objects):
        ident = str(obj.get("id"))
        x, y, w, h = positions[ident]
        cls = str(obj.get("class") or obj.get("type") or "default")
        asset = classes.get(cls) or classes.get("default") or {"asset_id": "default", "glyph": "roundrect"}
        color = order[index % max(1, len(order) - 2)] if len(order) > 2 else order[0]
        parts.append(_shape(x, y, w, h, asset.get("glyph", "roundrect"), color, stroke_w))
        parts.append(f'<text x="{x + w / 2:.1f}" y="{y + h / 2 + 4:.1f}" text-anchor="middle" '
                     f'font-family="{_esc(font)}" font-size="{style["fonts"]["sizes"]["label"]}" '
                     f'fill="#000000" data-node="{_esc(ident)}" data-class="{_esc(cls)}">'
                     f'{_esc(obj.get("label", ident))}</text>')

    parts.append('</svg>')
    text = "\n".join(parts)
    root = svgtools.parse(text)
    root.set("data-style", style["style_id"])
    root.set("data-style-hash", style["hash"])
    info = {"id": spec.get("id"), "kind": "generated", "nodes": len(objects),
            "edges": len(edges), "classes": sorted({str(o.get("class") or o.get("type") or "default")
                                                    for o in objects})}
    return svgtools.serialize(root), info


def style_board(style: dict, assets: dict) -> str:
    """A one-page style sheet: swatches, type scale, stroke samples and glyph assets."""
    canvas = style["canvas"]
    width, height = 720, 460
    font = style["fonts"]["family"]
    sizes = style["fonts"]["sizes"]
    palette = style["palette"]
    parts = [SVG_HEADER.format(w=width, h=height)]
    parts.append(f'<rect x="0" y="0" width="{width}" height="{height}" fill="#ffffff"/>')
    parts.append(f'<text x="24" y="40" font-family="{_esc(font)}" '
                 f'font-size="{sizes["title"]}" fill="#000000">Series style sheet</text>')
    x = 24
    for role, token in palette.items():
        parts.append(f'<rect x="{x}" y="60" width="96" height="48" fill="{token["hex"]}" '
                     f'stroke="{style["palette"].get("ink", token)["hex"]}" stroke-width="{_w(style["stroke"]["shape"])}"/>')
        parts.append(f'<text x="{x + 4}" y="126" font-family="{_esc(font)}" '
                     f'font-size="{sizes["caption"]}" fill="#000000">{_esc(role)} {token["hex"]}</text>')
        x += 104
    parts.append(f'<text x="24" y="168" font-family="{_esc(font)}" '
                 f'font-size="{sizes["label"]}" fill="#000000">Type scale — '
                 f'title {sizes["title"]} / label {sizes["label"]} / body {sizes["body"]} / caption {sizes["caption"]}</text>')
    parts.append(f'<line x1="24" y1="188" x2="696" y2="188" stroke="{palette["muted"]["hex"]}" '
                 f'stroke-width="{_w(style["stroke"]["connector"])}"/>')
    gx = 24
    for cls, item in list(assets["classes"].items())[:8]:
        color = palette["primary"]["hex"]
        glyph = item.get("glyph", "roundrect")
        parts.append(f'<g transform="translate({gx},210)">{glyph_svg(glyph, color, 56, _w(style["stroke"]["shape"]))}</g>')
        parts.append(f'<text x="{gx}" y="292" font-family="{_esc(font)}" '
                     f'font-size="{sizes["caption"]}" fill="#000000">{_esc(cls)}</text>')
        gx += 84
    parts.append('</svg>')
    root = svgtools.parse("\n".join(parts))
    root.set("data-style", style["style_id"])
    root.set("data-style-hash", style["hash"])
    return svgtools.serialize(root)
