"""Paper -> academic presentation, then iterative edits with a version trail.

    python3 src/run_case.py <input_dir> <output_dir>

Builds the deck from the paper on the case's template/starting deck, snapshots it as
version 1, applies any edit instructions from the case (each applied edit rebuilds the
deck and becomes a new version), then renders, verifies, and writes the per-page diff,
the edit log and result.json.
"""
from __future__ import annotations

import argparse
import datetime
import json
import sys
import time
import traceback
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import caseio            # noqa: E402
import deck as deck_mod  # noqa: E402
import edits as edits_mod      # noqa: E402
import outline as outline_mod  # noqa: E402
import paper as paper_mod      # noqa: E402
import render as render_mod    # noqa: E402
import verify as verify_mod    # noqa: E402
import versions as versions_mod  # noqa: E402
import template_profile  # noqa: E402

FIELD_MAP = {
    "presentation": "presentation", "pptx": "presentation", "deck": "presentation",
    "editable": "presentation", "editable_presentation": "presentation",
    "slides": "presentation", "slide_deck": "presentation",
    "evidence": "evidence_map", "evidence_map": "evidence_map", "mapping": "evidence_map",
    "sources": "evidence_map", "page_evidence": "evidence_map",
    "render": "render_record", "render_record": "render_record", "rendering": "render_record",
    "render_log": "render_record", "preview": "render_record",
    "verification": "verification", "checks": "verification", "verification_report": "verification",
    "outline": "outline", "plan": "outline", "narrative": "outline",
    "previews": "previews",
    "versions": "versions", "version_history": "versions", "history": "versions",
    "changes": "changes", "change_log": "changes", "edit_log": "changes", "edit_history": "changes",
    "edits": "changes", "changelog": "changes",
    "diff": "diff", "page_diff": "diff", "diffs": "diff",
}
DEFAULT_FIELDS = ["presentation", "evidence_map", "versions", "render_record", "verification"]

FUZZY_HINTS = [
    (('present', 'slide', 'deck', 'pptx'), 'presentation'),
    (('evidence', 'mapping', 'source'), 'evidence_map'),
    (('render', 'preview'), 'render_record'),
    (('verif', 'check', 'validate'), 'verification'),
    (('outline', 'plan', 'narrative'), 'outline'),
    (('version', 'history'), 'versions'),
    (('change', 'edit', 'log'), 'changes'),
    (('diff',), 'diff'),
]


def log(message: str) -> None:
    print(f"[{datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S')}] {message}")


def _write(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")


def write_evidence_map(plan: dict, source: dict, out_dir: Path) -> dict:
    evidence_map = {"paper": {"file": plan.get("paper", {}).get("file"),
                              "pages": plan.get("paper", {}).get("pages"),
                              "title": plan.get("paper", {}).get("title")},
                    "slides": [{"slide": s["index"], "kind": s["kind"], "title": s["title"],
                                "claim": s.get("claim") or s.get("title"),
                                "seconds": s.get("seconds"), "next": s.get("next"),
                                "sources": s["sources"]} for s in plan["slides"]],
                    "evidence_index": source.get("evidence", [])}
    _write(out_dir / "evidence_map.json", evidence_map)
    return evidence_map


def write_audit(out_dir: Path, plan: dict, manifest: dict, profile: dict | None) -> dict:
    size = manifest.get("size_in") or {"width": 0, "height": 0}
    plan_by_index = {s["index"]: s for s in plan["slides"]}
    slides = []
    for entry in manifest.get("slides", []):
        written = entry.get("written", [])
        fonts = sorted({w.get("font_size_pt") for w in written if w.get("font_size_pt")})
        pictures = [{"natural_px": w.get("natural_px"), "aspect": w.get("aspect"),
                     "natural_aspect": w.get("natural_aspect"),
                     "width_in": w.get("width_in"), "height_in": w.get("height_in")}
                    for w in written if w.get("kind") == "picture"]
        in_bounds = True
        for w in written:
            left = float(w.get("left_in") or 0)
            top = float(w.get("top_in") or 0)
            width = float(w.get("width_in") or 0)
            height = float(w.get("height_in") or 0)
            if left < -0.01 or top < -0.01 or left + width > size["width"] + 0.05 \
                    or top + height > size["height"] + 0.05:
                in_bounds = False
        source_plan = plan_by_index.get(entry.get("index"), {})
        slides.append({"slide": entry.get("index"), "kind": entry.get("kind"),
                       "layout": entry.get("layout"), "title": entry.get("title"),
                       "font_sizes_pt": fonts,
                       "bullets": len([w for w in written if w.get("kind") == "body"]),
                       "sources": len(source_plan.get("sources") or []),
                       "images": pictures, "shapes_in_bounds": in_bounds,
                       "notes_chars": len(entry.get("notes") or "")})
    theme = (profile or {}).get("theme") or {}
    return {
        "template": {"file": manifest.get("template"), "size_in": size,
                     "content_box": (profile or {}).get("content_box"),
                     "ladder": (profile or {}).get("ladder"),
                     "theme_fonts": {k: theme[k] for k in
                                     ("major_latin", "minor_latin", "major_ea", "minor_ea")
                                     if theme.get(k)},
                     "fonts_found": (profile or {}).get("fonts_found")},
        "slides": slides,
        "generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def render_audit_md(audit: dict, plan: dict) -> str:
    lines = ["# 逐页审计", "",
             "| slide | kind | layout | fonts (pt) | bullets | sources | image aspect | notes chars | in bounds |",
             "|---|---|---|---|---|---|---|---|---|"]
    for s in audit.get("slides", []):
        aspect = "; ".join(f"{i.get('aspect')} vs {i.get('natural_aspect')}"
                           for i in s.get("images") or []) or "-"
        lines.append(f"| {s.get('slide')} | {s.get('kind')} | {s.get('layout')} | "
                     f"{', '.join(str(f) for f in s.get('font_sizes_pt') or []) or '-'} | "
                     f"{s.get('bullets')} | {s.get('sources')} | {aspect} | "
                     f"{s.get('notes_chars')} | {s.get('shapes_in_bounds')} |")
    lines += ["", "## 逐页证据映射", ""]
    for s in plan.get("slides", []):
        pages = sorted({str(src.get("paper_page")) for src in s.get("sources") or []})
        labels = sorted({str(src.get("label")) for src in s.get("sources") or []
                         if src.get("label")})
        lines.append(f"- slide {s['index']} ({s['kind']}): pages {', '.join(pages) or '-'}"
                     + (f"; labels {', '.join(labels)}" if labels else ""))
    return "\n".join(lines) + "\n"


def rebuild_and_update(plan: dict, manifest_template: Path | None, manifest_deck: Path | None,
                       out_dir: Path, source: dict, profile: dict | None = None,
                       footer: str | None = None) -> dict:
    manifest = deck_mod.build_deck(plan, manifest_template, manifest_deck,
                                   out_dir / "presentation.pptx", profile=profile,
                                   footer_text=footer)
    _write(out_dir / "outline.json", plan)
    _write(out_dir / "manifest.json", manifest)
    write_evidence_map(plan, source, out_dir)
    return manifest


def run(input_dir: Path, out_dir: Path) -> int:
    started = time.time()
    out_dir.mkdir(parents=True, exist_ok=True)
    case = caseio.load_case(input_dir)
    cons = caseio.constraints(case)
    inputs = caseio.find_inputs(input_dir, case)
    case_id = case.get("case_id") or case.get("id") or input_dir.name
    requests = edits_mod.load_edits(case, input_dir)
    log(f"case={case_id} paper={inputs['paper']} template={inputs['template']} "
        f"deck={inputs['deck']} max_slides={cons['max_slides']} lang={cons['language']} "
        f"edits={len(requests)}")

    uncertainty: list[dict] = []
    if inputs["paper"] is None:
        result = {"case_id": case_id, "status": "failed",
                  "reason": "输入目录里没有论文 PDF", "uncertainty": [], "outputs": {}}
        _write(out_dir / "result.json", result)
        log("no paper PDF")
        return 0

    paper = paper_mod.load(inputs["paper"], out_dir / "_paper")
    log(f"paper: {paper['page_count']} pages, {len(paper['sections'])} sections, "
        f"{len(paper['evidence'])} figures/tables")
    if not paper["by_key"].get("abstract"):
        uncertainty.append({"kind": "no_abstract_section",
                            "detail": "未识别到 Abstract 章节，研究问题取引言/正文句子"})

    plan = outline_mod.build(paper, case, cons)
    log("plan: " + " | ".join(f"{s['index']}.{s['kind']}" for s in plan["slides"]))

    template, deck = inputs["template"], inputs["deck"]
    if template is None and deck is None:
        uncertainty.append({"kind": "no_template", "detail": "案例未提供模板，使用 python-pptx 默认主题"})
    elif template is None:
        uncertainty.append({"kind": "no_template", "detail": "案例未提供模板，沿用起始 deck 的母版与版式"})

    profile_data = template_profile.profile(template) if template else None
    footer = case.get("footer") or case.get("footer_text")
    manifest = rebuild_and_update(plan, template, deck, out_dir,
                                  {"evidence": [{k: item.get(k) for k in
                                                 ("label", "kind", "number", "caption", "page")}
                                                for item in paper["evidence"]]},
                                  profile=profile_data, footer=footer)
    _write(out_dir / "template_report.json", profile_data or {
        "template": None, "note": "案例未提供模板，使用默认主题；无模板画像"})
    source = {"pages": paper["pages"], "numbers": paper["numbers"],
              "evidence": [{k: item.get(k) for k in ("label", "kind", "number", "caption", "page")}
                           for item in paper["evidence"]],
              "title": paper["title"], "page_count": paper["page_count"],
              "sections": [{"key": s.get("key"), "name": s.get("name"), "page": s.get("page"),
                            "text": s.get("text")} for s in paper["sections"]]}
    _write(out_dir / "source_pages.json", source)
    _write(out_dir / "edit_requests.json", requests)
    if (out_dir / "changes.jsonl").exists():
        (out_dir / "changes.jsonl").unlink()
    if (out_dir / "versions").exists():
        import shutil
        shutil.rmtree(out_dir / "versions")
    (out_dir / "versions.json").unlink(missing_ok=True)

    baseline_plan = json.loads(json.dumps(plan))
    versions_mod.snapshot(out_dir, label="build", note="initial deck from the paper")
    log("version v001: build")

    change_records: list[dict] = []
    for index, edit in enumerate(requests, start=1):
        try:
            record = edits_mod.apply(edit, plan, source)
        except Exception:
            record = {"id": edit.get("id"), "action": edit.get("action"), "status": "unapplied",
                      "instruction": edit.get("instruction"), "slide": None,
                      "note": "编辑执行异常：" + traceback.format_exc(limit=2)[:200]}
        change_records.append(record)
        if record["status"] == "applied":
            manifest = rebuild_and_update(plan, template, deck, out_dir, source,
                                          profile=profile_data, footer=footer)
            versions_mod.append_change(out_dir, record)
            entry = versions_mod.snapshot(out_dir, label=f"edit {index}: {record['action']}",
                                          note=record.get("note", ""), changes=[record])
            log(f"version {entry['version']}: edit {index} {record['action']} on slide "
                f"{record.get('slide')}")
        else:
            versions_mod.append_change(out_dir, record)
            log(f"edit {index} {record.get('action')} not applied: {record.get('note')}")

    render_info = render_mod.render(out_dir / "presentation.pptx", out_dir)
    render_info["recorded_at"] = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    _write(out_dir / "render_record.json", render_info)
    log(f"render: available={render_info['available']} tool={render_info['tool']} "
        f"pages={render_info['pages']}")

    audit = write_audit(out_dir, plan, manifest, profile_data)
    _write(out_dir / "audit.json", audit)
    (out_dir / "audit.md").write_text(render_audit_md(audit, plan), encoding="utf-8")

    diffs = versions_mod.write_diff(out_dir, baseline_plan, plan, label="(v001 -> current)")
    _write(out_dir / "diff.json", diffs)

    report = verify_mod.verify(out_dir, plan, cons, source, manifest, template, render_info)
    extra = verify_mod.verify_versions(out_dir, plan)
    report["checks"].update(extra["checks"])
    report["errors"].extend(extra["errors"])
    counts: dict[str, int] = {}
    for error in report["errors"]:
        counts[error["kind"]] = counts.get(error["kind"], 0) + 1
    report["counts"] = {"errors": len(report["errors"]), "by_kind": counts}
    report["status"] = "pass" if not report["errors"] else "needs_fix"
    _write(out_dir / "verification.json", report)
    log(f"verification: {report['status']} errors={len(report['errors'])} {counts}")

    if not render_info["available"]:
        uncertainty.append({"kind": "render_unavailable",
                            "detail": "本机无 LibreOffice/PowerPoint 转换器，未渲染 PDF 预览；"
                                      "可用环境里的 office 渲染器把 presentation.pptx 导出为 "
                                      "presentation.pdf 后运行 src/verify_output.py 复核"})
    if not all(s["image"] for s in plan["slides"] if s["kind"] == "evidence"):
        uncertainty.append({"kind": "figure_region_missing",
                            "detail": "部分图/表未能从 PDF 裁出图像，证据页只保留文字与引用"})
    if cons["language"] != "en":
        uncertainty.append({"kind": "quoted_text_language",
                            "detail": "幻灯片标题与备注按要求的语言生成；要点与引用保持论文原文语言，未改写"})
    for record in change_records:
        if record["status"] != "applied":
            uncertainty.append({"kind": "edit_not_applied",
                                "detail": f"编辑 {record['id']}（{record.get('action')}）未应用："
                                          f"{record.get('note')}"})
    if report["errors"]:
        uncertainty.append({"kind": "verification_errors",
                            "detail": f"{len(report['errors'])} 项校验未通过",
                            "by_kind": counts})

    versions = versions_mod.load_versions(out_dir)
    presentation = {
        "file": "presentation.pptx",
        "slide_count": manifest.get("slide_count"),
        "layout_names_used": sorted({e["layout"] for e in manifest["slides"]}),
        "editable": True,
        "pdf": render_info.get("pdf"),
        "previews": render_info.get("previews", []),
        "notes_on_every_slide": True,
        "template": str(template) if template else None,
    }
    values = {"presentation": presentation, "evidence_map": write_evidence_map(plan, source, out_dir),
              "render_record": render_info, "verification": report, "outline": plan,
              "previews": render_info.get("previews", []), "versions": versions,
              "changes": change_records, "diff": diffs}
    requested = caseio.contract_fields(case) or DEFAULT_FIELDS
    outputs: dict = {}
    unresolved_fields: list[dict] = []
    for field in requested:
        key = FIELD_MAP.get(str(field).strip().lower())
        if key is None:
            low = str(field).strip().lower()
            for words, target in FUZZY_HINTS:
                if any(word in low for word in words):
                    key = target
                    break
        if key is None:
            outputs[field] = values
            unresolved_fields.append({"field": field, "reason": "no resolver for this field name",
                           "fallback": "all resolved values"})
            continue
        outputs[field] = values[key]

    status = "ok" if report["status"] == "pass" else "partial"
    result = {
        "case_id": case_id,
        "status": status,
        "outputs": outputs,
        "evidence": {
            "convention": "每条要点是论文原句；evidence_map.json 记录每页对应的论文页、章节、"
                          "图表编号与原文引用；校验器从真实 PPTX 与论文文本逐项复核；"
                          "versions.json/changes.jsonl/diff.md 记录每轮改动并可回退",
            "slides": [{"index": s["index"], "kind": s["kind"], "title": s["title"],
                        "sources": len(s["sources"])} for s in plan["slides"]],
            "checks": report["checks"],
            "paper": {"file": Path(paper["path"]).name, "pages": paper["page_count"]},
            "edits": [{"id": r["id"], "action": r.get("action"), "slide": r.get("slide"),
                       "status": r["status"]} for r in change_records],
        },
        "uncertainty": uncertainty,
        "unresolved_fields": unresolved_fields,
        "quality": {"slides": manifest.get("slide_count"),
                    "verification": report["status"],
                    "render": render_info["available"],
                    "versions": len(versions),
                    "edits_applied": sum(1 for r in change_records if r["status"] == "applied"),
                    "edits_requested": len(change_records)},
        "artifacts": {"presentation": "presentation.pptx", "evidence_map": "evidence_map.json",
                      "outline": "outline.json", "manifest": "manifest.json",
                      "versions": "versions.json", "changes": "changes.jsonl",
                      "diff": "diff.md", "render_record": "render_record.json",
                      "verification": "verification.json",
                      "pdf": "presentation.pdf" if render_info["available"] else None,
                      "previews": "previews/"},
        "run": {"command": "python3 src/run_case.py <input_dir> <output_dir>",
                "seconds": round(time.time() - started, 2),
                "finished_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds")},
    }
    _write(out_dir / "result.json", result)
    log(f"done status={status} versions={len(versions)} edits={len(change_records)}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Paper to academic deck, with edits and versions.")
    ap.add_argument("input_dir", nargs="?", default="/input")
    ap.add_argument("output_dir", nargs="?", default="/app/output")
    args = ap.parse_args()
    return run(Path(args.input_dir), Path(args.output_dir))


if __name__ == "__main__":
    raise SystemExit(main())
