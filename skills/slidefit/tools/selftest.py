"""Self-test: a built+edited deck verifies; thirteen wrong outcomes must be caught.

Deck checks (10): a number not in the paper, a missing figure reference, notes gone,
notes repeating the slide, an extra slide, an empty title, a changed theme, evidence
on the wrong page, a missing preview, a font inflated past its box.

Version/edit checks (3): a missing version snapshot, an edit without a log record,
a per-page diff that omits a changed slide. Plus an action test: rollback restores an
earlier version and the history keeps growing.
"""
from __future__ import annotations

import copy
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "examples"))
sys.dont_write_bytecode = True

import make_demo_case        # noqa: E402
import verify as verify_mod  # noqa: E402


def _replace_runs(prs, old: str, new: str) -> int:
    count = 0
    for slide in prs.slides:
        for shape in slide.shapes:
            if not shape.has_text_frame:
                continue
            for paragraph in shape.text_frame.paragraphs:
                for run in paragraph.runs:
                    if old in run.text:
                        run.text = run.text.replace(old, new)
                        count += 1
    return count


def main() -> int:
    from pptx import Presentation

    work = Path(tempfile.mkdtemp(prefix="deckstudio-selftest-"))
    case_dir = work / "case"
    out_dir = work / "out"
    make_demo_case.build(case_dir)
    subprocess.run([sys.executable, str(ROOT / "src" / "run_case.py"),
                    str(case_dir), str(out_dir)], check=True, capture_output=True, text=True,
                   env={**__import__("os").environ, "PYTHONDONTWRITEBYTECODE": "1"})

    def read(name):
        return json.loads((out_dir / name).read_text(encoding="utf-8"))

    plan, source, manifest = read("outline.json"), read("source_pages.json"), read("manifest.json")
    cons = plan["constraints"]
    template = case_dir / "template.pptx"
    render_record = read("render_record.json")

    def full(target: Path, plan_used: dict | None = None) -> dict:
        info = render_record if (target / "presentation.pdf").is_file() else {
            **render_record, "available": False, "pages": 0, "previews": []}
        report = verify_mod.verify(target, plan_used or plan, cons, source, manifest, template, info)
        extra = verify_mod.verify_versions(target, plan_used or plan)
        report["checks"].update(extra["checks"])
        report["errors"].extend(extra["errors"])
        counts: dict[str, int] = {}
        for error in report["errors"]:
            counts[error["kind"]] = counts.get(error["kind"], 0) + 1
        report["counts"] = {"errors": len(report["errors"]), "by_kind": counts}
        report["status"] = "pass" if not report["errors"] else "needs_fix"
        return report

    clean = full(out_dir)
    failures: list[str] = []

    def check(condition: bool, message: str) -> None:
        if not condition:
            failures.append(message)

    print(f"versions={len(read('versions.json'))} checks={clean['checks']}")
    check(clean["status"] == "pass", f"clean deck should verify, got {clean['status']}")
    for name, value in clean["checks"].items():
        check(value, f"clean run check failed: {name}")

    def new_copy(name: str) -> Path:
        target = work / name
        shutil.copytree(out_dir, target)
        return target

    def kinds_for(name: str, mutate=None, plan_override=None, remove_render=False) -> list[str]:
        target = new_copy(name)
        pptx_path = target / "presentation.pptx"
        if mutate is not None:
            prs = Presentation(str(pptx_path))
            mutate(prs, target)
            prs.save(str(pptx_path))
        if remove_render:
            (target / "presentation.pdf").unlink(missing_ok=True)
            shutil.rmtree(target / "previews", ignore_errors=True)
        return sorted(full(target, plan_override)["counts"]["by_kind"])

    # ---- deck checks ----
    kinds = kinds_for("numbers", lambda prs, t: _replace_runs(prs, "87.4%", "95.0%"))
    print(f"tamper(number)   -> {kinds}")
    check("numbers_traceable" in kinds, "a number not in the paper must be caught")

    kinds = kinds_for("figref", lambda prs, t: _replace_runs(prs, "Fig. 1", "Fig. 9"))
    print(f"tamper(figref)   -> {kinds}")
    check("figure_refs_valid" in kinds, "a reference to a missing figure must be caught")

    def notes_gone(prs, _t):
        list(prs.slides)[1].notes_slide.notes_text_frame.text = ""

    kinds = kinds_for("notes", notes_gone)
    print(f"tamper(notes)    -> {kinds}")
    check("notes_present" in kinds, "missing notes must be caught")

    def notes_repeat(prs, _t):
        slide = list(prs.slides)[1]
        text = " ".join(s.text_frame.text for s in slide.shapes if s.has_text_frame)
        slide.notes_slide.notes_text_frame.text = text

    kinds = kinds_for("notes_repeat", notes_repeat)
    print(f"tamper(repeat)   -> {kinds}")
    check("notes_not_repeated" in kinds, "notes repeating the slide must be caught")

    kinds = kinds_for("slide_count", lambda prs, t: prs.slides.add_slide(prs.slide_layouts[0]))
    print(f"tamper(slides)   -> {kinds}")
    check("slide_count" in kinds, "an extra slide over the limit must be caught")

    def empty_title(prs, _t):
        list(prs.slides)[1].shapes.title.text = ""

    kinds = kinds_for("empty_title", empty_title)
    print(f"tamper(title)    -> {kinds}")
    check("placeholders_filled" in kinds, "an empty title must be caught")

    target = new_copy("theme")
    src = target / "presentation.pptx"
    tmp = target / "presentation.tmp.pptx"
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "ppt/theme/theme1.xml":
                data = data.replace(b"<a:accent1>", b"<a:accent1><!-- tampered -->")
            zout.writestr(item, data)
    tmp.replace(src)
    kinds = sorted(full(target)["counts"]["by_kind"])
    print(f"tamper(theme)    -> {kinds}")
    check("template_preserved" in kinds, "a changed theme must be caught")

    bad_plan = copy.deepcopy(plan)
    for slide in bad_plan["slides"]:
        if slide["kind"] == "evidence" and slide.get("sources"):
            slide["sources"][0]["paper_page"] = 1
            break
    kinds = kinds_for("evidence", None, plan_override=bad_plan)
    print(f"tamper(evidence) -> {kinds}")
    check("evidence_complete" in kinds, "evidence on the wrong page must be caught")

    kinds = kinds_for("render", None, remove_render=True)
    print(f"tamper(render)   -> {kinds}")
    check("render" in kinds, "a missing preview must be caught")

    def huge_font(prs, _t):
        slide = list(prs.slides)[3]
        for shape in slide.shapes:
            if shape.has_text_frame and shape.is_placeholder and shape != slide.shapes.title:
                for paragraph in shape.text_frame.paragraphs:
                    for run in paragraph.runs:
                        run.font.size = __import__("pptx").util.Pt(60)

    kinds = kinds_for("font", huge_font)
    print(f"tamper(font)     -> {kinds}")
    check("text_fits" in kinds, "a font inflated past its box must be caught")

    # ---- format adaptation checks ----
    def _picture(slide):
        for shape in slide.shapes:
            if getattr(shape, "shape_type", None) == 13 or shape.name.startswith("Picture"):
                return shape
        return None

    def distort_picture(prs, _t):
        picture = _picture(list(prs.slides)[3])
        if picture is not None:
            picture.width = int(picture.width * 1.05)

    kinds = kinds_for("aspect", distort_picture)
    print(f"tamper(aspect)   -> {kinds}")
    check("figure_aspect" in kinds, "a distorted figure must be caught")

    def off_slide(prs, _t):
        picture = _picture(list(prs.slides)[3])
        if picture is not None:
            picture.left = prs.slide_width

    kinds = kinds_for("bounds", off_slide)
    print(f"tamper(bounds)   -> {kinds}")
    check("layout_bounds" in kinds, "a shape outside the page must be caught")

    def tiny_font(prs, _t):
        slide = list(prs.slides)[1]
        for shape in slide.shapes:
            if shape.has_text_frame and shape.is_placeholder and shape != slide.shapes.title:
                for paragraph in shape.text_frame.paragraphs:
                    for run in paragraph.runs:
                        run.font.size = __import__("pptx").util.Pt(6)

    kinds = kinds_for("tiny", tiny_font)
    print(f"tamper(floor)    -> {kinds}")
    check("font_floor" in kinds, "a font below the ladder floor must be caught")

    def off_ladder(prs, _t):
        slide = list(prs.slides)[2]
        title = slide.shapes.title
        if title is not None:
            for paragraph in title.text_frame.paragraphs:
                for run in paragraph.runs:
                    run.font.size = __import__("pptx").util.Pt(17)

    kinds = kinds_for("ladder", off_ladder)
    print(f"tamper(ladder)   -> {kinds}")
    check("type_scale" in kinds, "a font size outside the ladder must be caught")

    def bad_font(prs, _t):
        slide = list(prs.slides)[1]
        for shape in slide.shapes:
            if shape.has_text_frame and shape.is_placeholder and shape != slide.shapes.title:
                for paragraph in shape.text_frame.paragraphs:
                    for run in paragraph.runs:
                        run.font.name = "Comic Sans MS"

    kinds = kinds_for("fontname", bad_font)
    print(f"tamper(fontname) -> {kinds}")
    check("theme_fonts" in kinds, "an explicit non-theme font must be caught")

    def move_textbox(prs, _t, slide_index=1, top=300000):
        slide = list(prs.slides)[slide_index]
        for shape in slide.shapes:
            if shape.has_text_frame and shape.name.startswith("TextBox") and shape.top > 600000:
                shape.top = top
                break

    kinds = kinds_for("overlap", lambda prs, t: move_textbox(prs, t, 1, 300000))
    print(f"tamper(overlap)  -> {kinds}")
    check("no_overlap" in kinds, "overlapping shapes must be caught")

    kinds = kinds_for("footer", lambda prs, t: move_textbox(prs, t, 2, 300000))
    print(f"tamper(footer)   -> {kinds}")
    check("batch_consistency" in kinds, "an inconsistent footer must be caught")

    target = new_copy("no_profile")
    (target / "template_report.json").unlink()
    kinds = sorted(full(target)["counts"]["by_kind"])
    print(f"tamper(profile)  -> {kinds}")
    check("template_profile" in kinds, "a missing template report must be caught")

    target = new_copy("no_audit")
    (target / "audit.json").unlink()
    kinds = sorted(full(target)["counts"]["by_kind"])
    print(f"tamper(audit)    -> {kinds}")
    check("audit" in kinds, "a missing page audit must be caught")

    target = new_copy("bad_export")
    import pymupdf
    doc = pymupdf.open()
    doc.new_page(width=200, height=200)
    doc.save(str(target / "presentation.pdf"))
    doc.close()
    kinds = sorted(full(target)["counts"]["by_kind"])
    print(f"tamper(export)   -> {kinds}")
    check("export_consistent" in kinds, "an export with a different page size must be caught")

    # ---- version/edit checks ----
    target = new_copy("no_snapshot")
    (target / "versions" / "v001" / "presentation.pptx").unlink()
    kinds = sorted(full(target)["counts"]["by_kind"])
    print(f"tamper(snapshot) -> {kinds}")
    check("versions" in kinds, "a missing version snapshot must be caught")

    target = new_copy("no_edit_log")
    lines = [line for line in (target / "changes.jsonl").read_text(encoding="utf-8").splitlines()
             if line.strip() and json.loads(line).get("id") != "e5"]
    (target / "changes.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    kinds = sorted(full(target)["counts"]["by_kind"])
    print(f"tamper(editlog)  -> {kinds}")
    check("edits_logged" in kinds, "an unlogged edit must be caught")

    target = new_copy("no_diff")
    (target / "diff.md").write_text("# 逐页 diff\n\n（被清空）\n", encoding="utf-8")
    kinds = sorted(full(target)["counts"]["by_kind"])
    print(f"tamper(diff)     -> {kinds}")
    check("diff_consistent" in kinds, "a diff that omits changed slides must be caught")

    # ---- rollback action ----
    target = new_copy("rollback")
    subprocess.run([sys.executable, str(ROOT / "src" / "edit_deck.py"), str(target),
                    "--rollback", "v002"], check=True, capture_output=True, text=True, env={
                        **__import__("os").environ, "PYTHONDONTWRITEBYTECODE": "1"})
    rolled_plan = json.loads((target / "outline.json").read_text(encoding="utf-8"))
    versions = json.loads((target / "versions.json").read_text(encoding="utf-8"))
    report = full(target, rolled_plan)
    print(f"rollback(v002)   -> versions={len(versions)} slide2_bullets="
          f"{len(rolled_plan['slides'][1]['bullets'])} verification={report['status']}")
    check(len(versions) >= 7, "rollback must keep a growing version history")
    check(len(rolled_plan["slides"][1]["bullets"]) == 1, "rollback should restore the v002 content")
    check(report["status"] == "pass", "the rolled-back deck should still verify")

    print()
    if failures:
        print("SELFTEST FAILED")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("SELFTEST PASSED: clean deck verifies, twenty-three wrong outcomes are caught, rollback works")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
