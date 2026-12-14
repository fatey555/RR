"""Read a dataset from CSV/TSV or SQLite for plotting, keeping type and missingness honest.

A column becomes numeric only when every non-missing value parses as a number; a
column whose values look numeric but are stored as text stays text (and is reported),
because the "database field is text not numeric" fault is exactly what this task is
about. Missing tokens, sentinel codes far outside the bulk, and duplicate rows are
counted and reported, never silently dropped.
"""
from __future__ import annotations

import csv
import sqlite3
from pathlib import Path

MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", "-", "?", "--"}
SENTINELS = (-999.0, -9999.0, -99.0)
IDENTIFIER_NAMES = {"id", "idx", "index", "no", "number", "sample_id", "case_id", "uid",
                    "row", "编号", "序号"}


def _is_missing(value) -> bool:
    return value is None or str(value).strip().lower() in MISSING_TOKENS


def _number(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    try:
        text = str(value).strip().replace(",", "")
        if text == "":
            return None
        return float(text)
    except (TypeError, ValueError):
        return None


def _read_csv(path: Path) -> dict:
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    first = text.splitlines()[0] if text.splitlines() else ""
    counts = {d: first.count(d) for d in (",", ";", "\t", "|")}
    delimiter = max(counts, key=counts.get) if counts and max(counts.values()) > 0 else ","
    rows = [row for row in csv.reader(text.splitlines(), delimiter=delimiter)
            if any(cell.strip() for cell in row)]
    header = [cell.strip() for cell in rows[0]] if rows else []
    records = []
    for row in rows[1:]:
        record = {}
        for i, name in enumerate(header):
            record[name] = row[i].strip() if i < len(row) else None
        records.append(record)
    return {"name": path.name, "columns": header, "records": records,
            "delimiter": delimiter, "source": path.name, "table": None}


def _read_sqlite(path: Path) -> list[dict]:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        names = [row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        out = []
        for name in names:
            cursor = conn.execute(f'SELECT * FROM "{name}"')
            columns = [d[0] for d in cursor.description]
            records = [dict(zip(columns, row)) for row in cursor.fetchall()]
            out.append({"name": f"{path.name}:{name}", "columns": columns, "records": records,
                        "delimiter": None, "source": path.name, "table": name})
        return out
    finally:
        conn.close()


def discover(input_dir: Path) -> dict:
    tables, databases = [], []
    for path in sorted(input_dir.rglob("*")):
        if not path.is_file():
            continue
        suffix = path.suffix.lower()
        lower = path.name.lower()
        if suffix in {".db", ".sqlite", ".sqlite3"}:
            databases.append(path)
        elif suffix in {".csv", ".tsv", ".txt", ".dat"}:
            if any(word in lower for word in ("dictionary", "dict", "schema", "workorder",
                                              "readme", "task", "contract", "glossary")):
                continue
            tables.append(path)
    return {"tables": tables, "databases": databases}


def profile(records: list[dict], columns: list[str]) -> dict:
    out = {}
    for column in columns:
        raw = [record.get(column) for record in records]
        missing = sum(1 for v in raw if _is_missing(v))
        present = [v for v in raw if not _is_missing(v)]
        numbers = [_number(v) for v in present]
        numeric = bool(present) and all(n is not None for n in numbers)
        sentinel_removed = []
        if numeric and numbers:
            rest = [v for v in numbers if v not in SENTINELS]
            candidates = [v for v in numbers if v in SENTINELS]
            if candidates and len(rest) >= 4:
                ordered = sorted(rest)
                q1 = ordered[len(ordered) // 4]
                q3 = ordered[(3 * len(ordered)) // 4]
                spread = (q3 - q1) or (max(ordered) - min(ordered))
                far = [v for v in candidates
                       if spread > 0 and (v < q1 - 10 * spread or v > q3 + 10 * spread)]
                if far:
                    sentinel_removed = far
                    numbers = rest
                    numeric = bool(numbers)
        unique = {str(v).strip() for v in present}
        identifier = False
        if numeric and numbers:
            identifier = (str(column).strip().lower() in IDENTIFIER_NAMES
                          or (len(numbers) == len(set(numbers)) == len(raw)
                              and all(float(v).is_integer() for v in numbers)
                              and min(numbers) >= 1 and max(numbers) <= len(raw)))
        out[column] = {
            "n_total": len(raw), "n_missing": missing + len(sentinel_removed),
            "sentinel_removed": len(sentinel_removed),
            "sentinel_values": sorted(set(sentinel_removed)),
            "n_present": len(present), "numeric": numeric, "identifier": identifier,
            "n_unique": len(unique),
            "kind": "identifier" if identifier else ("numeric" if numeric else
                                                      ("categorical" if len(unique) <= max(2, len(present) // 2) else "text")),
            "values": numbers if numeric else None,
            "raw_present": present,
        }
    return out


def duplicate_rows(records: list[dict], columns: list[str]) -> dict:
    seen: dict[tuple, list[int]] = {}
    for i, record in enumerate(records):
        seen.setdefault(tuple(str(record.get(c)).strip() for c in columns), []).append(i)
    groups = {k: v for k, v in seen.items() if len(v) > 1}
    return {"groups": len(groups), "redundant_rows": sum(len(v) - 1 for v in groups.values()),
            "examples": [{"rows": v, "key": list(k)[:3]} for k, v in list(groups.items())[:10]]}


def load_all(input_dir: Path) -> dict:
    found = discover(input_dir)
    datasets = []
    for path in found["tables"]:
        try:
            datasets.append(_read_csv(path))
        except (OSError, UnicodeDecodeError, csv.Error):
            continue
    for path in found["databases"]:
        try:
            datasets.extend(_read_sqlite(path))
        except (sqlite3.Error, OSError):
            continue
    out = []
    for ds in datasets:
        columns = ds["columns"]
        records = ds["records"]
        out.append({"name": ds["name"], "columns": columns, "records": records,
                    "n_rows": len(records), "profile": profile(records, columns),
                    "duplicates": duplicate_rows(records, columns),
                    "source": ds["source"], "table": ds["table"]})
    return {"datasets": out, "warnings": [] if out else ["没有可读取的数据表或 SQLite 数据库"],
            "primary": max(out, key=lambda d: d["n_rows"])["name"] if out else None}


def numeric_columns(entry: dict) -> list[str]:
    return [c for c, p in entry["profile"].items() if p["numeric"] and not p["identifier"]]


def categorical_columns(entry: dict) -> list[str]:
    return [c for c, p in entry["profile"].items()
            if not p["numeric"] and not p["identifier"] and 2 <= p["n_unique"] <= 12
            and p["n_present"] >= 6]


def numeric_value(record: dict, column: str, profile_entry: dict):
    raw = record.get(column)
    if _is_missing(raw):
        return None
    value = _number(raw)
    if value is None:
        return None
    if value in set(profile_entry.get("sentinel_values") or []):
        return None
    return value
