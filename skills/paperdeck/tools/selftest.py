"""Self-test: a built deck verifies; ten wrong outcomes must be caught.

  * a number changed on a slide           -> numbers_traceable
  * a figure reference to a missing figure -> figure_refs_valid
  * notes removed                          -> notes_present
  * notes repeating the slide              -> notes_not_repeated
  * an extra slide over the limit          -> slide_count
  * an empty title                         -> placeholders_filled
  * a theme differing from the template    -> template_preserved
  * evidence pointing to the wrong page    -> evidence_complete
  * a preview missing                      -> render
  * a body font inflated past its box      -> text_fits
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

CJK = None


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

    work = Path(tempfile.mkdtemp(prefix="paperdeck-selftest-"))
    case_dir = work / "case"
    out_dir = work / "out"
    make_demo_case.build(case_dir)
    subprocess.run([sys.executable, str(ROOT / "src" / "run_case.py"),
                    str(case_dir), str(out_dir)], check=True, capture_output=True, text=True,
                   env={**__import__("os").environ, "PYTHONDONTWRITEBYTECODE": "1"})

    def read(name):
        return json.loads((out_dir / name).read_text(encoding="utf-8"))

    plan, source, manifest, cons = read("outline.json"), read("source_pages.json"), \
        read("manifest.json"), read("outline.json")["constraints"]
    template = case_dir / "template.pptx"
    render_record = read("render_record.json")
    clean = verify_mod.verify(out_dir, plan, cons, source, manifest, template, render_record)

    failures: list[str] = []

    def check(condition: bool, message: str) -> None:
        if not condition:
            failures.append(message)

    print(f"slides={read('verification.json')['figures']} checks={clean['checks']}")
    check(clean["status"] == "pass", f"clean deck should verify, got {clean['status']}")
    for name, value in clean["checks"].items():
        check(value, f"clean run check failed: {name}")

    def new_copy(name: str) -> Path:
        target = work / name
        shutil.copytree(out_dir, target)
        return target

    def verify_copy(name: str, mutate, plan_override=None, render=None,
                    remove_render: bool = False) -> list[str]:
        target = new_copy(name)
        pptx_path = target / "presentation.pptx"
        if mutate is not None:
            prs = Presentation(str(pptx_path))
            mutate(prs, target)
            prs.save(str(pptx_path))
        if remove_render:
            pdf = target / "presentation.pdf"
            if pdf.is_file():
                pdf.unlink()
            previews = target / "previews"
            if previews.is_dir():
                shutil.rmtree(previews)
        info = render if render is not None else read("render_record.json")
        report = verify_mod.verify(target, plan_override or plan, cons, source, manifest,
                                   template, info)
        return sorted(report["counts"]["by_kind"])

    def number_tamper(prs, _target):
        _replace_runs(prs, "87.4%", "95.0%")

    kinds = verify_copy("numbers", number_tamper)
    print(f"tamper(number)   -> {kinds}")
    check("numbers_traceable" in kinds, "a number not in the paper must be caught")

    def ref_tamper(prs, _target):
        _replace_runs(prs, "Fig. 1", "Fig. 9")

    kinds = verify_copy("figref", ref_tamper)
    print(f"tamper(figref)   -> {kinds}")
    check("figure_refs_valid" in kinds, "a reference to a missing figure must be caught")

    def notes_gone(prs, _target):
        slide = list(prs.slides)[1]
        slide.notes_slide.notes_text_frame.text = ""

    kinds = verify_copy("notes", notes_gone)
    print(f"tamper(notes)    -> {kinds}")
    check("notes_present" in kinds, "missing notes must be caught")

    def notes_repeat(prs, _target):
        slide = list(prs.slides)[1]
        text = " ".join(shape.text_frame.text for shape in slide.shapes if shape.has_text_frame)
        slide.notes_slide.notes_text_frame.text = text

    kinds = verify_copy("notes_repeat", notes_repeat)
    print(f"tamper(repeat)   -> {kinds}")
    check("notes_not_repeated" in kinds, "notes repeating the slide text must be caught")

    def extra_slide(prs, _target):
        layout = prs.slide_layouts[0]
        prs.slides.add_slide(layout)

    kinds = verify_copy("slide_count", extra_slide)
    print(f"tamper(slides)   -> {kinds}")
    check("slide_count" in kinds, "an extra slide over the limit must be caught")

    def empty_title(prs, _target):
        slide = list(prs.slides)[1]
        slide.shapes.title.text = ""

    kinds = verify_copy("empty_title", empty_title)
    print(f"tamper(title)    -> {kinds}")
    check("placeholders_filled" in kinds, "an empty title must be caught")

    def theme_tamper(prs, target):
        src = target / "presentation.pptx"
        tmp = target / "presentation.tmp.pptx"
        with zipfile.ZipFile(src) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename == "ppt/theme/theme1.xml":
                    data = data.replace(b"<a:accent1>", b"<a:accent1><!-- tampered -->")
                zout.writestr(item, data)
        tmp.replace(src)
        raise RuntimeError("theme rewritten")  # skip the normal save

    target = new_copy("theme")
    try:
        prs = Presentation(str(target / "presentation.pptx"))
        theme_tamper(prs, target)
    except RuntimeError:
        pass
    report = verify_mod.verify(target, plan, cons, source, manifest, template, render_record)
    kinds = sorted(report["counts"]["by_kind"])
    print(f"tamper(theme)    -> {kinds}")
    check("template_preserved" in kinds, "a changed theme must be caught")

    bad_plan = copy.deepcopy(plan)
    for slide in bad_plan["slides"]:
        if slide["kind"] == "evidence" and slide.get("sources"):
            slide["sources"][0]["paper_page"] = 1
            break
    kinds = verify_copy("evidence", None, plan_override=bad_plan)
    print(f"tamper(evidence) -> {kinds}")
    check("evidence_complete" in kinds, "an evidence quote not on its page must be caught")

    kinds = verify_copy("render", None, remove_render=True,
                        render={"available": False, "pages": 0, "previews": [], "tool": None})
    print(f"tamper(render)   -> {kinds}")
    check("render" in kinds, "a missing preview must be caught")

    def huge_font(prs, _target):
        slide = list(prs.slides)[3]
        for shape in slide.shapes:
            if shape.has_text_frame and shape.is_placeholder and shape != slide.shapes.title:
                for paragraph in shape.text_frame.paragraphs:
                    for run in paragraph.runs:
                        run.font.size = __import__("pptx").util.Pt(60)

    kinds = verify_copy("font", huge_font)
    print(f"tamper(font)     -> {kinds}")
    check("text_fits" in kinds, "a font inflated past its box must be caught")

    print()
    if failures:
        print("SELFTEST FAILED")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("SELFTEST PASSED: clean deck verifies, ten wrong outcomes are caught")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
