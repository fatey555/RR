"""SVG toolkit: read a figure, see its visual language, restyle it without moving content.

Restyling here is attribute surgery, not redrawing: an existing figure keeps every
element and every label, and only fill/stroke colours, font-family and stroke-width
are rewritten to the series style. That is why "content preserved" can be checked by
counting elements and comparing text before and after.

Colour distance is measured in CIELAB so "these two blues are nearly the same" is a
number the verifier can use, not an opinion.
"""
from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
ATTRS = ("fill", "stroke", "font-family", "font-size", "stroke-width", "style")

NAMED = {
    "black": "#000000", "white": "#ffffff", "red": "#ff0000", "green": "#008000",
    "blue": "#0000ff", "gray": "#808080", "grey": "#808080", "orange": "#ffa500",
    "yellow": "#ffff00", "purple": "#800080", "teal": "#008080", "navy": "#000080",
}
HEX3 = re.compile(r"^#([0-9a-fA-F])([0-9a-fA-F])([0-9a-fA-F])$")
HEX6 = re.compile(r"^#([0-9a-fA-F]{6})$")
RGB = re.compile(r"rgba?\(\s*([0-9.]+)\s*,\s*([0-9.]+)\s*,\s*([0-9.]+)")


def parse_color(value: str | None) -> str | None:
    """Normalise a colour to lower-case #rrggbb; None for none/url()/transparent."""
    if value is None:
        return None
    text = value.strip()
    if not text or text.lower() in {"none", "transparent", "currentcolor", "inherit"}:
        return None
    if text.startswith("url(") or text.startswith("#") and len(text) > 7:
        # url() paints and paint-server ids (#grad) are not flat colours
        if text.startswith("url("):
            return None
    low = text.lower()
    if low in NAMED:
        return NAMED[low]
    m = HEX6.match(text)
    if m:
        return "#" + m.group(1).lower()
    m = HEX3.match(text)
    if m:
        return "#" + "".join(c * 2 for c in m.groups()).lower()
    m = RGB.match(text)
    if m:
        return "#%02x%02x%02x" % tuple(min(255, max(0, int(round(float(x))))) for x in m.groups())
    return None


def _linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def rgb_to_lab(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    r, g, b = _linear(r), _linear(g), _linear(b)
    x = r * 0.4124564 + g * 0.3575761 + b * 0.1804375
    y = r * 0.2126729 + g * 0.7151522 + b * 0.0721750
    z = r * 0.0193339 + g * 0.1191920 + b * 0.9503041

    def f(t):
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116

    fx, fy, fz = f(x / 0.95047), f(y / 1.0), f(z / 1.08883)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def delta_e(a: str, b: str) -> float:
    la, aa, ba = rgb_to_lab(a)
    lb, ab, bb = rgb_to_lab(b)
    return math.sqrt((la - lb) ** 2 + (aa - ab) ** 2 + (ba - bb) ** 2)


def local(tag: str) -> str:
    return tag.split("}", 1)[1] if "}" in tag else tag


def parse(svg_text: str) -> ET.Element:
    return ET.fromstring(svg_text)


def serialize(root: ET.Element) -> str:
    ET.register_namespace("", SVG_NS)
    body = ET.tostring(root, encoding="unicode")
    return body if body.lstrip().startswith("<svg") else body


def viewbox(root: ET.Element) -> tuple[float, float, float, float]:
    vb = root.get("viewBox")
    if vb:
        parts = [float(p) for p in re.split(r"[ ,]+", vb.strip()) if p]
        if len(parts) == 4:
            return tuple(parts)  # type: ignore
    width = float(re.sub(r"[^0-9.]", "", root.get("width") or "640") or 640)
    height = float(re.sub(r"[^0-9.]", "", root.get("height") or "420") or 420)
    return 0.0, 0.0, width, height


def stats(svg_text: str) -> dict:
    """Everything the style layer needs to know about one figure."""
    root = parse(svg_text)
    fills: dict[str, int] = {}
    strokes: dict[str, int] = {}
    fonts: dict[str, int] = {}
    sizes: dict[str, int] = {}
    widths: dict[str, int] = {}
    texts: list[str] = []
    elements = 0
    shapes = 0
    nodes = 0
    for element in root.iter():
        name = local(element.tag)
        if name in {"svg", "defs", "style", "title", "desc", "metadata"}:
            continue
        elements += 1
        if name in {"rect", "circle", "ellipse", "line", "polygon", "polyline", "path"}:
            shapes += 1
        classes = (element.get("class") or "") + " " + (element.get("data-node") or "")
        if "node" in classes or element.get("data-node") is not None:
            nodes += 1
        style = element.get("style") or ""
        inline = dict(re.findall(r"([a-zA-Z-]+)\s*:\s*([^;]+)", style))
        for key, bucket in (("fill", fills), ("stroke", strokes)):
            raw = element.get(key) or inline.get(key)
            color = parse_color(raw)
            if color:
                bucket[color] = bucket.get(color, 0) + 1
        family = element.get("font-family") or inline.get("font-family")
        if family:
            fonts[family.strip()] = fonts.get(family.strip(), 0) + 1
        size = element.get("font-size") or inline.get("font-size")
        if size:
            sizes[str(size).strip()] = sizes.get(str(size).strip(), 0) + 1
        sw = element.get("stroke-width") or inline.get("stroke-width")
        if sw:
            widths[str(sw).strip()] = widths.get(str(sw).strip(), 0) + 1
        if name in {"text", "tspan"} and element.text and element.text.strip():
            texts.append(element.text.strip())
    return {"fills": fills, "strokes": strokes, "fonts": fonts, "font_sizes": sizes,
            "stroke_widths": widths, "texts": texts, "elements": elements,
            "shapes": shapes, "nodes": nodes,
            "viewbox": viewbox(root)}


def dominant(colors: dict[str, int]) -> list[tuple[str, int]]:
    return sorted(colors.items(), key=lambda kv: (-kv[1], kv[0]))


def _style_updates(element: ET.Element, updates: dict[str, str]) -> None:
    style = element.get("style")
    if style:
        inline = dict(re.findall(r"([a-zA-Z-]+)\s*:\s*([^;]+)", style))
        inline.update({k: v for k, v in updates.items() if v is not None})
        element.set("style", ";".join(f"{k}:{v}" for k, v in inline.items()))
    for key, value in updates.items():
        if value is not None and element.get(key) is not None:
            element.set(key, value)


def restyle(svg_text: str, style: dict) -> tuple[str, dict]:
    """Rewrite colours/fonts/stroke on every element; keep every element and text."""
    root = parse(svg_text)
    palette = style["palette"]
    color_map: dict[str, str] = {}

    def map_color(hex_color: str) -> str:
        if hex_color in color_map:
            return color_map[hex_color]
        if hex_color in {"#ffffff", "#fefefe", "#fffffe"}:
            color_map[hex_color] = hex_color
            return hex_color
        nearest = min(palette.values(), key=lambda token: delta_e(hex_color, token["hex"]))
        target = nearest["hex"]
        color_map[hex_color] = target
        return target

    allowed_sizes = style["fonts"]["sizes"]
    size_values = [float(re.sub(r"[^0-9.]", "", str(v)) or 12) for v in allowed_sizes.values()]

    def map_size(raw: str) -> str:
        try:
            value = float(re.sub(r"[^0-9.]", "", raw) or 0)
        except ValueError:
            return str(allowed_sizes["body"])
        nearest = min(size_values, key=lambda s: abs(s - value))
        for name, size in allowed_sizes.items():
            if float(size) == nearest:
                return f"{int(nearest) if float(nearest).is_integer() else nearest}"
        return str(allowed_sizes["body"])

    def map_stroke(_raw: str) -> str:
        width = style["stroke"]["shape"]
        return f"{int(width) if float(width).is_integer() else width}"

    stroke_allowed = {style["stroke"]["shape"], style["stroke"]["connector"]}
    for element in root.iter():
        name = local(element.tag)
        if name in {"svg", "defs", "style", "title", "desc", "metadata"}:
            continue
        updates: dict[str, str] = {}
        for key in ("fill", "stroke"):
            raw = element.get(key)
            if raw and raw.startswith("url("):
                continue
            color = parse_color(raw)
            if color:
                updates[key] = map_color(color)
        style_text = element.get("style") or ""
        inline = dict(re.findall(r"([a-zA-Z-]+)\s*:\s*([^;]+)", style_text))
        for key in ("fill", "stroke"):
            raw = inline.get(key)
            if raw and not raw.strip().startswith("url("):
                color = parse_color(raw)
                if color:
                    updates[key] = map_color(color)
        if element.get("font-family") or inline.get("font-family"):
            updates["font-family"] = style["fonts"]["family"]
        if name in {"text", "tspan"}:
            # labels always use the ink colour: a label mapped to the same colour as
            # the box behind it would be invisible, which is a readability fault.
            ink = palette.get("ink") or palette.get("primary")
            if ink:
                updates["fill"] = ink["hex"]
        if element.get("font-size") or inline.get("font-size"):
            updates["font-size"] = map_size(element.get("font-size") or inline.get("font-size"))
        sw = element.get("stroke-width") or inline.get("stroke-width")
        if sw:
            try:
                numeric = float(str(sw).replace("px", "").strip())
                # quantise to the two allowed classes by distance
                nearest = min(stroke_allowed, key=lambda w: abs(float(w) - numeric))
                updates["stroke-width"] = f"{int(nearest) if float(nearest).is_integer() else nearest}"
            except ValueError:
                updates["stroke-width"] = str(style["stroke"]["shape"])
        if updates:
            _style_updates(element, updates)

    root.set("data-style", style["style_id"])
    root.set("data-style-hash", style["hash"])
    return serialize(root), color_map


def color_violations(svg_text: str, palette: dict) -> list[str]:
    allowed = {token["hex"].lower() for token in palette.values()}
    allowed |= {"#ffffff", "#000000"}
    out = []
    for element in parse(svg_text).iter():
        for key in ("fill", "stroke"):
            raw = element.get(key)
            if raw and raw.startswith("url("):
                continue
            color = parse_color(raw)
            if color and color not in allowed:
                out.append(color)
        inline = dict(re.findall(r"([a-zA-Z-]+)\s*:\s*([^;]+)", element.get("style") or ""))
        for key in ("fill", "stroke"):
            raw = inline.get(key)
            if raw and not raw.strip().startswith("url("):
                color = parse_color(raw)
                if color and color not in allowed:
                    out.append(color)
    return out


def font_violations(svg_text: str, family: str) -> list[str]:
    out = []
    for element in parse(svg_text).iter():
        value = element.get("font-family")
        inline = dict(re.findall(r"([a-zA-Z-]+)\s*:\s*([^;]+)", element.get("style") or ""))
        if inline.get("font-family"):
            value = inline["font-family"]
        if value and value.strip() != family:
            out.append(value.strip())
    return out


def stroke_violations(svg_text: str, allowed: list[float]) -> list[str]:
    allowed_set = {f"{int(w) if float(w).is_integer() else w}" for w in allowed}
    out = []
    for element in parse(svg_text).iter():
        value = element.get("stroke-width")
        inline = dict(re.findall(r"([a-zA-Z-]+)\s*:\s*([^;]+)", element.get("style") or ""))
        if inline.get("stroke-width"):
            value = inline["stroke-width"]
        if value and value.strip() not in allowed_set:
            out.append(value.strip())
    return out
