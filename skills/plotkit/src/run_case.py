"""Make publication-grade figures from a table, with a manifest that ties each mark to data.

    python3 src/run_case.py --input /input --output /app/output

Pipeline: load CSV/TSV or SQLite -> profile columns (missing, sentinels, duplicates) ->
plan figure types from the data shape -> draw PNG (300 dpi) + PDF + SVG -> write a
manifest recording every element's values, encoding, axis, palette and font ->
re-compute each element from the data to verify the figure and the data agree.

Outputs
    result.json            contract fields + status + uncertainty
    figure_manifest.json   per figure: files, size, dpi, panels, stats, encoding, palette, caption
    chart_plan.json        recommended chart type, why, and what was rejected
    captions.md            captions that can be read without the paper
    figures/*.png|pdf|svg  the rendered figures
    verification.json      machine checks (values, axes, contrast, font, export, labels)
    provenance.json        inputs, versions, font, palette, missingness
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import captions as captions_mod   # noqa: E402
import charts as charts_mod       # noqa: E402
import dataio                     # noqa: E402
import verify as verify_mod       # noqa: E402

FIELD_MAP = {
    "figures": "figures", "charts": "figures", "figure_manifest": "figures",
    "manifest": "figures", "captions": "captions", "caption": "captions",
    "report": "captions", "verification": "verification", "checks": "verification",
    "provenance": "provenance", "chart_plan": "chart_plan", "plan": "chart_plan",
}
DEFAULT_FIELDS = ["figures", "captions", "verification"]

FUZZY_HINTS = [
    (('figure', 'chart', 'plot', 'image'), 'figures'),
    (('caption', 'legend'), 'captions'),
    (('verif', 'check', 'validate'), 'verification'),
    (('prov',), 'provenance'),
    (('plan',), 'chart_plan'),
]


def log(message: str, sink: list[str]) -> None:
    line = f"[{time.strftime('%Y-%m-%dT%H:%M:%S')}] {message}"
    print(line)
    sink.append(line)


def load_case(input_dir: Path) -> dict:
    for name in ("case.json", "input.json", "task.json"):
        path = input_dir / name
        if path.is_file():
            try:
                return json.loads(path.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError as exc:
                return {"_case_error": f"{name} is not valid JSON: {exc}"}
    return {}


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


def main() -> int:
    ap = argparse.ArgumentParser(description="Publication-grade figures with a data manifest.")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    args = ap.parse_args()

    input_dir = Path(args.input)
    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    logs: list[str] = []
    started = time.time()

    case = load_case(input_dir)
    log(f"input={input_dir} output={out_dir}", logs)

    loaded = dataio.load_all(input_dir)
    if not loaded["datasets"]:
        result = {"case_id": case.get("case_id") or case.get("id"), "status": "failed",
                  "reason": "输入目录中没有可读取的数据表或 SQLite 数据库",
                  "outputs": {}, "evidence": {}, "uncertainty": []}
        (out_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                             encoding="utf-8")
        log("FAILED: no data", logs)
        return 0

    font = charts_mod.pick_font()
    log(f"font={font['family']} cjk={font['cjk']}", logs)

    datasets = loaded["datasets"]
    manifest: list[dict] = []
    chart_plan: list[dict] = []
    caption_lines = []
    for entry in datasets:
        figures = charts_mod.plan_figures(entry, case, font["cjk"])
        for figure in figures:
            try:
                rendered = charts_mod.render_figure(figure, entry, out_dir, font, case)
            except Exception:
                log(f"render failed for {figure['id']}: {traceback.format_exc(limit=3)}", logs)
                continue
            index = len(manifest) + 1
            rendered["dataset"] = entry["name"]
            rendered["caption"] = captions_mod.caption_for(figure, entry, font["cjk"], index)
            rendered["chart"] = captions_mod.plan_notes(figure, font["cjk"])
            if figure.get("notes"):
                rendered["notes"] = figure["notes"]
            manifest.append(rendered)
            chart_plan.append({"figure": rendered["id"], "dataset": entry["name"],
                               **rendered["chart"]})
            caption_lines.append(f"## {rendered['id']}\n\n{rendered['caption']}\n")

    log(f"figures: {len(manifest)}", logs)

    verification = verify_mod.verify(manifest, datasets, out_dir)
    log(f"verification: {verification['status']} errors={verification['counts']['errors']}", logs)

    (out_dir / "figure_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "chart_plan.json").write_text(
        json.dumps(chart_plan, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "captions.md").write_text(
        "# 图注\n\n" + "\n".join(caption_lines), encoding="utf-8")
    (out_dir / "verification.json").write_text(
        json.dumps(verification, indent=2, ensure_ascii=False), encoding="utf-8")

    import matplotlib
    provenance = {
        "inputs": [{"name": e["name"], "n_rows": e["n_rows"], "n_columns": len(e["columns"]),
                    "numeric_columns": [c for c, p in e["profile"].items() if p["numeric"]],
                    "categorical_columns": [c for c, p in e["profile"].items()
                                            if not p["numeric"] and not p["identifier"]][:10],
                    "missing": {c: p["n_missing"] for c, p in e["profile"].items() if p["n_missing"]},
                    "sentinel_removed": {c: p["sentinel_removed"] for c, p in e["profile"].items()
                                         if p["sentinel_removed"]},
                    "duplicates": e["duplicates"]["redundant_rows"]}
                   for e in datasets],
        "palette": charts_mod.PALETTE,
        "palette_name": "Okabe-Ito",
        "font": font,
        "dpi": charts_mod.DPI,
        "width_mm": charts_mod.WIDTH_MM,
        "versions": {"python": sys.version.split()[0], "matplotlib": matplotlib.__version__,
                     "numpy": charts_mod.np.__version__},
        "skill": "plotkit 1.0.0",
        "command": "python3 src/run_case.py --input <case> --output <out>",
    }
    (out_dir / "provenance.json").write_text(json.dumps(provenance, indent=2, ensure_ascii=False),
                                             encoding="utf-8")

    uncertainty = []
    for entry in datasets:
        missing_cols = {c: p["n_missing"] for c, p in entry["profile"].items() if p["n_missing"]}
        if missing_cols:
            uncertainty.append({"kind": "missing_values",
                                "detail": f"{entry['name']} 存在缺失值，按可用观测绘图，未填补",
                                "by_column": missing_cols})
        sentinel = {c: p["sentinel_removed"] for c, p in entry["profile"].items()
                    if p["sentinel_removed"]}
        if sentinel:
            uncertainty.append({"kind": "sentinel_values",
                                "detail": "探测到远超出主体分布的哨兵值，按缺失处理",
                                "by_column": sentinel})
        if entry["duplicates"]["redundant_rows"]:
            uncertainty.append({"kind": "duplicate_rows",
                                "detail": f"{entry['name']} 有 {entry['duplicates']['redundant_rows']} 行完全重复，"
                                          f"已报告、未静默删除"})
    if not font["cjk"]:
        uncertainty.append({"kind": "no_cjk_font",
                            "detail": "未找到中文字体，坐标轴标目与图注改用英文以免出现方框"})
    uncertainty.append({"kind": "units_unknown",
                        "detail": "数据未提供字段单位，图上未编造单位；如数据字典给出单位应写入坐标轴标目"})
    uncertainty.append({"kind": "axis_scale",
                        "detail": "箱线图纵轴按数据范围设置（非零基线），不用于柱状比例比较；"
                                  "直方图纵轴自 0 起"})
    if verification["counts"]["errors"]:
        uncertainty.append({"kind": "verification_errors",
                            "detail": f"{verification['counts']['errors']} 项检查未通过",
                            "by_kind": verification["counts"]["by_kind"]})

    values = {
        "figures": manifest,
        "captions": {"markdown": "# 图注\n\n" + "\n".join(caption_lines),
                     "list": [m["caption"] for m in manifest]},
        "verification": verification,
        "provenance": provenance,
        "chart_plan": chart_plan,
    }
    requested = contract_fields(case) or DEFAULT_FIELDS
    outputs: dict[str, object] = {}
    unresolved: list[dict] = []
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
            unresolved.append({"field": field, "reason": "no resolver for this field name",
                               "fallback": "all resolved values"})
            continue
        outputs[field] = values[key]

    status = "ok"
    if not manifest:
        status = "failed"
    if verification["counts"]["errors"]:
        status = "partial"

    result = {
        "case_id": case.get("case_id") or case.get("id"),
        "status": status,
        "dataset": {"primary": loaded["primary"],
                    "names": [d["name"] for d in datasets]},
        "outputs": outputs,
        "evidence": {
            "convention": "每个图元（箱体统计量/直方图计数/相关矩阵/回归系数）都写入 figure_manifest.json，"
                          "并由 verify 用源数据重算比对",
            "figures": len(manifest),
            "rows": {e["name"]: e["n_rows"] for e in datasets},
            "verification_checks": verification["checks"],
        },
        "uncertainty": uncertainty,
        "unresolved_fields": unresolved,
        "quality": {
            "figures": len(manifest),
            "datasets": len(datasets),
            "verification_status": verification["status"],
            "dpi": charts_mod.DPI,
        },
        "artifacts": {
            "figures": [m.get("files") for m in manifest],
            "manifest": "figure_manifest.json", "captions": "captions.md",
            "chart_plan": "chart_plan.json", "verification": "verification.json",
            "provenance": "provenance.json",
        },
        "run": {"command": "python3 src/run_case.py --input <case> --output <out>",
                "seconds": round(time.time() - started, 2)},
    }
    (out_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                         encoding="utf-8")
    log(f"done in {round(time.time() - started, 2)}s status={status}", logs)
    (out_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
