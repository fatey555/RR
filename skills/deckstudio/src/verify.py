"""Verify the delivered deck against the paper and the plan.

Reads the saved PPTX back (not the in-memory model) and checks:
  file_opens / slide_count / template_preserved / placeholders_filled / notes_present /
  notes_not_repeated / evidence_complete / numbers_traceable / figure_refs_valid /
  text_fits / editable / render / language_labels
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from pptx import Presentation

NUM = re.compile(r"\d+(?:[.,]\d+)*%?")
FIGREF = re.compile(r"Fig(?:ure)?\.?\s*(\d+)")
TABREF = re.compile(r"Table\s*(\d+)")
CJK = re.compile(r"[\u4e00-\u9fff]")
PROMPT = re.compile(r"click to add|单击此处|单击以添加|lorem ipsum", re.IGNORECASE)


def _norm(text: str) -> str:
    return " ".join(str(text or "").split())


def _squash(text: str) -> str:
    return "".join(str(text or "").split())


def _refs(text: str) -> list[str]:
    out = [f"Fig. {m.group(1)}" for m in FIGREF.finditer(text or "")]
    out += [f"Table {m.group(1)}" for m in TABREF.finditer(text or "")]
    return sorted(set(out))


def _shape_texts(slide) -> list[dict]:
    out = []
    for shape in slide.shapes:
        if not shape.has_text_frame:
            continue
        text = " ".join(shape.text_frame.text.split())
        if text:
            out.append({"name": shape.name, "text": text,
                        "width_in": round(shape.width / 914400, 2),
                        "height_in": round(shape.height / 914400, 2),
                        "is_title": shape.is_placeholder and shape.placeholder_format.type in {1, 3}
                        if shape.is_placeholder else False})
    return out


def verify(out_dir: Path, plan: dict, cons: dict, source: dict, manifest: dict,
           template: Path | None, render_info: dict) -> dict:
    errors: list[dict] = []
    checks = {key: True for key in (
        "file_opens", "slide_count", "template_preserved", "placeholders_filled",
        "notes_present", "notes_not_repeated", "evidence_complete", "numbers_traceable",
        "figure_refs_valid", "text_fits", "editable", "render", "language_labels")}
    pptx_path = out_dir / "presentation.pptx"

    def fail(kind: str, owner: str, detail: str) -> None:
        errors.append({"kind": kind, "owner": owner, "detail": detail})

    prs = None
    try:
        prs = Presentation(str(pptx_path))
    except Exception as exc:
        checks["file_opens"] = False
        checks["editable"] = False
        fail("file_opens", "presentation.pptx", f"python-pptx 无法打开：{exc}")
        checks = {k: (False if v is False else v) for k, v in checks.items()}
        counts: dict[str, int] = {}
        for error in errors:
            counts[error["kind"]] = counts.get(error["kind"], 0) + 1
        return {"status": "needs_fix", "figures": 0, "checks": checks, "errors": errors,
                "counts": {"errors": len(errors), "by_kind": counts}}

    slides = list(prs.slides)
    slide_count = len(slides)
    if not (cons["min_slides"] <= slide_count <= cons["max_slides"]):
        checks["slide_count"] = False
        fail("slide_count", "presentation.pptx",
             f"页数 {slide_count} 不在 {cons['min_slides']}..{cons['max_slides']} 范围")

    # template/theme preserved
    if template and Path(template).is_file():
        import deck as deck_mod
        before = deck_mod.theme_fingerprint(Path(template))
        after = deck_mod.theme_fingerprint(pptx_path)
        if before.get("theme_sha") and after.get("theme_sha") != before.get("theme_sha"):
            checks["template_preserved"] = False
            fail("template_preserved", "presentation.pptx",
                 f"主题 XML 与模板不一致（{before.get('theme_sha')} -> {after.get('theme_sha')}）")
        if before.get("layouts") and not set(after.get("layouts") or []) >= set(before.get("layouts") or []):
            checks["template_preserved"] = False
            fail("template_preserved", "presentation.pptx", "输出缺少模板的版式")
        if before.get("masters") and after.get("masters") != before.get("masters"):
            checks["template_preserved"] = False
            fail("template_preserved", "presentation.pptx", "母版集合与模板不一致")

    # text-level checks
    all_written_text = []
    actual_items: list[tuple[dict, list[dict]]] = []
    for slide, entry in zip(slides, manifest.get("slides", [])):
        live: list[dict] = []
        for item in entry.get("written", []):
            shape = next((s for s in slide.shapes if s.name == item["name"]), None)
            text = item.get("text", "")
            font = item.get("font_size_pt")
            if shape is not None and shape.has_text_frame:
                text = shape.text_frame.text
                for paragraph in shape.text_frame.paragraphs:
                    for run in paragraph.runs:
                        if run.font.size is not None:
                            font = run.font.size.pt
                            break
                    if font is not None and paragraph.runs:
                        break
            if text:
                all_written_text.append(text)
            live.append({**item, "text": text, "font_size_pt": font})
        actual_items.append((entry, live))
        slide_text = " ".join(text["text"] for text in _shape_texts(slide))
        notes = ""
        try:
            notes = " ".join(slide.notes_slide.notes_text_frame.text.split())
        except Exception:
            notes = ""
        if not notes or len(notes) < 25:
            checks["notes_present"] = False
            fail("notes_present", f"slide {entry.get('index')}", "讲稿备注缺失或过短")
        if notes and _squash(notes) == _squash(slide_text):
            checks["notes_not_repeated"] = False
            fail("notes_not_repeated", f"slide {entry.get('index')}", "备注与页面文字相同")
        # placeholders filled, no prompt text
        for shape in slide.shapes:
            if shape.has_text_frame and PROMPT.search(shape.text_frame.text or ""):
                checks["placeholders_filled"] = False
                fail("placeholders_filled", f"slide {entry.get('index')}", "占位符提示文字未替换")
            if shape.is_placeholder and not _norm(shape.text_frame.text if shape.has_text_frame else ""):
                if shape.placeholder_format.type in {1, 3, 2}:
                    checks["placeholders_filled"] = False
                    fail("placeholders_filled", f"slide {entry.get('index')}",
                         f"空占位符：{shape.name}")
        if slide.shapes.title is not None and not _norm(slide.shapes.title.text):
            checks["placeholders_filled"] = False
            fail("placeholders_filled", f"slide {entry.get('index')}", "标题为空")
        # editable: has text shapes
        text_shapes = [s for s in slide.shapes if s.has_text_frame and _norm(s.text_frame.text)]
        if not text_shapes:
            checks["editable"] = False
            fail("editable", f"slide {entry.get('index')}", "该页没有可编辑文字框")

    # evidence completeness (against the plan's sources)
    pages = source.get("pages", [])
    full_text = _squash(" ".join(pages))
    planned = plan.get("slides", [])
    for slide in planned:
        sources = slide.get("sources") or []
        if not sources:
            checks["evidence_complete"] = False
            fail("evidence_complete", f"slide {slide.get('index')}", "该页没有证据来源")
            continue
        for src in sources:
            quote = _squash(src.get("quote", ""))
            page = int(src.get("paper_page") or 0)
            if not quote:
                checks["evidence_complete"] = False
                fail("evidence_complete", f"slide {slide.get('index')}", "证据缺少原文引用")
                continue
            if page < 1 or page > len(pages):
                checks["evidence_complete"] = False
                fail("evidence_complete", f"slide {slide.get('index')}",
                     f"来源页 {page} 越界（论文共 {len(pages)} 页）")
            elif quote not in _squash(pages[page - 1]):
                checks["evidence_complete"] = False
                fail("evidence_complete", f"slide {slide.get('index')}",
                     f"引用未在第 {page} 页找到：{quote[:50]}...")

    # numbers & figure refs in written text
    written = " ".join(all_written_text)
    paper_numbers = set(source.get("numbers", []))
    unknown_numbers = sorted({n for n in NUM.findall(written) if n not in paper_numbers})
    if unknown_numbers:
        checks["numbers_traceable"] = False
        fail("numbers_traceable", "slides",
             "以下数字在论文全文中未找到：" + ", ".join(unknown_numbers[:10]))
    paper_labels = {item["label"] for item in source.get("evidence", [])}
    bad_refs = sorted({ref for ref in _refs(written) if ref not in paper_labels})
    if bad_refs:
        checks["figure_refs_valid"] = False
        fail("figure_refs_valid", "slides", "这些图表引用在论文中不存在：" + ", ".join(bad_refs))

    # layout fit (estimate): use the font size currently in the saved file
    for entry, live_items in actual_items:
        for item in live_items:
            if item.get("kind") not in {"body", "subtitle", "title"}:
                continue
            width_in = float(item.get("width_in") or 0)
            height_in = float(item.get("height_in") or 0)
            if width_in <= 0 or height_in <= 0:
                continue
            font = float(item.get("font_size_pt") or (24.0 if item.get("kind") == "body" else 28.0))
            lines = 0
            for paragraph in item.get("text", "").split("\n"):
                chars_per_line = max(8.0, width_in * 72.0 / (font * 0.5))
                lines += max(1, -(-len(paragraph) // int(chars_per_line)))
            needed_in = lines * font * 1.25 / 72.0
            if needed_in > height_in * 1.15:
                checks["text_fits"] = False
                fail("text_fits", f"slide {entry.get('index')}",
                     f"{item.get('kind')} 估算 {lines} 行 @ {font:g}pt 需 {needed_in:.1f} in，"
                     f"框高 {height_in:.1f} in")

    # render
    pdf = out_dir / "presentation.pdf"
    if not pdf.is_file() or not (render_info or {}).get("available", False):
        checks["render"] = False
        fail("render", "presentation.pdf", "未渲染 PDF 预览（可先用环境里的 office 渲染器导出）")
    else:
        pages_in_pdf = int((render_info or {}).get("pages") or 0)
        if pages_in_pdf != slide_count:
            checks["render"] = False
            fail("render", "presentation.pdf", f"PDF {pages_in_pdf} 页 vs PPTX {slide_count} 页")
        if (render_info or {}).get("previews") and len((render_info or {}).get("previews", [])) != slide_count:
            checks["render"] = False
            fail("render", "previews/", "PNG 预览数与页数不一致")

    # language labels
    titles = [entry.get("title", "") for entry in manifest.get("slides", [])]
    if cons["language"] == "zh":
        if not any(CJK.search(title or "") for title in titles[1:]):
            checks["language_labels"] = False
            fail("language_labels", "slides", "要求中文标题，但标题未包含中文")
    else:
        if any(CJK.search(title or "") for title in titles):
            checks["language_labels"] = False
            fail("language_labels", "slides", "英文演示中出现中文标题")

    counts: dict[str, int] = {}
    for error in errors:
        counts[error["kind"]] = counts.get(error["kind"], 0) + 1
    return {"status": "pass" if not errors else "needs_fix", "figures": slide_count,
            "checks": checks, "errors": errors,
            "counts": {"errors": len(errors), "by_kind": counts}}


def verify_versions(out_dir: Path, final_plan: dict) -> dict:
    """Version trail checks: history exists, active file matches latest, edits logged, diff complete."""
    import versions as versions_mod

    errors: list[dict] = []
    checks = {"versions": True, "edits_logged": True, "diff_consistent": True}

    def fail(kind: str, owner: str, detail: str) -> None:
        checks[kind] = False
        errors.append({"kind": kind, "owner": owner, "detail": detail})

    versions = versions_mod.load_versions(out_dir)
    if not versions:
        fail("versions", "versions.json", "缺少版本记录")
    else:
        for entry in versions:
            folder = out_dir / "versions" / entry["version"]
            for name in ("presentation.pptx", "outline.json"):
                if not (folder / name).is_file():
                    fail("versions", entry["version"], f"{entry['version']} 缺少 {name}")
        latest = versions[-1]["version"]
        active = out_dir / "presentation.pptx"
        latest_file = out_dir / "versions" / latest / "presentation.pptx"
        if active.is_file() and latest_file.is_file() and \
                versions_mod.sha256(active) != versions_mod.sha256(latest_file):
            fail("versions", "presentation.pptx", "当前 deck 与最新版本快照不一致")

    requested: list[dict] = []
    request_path = out_dir / "edit_requests.json"
    if request_path.is_file():
        try:
            requested = json.loads(request_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            requested = []
    changes: list[dict] = []
    change_path = out_dir / "changes.jsonl"
    if change_path.is_file():
        for line in change_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    changes.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    logged_ids = {c.get("id") for c in changes}
    for edit in requested:
        if edit.get("id") not in logged_ids:
            fail("edits_logged", "changes.jsonl", f"编辑 {edit.get('id')} 没有日志记录")

    if versions:
        old_path = out_dir / "versions" / versions[0]["version"] / "outline.json"
        diff_path = out_dir / "diff.md"
        if old_path.is_file():
            old_plan = json.loads(old_path.read_text(encoding="utf-8"))
            diffs = versions_mod.diff_plans(old_plan, final_plan)
            text = diff_path.read_text(encoding="utf-8") if diff_path.is_file() else ""
            for item in diffs:
                if f"slide {item['slide']}" not in text:
                    fail("diff_consistent", "diff.md",
                         f"diff 缺少 slide {item['slide']} 的改动")
    return {"checks": checks, "errors": errors}
