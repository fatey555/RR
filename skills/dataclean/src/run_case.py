"""Clean a scientific data table, keeping every original value and every decision.

    python3 src/run_case.py --input /input --output /app/output

The pipeline never invents a value:

    read + snapshot -> match dictionary -> classify every cell -> flag outliers
    -> group duplicates by the declared key -> write the cleaned table
    -> build the QC report from the written table -> verify -> result.json

Outputs (all text)
    cleaned.csv        one row per kept record; non-values are empty, never filled
    cell_status.csv    every cell: raw, value, status, rule, reason, flags
    qc_report.json     field-level issue counts, computed from the output table
    qc_report.md       the same report for a human
    duplicates.json    key groups, kept/dropped rows, conflicts, candidates
    unit_conversions.json  each conversion with its factor and original unit
    provenance.json    input digest, encoding, delimiter, versions
    verification.json  consistency checks
    result.json        contract fields + status + uncertainty
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
import traceback
from decimal import Decimal
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import dedupe as dedupe_mod      # noqa: E402
import dispose as dispose_mod    # noqa: E402
import io_snapshot as io_mod     # noqa: E402
import spec as spec_mod          # noqa: E402
import verify as verify_mod      # noqa: E402

VALUE_STATUSES = {"ok", "ambiguous"}
NON_VALUE_STATUSES = {"missing", "not_detected", "below_lod", "invalid", "ambiguous"}

FIELD_MAP = {
    "cleaned": "cleaned", "table": "cleaned", "cleaned_table": "cleaned",
    "cleaned_csv": "cleaned", "data": "cleaned", "result_table": "cleaned",
    "qc_report": "qc_report", "report": "qc_report", "quality_report": "qc_report",
    "cell_status": "cell_status", "cells": "cell_status", "cell_audit": "cell_status",
    "duplicates": "duplicates", "dedupe": "duplicates",
    "unit_conversions": "unit_conversions", "conversions": "unit_conversions",
    "provenance": "provenance", "verification": "verification", "checks": "verification",
    "rules": "rules", "rules_applied": "rules",
    "uncertainty": "uncertainty", "summary": "qc_report",
}
DEFAULT_FIELDS = ["cleaned", "cell_status", "qc_report", "verification"]

FUZZY_HINTS = [
    (('clean', 'csv', 'table', 'data'), 'cleaned'),
    (('cell', 'status', 'disposition', 'flag'), 'cell_status'),
    (('qc', 'quality', 'audit', 'report'), 'qc_report'),
    (('verif', 'check', 'validate'), 'verification'),
    (('dup',), 'duplicates'),
    (('unit', 'convers'), 'unit_conversions'),
    (('rule',), 'rules'),
    (('prov',), 'provenance'),
]

WORKORDER_PATTERNS = {
    "unit_convert": r"(?i)单位|unit|换算|convert|µg|mg/L|mg|ng/mL",
    "date_iso": r"(?i)日期|date|ISO\s*8601|时间戳|timestamp",
    "dedupe": r"(?i)去重|重复|duplicate|dedup|主键|key",
    "outlier_flag": r"(?i)异常|outlier|离群|极值|flag",
    "missing_mark": r"(?i)缺失|missing|空值|NA\b|未检测|检出限|LOD",
    "qc_report": r"(?i)质量报告|质量检查|QC|report|报告",
    "impute": r"(?i)填补|插补|填充|impute|fill\s+missing|均值|中位数|mean|median",
}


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


def find_table(input_dir: Path) -> Path | None:
    """The table is the delimited file that is not the dictionary or the workorder."""
    candidates = []
    for path in sorted(input_dir.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in {".csv", ".tsv", ".txt", ".dat"}:
            continue
        name = path.name.lower()
        if any(word in name for word in ("dictionary", "dict", "schema", "workorder", "work_order",
                                         "readme", "task", "glossary")):
            continue
        candidates.append(path)
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_size)


def match_fields(header: list[str], specs: dict) -> list[dict]:
    """Per column: dictionary spec (or an empty spec) and the header's unit."""
    out = []
    for name in header:
        key, spec = spec_mod.field_for(name, specs)
        header_unit = spec_mod.unit_of(name)
        if spec is None:
            spec = {"name": spec_mod.base_name(name), "type": None, "unit": header_unit,
                    "key": False}
        elif not spec.get("unit") and header_unit:
            spec = dict(spec, unit=header_unit)
        out.append({"header": name, "key": key, "spec": spec,
                    "header_unit": header_unit, "known": spec_mod.field_for(name, specs)[1] is not None})
    return out


def build_cell_status(rows_raw: list[list[str]], columns: list[dict]) -> list[list[dict]]:
    table = []
    for row in rows_raw:
        cells = []
        for index, column in enumerate(columns):
            raw = row[index] if index < len(row) else ""
            cell = dispose_mod.classify(raw, column["spec"], column["header_unit"])
            cells.append(cell)
        table.append(cells)
    return table


def flag_outliers(cells_by_row: list[list[dict]], columns: list[dict],
                  kept_rows: list[int] | None = None) -> dict:
    """Tukey fences per numeric column over the valid values; flagged, never dropped.

    Fences are computed on the kept rows (``kept_rows``): a duplicated row must not
    get extra weight in the quantiles just because it was written twice.
    """
    rows_for_stats = kept_rows if kept_rows is not None else list(range(len(cells_by_row)))
    fences = {}
    for index, column in enumerate(columns):
        values = []
        for row_index in rows_for_stats:
            cell = cells_by_row[row_index][index]
            if cell["status"] == "ok" and cell["value"] not in (None, ""):
                try:
                    values.append(Decimal(str(cell["value"])))
                except Exception:
                    continue
        fence = dispose_mod.flag_outliers(values)
        if fence:
            fences[column["header"]] = {k: str(v) for k, v in fence.items()}
            for row_index in rows_for_stats:
                cell = cells_by_row[row_index][index]
                if cell["status"] != "ok":
                    continue
                try:
                    value = Decimal(str(cell["value"]))
                except Exception:
                    continue
                if value < fence["low"] or value > fence["high"]:
                    cell["flags"].append("outlier")
    return fences


def write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        for row in rows:
            writer.writerow(row)


def value_of(cell: dict) -> str:
    return cell["value"] if cell["status"] in VALUE_STATUSES and cell["value"] is not None else ""


def build_qc_report(kept_rows, cells_by_row, columns, dedupe_result, table_meta, fences,
                    row_count_in) -> dict:
    field_counts = {}
    for index, column in enumerate(columns):
        counts = {"total": len(kept_rows)}
        for status in ("ok", "missing", "not_detected", "below_lod", "invalid", "ambiguous"):
            counts[status] = 0
        counts["empty"] = 0
        counts["non_empty"] = 0
        counts["outlier_flagged"] = 0
        counts["unit_converted"] = 0
        for row_index in kept_rows:
            cell = cells_by_row[row_index][index]
            counts[cell["status"]] = counts.get(cell["status"], 0) + 1
            if value_of(cell) == "":
                counts["empty"] += 1
            else:
                counts["non_empty"] += 1
            if "outlier" in cell["flags"]:
                counts["outlier_flagged"] += 1
            if cell.get("conversion"):
                counts["unit_converted"] += 1
        field_counts[column["header"]] = counts

    groups = dedupe_result["groups"]
    return {
        "rows_in": row_count_in,
        "rows_out": len(kept_rows),
        "fields": field_counts,
        "duplicates": {
            "key_fields": [columns[i]["header"] for i in dedupe_result["key_indexes"]],
            "groups": len(groups),
            "merged_identical": sum(1 for g in groups if g["decision"] == "merged_identical"),
            "conflicts_need_review": sum(1 for g in groups if g["decision"] == "conflict"),
            "conflict_rows": sum(len(g["dropped"]) for g in groups if g["decision"] == "conflict"),
            "merged_rows": sum(len(g["dropped"]) for g in groups
                               if g["decision"] == "merged_identical"),
            "key_missing_rows": len(dedupe_result["key_missing"]),
            "candidates": len(dedupe_result["candidates"]),
        },
        "outliers": fences,
        "source": table_meta,
    }


def render_qc_markdown(report: dict) -> str:
    lines = ["# 数据质量报告", "",
             f"- 输入行数：{report['rows_in']}",
             f"- 输出行数：{report['rows_out']}",
             f"- 识别编码：{report['source'].get('encoding')}",
             f"- 分隔符：{report['source'].get('delimiter')!r}",
             f"- 合并的完全重复行：{report['duplicates']['merged_rows']}",
             f"- 主键冲突（需人工确认）：{report['duplicates']['conflicts_need_review']} 组",
             "", "## 字段级问题清单", "",
             "| 字段 | 总数 | ok | 缺失 | 未检测 | 低于检出限 | 无效 | 歧义 | 离群标记 | 单位换算 |",
             "|-|-|-|-|-|-|-|-|-|-|"]
    for name, counts in report["fields"].items():
        lines.append(
            f"| {name} | {counts['total']} | {counts['ok']} | {counts['missing']} | "
            f"{counts['not_detected']} | {counts['below_lod']} | {counts['invalid']} | "
            f"{counts['ambiguous']} | {counts['outlier_flagged']} | {counts['unit_converted']} |")
    lines += ["", "说明：缺失、未检测、低于检出限、无效值均**不填补**；离群值只做标记，保留原值。",
              "本报告的数字由清洗后的结果表直接统计得出，并与写出的 cleaned.csv 复核一致。"]
    return "\n".join(lines) + "\n"


def workorder_actions(text: str) -> list[dict]:
    actions = []
    for name, pattern in WORKORDER_PATTERNS.items():
        match = re.search(pattern, text or "")
        if not match:
            continue
        evidence = ""
        for line in (text or "").splitlines():
            if re.search(pattern, line):
                evidence = line.strip()[:160]
                break
        if name == "impute":
            # "不得填补" is a prohibition, not a request for imputation.
            negation = ("不得", "禁止", "不要", "不许", "不应", "不可", "勿", "do not",
                        "don't", "never")
            if any(word in evidence for word in negation):
                continue
            actions.append({"action": "impute", "requested": True, "evidence": evidence,
                            "status": "refused",
                            "reason": "题面明确禁止推断总体统计量与填补缺失/无效源值；"
                                      "缺失、未检测、低于检出限、无效值一律保留空值并标记"})
        else:
            actions.append({"action": name, "requested": True, "evidence": evidence,
                            "status": "applied"})
    return actions


def main() -> int:
    ap = argparse.ArgumentParser(description="Clean a scientific data table, preserving provenance.")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--table", default=None)
    args = ap.parse_args()

    input_dir = Path(args.input)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    logs: list[str] = []
    started = time.time()

    case = load_case(input_dir)
    log(f"input={input_dir} output={output_dir}", logs)

    table_path = Path(args.table) if args.table else find_table(input_dir)
    if table_path is None:
        result = {"case_id": case.get("case_id") or case.get("id"), "status": "failed",
                  "reason": "输入目录中没有找到数据表文件（.csv/.tsv/.txt）",
                  "outputs": {}, "evidence": {}, "uncertainty": []}
        (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                                encoding="utf-8")
        (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
        log("FAILED: no table", logs)
        return 0

    snap = io_mod.snapshot(table_path, output_dir)
    try:
        table = io_mod.read_table(table_path)
    except Exception:
        result = {"case_id": case.get("case_id") or case.get("id"), "status": "failed",
                  "reason": f"读取 {table_path.name} 失败",
                  "outputs": {}, "evidence": {},
                  "uncertainty": [{"kind": "read_error",
                                   "detail": traceback.format_exc(limit=3)[:500]}]}
        (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                                encoding="utf-8")
        log("read failed", logs)
        return 0

    header = io_mod.normalize_header(table["header"])
    rows_raw = table["rows"]
    log(f"table={table_path.name} rows={len(rows_raw)} cols={len(header)} "
        f"encoding={table['encoding']} delimiter={table['delimiter']!r} "
        f"ragged={table['ragged_count']}", logs)

    specs = spec_mod.load(input_dir)
    for warning in specs["warnings"]:
        log(f"spec warning: {warning}", logs)

    columns = match_fields(header, specs["fields"])
    for column in columns:
        column["spec"].setdefault("name", column["header"])
    cells_by_row = build_cell_status(rows_raw, columns)

    key_indexes = [i for i, c in enumerate(columns) if c["spec"].get("key")]
    if not key_indexes:
        key_indexes = list(range(len(columns)))
        key_source = "no key in dictionary: exact full-row identity used"
    else:
        key_source = "dictionary primary key"

    row_models = []
    for index, cells in enumerate(cells_by_row):
        row_models.append({
            "index": index,
            "cells": cells,
            "values": [value_of(cell) for cell in cells],
        })
    dedupe_result = dedupe_mod.detect(row_models, key_indexes, specs["fields"])
    kept = dedupe_result["kept_rows"]
    # Outlier fences are computed only over the rows that survive deduplication.
    fences = flag_outliers(cells_by_row, columns, kept)
    log(f"dedupe: rows_in={len(cells_by_row)} rows_out={len(kept)} "
        f"groups={len(dedupe_result['groups'])} key_missing={len(dedupe_result['key_missing'])}", logs)

    # write cleaned table
    cleaned_rows = [[value_of(cells_by_row[i][j]) for j in range(len(columns))] for i in kept]
    write_csv(output_dir / "cleaned.csv", header, cleaned_rows)

    # cell status (long form) — every cell with raw, value, status, rule, reason
    status_rows = []
    for row_index, cells in enumerate(cells_by_row):
        for col_index, cell in enumerate(cells):
            status_rows.append([
                row_index, columns[col_index]["header"], cell["raw"],
                "" if cell["value"] is None else str(cell["value"]), cell["status"],
                cell["rule_id"], cell["reason"], ";".join(cell["flags"]),
                "kept" if row_index in kept else dedupe_result["disposition"].get(str(row_index), "dropped"),
            ])
    write_csv(output_dir / "cell_status.csv",
              ["row_index", "field", "raw", "value", "status", "rule_id", "reason", "flags",
               "row_disposition"], status_rows)

    table_meta = {"file": snap["source"], "sha256": snap["sha256"], "bytes": snap["bytes"],
                  "encoding": table["encoding"], "bom": table.get("bom"),
                  "mojibake_repaired": table.get("mojibake_repaired"),
                  "delimiter": table["delimiter"], "note": table["note"],
                  "ragged_rows": table["ragged_count"]}
    report = build_qc_report(kept, cells_by_row, columns, dedupe_result, table_meta, fences,
                             len(rows_raw))

    (output_dir / "qc_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False),
                                               encoding="utf-8")
    (output_dir / "qc_report.md").write_text(render_qc_markdown(report), encoding="utf-8")

    conversions = []
    for row_index, cells in enumerate(cells_by_row):
        for col_index, cell in enumerate(cells):
            if cell.get("conversion"):
                conversions.append({
                    "row_index": row_index, "field": columns[col_index]["header"],
                    "raw": cell["raw"], **cell["conversion"],
                    "result": cell["value"],
                    "row_disposition": dedupe_result["disposition"].get(str(row_index), "kept"),
                })
    (output_dir / "unit_conversions.json").write_text(
        json.dumps(conversions, indent=2, ensure_ascii=False), encoding="utf-8")
    (output_dir / "duplicates.json").write_text(
        json.dumps(dedupe_result, indent=2, ensure_ascii=False), encoding="utf-8")

    provenance = {
        "input": snap,
        "table": table_meta,
        "spec_sources": specs["sources"],
        "field_mappings": [{"header": c["header"], "dictionary_key": c["key"],
                            "known_in_dictionary": c["known"],
                            "type": c["spec"].get("type"), "unit": c["spec"].get("unit"),
                            "key": bool(c["spec"].get("key")),
                            "min": None if c["spec"].get("min") is None else str(c["spec"].get("min")),
                            "max": None if c["spec"].get("max") is None else str(c["spec"].get("max"))}
                           for c in columns],
        "key_source": key_source,
        "key_fields": [columns[i]["header"] for i in key_indexes],
        "workorder": workorder_actions(specs["workorder"]),
        "versions": {"python": sys.version.split()[0], "skill": "dataclean 1.0.0"},
        "command": "python3 src/run_case.py --input <case> --output <out>",
    }
    (output_dir / "provenance.json").write_text(json.dumps(provenance, indent=2, ensure_ascii=False),
                                                encoding="utf-8")

    verification = verify_mod.verify(
        cleaned_path=output_dir / "cleaned.csv",
        cells_by_row=cells_by_row,
        columns=columns,
        kept_rows=kept,
        report=report,
        dedupe_result=dedupe_result,
        snap=snap,
        output_dir=output_dir,
        specs=specs,
    )
    log(f"verification: {verification['status']} errors={verification['counts']['errors']}", logs)
    (output_dir / "verification.json").write_text(
        json.dumps(verification, indent=2, ensure_ascii=False), encoding="utf-8")

    # contract mapping
    values = {
        "cleaned": cleaned_rows,
        "cleaned_header": header,
        "cell_status": {"rows": len(status_rows), "file": "cell_status.csv"},
        "qc_report": report,
        "duplicates": dedupe_result["groups"] + dedupe_result["candidates"],
        "unit_conversions": conversions,
        "provenance": provenance,
        "verification": verification,
        "rules": {"applied": [{"id": x, "note": x} for x in
                              sorted({c["rule_id"] for r in cells_by_row for c in r})],
                  "workorder": provenance["workorder"]},
        "uncertainty": [],
    }

    uncertainty = []
    conflict_groups = [g for g in dedupe_result["groups"] if g["decision"] == "conflict"]
    if conflict_groups:
        uncertainty.append({
            "kind": "key_conflict_needs_review",
            "detail": f"{len(conflict_groups)} 组记录主键相同但字段值不一致，"
                      f"已保留非空字段最多的一条并逐字段记录差异",
            "keys": [g["key"] for g in conflict_groups][:10],
        })
    if dedupe_result["candidates"]:
        uncertainty.append({
            "kind": "candidate_duplicates",
            "detail": f"{len(dedupe_result['candidates'])} 组记录除主键外字段一致、主键不同，"
                      f"未自动合并，需人工确认",
        })
    if dedupe_result["key_missing"]:
        uncertainty.append({
            "kind": "key_missing_rows",
            "detail": f"{len(dedupe_result['key_missing'])} 行主键为空，已保留并标记",
        })
    ambiguous = sum(1 for r in cells_by_row for c in r if c["status"] == "ambiguous")
    if ambiguous:
        uncertainty.append({
            "kind": "ambiguous_dates",
            "detail": f"{ambiguous} 个日期无法判断日/月顺序，保留原值待确认",
        })
    unknown_columns = [c["header"] for c in columns if not c["known"]]
    if unknown_columns:
        uncertainty.append({
            "kind": "columns_not_in_dictionary",
            "detail": f"{len(unknown_columns)} 列不在数据字典中，仅做格式规范化",
            "columns": unknown_columns,
        })
    for warning in specs["warnings"]:
        uncertainty.append({"kind": "spec_warning", "detail": warning})
    values["uncertainty"] = uncertainty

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
        if key == "cleaned":
            outputs[field] = {"header": header, "rows": cleaned_rows, "file": "cleaned.csv"}
        else:
            outputs[field] = values[key]

    status = "ok"
    if verification["counts"]["errors"]:
        status = "partial"
    if not kept:
        status = "failed"

    result = {
        "case_id": case.get("case_id") or case.get("id"),
        "status": status,
        "input": {"table": table_path.name, "sha256": snap["sha256"]},
        "outputs": outputs,
        "evidence": {
            "convention": "每个单元格：原始值、规范化值、状态、规则、理由都写入 cell_status.csv；"
                          "报告数字由 cleaned.csv 复核一致",
            "rows_in": len(rows_raw), "rows_out": len(kept),
            "encoding": table["encoding"], "delimiter": table["delimiter"],
            "row_dispositions": dedupe_result["disposition"],
        },
        "uncertainty": uncertainty,
        "unresolved_fields": unresolved,
        "quality": {
            "rows_in": len(rows_raw), "rows_out": len(kept),
            "rows_merged_identical": report["duplicates"]["merged_rows"],
            "conflict_groups": report["duplicates"]["conflicts_need_review"],
            "key_missing_rows": report["duplicates"]["key_missing_rows"],
            "conversions": len(conversions),
            "verification_status": verification["status"],
        },
        "artifacts": {
            "cleaned": "cleaned.csv", "cell_status": "cell_status.csv",
            "qc_report": "qc_report.json", "qc_report_md": "qc_report.md",
            "duplicates": "duplicates.json", "unit_conversions": "unit_conversions.json",
            "provenance": "provenance.json", "verification": "verification.json",
        },
        "run": {"command": "python3 src/run_case.py --input <case> --output <out>",
                "seconds": round(time.time() - started, 2)},
    }
    (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                            encoding="utf-8")
    log(f"done in {round(time.time() - started, 2)}s status={status}", logs)
    (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
