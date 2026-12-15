"""Run the five-step analysis chain and write a report whose numbers are traceable.

    python3 src/run_case.py --input /input --output /app/output

Steps: ingest -> clean -> analyze -> visualize -> report. Each writes an artifact and
records its input hash, row counts and decisions in pipeline.json. The report is
assembled from a registry of values that come out of the analysis and the figure
manifest; verification checks that the chain's lineage holds, rows balance, and every
number in the report is a registered value (not something typed in).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import traceback
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import charts as charts_mod       # noqa: E402
import steps as steps_mod         # noqa: E402
import verify as verify_mod       # noqa: E402
import verify_figures as verify_figures_mod  # noqa: E402

FIELD_MAP = {
    "steps": "steps", "pipeline": "steps", "ledger": "steps",
    "analysis": "analysis", "analyses": "analysis", "statistics": "analysis",
    "results": "analysis", "interpretation": "analysis",
    "figures": "figures", "charts": "figures", "figure_manifest": "figures",
    "report": "report", "report_md": "report", "manuscript": "report",
    "verification": "verification", "checks": "verification",
    "provenance": "provenance", "cleaned": "cleaned", "table": "cleaned",
}
DEFAULT_FIELDS = ["steps", "analysis", "figures", "report", "verification"]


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


def read_task_text(input_dir: Path) -> str:
    for name in ("task.md", "README.md", "workorder.md"):
        path = input_dir / name
        if path.is_file():
            return path.read_text(encoding="utf-8-sig")
    return ""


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
    ap = argparse.ArgumentParser(description="Multi-step scientific analysis pipeline.")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    args = ap.parse_args()

    input_dir = Path(args.input)
    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    logs: list[str] = []
    started = time.time()

    case = load_case(input_dir)
    task_text = read_task_text(input_dir)
    log(f"input={input_dir} output={out_dir}", logs)

    ledger = steps_mod.Ledger()
    registry = steps_mod.Registry()

    # ---- step 1 ---------------------------------------------------------
    try:
        art1, entry, sha1 = steps_mod.step_ingest(input_dir, out_dir, case)
    except Exception:
        result = {"case_id": case.get("case_id") or case.get("id"), "status": "failed",
                  "reason": "导入步骤失败", "outputs": {}, "evidence": {},
                  "uncertainty": [{"kind": "ingest_failed",
                                   "detail": traceback.format_exc(limit=3)[:500]}]}
        (out_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                             encoding="utf-8")
        log("step1 failed", logs)
        return 0

    if entry is None:
        result = {"case_id": case.get("case_id") or case.get("id"), "status": "failed",
                  "reason": "输入目录中没有可读取的数据表或 SQLite 数据库",
                  "outputs": {}, "evidence": {}, "uncertainty": []}
        (out_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                             encoding="utf-8")
        log("FAILED: no data", logs)
        return 0

    step1_rows = entry["n_rows"]
    ledger.add("step1_ingest", "数据导入与字段画像", [],
               {"step1_ingest.json": sha1}, rows_in=step1_rows, rows_out=step1_rows,
               input_sha=art1["raw_files"][0]["sha256"] if art1["raw_files"] else None,
               notes=[f"主数据集 {entry['name']}，{entry['n_rows']} 行，{len(entry['columns'])} 列"])
    log(f"step1 ingest: {entry['name']} rows={step1_rows}", logs)

    # ---- step 2 ---------------------------------------------------------
    try:
        art2, cleaned_entry, rows, sha2 = steps_mod.step_clean(entry, out_dir)
    except Exception:
        art2 = {"rules": [], "rows_in": step1_rows, "rows_out": step1_rows,
                "cells_total": 0, "cells_missing": 0, "cells_sentinel": 0,
                "duplicates_reported": 0, "dropped_rows": 0, "dropped_reason": "clean failed"}
        cleaned_entry = entry
        rows = []
        sha2 = ""
        ledger.add("step2_clean", "清洗", ["step1_ingest"], {"step2_clean.json": ""},
                   rows_in=step1_rows, rows_out=step1_rows, input_sha=sha1,
                   status="failed", notes=[traceback.format_exc(limit=3)[:300]])
        log("step2 failed", logs)
    else:
        ledger.add("step2_clean", "清洗", ["step1_ingest"],
                   {"step2_clean.json": sha2, "cleaned.csv": steps_mod.sha256_file(out_dir / "cleaned.csv")},
                   rows_in=art2["rows_in"], rows_out=art2["rows_out"], input_sha=sha1,
                   decisions=art2["rules"],
                   notes=[f"缺失 {art2['cells_missing']} 格、哨兵 {art2['cells_sentinel']} 格，"
                          f"删除 {art2['dropped_rows']} 行"])
        log(f"step2 clean: rows {art2['rows_in']}->{art2['rows_out']}, "
            f"missing={art2['cells_missing']}", logs)

    # ---- step 3 ---------------------------------------------------------
    try:
        art3, statements, sha3 = steps_mod.step_analyze(cleaned_entry, case, task_text, out_dir)
    except Exception:
        art3 = {"request": {}, "analyses": [], "statements": [], "note": "analyze failed"}
        statements = []
        sha3 = ""
        ledger.add("step3_analyze", "统计分析与假设检验", ["step2_clean"],
                   {"step3_analyze.json": ""}, rows_in=art2["rows_out"], rows_out=art2["rows_out"],
                   input_sha=sha2, status="failed",
                   notes=[traceback.format_exc(limit=3)[:300]])
        log("step3 failed", logs)
    else:
        ledger.add("step3_analyze", "统计分析与假设检验", ["step2_clean"],
                   {"step3_analyze.json": sha3}, rows_in=art2["rows_out"],
                   rows_out=art2["rows_out"], input_sha=sha2,
                   notes=[f"{len(art3['analyses'])} 个分析"])
        log(f"step3 analyze: {len(art3['analyses'])} analyses", logs)

    # ---- step 4 ---------------------------------------------------------
    font = charts_mod.pick_font()
    try:
        art4, figure_count, sha4 = steps_mod.step_visualize(cleaned_entry, case, out_dir, font)
    except Exception:
        art4 = {"font": font, "figures": [], "figure_count": 0}
        figure_count = 0
        sha4 = ""
        ledger.add("step4_visualize", "可视化", ["step2_clean"], {"step4_visualize.json": ""},
                   rows_in=art2["rows_out"], rows_out=art2["rows_out"], input_sha=sha2,
                   status="failed", notes=[traceback.format_exc(limit=3)[:300]])
        log("step4 failed", logs)
    else:
        ledger.add("step4_visualize", "可视化", ["step2_clean"], {"step4_visualize.json": sha4},
                   rows_in=art2["rows_out"], rows_out=art2["rows_out"], input_sha=sha2,
                   notes=[f"{figure_count} 张图，字体 {font['family']}"])
        log(f"step4 visualize: {figure_count} figures", logs)

    # ---- step 5 ---------------------------------------------------------
    try:
        report_text, sha5 = steps_mod.step_report(art2, art3, art4, cleaned_entry, registry,
                                                  out_dir)
        ledger.add("step5_report", "报告生成与数字回填", ["step3_analyze", "step4_visualize"],
                   {"report.md": sha5}, rows_in=art2["rows_out"], rows_out=art2["rows_out"],
                   input_sha=[sha3, sha4])
    except Exception:
        report_text = ""
        sha5 = ""
        ledger.add("step5_report", "报告生成与数字回填", ["step3_analyze", "step4_visualize"],
                   {"report.md": ""}, rows_in=art2["rows_out"], rows_out=art2["rows_out"],
                   input_sha=[sha3, sha4], status="failed",
                   notes=[traceback.format_exc(limit=3)[:300]])
        log("step5 failed", logs)

    # ---- verification ---------------------------------------------------
    figures = []
    manifest_path = out_dir / "figure_manifest.json"
    if manifest_path.is_file():
        try:
            figures = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            figures = []
    verification = verify_mod.verify(ledger.steps, art2, art3, art4, report_text,
                                     registry.values, figures, out_dir)
    try:
        figure_verification = verify_figures_mod.verify(figures, [cleaned_entry], out_dir)
    except Exception:
        figure_verification = {"status": "not_run", "errors": [], "checks": {}}
    log(f"verification: {verification['status']} errors={verification['counts']['errors']}", logs)

    pipeline = {"steps": ledger.steps,
                "artifact_hashes": {name: sha for step in ledger.steps
                                    for name, sha in (step.get("outputs") or {}).items()},
                "status": "ok" if all(s["status"] == "ok" for s in ledger.steps) else "partial"}
    (out_dir / "pipeline.json").write_text(json.dumps(pipeline, indent=2, ensure_ascii=False),
                                           encoding="utf-8")
    (out_dir / "verification.json").write_text(
        json.dumps({"pipeline": verification, "figures": figure_verification},
                   indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "step5_report.json").write_text(json.dumps({
        "report_sha256": sha5, "registry": registry.values, "sources": registry.sources,
    }, indent=2, ensure_ascii=False), encoding="utf-8")

    provenance = {
        "inputs": art1.get("raw_files", []),
        "dataset": entry["name"], "rows": step1_rows,
        "python": sys.version.split()[0],
        "versions": {"matplotlib": __import__("matplotlib").__version__},
        "skill": "multistep 1.0.0",
        "command": "python3 src/run_case.py --input <case> --output <out>",
        "steps": [s["id"] for s in ledger.steps],
    }
    (out_dir / "provenance.json").write_text(json.dumps(provenance, indent=2, ensure_ascii=False),
                                             encoding="utf-8")

    uncertainty = []
    if art2.get("cells_missing"):
        uncertainty.append({"kind": "missing_values",
                            "detail": f"{art2['cells_missing']} 个缺失单元格未填补，按可用观测分析"})
    if art2.get("cells_sentinel"):
        uncertainty.append({"kind": "sentinel_values",
                            "detail": f"{art2['cells_sentinel']} 个哨兵值按缺失处理"})
    if art2.get("duplicates_reported"):
        uncertainty.append({"kind": "duplicate_rows",
                            "detail": f"{art2['duplicates_reported']} 行完全重复，已报告未删除"})
    caveats = []
    for statement in statements:
        caveats.extend(statement.get("caveats") or [])
    if caveats:
        uncertainty.append({"kind": "assumption_caveats",
                            "detail": f"{len(caveats)} 条假设/样本量提示：" + "；".join(caveats[:6])})
    if not font["cjk"]:
        uncertainty.append({"kind": "no_cjk_font", "detail": "未找到中文字体，图注改用英文"})
    uncertainty.append({"kind": "units_unknown",
                        "detail": "数据未提供字段单位，报告与图上未编造单位"})
    failed_steps = [s["id"] for s in ledger.steps if s["status"] != "ok"]
    if failed_steps:
        uncertainty.append({"kind": "failed_steps", "detail": "以下步骤失败："
                            + "、".join(failed_steps)})
    if verification["counts"]["errors"]:
        uncertainty.append({"kind": "verification_errors",
                            "detail": f"{verification['counts']['errors']} 项校验未通过",
                            "by_kind": verification["counts"]["by_kind"]})
    if figure_verification.get("status") not in (None, "pass"):
        uncertainty.append({"kind": "figure_verification",
                            "detail": f"图件校验 {figure_verification.get('status')}",
                            "by_kind": (figure_verification.get("counts") or {}).get("by_kind")})

    values = {
        "steps": ledger.steps,
        "analysis": {"analyses": art3.get("analyses", []), "statements": statements,
                     "request": art3.get("request")},
        "figures": figures,
        "report": report_text,
        "verification": verification,
        "provenance": provenance,
        "cleaned": {"file": "cleaned.csv", "rows": art2.get("rows_out"),
                    "columns": entry["columns"]},
    }
    requested = contract_fields(case) or DEFAULT_FIELDS
    outputs: dict[str, object] = {}
    unresolved: list[dict] = []
    for field in requested:
        key = FIELD_MAP.get(str(field).strip().lower())
        if key is None:
            low = str(field).strip().lower()
            if any(w in low for w in ("step", "ledger", "pipeline")):
                key = "steps"
            elif any(w in low for w in ("analys", "stat", "result", "interpret")):
                key = "analysis"
            elif any(w in low for w in ("figure", "chart", "plot")):
                key = "figures"
            elif any(w in low for w in ("report", "summary", "manuscript")):
                key = "report"
            elif any(w in low for w in ("verif", "check", "audit")):
                key = "verification"
            elif "clean" in low or "table" in low or "csv" in low:
                key = "cleaned"
        if key is None:
            outputs[field] = values
            unresolved.append({"field": field, "reason": "no resolver for this field name",
                               "fallback": "all resolved values"})
            continue
        outputs[field] = values[key]

    status = "ok"
    if failed_steps:
        status = "failed" if any(s["id"] == "step1_ingest" for s in ledger.steps
                                 and s["status"] != "ok") else "partial"
    if verification["counts"]["errors"] or figure_verification.get("status") == "needs_fix":
        status = "partial"

    result = {
        "case_id": case.get("case_id") or case.get("id"),
        "status": status,
        "dataset": entry["name"],
        "outputs": outputs,
        "steps": ledger.steps,
        "analysis": {"analyses": art3.get("analyses", []), "statements": statements,
                     "request": art3.get("request")},
        "figures": figures,
        "report": report_text,
        "verification": verification,
        "all_pass": verification["status"] == "pass",
        "evidence": {
            "convention": "pipeline.json 记录每步输入/输出 sha256 与行数变化；"
                          "报告中的每个数字都来自 step5_report.json 的 registry",
            "steps": [s["id"] for s in ledger.steps],
            "rows": {"in": art2.get("rows_in"), "out": art2.get("rows_out")},
            "checks": verification["checks"],
            "figure_checks": figure_verification.get("checks"),
        },
        "uncertainty": uncertainty,
        "unresolved_fields": unresolved,
        "quality": {
            "steps": len(ledger.steps),
            "analyses": len(art3.get("analyses", [])),
            "figures": figure_count,
            "verification_status": verification["status"],
        },
        "artifacts": {
            "pipeline": "pipeline.json", "cleaned": "cleaned.csv",
            "analyses": "step3_analyze.json", "figures": "figures/",
            "manifest": "figure_manifest.json", "report": "report.md",
            "verification": "verification.json", "provenance": "provenance.json",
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
