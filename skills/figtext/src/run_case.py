"""Correct the text of a scientific figure and typeset it in the required language.

    python3 src/run_case.py --input /input --output /app/output

Pipeline: read the case (labels + correct text + language mode + font rules) -> find
each label in the figure's SVG text elements -> compose the required content (zh / en
/ bilingual) -> wrap long labels, keep a legible font size, re-place multi-line blocks
-> replace only those text elements -> verify that nothing else moved -> write the
updated SVG and its PNG preview plus the label check.

Outputs (text)
    figures/<id>.svg     the updated figure (every non-target element untouched)
    figures/<id>.png     preview rendered from the SVG
    label_check.json     per label: old text, new text, language, lines, status
    verification.json    nine checks (content, language, overlap, font, canvas, preservation)
    provenance.json      inputs, mode, font rules, renderer
    result.json          contract fields + status + uncertainty
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
import time
import traceback
import xml.etree.ElementTree as ET
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import caseio                 # noqa: E402
import render as render_mod   # noqa: E402
import svgtext                # noqa: E402
import verify as verify_mod   # noqa: E402

FIELD_MAP = {
    "figures": "figures", "svgs": "figures", "figure_files": "figures", "images": "figures",
    "label_check": "label_check", "labels": "label_check", "label_report": "label_check",
    "check": "label_check", "corrections": "label_check",
    "verification": "verification", "checks": "verification",
    "provenance": "provenance", "report": "label_check",
}
DEFAULT_FIELDS = ["figures", "label_check", "verification"]


def log(message: str, sink: list[str]) -> None:
    line = f"[{time.strftime('%Y-%m-%dT%H:%M:%S')}] {message}"
    print(line)
    sink.append(line)


def contract_fields(case: dict) -> list[str]:
    contract = case.get("output_contract")
    if not contract:
        return []
    if isinstance(contract, dict):
        fields = contract.get("fields") or contract.get("required") or []
    elif isinstance(contract, list):
        fields = contract
    else:
        fields = []
    if isinstance(fields, dict):
        return list(fields)
    return [f if isinstance(f, str) else f.get("name", "") for f in fields if f]


def normal(text: str) -> str:
    return " ".join((text or "").split()).casefold()


def find_record(records: list[dict], label: dict) -> dict | None:
    """Match a label: by element id, by exact old text, by substring, by bbox."""
    lid = str(label.get("id") or "")
    for record in records:
        if record["id"] and str(record["id"]) == lid:
            return record
    old = label.get("old")
    if old:
        target = normal(old)
        for record in records:
            if normal(record["text"]) == target:
                return record
        for record in records:
            if target and target in normal(record["text"]):
                return record
    bbox = label.get("bbox")
    if isinstance(bbox, dict) and "x" in bbox and "y" in bbox:
        bx, by = float(bbox.get("x")), float(bbox.get("y"))
        bw, bh = float(bbox.get("w") or bbox.get("width") or 1e9), float(bbox.get("h") or bbox.get("height") or 1e9)
        for record in records:
            if bx - 2 <= record["x"] <= bx + bw + 2 and by - 20 <= record["y"] <= by + bh + 20:
                return record
        return None
    return None


def apply_symbols(label: dict, mapping: dict) -> dict:
    if not mapping:
        return label
    out = dict(label)
    for key in ("zh", "en", "single", "old"):
        if out.get(key):
            out[key] = caseio.apply_symbol_map(out[key], mapping)
    return out


def available_width(label: dict, record: dict, viewbox: tuple) -> float:
    if label.get("max_width"):
        return float(label["max_width"])
    bbox = label.get("bbox")
    if isinstance(bbox, dict):
        w = bbox.get("w") or bbox.get("width")
        if w:
            return float(w)
    return max(40.0, viewbox[2] * 0.6)


def main() -> int:
    ap = argparse.ArgumentParser(description="Fix figure text and typeset zh/en/bilingual.")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    args = ap.parse_args()

    input_dir = Path(args.input)
    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    fig_dir = out_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    logs: list[str] = []
    started = time.time()

    case = caseio.load_case(input_dir)
    labels = caseio.labels_from(case)
    mode = caseio.language_mode(case, labels)
    font = caseio.font_spec(case)
    symbols = caseio.symbol_map(case)
    figures_files = caseio.figure_files(input_dir, case)
    log(f"input={input_dir} mode={mode} labels={len(labels)} figures={len(figures_files)}", logs)

    if not figures_files:
        result = {"case_id": case.get("case_id") or case.get("id"), "status": "failed",
                  "reason": "输入目录里没有 .svg 图稿", "outputs": {}, "evidence": {},
                  "uncertainty": []}
        (out_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                             encoding="utf-8")
        return 2

    figure_results = []
    label_check = []
    all_checks = {}
    all_errors = []
    figure_contracts = []
    for path in figures_files:
        fid = path.stem
        before_text = path.read_text(encoding="utf-8")
        root = svgtext.parse(before_text)
        viewbox = svgtools_viewbox(root)
        records = svgtext.text_records(root)
        applied: list[dict] = []
        applied_ids = set()
        for raw_label in labels:
            label = apply_symbols(raw_label, symbols)
            # match against the ORIGINAL old text: the symbol map rewrites the
            # replacement, not the string that is already in the figure
            record = find_record([r for r in records if id(r) not in applied_ids], raw_label)
            if record is None:
                label_check.append({"figure": fid, "id": label["id"], "old": label.get("old"),
                                    "new": None, "status": "unmatched",
                                    "note": "在 SVG 文字元素中找不到该标签"})
                continue
            applied_ids.add(id(record))
            max_width = available_width(label, record, viewbox)
            size = float(label.get("font_size") or record["font_size"])
            size = max(size, font["min_size"])
            if font.get("max_size"):
                size = min(size, font["max_size"])
            lines, note = svgtext.compose_lines(label, mode, max_width, size)
            if not lines:
                label_check.append({"figure": fid, "id": label["id"], "old": label.get("old"),
                                    "new": None, "status": "unresolved", "note": note})
                continue
            if font.get("family"):
                svgtext.set_attr(record["element"], "font-family", font["family"])
            svgtext.replace_text(record, lines, size)
            text_now = svgtext.content_of(record["element"])
            applied.append({"label": label, "old_raw": raw_label.get("old"),
                            "lines": lines, "text": text_now,
                            "font_size": size, "max_width": max_width, "note": note})
            label_check.append({
                "figure": fid, "id": label["id"], "old": label.get("old"),
                "new": text_now, "language": mode, "lines": lines,
                "font_size": size, "max_width": max_width, "status": "replaced",
                "note": note or "",
            })
        after_text = svgtext.serialize(root)
        svg_out = fig_dir / f"{fid}.svg"
        png_out = fig_dir / f"{fid}.png"
        svg_out.write_text(after_text, encoding="utf-8")
        render_info = render_mod.to_png(svg_out, png_out, target_width=1200)
        report = verify_mod.verify(before_text, after_text, labels, mode, font, applied, viewbox)
        all_checks[fid] = report["checks"]
        all_errors.extend([{**e, "figure": fid} for e in report["errors"]])
        figure_contracts.append({"id": fid, "svg": f"figures/{fid}.svg", "png": f"figures/{fid}.png",
                                 "render": render_info})
        figure_results.append({"id": fid, "check": report["status"],
                               "applied": [a["label"]["id"] for a in applied]})
        log(f"{fid}: applied={len(applied)}/{len(labels)} check={report['status']} "
            f"errors={report['counts']['errors']}", logs)

    merged_checks = {"graphics_preserved": True, "non_target_text_preserved": True,
                     "target_text_correct": True, "old_text_removed": True,
                     "language_mode": True, "no_overlap": True, "inside_canvas": True,
                     "font_floor": True, "lines_fit": True}
    for checks in all_checks.values():
        for key, value in checks.items():
            merged_checks[key] = merged_checks.get(key, True) and bool(value)
    counts: dict[str, int] = {}
    for error in all_errors:
        counts[error["kind"]] = counts.get(error["kind"], 0) + 1
    verification = {"status": "pass" if not all_errors else "needs_fix",
                    "checks": merged_checks, "errors": all_errors,
                    "counts": {"errors": len(all_errors), "by_kind": counts}}

    (out_dir / "label_check.json").write_text(
        json.dumps(label_check, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "verification.json").write_text(
        json.dumps(verification, indent=2, ensure_ascii=False), encoding="utf-8")

    unresolved = [c for c in label_check if c["status"] != "replaced"]
    provenance = {
        "figures": [p.name for p in figures_files],
        "language_mode": mode,
        "font": font,
        "symbol_map": symbols,
        "labels": len(labels),
        "python": sys.version.split()[0],
        "skill": "figtext 1.0.0",
        "command": "python3 src/run_case.py --input <case> --output <out>",
    }
    (out_dir / "provenance.json").write_text(json.dumps(provenance, indent=2, ensure_ascii=False),
                                             encoding="utf-8")

    uncertainty = []
    if not labels:
        uncertainty.append({"kind": "no_label_table",
                            "detail": "案例未提供标签对照表：只做了符号规范化，未替换文字"})
    if unresolved:
        uncertainty.append({"kind": "unresolved_labels",
                            "detail": f"{len(unresolved)} 条标签未处理",
                            "labels": [c["id"] for c in unresolved]})
    for item in unresolved:
        if item.get("note"):
            uncertainty.append({"kind": "label_note", "detail": f"{item['id']}: {item['note']}"})
    no_preview = [f["id"] for f in figure_contracts
                  if not (f.get("render") or {}).get("ok", False)]
    if no_preview:
        uncertainty.append({"kind": "previews_unavailable",
                            "detail": "以下图未生成 PNG 预览（SVG 已产出）", "figures": no_preview})
    if verification["counts"]["errors"]:
        uncertainty.append({"kind": "verification_errors",
                            "detail": f"{verification['counts']['errors']} 项校验未通过",
                            "by_kind": verification["counts"]["by_kind"]})
    uncertainty.append({"kind": "scientific_content_from_case",
                        "detail": "替换文字全部来自案例给定的对照表/正确文本，未自行翻译或改写科学内容"})

    values = {"figures": figure_contracts, "label_check": label_check,
              "verification": verification, "provenance": provenance}
    requested = contract_fields(case) or DEFAULT_FIELDS
    outputs: dict[str, object] = {}
    unresolved_fields: list[dict] = []
    for field in requested:
        key = FIELD_MAP.get(str(field).strip().lower())
        if key is None:
            outputs[field] = None
            unresolved_fields.append({"field": field, "reason": "no resolver for this field name"})
            continue
        outputs[field] = values[key]

    status = "ok"
    if verification["counts"]["errors"] or unresolved or not labels:
        status = "partial"
    result = {
        "case_id": case.get("case_id") or case.get("id"),
        "status": status,
        "language": mode,
        "font": font,
        "outputs": outputs,
        "evidence": {
            "convention": "替换文字来自案例给定对照表；只改目标文字元素；"
                          "校验器比较非文本签名与非目标文字签名，并检查重叠/字号/画布",
            "labels_replaced": sum(1 for c in label_check if c["status"] == "replaced"),
            "labels_total": len(labels),
            "checks": verification["checks"],
        },
        "uncertainty": uncertainty,
        "unresolved_fields": unresolved_fields,
        "quality": {"figures": len(figure_contracts), "labels": len(label_check),
                    "replaced": sum(1 for c in label_check if c["status"] == "replaced"),
                    "verification_status": verification["status"]},
        "artifacts": {"figures": "figures/", "label_check": "label_check.json",
                      "verification": "verification.json", "provenance": "provenance.json"},
        "run": {"command": "python3 src/run_case.py --input <case> --output <out>",
                "seconds": round(time.time() - started, 2)},
    }
    (out_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                         encoding="utf-8")
    log(f"done in {round(time.time() - started, 2)}s status={status}", logs)
    (out_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
    return 0


def svgtools_viewbox(root) -> tuple[float, float, float, float]:
    vb = root.get("viewBox")
    if vb:
        parts = [float(p) for p in vb.replace(",", " ").split()]
        if len(parts) == 4:
            return tuple(parts)  # type: ignore
    import re as _re
    width = float(_re.sub(r"[^0-9.]", "", root.get("width") or "640") or 640)
    height = float(_re.sub(r"[^0-9.]", "", root.get("height") or "480") or 480)
    return 0.0, 0.0, width, height


if __name__ == "__main__":
    raise SystemExit(main())
