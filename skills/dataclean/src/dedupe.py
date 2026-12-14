"""Group rows by the primary key the dictionary declares, and record every decision.

Two things make a duplicate dangerous: silently dropping a row that is not actually a
duplicate (two batches can share a sample id), and silently keeping a row that is.
So this module never merges on a fuzzy guess:

  * rows whose normalised key is equal and whose canonical values are equal are
    merged as identical, and the dropped row index is recorded;
  * rows whose key is equal but whose values differ are a **conflict**: the most
    complete row is kept, the difference is recorded field by field, and the group
    is flagged for review rather than silently resolved;
  * rows with no key value are kept and flagged, because a missing key is not
    evidence of a duplicate;
  * rows that share every non-key value but have different keys are reported as a
    candidate duplicate — a human decides whether one of the keys is wrong.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation


def norm_key(value: str | None) -> str:
    if value is None:
        return ""
    text = str(value).strip().casefold()
    text = " ".join(text.split())
    return text


def _completeness(cells: list[dict]) -> int:
    return sum(1 for cell in cells if cell["status"] == "ok")


def _canonical_signature(cells: list[dict]) -> tuple:
    return tuple((cell["value"], cell["status"]) for cell in cells)


def detect(rows: list[dict], key_indexes: list[int], fields: dict) -> dict:
    """rows: [{"index": i, "cells": [cell...], "values": [str...]}]"""
    groups: dict[tuple, list[int]] = {}
    key_missing: list[int] = []
    for row in rows:
        key_parts = [norm_key(row["values"][i] if i < len(row["values"]) else "") for i in key_indexes]
        if not key_indexes or any(part == "" for part in key_parts):
            key_missing.append(row["index"])
            continue
        groups.setdefault(tuple(key_parts), []).append(row["index"])

    by_index = {row["index"]: row for row in rows}
    decisions = []
    kept: list[int] = []
    disposition: dict[int, str] = {}

    for key, indexes in groups.items():
        if len(indexes) == 1:
            kept.append(indexes[0])
            disposition[indexes[0]] = "kept"
            continue
        cells = [by_index[i]["cells"] for i in indexes]
        signatures = [_canonical_signature(c) for c in cells]
        if len(set(signatures)) == 1:
            kept.append(indexes[0])
            disposition[indexes[0]] = "kept"
            for dropped in indexes[1:]:
                disposition[dropped] = "merged_identical"
            decisions.append({
                "key": list(key), "rows": indexes, "decision": "merged_identical",
                "kept": indexes[0], "dropped": indexes[1:],
                "basis": "主键相同且所有字段的规范化值完全一致，判定为同一条记录",
            })
            continue
        # conflicting values under the same key
        best_index = max(indexes, key=lambda i: (_completeness(by_index[i]["cells"]), -i))
        differences = {}
        for field_i in range(len(cells[0])):
            values = {}
            for idx in indexes:
                values[str(idx)] = by_index[idx]["cells"][field_i]["value"]
            if len(set(map(str, values.values()))) > 1:
                differences[str(field_i)] = values
        for idx in indexes:
            disposition[idx] = "kept" if idx == best_index else "conflict_dropped"
        kept.append(best_index)
        decisions.append({
            "key": list(key), "rows": indexes, "decision": "conflict",
            "kept": best_index, "dropped": [i for i in indexes if i != best_index],
            "differences": differences,
            "basis": "主键相同但字段值不一致：保留非空字段最多的一条，"
                     "差异已逐字段记录，需人工确认",
            "needs_review": True,
        })

    for idx in key_missing:
        kept.append(idx)
        disposition[idx] = "key_missing"

    # candidate duplicates that differ only in the key
    non_key = [i for i in range(len(rows[0]["cells"])) if i not in key_indexes] if rows else []
    candidates = []
    if non_key:
        buckets: dict[tuple, list[int]] = {}
        for row in rows:
            signature = tuple(str(row["cells"][i]["value"]) for i in non_key)
            if all(part in ("None", "") for part in signature):
                continue
            buckets.setdefault(signature, []).append(row["index"])
        for signature, indexes in buckets.items():
            if len(indexes) < 2:
                continue
            keys = {tuple(norm_key(rows_by_index(rows, i)["values"][j]) for j in key_indexes)
                    for i in indexes}
            if len(keys) > 1:
                candidates.append({
                    "rows": indexes, "decision": "candidate_duplicate",
                    "basis": "除主键外所有字段一致，主键不同——可能是录入/格式差异，需人工确认",
                })

    return {
        "key_indexes": key_indexes,
        "groups": decisions,
        "kept_rows": sorted(kept),
        "key_missing": sorted(key_missing),
        "disposition": {str(k): v for k, v in disposition.items()},
        "candidates": candidates,
    }


def rows_by_index(rows: list[dict], index: int) -> dict:
    for row in rows:
        if row["index"] == index:
            return row
    raise KeyError(index)


def parse_decimal(text: str | None) -> Decimal | None:
    if text is None or text == "":
        return None
    try:
        return Decimal(str(text))
    except InvalidOperation:
        return None
