"""Build the editable deck from the plan using the case's template.

The template's master, theme, layouts, fonts and footer stay as they are: the script
adds slides that belong to the template's layouts and fills their placeholders. If a
case provides a starting deck instead of a template, its slides are replaced but its
master/layouts are kept.

Everything the script writes is recorded in the manifest (slide, shape, text, box
size, layout name, image) so the verifier can check numbers, fit and notes against
what is really in the file.
"""
from __future__ import annotations

import math
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import PP_PLACEHOLDER
from pptx.util import Emu, Inches, Pt

TITLE_TYPES = {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE}
META_TYPES = {PP_PLACEHOLDER.DATE, PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.SLIDE_NUMBER,
              PP_PLACEHOLDER.HEADER}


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
    if ptype in META_TYPES:
        return "meta"
    return "body"


def layout_roles(prs) -> dict:
    """Pick layouts by placeholder structure, not by name."""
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
    """Remove existing slides but keep masters/layouts/theme."""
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


def _fit_pt(shape, text: str, max_pt: float, min_pt: float) -> float | None:
    """Largest font size whose estimated line count fits the box."""
    width_in = shape.width / 914400
    height_in = shape.height / 914400
    if width_in <= 0 or height_in <= 0:
        return None
    pt = float(max_pt)
    while pt >= min_pt:
        chars_per_line = max(6.0, width_in * 72.0 / (pt * 0.5))
        lines = 0
        for paragraph in text.split("\n"):
            lines += max(1, math.ceil(len(paragraph) / chars_per_line))
        if lines * pt * 1.2 / 72.0 <= height_in:
            return pt
        pt -= 2
    return float(min_pt)


def _apply_fit(shape, text: str, max_pt: float, min_pt: float) -> float | None:
    pt = _fit_pt(shape, text, max_pt, min_pt)
    if pt:
        for paragraph in shape.text_frame.paragraphs:
            for run in paragraph.runs:
                run.font.size = Pt(pt)
    return pt


def build_deck(plan: dict, template: Path | None, deck: Path | None, out_path: Path) -> dict:
    prs = Presentation(str(template or deck)) if (template or deck) else Presentation()
    clear_slides(prs)
    roles = layout_roles(prs)
    slide_width = prs.slide_width
    manifest = {"template": str(template) if template else None,
                "starting_deck": str(deck) if deck else None,
                "layouts": {key: (layout.name if layout is not None else None)
                            for key, layout in roles.items()},
                "slides": []}

    for item in plan["slides"]:
        kind = item["kind"]
        layout = roles["title"] if kind == "title" else roles["content"]
        slide = prs.slides.add_slide(layout)
        written: list[dict] = []

        title_shape = slide.shapes.title
        if title_shape is not None:
            title_shape.text = item["title"]
            title_pt = _apply_fit(title_shape, item["title"], 40, 20)
            written.append({"name": title_shape.name, "kind": "title", "text": item["title"],
                            "font_size_pt": title_pt,
                            "width_in": round(title_shape.width / 914400, 2),
                            "height_in": round(title_shape.height / 914400, 2),
                            "left_in": round(title_shape.left / 914400, 2),
                            "top_in": round(title_shape.top / 914400, 2)})

        image = item.get("image")
        if kind == "title":
            subtitle = _placeholder(slide, "subtitle")
            lines = item["bullets"]
            if subtitle is not None and lines:
                _set_text(subtitle, lines)
                subtitle_pt = _apply_fit(subtitle, "\n".join(lines), 24, 12)
                written.append({"name": subtitle.name, "kind": "subtitle",
                                "text": " ".join(lines), "font_size_pt": subtitle_pt,
                                "width_in": round(subtitle.width / 914400, 2),
                                "height_in": round(subtitle.height / 914400, 2),
                                "left_in": round(subtitle.left / 914400, 2),
                                "top_in": round(subtitle.top / 914400, 2)})
            elif lines:
                box = slide.shapes.add_textbox(Inches(0.8), Inches(4.2), Inches(8.4), Inches(1.0))
                box.text_frame.text = " ".join(lines)
                box_pt = _apply_fit(box, " ".join(lines), 24, 12)
                written.append({"name": box.name, "kind": "subtitle",
                                "text": " ".join(lines), "font_size_pt": box_pt,
                                "width_in": 8.4, "height_in": 1.0,
                                "left_in": 0.8, "top_in": 4.2})
        else:
            body = _placeholder(slide, "body")
            lines = item.get("bullets") or []
            if body is not None:
                if image:
                    # set all four coordinates: setting only width makes the
                    # placeholder's height collapse to 0 (inherits nothing)
                    body_left, body_top = body.left, body.top
                    body_height = body.height
                    body.left = body_left
                    body.top = body_top
                    body.width = Emu(int(slide_width * 0.44))
                    body.height = body_height
                if lines:
                    _set_text(body, lines)
                    body_pt = _apply_fit(body, "\n".join(lines), 24, 12)
                    written.append({"name": body.name, "kind": "body",
                                    "text": "\n".join(lines), "font_size_pt": body_pt,
                                    "width_in": round(body.width / 914400, 2),
                                    "height_in": round(body.height / 914400, 2),
                                    "left_in": round(body.left / 914400, 2),
                                    "top_in": round(body.top / 914400, 2)})
            elif lines:
                box = slide.shapes.add_textbox(Inches(0.6), Inches(1.5), Inches(8.6), Inches(4.6))
                box.text_frame.text = "\n".join(lines)
                box_pt = _apply_fit(box, "\n".join(lines), 24, 12)
                written.append({"name": box.name, "kind": "body", "text": "\n".join(lines),
                                "font_size_pt": box_pt,
                                "width_in": 8.6, "height_in": 4.6,
                                "left_in": 0.6, "top_in": 1.5})
            if image and Path(image).is_file():
                picture = _placeholder(slide, "picture")
                if picture is not None:
                    picture.insert_picture(str(image))
                    written.append({"name": picture.name, "kind": "picture",
                                    "image": str(image), "width_in": round(picture.width / 914400, 2),
                                    "height_in": round(picture.height / 914400, 2)})
                else:
                    target_w = int(slide_width * 0.48)
                    pic = slide.shapes.add_picture(str(image), Emu(int(slide_width * 0.50)),
                                                   Inches(1.7), width=target_w)
                    written.append({"name": pic.name, "kind": "picture", "image": str(image),
                                    "width_in": round(pic.width / 914400, 2),
                                    "height_in": round(pic.height / 914400, 2),
                                    "left_in": round(pic.left / 914400, 2),
                                    "top_in": round(pic.top / 914400, 2)})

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
    """Theme XML + layout names: used to check the template was not restyled."""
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
