"""Paper -> academic presentation, with evidence mapping, notes and a real preview.

    python3 src/run_case.py <input_dir> <output_dir>

Reads the case (paper PDF, template/starting deck, slide count, language), extracts
the paper's sections and figures, plans a page-level narrative, builds an editable
PPTX on the case's template, writes the page-level evidence map, renders PDF/PNG
previews when a converter exists, then verifies the saved files and writes result.json.
"""
from __future__ import annotations

import argparse
import datetime
import json
import sys
import traceback
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import caseio            # noqa: E402
import deck as deck_mod  # noqa: E402
import outline as outline_mod  # noqa: E402
import paper as paper_mod      # noqa: E402
import render as render_mod    # noqa: E402
import verify as verify_mod    # noqa: E402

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
}
DEFAULT_FIELDS = ["presentation", "evidence_map", "render_record", "verification"]

FUZZY_HINTS = [
    (('present', 'slide', 'deck', 'pptx'), 'presentation'),
    (('evidence', 'mapping', 'source'), 'evidence_map'),
    (('render', 'preview'), 'render_record'),
    (('verif', 'check', 'validate'), 'verification'),
    (('outline', 'plan', 'narrative'), 'outline'),
]


def log(message: str) -> None:
    print(f"[{datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S')}] {message}")


def _write(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")


def run(input_dir: Path, out_dir: Path) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    case = caseio.load_case(input_dir)
    cons = caseio.constraints(case)
    inputs = caseio.find_inputs(input_dir, case)
    case_id = case.get("case_id") or case.get("id") or input_dir.name
    log(f"case={case_id} paper={inputs['paper']} template={inputs['template']} "
        f"deck={inputs['deck']} max_slides={cons['max_slides']} lang={cons['language']}")

    uncertainty: list[dict] = []
    status = "ok"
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

    template = inputs["template"]
    deck = inputs["deck"]
    if template is None and deck is None:
        uncertainty.append({"kind": "no_template", "detail": "案例未提供模板，使用 python-pptx 默认主题"})
    elif template is None:
        uncertainty.append({"kind": "no_template", "detail": "案例未提供模板，沿用起始 deck 的母版与版式"})

    manifest = deck_mod.build_deck(plan, template, deck, out_dir / "presentation.pptx")
    _write(out_dir / "outline.json", plan)
    _write(out_dir / "manifest.json", manifest)

    source = {"pages": paper["pages"], "numbers": paper["numbers"],
              "evidence": [{k: item.get(k) for k in ("label", "kind", "number", "caption", "page")}
                           for item in paper["evidence"]],
              "title": paper["title"], "page_count": paper["page_count"]}
    _write(out_dir / "source_pages.json", source)
    evidence_map = {"paper": {"file": Path(paper["path"]).name, "pages": paper["page_count"],
                              "title": paper["title"]},
                    "slides": [{"slide": s["index"], "kind": s["kind"], "title": s["title"],
                                "claim": s.get("claim") or s.get("title"),
                                "seconds": s.get("seconds"), "next": s.get("next"),
                                "sources": s["sources"]} for s in plan["slides"]],
                    "evidence_index": source["evidence"]}
    _write(out_dir / "evidence_map.json", evidence_map)

    render_info = render_mod.render(out_dir / "presentation.pptx", out_dir)
    render_info["recorded_at"] = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    _write(out_dir / "render_record.json", render_info)
    log(f"render: available={render_info['available']} tool={render_info['tool']} "
        f"pages={render_info['pages']}")

    report = verify_mod.verify(out_dir, plan, cons, source, manifest, template, render_info)
    _write(out_dir / "verification.json", report)
    log(f"verification: {report['status']} errors={report['counts']['errors']} "
        f"{report['counts']['by_kind']}")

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
    if report["counts"]["errors"]:
        uncertainty.append({"kind": "verification_errors",
                            "detail": f"{report['counts']['errors']} 项校验未通过",
                            "by_kind": report["counts"]["by_kind"]})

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
    values = {"presentation": presentation, "evidence_map": evidence_map,
              "render_record": render_info, "verification": report, "outline": plan,
              "previews": render_info.get("previews", [])}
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

    if report["status"] != "pass":
        status = "partial"
    result = {
        "case_id": case_id,
        "status": status,
        "outputs": outputs,
        "evidence": {
            "convention": "每条要点是论文原句；evidence_map.json 记录每页对应的论文页、章节、"
                          "图表编号与原文引用；校验器从真实 PPTX 与论文文本逐项复核",
            "slides": plan["slides"] and [{"index": s["index"], "kind": s["kind"],
                                           "title": s["title"], "sources": len(s["sources"])}
                                          for s in plan["slides"]],
            "checks": report["checks"],
            "paper": {"file": Path(paper["path"]).name, "pages": paper["page_count"]},
        },
        "uncertainty": uncertainty,
        "unresolved_fields": unresolved_fields,
        "quality": {"slides": manifest.get("slide_count"),
                    "verification": report["status"],
                    "render": render_info["available"]},
        "artifacts": {"presentation": "presentation.pptx", "evidence_map": "evidence_map.json",
                      "outline": "outline.json", "manifest": "manifest.json",
                      "render_record": "render_record.json", "verification": "verification.json",
                      "pdf": "presentation.pdf" if render_info["available"] else None,
                      "previews": "previews/"},
        "run": {"command": "python3 src/run_case.py <input_dir> <output_dir>",
                "seconds": None,
                "finished_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds")},
    }
    _write(out_dir / "result.json", result)
    log(f"done status={status}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Turn a paper into an academic presentation.")
    ap.add_argument("input_dir", nargs="?", default="/input")
    ap.add_argument("output_dir", nargs="?", default="/app/output")
    args = ap.parse_args()
    return run(Path(args.input_dir), Path(args.output_dir))


if __name__ == "__main__":
    raise SystemExit(main())
