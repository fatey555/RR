"""Build the editable deck on the case's template and fit content into its format.

Template/master/layouts/theme are kept. Layouts are chosen by placeholder type, text is
fitted with the template's type-scale ladder (recorded), figures are scaled into a
container box preserving aspect ratio, and a footer + slide number are placed at fixed
positions so the whole deck is consistent.
"""
from __future__ import annotations

import math
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import PP_PLACEHOLDER
from pptx.enum.text import PP_ALIGN
from pptx.util import Emu, Inches, Pt

TITLE_TYPES = {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE}
META_TYPES = {PP_PLACEHOLDER.DATE, PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.SLIDE_NUMBER,
              PP_PLACEHOLDER.HEADER}
DEFAULT_LADDER = {"title": [40, 36, 32, 28, 24, 20], "body": [28, 24, 20, 18, 16, 14, 12],
                  "footer": 10, "floor": 12}


def _kind(placeholder) -> str:
    try:
        ptype = placeholder.placeholder_format.type
    except Exception:
        return "body"
    if ptype in TITLE_TYPES:
        return "title"
    if ptype == PP_PLACEHOLDER.SUBTITLE:
        return "subtitle"
    if ptype == PP_PLACEHOLDER.PICTURE:
        return "picture"
    if ptype == PP_PLACEHOLDER.FOOTER:
        return "footer"
    if ptype == PP_PLACEHOLDER.DATE:
        return "date"
    if ptype == PP_PLACEHOLDER.SLIDE_NUMBER:
        return "slidenumber"
    if ptype in META_TYPES:
        return "meta"
    return "body"


def layout_roles(prs) -> dict:
    roles = {"title": None, "content": None, "picture": None, "fallback": None}
    for layout in prs.slide_layouts:
        kinds = {_kind(ph) for ph in layout.placeholders}
        if "title" in kinds and roles["fallback"] is None:
            roles["fallback"] = layout
        if "title" in kinds and "subtitle" in kinds and roles["title"] is None:
            roles["title"] = layout
        if "title" in kinds and "body" in kinds and "subtitle" not in kinds and roles["content"] is None:
            roles["content"] = layout
        if "title" in kinds and "picture" in kinds and roles["picture"] is None:
            roles["picture"] = layout
    roles["fallback"] = roles["fallback"] or roles["title"] or roles["content"] or prs.slide_layouts[0]
    roles["content"] = roles["content"] or roles["fallback"]
    roles["title"] = roles["title"] or roles["content"]
    return roles


def clear_slides(prs) -> None:
    try:
        slide_ids = prs.slides._sldIdLst
        for sld_id in list(slide_ids):
            r_id = getattr(sld_id, "rId", None) or sld_id.get(
                "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
            if r_id:
                try:
                    prs.part.drop_rel(r_id)
                except Exception:
                    pass
            slide_ids.remove(sld_id)
    except Exception:
        pass


def _placeholder(slide, kind: str):
    for shape in slide.placeholders:
        if _kind(shape) == kind:
            return shape
    return None


def _set_text(shape, lines: list[str]) -> None:
    frame = shape.text_frame
    frame.word_wrap = True
    frame.clear()
    for index, line in enumerate(lines):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.text = line
        paragraph.level = 0


def _fit_pt(shape, text: str, ladder: list[int]) -> float:
    width_in = shape.width / 914400
    height_in = shape.height / 914400
    if width_in <= 0 or height_in <= 0:
        return float(ladder[-1])
    for pt in ladder:
        chars_per_line = max(6.0, width_in * 72.0 / (pt * 0.5))
        lines = 0
        for paragraph in text.split("\n"):
            lines += max(1, math.ceil(len(paragraph) / chars_per_line))
        if lines * pt * 1.2 / 72.0 <= height_in:
            return float(pt)
    return float(ladder[-1])


def _apply_fit(shape, text: str, ladder: list[int]) -> float:
    pt = _fit_pt(shape, text, ladder)
    for paragraph in shape.text_frame.paragraphs:
        for run in paragraph.runs:
            run.font.size = Pt(pt)
    return pt


def _geom(shape) -> dict:
    return {"left_in": round(shape.left / 914400, 2), "top_in": round(shape.top / 914400, 2),
            "width_in": round(shape.width / 914400, 2),
            "height_in": round(shape.height / 914400, 2)}


def _picture_box(content: dict) -> dict:
    return {"left": content["x"] + content["w"] * 0.50, "top": content["y"] + content["h"] * 0.06,
            "width": content["w"] * 0.46, "height": content["h"] * 0.84}


def _fit_picture(image: Path, box: dict) -> dict:
    from PIL import Image
    with Image.open(image) as im:
        nat_w, nat_h = im.size
    scale = min(box["width"] / nat_w, box["height"] / nat_h)
    width = nat_w * scale
    height = nat_h * scale
    left = box["left"] + (box["width"] - width) / 2.0
    top = box["top"] + (box["height"] - height) / 2.0
    return {"natural_px": [nat_w, nat_h], "natural_aspect": round(nat_w / nat_h, 4),
            "left": round(left, 3), "top": round(top, 3), "width": round(width, 3),
            "height": round(height, 3), "aspect": round(width / height, 4), "box": box}


def build_deck(plan: dict, template: Path | None, deck: Path | None, out_path: Path,
               profile: dict | None = None, footer_text: str | None = None) -> dict:
    prs = Presentation(str(template or deck)) if (template or deck) else Presentation()
    clear_slides(prs)
    roles = layout_roles(prs)
    slide_width = prs.slide_width
    slide_height = prs.slide_height
    width_in = slide_width / 914400
    height_in = slide_height / 914400
    theme = (profile or {}).get("theme") or {}
    ladder = dict(DEFAULT_LADDER)
    ladder.update((profile or {}).get("ladder") or {})
    content = (profile or {}).get("content_box") or {"x": 0.5, "y": 1.5,
                                                     "w": round(width_in - 1.0, 2),
                                                     "h": round(height_in - 2.0, 2)}
    footer_size = ladder.get("footer") or 10
    footer_label = footer_text or (plan.get("constraints") or {}).get("footer") \
        or (plan.get("title") or "")[:70]
    manifest = {"template": str(template) if template else None,
                "starting_deck": str(deck) if deck else None,
                "layouts": {key: (layout.name if layout is not None else None)
                            for key, layout in roles.items()},
                "ladder": ladder, "content_box": content, "theme": theme,
                "size_in": {"width": round(width_in, 3), "height": round(height_in, 3)},
                "slides": []}
    total_slides = len(plan["slides"])

    for item in plan["slides"]:
        kind = item["kind"]
        layout = roles["title"] if kind == "title" else roles["content"]
        slide = prs.slides.add_slide(layout)
        written: list[dict] = []

        title_shape = slide.shapes.title
        if title_shape is not None:
            title_shape.text = item["title"]
            title_pt = _apply_fit(title_shape, item["title"], ladder["title"])
            written.append({"name": title_shape.name, "kind": "title", "text": item["title"],
                            "font_size_pt": title_pt, **_geom(title_shape)})

        image = item.get("image")
        if kind == "title":
            subtitle = _placeholder(slide, "subtitle")
            lines = item["bullets"]
            if subtitle is not None and lines:
                _set_text(subtitle, lines)
                subtitle_pt = _apply_fit(subtitle, "\n".join(lines), ladder["body"])
                written.append({"name": subtitle.name, "kind": "subtitle",
                                "text": " ".join(lines), "font_size_pt": subtitle_pt,
                                **_geom(subtitle)})
            elif lines:
                box = slide.shapes.add_textbox(Inches(0.8), Inches(4.2), Inches(8.4), Inches(1.0))
                box.text_frame.text = " ".join(lines)
                box_pt = _apply_fit(box, " ".join(lines), ladder["body"])
                written.append({"name": box.name, "kind": "subtitle",
                                "text": " ".join(lines), "font_size_pt": box_pt,
                                "left_in": 0.8, "top_in": 4.2, "width_in": 8.4, "height_in": 1.0})
        else:
            body = _placeholder(slide, "body")
            lines = item.get("bullets") or []
            if body is not None:
                if image:
                    body_left, body_top = body.left, body.top
                    body_height = body.height
                    body.left = body_left
                    body.top = body_top
                    body.width = Emu(int(content["w"] * 914400 * 0.46))
                    body.height = body_height
                if lines:
                    _set_text(body, lines)
                    body_pt = _apply_fit(body, "\n".join(lines), ladder["body"])
                    written.append({"name": body.name, "kind": "body",
                                    "text": "\n".join(lines), "font_size_pt": body_pt,
                                    **_geom(body)})
            elif lines:
                box = slide.shapes.add_textbox(Inches(0.6), Inches(1.5), Inches(8.6), Inches(4.6))
                box.text_frame.text = "\n".join(lines)
                box_pt = _apply_fit(box, "\n".join(lines), ladder["body"])
                written.append({"name": box.name, "kind": "body", "text": "\n".join(lines),
                                "font_size_pt": box_pt, "left_in": 0.6, "top_in": 1.5,
                                "width_in": 8.6, "height_in": 4.6})
            if image and Path(image).is_file():
                placement = _fit_picture(Path(image), _picture_box(content))
                pic = slide.shapes.add_picture(
                    str(image), Inches(placement["left"]), Inches(placement["top"]),
                    width=Inches(placement["width"]), height=Inches(placement["height"]))
                written.append({"name": pic.name, "kind": "picture", "image": str(image),
                                "natural_px": placement["natural_px"],
                                "natural_aspect": placement["natural_aspect"],
                                "aspect": placement["aspect"],
                                "content_box": content,
                                "left_in": placement["left"], "top_in": placement["top"],
                                "width_in": placement["width"],
                                "height_in": placement["height"]})

        # consistent footer + slide number (fixed geometry on every slide)
        box = slide.shapes.add_textbox(Inches(content["x"]), Emu(int(slide_height - 0.34 * 914400)),
                                       Inches(max(1.0, width_in - 2.2)), Inches(0.28))
        box.text_frame.text = footer_label
        for paragraph in box.text_frame.paragraphs:
            for run in paragraph.runs:
                run.font.size = Pt(footer_size)
        written.append({"name": box.name, "kind": "footer", "text": footer_label,
                        "font_size_pt": footer_size,
                        "left_in": round(box.left / 914400, 2),
                        "top_in": round(box.top / 914400, 2),
                        "width_in": round(box.width / 914400, 2),
                        "height_in": round(box.height / 914400, 2)})
        number_box = slide.shapes.add_textbox(Emu(int(slide_width - 0.95 * 914400)),
                                              Emu(int(slide_height - 0.34 * 914400)),
                                              Inches(0.62), Inches(0.28))
        number_box.text_frame.text = f"{item['index']} / {total_slides}"
        number_box.text_frame.paragraphs[0].alignment = PP_ALIGN.RIGHT
        for paragraph in number_box.text_frame.paragraphs:
            for run in paragraph.runs:
                run.font.size = Pt(footer_size)
        written.append({"name": number_box.name, "kind": "slidenumber",
                        "text": f"{item['index']} / {total_slides}",
                        "font_size_pt": footer_size,
                        "left_in": round(number_box.left / 914400, 2),
                        "top_in": round(number_box.top / 914400, 2),
                        "width_in": round(number_box.width / 914400, 2),
                        "height_in": round(number_box.height / 914400, 2)})

        notes = slide.notes_slide.notes_text_frame
        notes.text = item.get("notes", "")
        manifest["slides"].append({"index": item["index"], "kind": kind,
                                   "layout": slide.slide_layout.name,
                                   "title": item["title"], "written": written,
                                   "notes": item.get("notes", "")})
    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    manifest["slide_count"] = len(prs.slides)
    manifest["output"] = str(out_path)
    return manifest


def theme_fingerprint(path: Path) -> dict:
    import zipfile

    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            themes = sorted(n for n in names if n.startswith("ppt/theme/"))
            theme_blob = archive.read(themes[0]) if themes else b""
            layouts = sorted(Path(n).stem for n in names if n.startswith("ppt/slideLayouts/"))
            masters = sorted(Path(n).stem for n in names if n.startswith("ppt/slideMasters/"))
        return {"theme_sha": __import__("hashlib").sha256(theme_blob).hexdigest()[:16],
                "layouts": layouts, "masters": masters,
                "theme_names": themes[:2]}
    except Exception as exc:
        return {"error": str(exc)}
