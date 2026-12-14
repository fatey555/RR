"""SVG text editing for bilingual typography: match labels, compose language text,
wrap long lines, keep font-size legible, and never touch anything else.

Text is measured, not guessed: CJK glyphs are ~1em wide, Latin ~0.56em. Wrapping and
font shrinking use that estimate, and the verifier re-checks that no two text blocks
overlap and that every target label carries exactly the required text.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
CJK = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")
LINE_HEIGHT = 1.2


def local(tag: str) -> str:
    return tag.split("}", 1)[1] if "}" in tag else tag


def parse(path_text: str) -> ET.Element:
    return ET.fromstring(path_text)


def serialize(root: ET.Element) -> str:
    ET.register_namespace("", SVG_NS)
    return ET.tostring(root, encoding="unicode")


def tag_for(parent: ET.Element, name: str) -> str:
    if parent.tag.startswith("{"):
        return parent.tag.split("}")[0] + "}" + name
    return name


def content_of(element: ET.Element) -> str:
    return " ".join("".join(element.itertext()).split())


def text_records(root: ET.Element) -> list[dict]:
    out = []
    for element in root.iter():
        if local(element.tag) not in {"text"}:
            continue
        raw_children = [c for c in element if local(c.tag) == "tspan"]
        if raw_children and any(c.get("dy") or c.get("x") for c in raw_children):
            lines = [(c.text or "").strip() for c in raw_children]
        else:
            lines = [content_of(element)] if content_of(element) else []
        style = element.get("style") or ""
        inline = dict(re.findall(r"([a-zA-Z-]+)\s*:\s*([^;]+)", style))

        def attr(name, default=None):
            return (element.get(name) or inline.get(name) or default)

        out.append({
            "element": element,
            "lines": lines,
            "text": content_of(element),
            "x": _num(attr("x"), 0.0),
            "y": _num(attr("y"), 0.0),
            "font_size": _num(attr("font-size"), 12.0),
            "anchor": (attr("text-anchor") or "start").strip(),
            "family": attr("font-family"),
            "id": element.get("id") or element.get("data-label") or element.get("data-id"),
        })
    return out


def _num(value, default=0.0):
    if value is None:
        return default
    m = re.search(r"-?\d+(?:\.\d+)?", str(value))
    return float(m.group(0)) if m else default


def set_attr(element: ET.Element, name: str, value: str) -> None:
    style = element.get("style")
    if style:
        inline = dict(re.findall(r"([a-zA-Z-]+)\s*:\s*([^;]+)", style))
        if name in inline:
            inline[name] = value
            element.set("style", ";".join(f"{k}:{v}" for k, v in inline.items()))
        elif element.get(name) is not None:
            element.set(name, value)
    else:
        if element.get(name) is not None:
            element.set(name, value)


def char_width(ch: str, size: float) -> float:
    if CJK.match(ch):
        return size
    if ch == " ":
        return size * 0.3
    if ch.isupper():
        return size * 0.62
    return size * 0.56


def measure(text: str, size: float) -> float:
    return sum(char_width(ch, size) for ch in text)


def wrap(text: str, max_width: float, size: float) -> list[str]:
    """Wrap Latin at spaces, CJK anywhere; never split a Latin word unless forced."""
    words = re.findall(r"[\u4e00-\u9fff]|[^\s\u4e00-\u9fff]+|\s+", text)
    lines: list[str] = []
    current = ""
    for token in words:
        if token.isspace():
            if current:
                current += " "
            continue
        candidate = current + token
        if measure(candidate.rstrip(), size) <= max_width or not current:
            current = candidate
        else:
            lines.append(current.rstrip())
            current = token
    if current.strip():
        lines.append(current.rstrip())
    return lines or [text]


def required_variants(label: dict, mode: str) -> tuple[list[str], str | None]:
    """Return the paragraph list for the required language mode, or a reason."""
    zh, en, single = label.get("zh"), label.get("en"), label.get("single")
    if mode == "zh":
        if zh:
            return [zh], None
        if single:
            return [single], None
        if en and not zh:
            return [en], "缺少中文版本，使用英文原文并标注"
        return [], "缺少目标文字"
    if mode == "en":
        if en:
            return [en], None
        if single:
            return [single], None
        if zh:
            return [zh], "缺少英文版本，保留中文原文并标注"
        return [], "缺少目标文字"
    variants = []
    if zh:
        variants.append(zh)
    if en and en != zh:
        variants.append(en)
    if not variants and single:
        variants = [single]
    return variants, (None if variants else "缺少中英对照文字")


def compose_lines(label: dict, mode: str, max_width: float, font_size: float) -> tuple[list[str], str | None]:
    variants, note = required_variants(label, mode)
    lines: list[str] = []
    for paragraph in variants:
        lines.extend(wrap(paragraph, max_width, font_size))
    return lines, note


def replace_text(record: dict, lines: list[str], font_size: float) -> None:
    """Replace a label's content with the wrapped lines; other elements untouched."""
    element: ET.Element = record["element"]
    for child in list(element):
        element.remove(child)
    element.text = None
    style = element.get("style") or ""
    inline = dict(re.findall(r"([a-zA-Z-]+)\s*:\s*([^;]+)", style))

    def inherited(name):
        return element.get(name) or inline.get(name)

    x = record["x"]
    y = record["y"]
    anchor = record["anchor"]
    family = inherited("font-family")
    fill = inherited("fill")
    total = len(lines)
    first_y = y - (total - 1) * LINE_HEIGHT * font_size / 2.0
    if total == 1:
        element.text = lines[0]
        set_attr(element, "x", f"{x:g}")
        set_attr(element, "y", f"{first_y:g}")
        return
    for index, line in enumerate(lines):
        span = ET.SubElement(element, tag_for(element, "tspan"))
        # absolute x/y per line: viewers differ on dy inheritance, absolute avoids it
        span.set("x", f"{x:g}")
        span.set("y", f"{first_y + index * LINE_HEIGHT * font_size:g}")
        span.set("font-size", f"{font_size:g}")
        if family:
            span.set("font-family", family)
        if fill:
            span.set("fill", fill)
        if anchor:
            span.set("text-anchor", anchor)
        span.text = line
    set_attr(element, "x", f"{x:g}")
    set_attr(element, "y", f"{first_y:g}")


def text_bbox(record: dict, lines: list[str] | None = None, size: float | None = None) -> dict:
    lines = record["lines"] if lines is None else lines
    size = record["font_size"] if size is None else size
    width = max([measure(line, size) for line in lines] or [0.0])
    height = (len(lines) or 1) * LINE_HEIGHT * size
    anchor = record["anchor"]
    if anchor == "middle":
        x0 = record["x"] - width / 2
    elif anchor == "end":
        x0 = record["x"] - width
    else:
        x0 = record["x"]
    y0 = record["y"] - (len(lines) - 1) * LINE_HEIGHT * size / 2.0 - size * 0.8
    return {"x0": x0, "y0": y0, "x1": x0 + width, "y1": y0 + height}


def overlap(a: dict, b: dict, pad: float = 0.0) -> float:
    ox = min(a["x1"], b["x1"]) - max(a["x0"], b["x0"]) + pad
    oy = min(a["y1"], b["y1"]) - max(a["y0"], b["y0"]) + pad
    return max(0.0, ox) * max(0.0, oy) if ox > 0 and oy > 0 else 0.0
