"""Load a dataset from CSV/TSV or a SQLite database, keeping type information honest.

The fixed cases are UCI tables (Concrete 1030, Iris 150, Wine 178) and may arrive as
a delimited file or as a SQLite database. So both are read here, and a column only
becomes numeric when every non-missing value parses as a number — otherwise it stays
text, because a column of numbers stored as text is exactly the fault this task
warns about.

Missing values are counted, never dropped silently: the loader reports, for every
column, how many cells were missing and which token marked them.
"""
from __future__ import annotations

import csv
import json
import re
import sqlite3
from pathlib import Path

MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", "-", "?", "--"}
# Sentinel codes only count as missing when they sit far outside the rest of the
# column (a real -999 is possible in principle, so the decision is recorded).
SENTINEL_CANDIDATES = (-999.0, -9999.0, -99.0)
IDENTIFIER_NAMES = {"id", "idx", "index", "no", "number", "sample_id", "case_id",
                    "row", "uid", "编号", "序号"}
INT_RE = re.compile(r"^[-+]?\d+$")
FLOAT_RE = re.compile(r"^[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?$")


def _is_missing(value) -> bool:
    if value is None:
        return True
    return str(value).strip().lower() in MISSING_TOKENS


def _as_number(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    text = str(value).strip().replace(",", "")
    if FLOAT_RE.match(text):
        try:
            return float(text)
        except ValueError:
            return None
    return None


def find_sources(input_dir: Path) -> dict:
    """Locate the data table(s): delimited files and SQLite databases."""
    tables = []
    databases = []
    for path in sorted(input_dir.rglob("*")):
        if not path.is_file():
            continue
        suffix = path.suffix.lower()
        name = path.name.lower()
        if suffix in {".db", ".sqlite", ".sqlite3"}:
            databases.append(path)
        elif suffix in {".csv", ".tsv", ".txt", ".dat"}:
            if any(word in name for word in ("dictionary", "dict", "schema", "workorder",
                                             "readme", "task", "contract", "glossary")):
                continue
            tables.append(path)
    return {"tables": tables, "databases": databases}


def read_csv_table(path: Path, delimiter: str | None = None) -> dict:
    raw = path.read_text(encoding="utf-8-sig", errors="replace")
    if delimiter is None:
        counts = {}
        for line in raw.splitlines()[:30]:
            for candidate in (",", ";", "\t", "|"):
                counts[candidate] = counts.get(candidate, 0) + line.count(candidate)
        delimiter = max(counts, key=counts.get) if counts else ","
    rows = list(csv.reader(raw.splitlines(), delimiter=delimiter))
    rows = [row for row in rows if any(cell.strip() for cell in row)]
    header = [cell.strip() for cell in rows[0]] if rows else []
    body = rows[1:]
    records = []
    for row in body:
        record = {}
        for index, name in enumerate(header):
            record[name] = row[index].strip() if index < len(row) else None
        records.append(record)
    return {"name": path.name, "source": path.name, "delimiter": delimiter,
            "columns": header, "records": records}


def read_sqlite(path: Path) -> list[dict]:
    """Every table becomes a dataset; the largest is also marked as primary."""
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        names = [row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        out = []
        for name in names:
            cursor = conn.execute(f'SELECT * FROM "{name}"')
            columns = [description[0] for description in cursor.description]
            records = [dict(zip(columns, row)) for row in cursor.fetchall()]
            out.append({"name": f"{path.name}:{name}", "source": path.name,
                        "table": name, "columns": columns, "records": records,
                        "delimiter": None})
        return out
    finally:
        conn.close()


def profile(records: list[dict], columns: list[str]) -> dict:
    """Per column: type, missing count, unique count, parsed values.

    A column is numeric only when every non-missing value parses as a number.
    """
    profiles = {}
    for column in columns:
        values = [record.get(column) for record in records]
        missing = sum(1 for value in values if _is_missing(value))
        present = [value for value in values if not _is_missing(value)]
        numbers = [_as_number(value) for value in present]
        numeric = bool(present) and all(number is not None for number in numbers)
        sentinel_removed = []
        if numeric and numbers:
            rest = [v for v in numbers if v not in SENTINEL_CANDIDATES]
            candidates = [v for v in numbers if v in SENTINEL_CANDIDATES]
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
                    present = [p for p in present
                               if _as_number(p) is None or _as_number(p) not in far]
                    numeric = bool(numbers)
        unique = len({str(value).strip() for value in present})
        identifier = False
        if numeric and numbers:
            identifier = (str(column).strip().lower() in IDENTIFIER_NAMES
                          or (len(numbers) == len(set(numbers)) == len(values)
                              and all(float(v).is_integer() for v in numbers)
                              and min(numbers) >= 1 and max(numbers) <= len(values)))
        profiles[column] = {
            "n_total": len(values),
            "n_missing": missing + len(sentinel_removed),
            "sentinel_removed": len(sentinel_removed),
            "sentinel_values": sorted(set(sentinel_removed)),
            "missing_rate": round((missing + len(sentinel_removed)) / len(values), 4) if values else 0.0,
            "n_present": len(present),
            "numeric": numeric,
            "identifier": identifier,
            "n_unique": unique,
            "kind": "identifier" if identifier else ("numeric" if numeric else
                                                      ("categorical" if unique <= max(2, len(present) // 2) else "text")),
            "values": numbers if numeric else None,
            "raw_present": present,
        }
    return profiles


def numeric_value(record: dict, column: str, profile: dict):
    """A numeric cell, or None when it is missing, unparseable, or a detected sentinel."""
    raw = record.get(column)
    if _is_missing(raw):
        return None
    value = _as_number(raw)
    if value is None:
        return None
    if value in set(profile.get("sentinel_values") or []):
        return None
    return value


def unique_values(records: list[dict], column: str, limit: int = 30) -> list[str]:
    seen = []
    for record in records:
        value = record.get(column)
        if _is_missing(value):
            continue
        text = str(value).strip()
        if text not in seen:
            seen.append(text)
        if len(seen) >= limit:
            break
    return seen


def duplicate_rows(records: list[dict], columns: list[str]) -> dict:
    """Exact duplicate rows, counted and listed — never dropped silently."""
    seen: dict[tuple, list[int]] = {}
    for index, record in enumerate(records):
        key = tuple(str(record.get(column)).strip() for column in columns)
        seen.setdefault(key, []).append(index)
    groups = {key: idx for key, idx in seen.items() if len(idx) > 1}
    return {"n_groups": len(groups), "n_rows_in_groups": sum(len(v) for v in groups.values()),
            "n_redundant_rows": sum(len(v) - 1 for v in groups.values()),
            "groups": [{"key": list(key), "rows": idx} for key, idx in list(groups.items())[:20]]}


def load_all(input_dir: Path) -> dict:
    sources = find_sources(input_dir)
    datasets = []
    for path in sources["tables"]:
        try:
            datasets.append(read_csv_table(path))
        except (OSError, UnicodeDecodeError, csv.Error):
            continue
    for path in sources["databases"]:
        try:
            datasets.extend(read_sqlite(path))
        except (sqlite3.Error, OSError):
            continue
    warnings = []
    if not datasets:
        warnings.append("输入目录中没有可读取的数据表或 SQLite 数据库")
    out = []
    for dataset in datasets:
        records = dataset["records"]
        columns = dataset["columns"]
        entry = {"name": dataset["name"], "source": dataset["source"],
                 "table": dataset.get("table"), "delimiter": dataset.get("delimiter"),
                 "n_rows": len(records), "columns": columns,
                 "profile": profile(records, columns),
                 "duplicates": duplicate_rows(records, columns),
                 "_records": records}
        out.append(entry)
    # the largest table is the primary one when several exist
    primary = max(out, key=lambda d: d["n_rows"])["name"] if out else None
    return {"datasets": out, "primary": primary, "warnings": warnings,
            "records": {d["name"]: d for d in out}}


def records_of(loaded: dict, name: str) -> tuple[list[dict], list[str]]:
    """Re-read records for a dataset name (kept out of the JSON-safe summary)."""
    entry = loaded["records"][name]
    return entry["_records"], entry["columns"]
