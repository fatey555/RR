"""Check the cleaned table against the input, the rules and its own report.

Each check is something a careless cleaner would get wrong:

  * ``value_invented`` — a cell that had no valid value now has one. This is the
    check that makes “do not impute” a fact rather than a promise.
  * ``value_not_derived`` — a written value cannot be re-derived from its raw
    string under the rules, so the table says something the rules do not.
  * ``report_mismatch`` — a number in the QC report differs from the written table.
  * ``row_unaccounted`` — an input row is neither kept nor explained in a duplicate
    group; a row was dropped without a record.
  * ``rules_not_recorded`` — a cell carries no rule id or reason.
  * ``snapshot_changed`` — the raw snapshot no longer matches its digest.
  * ``duplicate_key_left`` — two kept rows share a primary key.
"""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

import dispose as dispose_mod
import re


def _read_csv(path: Path) -> list[list[str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return [row for row in csv.reader(handle)]


def verify(cleaned_path: Path, cells_by_row: list[list[dict]], columns: list[dict],
           kept_rows: list[int], report: dict, dedupe_result: dict, snap: dict,
           output_dir: Path, specs: dict) -> dict:
    errors: list[dict] = []
    warnings: list[dict] = []

    # 1. no value on a non-value cell
    for row_index, cells in enumerate(cells_by_row):
        for col_index, cell in enumerate(cells):
            header = columns[col_index]["header"]
            if cell["status"] not in {"ok"} and cell["value"] not in (None, ""):
                # ambiguous dates keep the raw text as value by design; only that is allowed
                if not (cell["status"] == "ambiguous" and cell["value"] == cell["raw"]):
                    errors.append({
                        "kind": "value_invented", "owner": f"row {row_index} {header}",
                        "detail": f"状态为 {cell['status']} 却写入了值 {cell['value']!r}",
                    })
    # 2. re-derive every written value from its raw string
    for row_index in kept_rows:
        for col_index, cell in enumerate(cells_by_row[row_index]):
            if cell["status"] not in {"ok", "missing", "not_detected", "below_lod", "invalid",
                                      "ambiguous"}:
                continue
            again = dispose_mod.classify(cell["raw"], columns[col_index]["spec"],
                                         columns[col_index]["header_unit"])
            if cell["status"] == "ok" and str(again["value"]) != str(cell["value"]):
                errors.append({
                    "kind": "value_not_derived", "owner": f"row {row_index} "
                                                           f"{columns[col_index]['header']}",
                    "detail": f"写入值 {cell['value']!r} 与按规则由原始值 "
                              f"{cell['raw']!r} 推导的结果 {again['value']!r} 不一致",
                })
    # 3. report vs written table
    data = _read_csv(cleaned_path)
    if data:
        header = data[0]
        body = data[1:]
        if len(header) != len(columns):
            errors.append({"kind": "report_mismatch", "owner": "cleaned.csv",
                           "detail": "cleaned.csv 的列数与表头不一致"})
        for col_index, column in enumerate(columns):
            name = column["header"]
            if name not in report["fields"]:
                continue
            counted = report["fields"][name]
            non_empty = 0
            for row in body:
                if col_index < len(row) and row[col_index] != "":
                    non_empty += 1
            empty = len(body) - non_empty
            if counted.get("non_empty") != non_empty or counted.get("empty") != empty:
                errors.append({
                    "kind": "report_mismatch", "owner": name,
                    "detail": f"报告 non_empty={counted.get('non_empty')} empty={counted.get('empty')}，"
                              f"实际表 non_empty={non_empty} empty={empty}",
                })
            if counted.get("total") != len(body):
                errors.append({"kind": "report_mismatch", "owner": name,
                               "detail": "报告 total 与结果表行数不一致"})
    else:
        errors.append({"kind": "report_mismatch", "owner": "cleaned.csv",
                       "detail": "cleaned.csv 为空"})

    # 4. every input row accounted for, and every disposition honoured
    disposition = dedupe_result["disposition"]
    rows_in = len(cells_by_row)
    accounted = set(kept_rows) | {int(k) for k in disposition}
    missing = [i for i in range(rows_in) if i not in accounted]
    if missing:
        errors.append({"kind": "row_unaccounted", "owner": "rows",
                       "detail": f"{len(missing)} 行既不在保留列表也没有去重记录：{missing[:10]}"})
    # `accounted` alone is too weak: every row has a disposition. A row marked
    # "kept" that is absent from kept_rows is exactly the silent drop this catches.
    kept_set = set(kept_rows)
    for key, value in disposition.items():
        row_index = int(key)
        if value in {"kept", "key_missing"} and row_index not in kept_set:
            errors.append({
                "kind": "row_unaccounted", "owner": f"row {row_index}",
                "detail": f"该行 disposition 为 {value}，但不在保留列表中——被无记录地丢弃",
            })
        if value in {"merged_identical", "conflict_dropped"} and row_index in kept_set:
            errors.append({
                "kind": "row_unaccounted", "owner": f"row {row_index}",
                "detail": f"该行 disposition 为 {value}，却仍在保留列表中",
            })
    for group in dedupe_result["groups"]:
        for dropped in group.get("dropped", []):
            if str(dropped) not in disposition:
                errors.append({"kind": "row_unaccounted", "owner": f"row {dropped}",
                               "detail": "被合并/删除的行没有 disposition 记录"})

    # 5. rules recorded on every cell
    for row_index, cells in enumerate(cells_by_row):
        for cell in cells:
            if not cell.get("rule_id") or not cell.get("reason"):
                errors.append({"kind": "rules_not_recorded", "owner": f"row {row_index}",
                               "detail": "单元格缺少 rule_id 或 reason"})

    # 6. snapshot intact
    snap_path = output_dir / snap["snapshot"]
    if snap_path.is_file():
        digest = hashlib.sha256(snap_path.read_bytes()).hexdigest()
        if digest != snap["sha256"]:
            errors.append({"kind": "snapshot_changed", "owner": snap["source"],
                           "detail": "原始快照的 sha256 与记录不一致"})
    else:
        errors.append({"kind": "snapshot_changed", "owner": snap["source"],
                       "detail": "原始快照文件不存在"})

    # 7. duplicates among kept rows
    key_indexes = dedupe_result["key_indexes"]
    seen = {}
    for row_index in kept_rows:
        parts = []
        for i in key_indexes:
            value = cells_by_row[row_index][i]["value"]
            parts.append(" ".join(str(value).strip().casefold().split()) if value else "")
        key = tuple(parts)
        if key in seen:
            errors.append({
                "kind": "duplicate_key_left", "owner": f"rows {seen[key]} and {row_index}",
                "detail": f"保留的行里仍存在相同主键 {key}",
            })
        seen.setdefault(key, row_index)

    counts: dict[str, int] = {}
    for error in errors:
        counts[error["kind"]] = counts.get(error["kind"], 0) + 1

    return {
        "status": "pass" if not errors else "needs_fix",
        "rows_in": rows_in,
        "rows_out": len(kept_rows),
        "checks": {
            "no_imputation": not any(e["kind"] == "value_invented" for e in errors),
            "values_rederived": not any(e["kind"] == "value_not_derived" for e in errors),
            "report_matches_table": not any(e["kind"] == "report_mismatch" for e in errors),
            "rows_accounted": not any(e["kind"] == "row_unaccounted" for e in errors),
            "rules_recorded": not any(e["kind"] == "rules_not_recorded" for e in errors),
            "snapshot_intact": not any(e["kind"] == "snapshot_changed" for e in errors),
            "keys_unique": not any(e["kind"] == "duplicate_key_left" for e in errors),
        },
        "errors": errors,
        "warnings": warnings,
        "counts": {"errors": len(errors), "by_kind": counts},
    }
