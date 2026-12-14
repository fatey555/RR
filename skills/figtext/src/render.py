"""Render an SVG to a PNG preview without requiring cairo.

Order of attempts: cairosvg (if installed), then rsvg-convert / inkscape / magick,
then a built-in rasteriser over the common SVG subset (rect, circle, ellipse, line,
polygon, polyline, path M/L/H/V/C/Q/Z, text, translate). The built-in path keeps the
skill usable on a minimal image; when even that fails the caller records the failure
instead of claiming a preview exists.

The preview is a convenience for inspection — the editable deliverable is the SVG,
and the verifier checks the SVG, not the raster.
"""
from __future__ import annotations

import math
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import svgtools

FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\segoeui.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
]


def _font(size: int):
    from PIL import ImageFont
    for path in FONT_CANDIDATES:
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


_COVERAGE: dict[str, set[int]] = {}


def _coverage(path: str) -> set[int]:
    if path in _COVERAGE:
        return _COVERAGE[path]
    codes: set[int] = set()
    try:
        from fontTools.ttLib import TTFont
        font = TTFont(path, fontNumber=0, lazy=True)
        codes = set(font.getBestCmap().keys())
        font.close()
    except Exception:
        pass
    _COVERAGE[path] = codes
    return codes


def _font_for(text: str, size: int):
    """Pick the first candidate font that covers every non-space character of text."""
    from PIL import ImageFont
    needed = {ord(ch) for ch in text if not ch.isspace()}
    best, best_score, fallback = None, -1, None
    for path in FONT_CANDIDATES:
        if not Path(path).is_file():
            continue
        try:
            font = ImageFont.truetype(path, size)
        except Exception:
            continue
        if fallback is None:
            fallback = font
        covered = _coverage(path)
        score = len(needed & covered) if covered else 0
        if needed and needed <= covered:
            return font
        if score > best_score:
            best, best_score = font, score
    return fallback if fallback is not None else _font(size)


def _num(value, default=0.0):
    if value is None:
        return default
    try:
        return float(str(value).replace("px", "").strip())
    except ValueError:
        return default


def _parse_points(text: str) -> list[tuple[float, float]]:
    nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", text or "")]
    return [(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]


def _flatten_path(d: str) -> list[list[tuple[float, float]]]:
    """Very small path flattener: M/L/H/V/C/Q/Z, absolute and relative."""
    tokens = re.findall(r"[MmLlHhVvCcQqZz]|-?\d+(?:\.\d+)?", d or "")
    polygons: list[list[tuple[float, float]]] = []
    current: list[tuple[float, float]] = []
    x = y = 0.0
    i = 0
    command = "M"

    def close_current():
        nonlocal current
        if current:
            polygons.append(current)
        current = []

    while i < len(tokens):
        token = tokens[i]
        if re.match(r"[MmLlHhVvCcQqZz]", token):
            command = token
            i += 1
            if command in "Zz":
                close_current()
                continue
        if command in "Mm":
            nx, ny = float(tokens[i]), float(tokens[i + 1])
            i += 2
            if command == "m":
                nx += x
                ny += y
            x, y = nx, ny
            close_current()
            current = [(x, y)]
            command = "L" if command == "M" else "l"
        elif command in "Ll":
            nx, ny = float(tokens[i]), float(tokens[i + 1])
            i += 2
            if command == "l":
                nx += x
                ny += y
            x, y = nx, ny
            current.append((x, y))
        elif command in "Hh":
            nx = float(tokens[i])
            i += 1
            x = x + nx if command == "h" else nx
            current.append((x, y))
        elif command in "Vv":
            ny = float(tokens[i])
            i += 1
            y = y + ny if command == "v" else ny
            current.append((x, y))
        elif command in "Cc":
            x1, y1, x2, y2, x3, y3 = (float(t) for t in tokens[i:i + 6])
            i += 6
            if command == "c":
                x1 += x; y1 += y; x2 += x; y2 += y; x3 += x; y3 += y
            for t in (0.25, 0.5, 0.75, 1.0):
                cx = (1 - t) ** 3 * x + 3 * (1 - t) ** 2 * t * x1 + 3 * (1 - t) * t * t * x2 + t ** 3 * x3
                cy = (1 - t) ** 3 * y + 3 * (1 - t) ** 2 * t * y1 + 3 * (1 - t) * t * t * y2 + t ** 3 * y3
                current.append((cx, cy))
            x, y = x3, y3
        elif command in "Qq":
            x1, y1, x2, y2 = (float(t) for t in tokens[i:i + 4])
            i += 4
            if command == "q":
                x1 += x; y1 += y; x2 += x; y2 += y
            for t in (0.33, 0.66, 1.0):
                cx = (1 - t) ** 2 * x + 2 * (1 - t) * t * x1 + t ** 2 * x2
                cy = (1 - t) ** 2 * y + 2 * (1 - t) * t * y1 + t ** 2 * y2
                current.append((cx, cy))
            x, y = x2, y2
        else:
            i += 1
    close_current()
    return polygons


def _translate(transform: str | None) -> tuple[float, float]:
    if not transform:
        return 0.0, 0.0
    m = re.search(r"translate\(\s*(-?[\d.]+)[ ,]+(-?[\d.]+)\s*\)", transform)
    if m:
        return float(m.group(1)), float(m.group(2))
    m = re.search(r"translate\(\s*(-?[\d.]+)\s*\)", transform)
    return (float(m.group(1)), 0.0) if m else (0.0, 0.0)


def rasterise(svg_text: str, out_path: Path, scale: float = 2.0) -> dict:
    """Built-in fallback renderer. Returns counts of drawn and skipped elements."""
    from PIL import Image, ImageDraw

    root = svgtools.parse(svg_text)
    vx, vy, vw, vh = svgtools.viewbox(root)
    if vw <= 0 or vh <= 0:
        vw, vh = 640.0, 420.0
    width = max(1, int(vw * scale))
    height = max(1, int(vh * scale))
    canvas = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(canvas)
    drawn = skipped = 0

    def S(px, py, ox, oy):
        return (px + ox - vx) * scale, (py + oy - vy) * scale

    def colors(element, ox, oy):
        fill = svgtools.parse_color(element.get("fill")) or "#000000"
        stroke = svgtools.parse_color(element.get("stroke")) or None
        width_px = _num(element.get("stroke-width"), 1.0) * scale
        return fill, stroke, width_px

    def walk(element, ox=0.0, oy=0.0):
        nonlocal drawn, skipped
        tx, ty = _translate(element.get("transform"))
        ox += tx
        oy += ty
        name = svgtools.local(element.tag)
        if name in {"defs", "style", "title", "desc", "metadata"}:
            return
        if name == "rect":
            x, y = _num(element.get("x")) + ox, _num(element.get("y")) + oy
            w, h = _num(element.get("width")), _num(element.get("height"))
            fill, stroke, sw = colors(element, ox, oy)
            rx = _num(element.get("rx"), 0) * scale
            box = [S(x, y, 0, 0), S(x + w, y + h, 0, 0)]
            if rx > 0:
                draw.rounded_rectangle(box, radius=rx, fill=fill, outline=stroke, width=max(1, int(sw)))
            else:
                draw.rectangle(box, fill=fill, outline=stroke, width=max(1, int(sw)))
            drawn += 1
        elif name == "circle":
            cx, cy = _num(element.get("cx")) + ox, _num(element.get("cy")) + oy
            r = _num(element.get("r"))
            fill, stroke, sw = colors(element, ox, oy)
            x0, y0 = S(cx - r, cy - r, 0, 0)
            x1, y1 = S(cx + r, cy + r, 0, 0)
            draw.ellipse([x0, y0, x1, y1], fill=fill, outline=stroke, width=max(1, int(sw)))
            drawn += 1
        elif name == "ellipse":
            cx, cy = _num(element.get("cx")) + ox, _num(element.get("cy")) + oy
            rx, ry = _num(element.get("rx")), _num(element.get("ry"))
            fill, stroke, sw = colors(element, ox, oy)
            x0, y0 = S(cx - rx, cy - ry, 0, 0)
            x1, y1 = S(cx + rx, cy + ry, 0, 0)
            draw.ellipse([x0, y0, x1, y1], fill=fill, outline=stroke, width=max(1, int(sw)))
            drawn += 1
        elif name == "line":
            x1, y1 = S(_num(element.get("x1")) + ox, _num(element.get("y1")) + oy, 0, 0)
            x2, y2 = S(_num(element.get("x2")) + ox, _num(element.get("y2")) + oy, 0, 0)
            _, stroke, sw = colors(element, ox, oy)
            draw.line([x1, y1, x2, y2], fill=stroke or "#000000", width=max(1, int(sw)))
            drawn += 1
        elif name in {"polygon", "polyline"}:
            pts = _parse_points(element.get("points"))
            fill, stroke, sw = colors(element, ox, oy)
            if pts:
                pts = [S(px + ox, py + oy, 0, 0) for px, py in pts]
                if name == "polygon":
                    draw.polygon(pts, fill=fill, outline=stroke)
                else:
                    draw.line(pts, fill=stroke or "#000000", width=max(1, int(sw)))
                drawn += 1
        elif name == "path":
            fill, stroke, sw = colors(element, ox, oy)
            for polygon in _flatten_path(element.get("d") or ""):
                pts = [S(px + ox, py + oy, 0, 0) for px, py in polygon]
                if len(pts) >= 3 and fill and fill != "none":
                    draw.polygon(pts, fill=fill, outline=stroke)
                elif len(pts) >= 2:
                    draw.line(pts, fill=stroke or fill or "#000000", width=max(1, int(sw)))
            drawn += 1
        elif name in {"text", "tspan"}:
            text = (element.text or "").strip()
            if text:
                x, y = S(_num(element.get("x")) + ox, _num(element.get("y")) + oy, 0, 0)
                fill = svgtools.parse_color(element.get("fill")) or "#000000"
                size = max(6, int(_num(element.get("font-size"), 12) * scale))
                font = _font_for(text, size)
                anchor = element.get("text-anchor") or "start"
                length = draw.textlength(text, font=font)
                if anchor == "middle":
                    x -= length / 2
                elif anchor == "end":
                    x -= length
                draw.text((x, y - size), text, fill=fill, font=font)
                drawn += 1
        for child in element:
            walk(child, ox, oy)

    walk(root)
    canvas.save(out_path)
    return {"method": "builtin-pil", "drawn": drawn, "skipped": skipped,
            "px": [width, height], "scale": scale}


def to_png(svg_path: Path, png_path: Path, target_width: int = 1200) -> dict:
    """Try every renderer; return which one worked (or why none did)."""
    svg_text = svg_path.read_text(encoding="utf-8")
    try:
        import cairosvg  # type: ignore
        cairosvg.svg2png(bytestring=svg_text.encode("utf-8"),
                         write_to=str(png_path), output_width=target_width)
        return {"method": "cairosvg", "px": None, "ok": True}
    except Exception:
        pass
    for name, args in (("rsvg-convert", ["rsvg-convert", "-w", str(target_width), "-o", str(png_path), str(svg_path)]),
                       ("inkscape", ["inkscape", str(svg_path), "--export-type=png",
                                     f"--export-filename={png_path}", f"--export-width={target_width}"]),
                       ("magick", ["magick", str(svg_path), "-resize", f"{target_width}x", str(png_path)])):
        if shutil.which(name):
            try:
                subprocess.run(args, capture_output=True, timeout=120)
                if png_path.is_file() and png_path.stat().st_size > 0:
                    return {"method": name, "px": None, "ok": True}
            except (OSError, subprocess.SubprocessError):
                continue
    try:
        root = svgtools.parse(svg_text)
        _, _, vw, vh = svgtools.viewbox(root)
        scale = target_width / vw if vw > 0 else 2.0
        info = rasterise(svg_text, png_path, scale=scale)
        info["ok"] = True
        return info
    except Exception as exc:  # pragma: no cover - reported, not hidden
        return {"method": "none", "ok": False, "error": str(exc)}
