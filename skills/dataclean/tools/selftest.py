"""Self-test: a clean pass must verify, and six ways to cheat must fail.

Each negative case is a way a cleaning pipeline quietly lies about the data:

  1. fill a missing cell with a number       -> value_invented
  2. keep both rows of a duplicate key       -> duplicate_key_left
  3. edit a cleaned value so it no longer    -> value_not_derived
     follows from its raw string
  4. change a number in the QC report        -> report_mismatch
  5. drop a row with no record               -> row_unaccounted
  6. alter the raw snapshot                  -> snapshot_changed

    python3 tools/selftest.py
"""
from __future__ import annotations

import copy
import hashlib
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "examples"))
sys.dont_write_bytecode = True

import dedupe as dedupe_mod        # noqa: E402
import dispose as dispose_mod      # noqa: E402
import io_snapshot as io_mod       # noqa: E402
import make_demo_case              # noqa: E402
import spec as spec_mod            # noqa: E402
import verify as verify_mod        # noqa: E402
import run_case as rc              # noqa: E402


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="dataclean-selftest-"))
    case_dir = work / "case"
    out_dir = work / "out"
    make_demo_case.build(case_dir)

    subprocess.run([sys.executable, str(ROOT / "src" / "run_case.py"),
                    "--input", str(case_dir), "--output", str(out_dir)],
                   check=True, capture_output=True, text=True, env={
                       **__import__("os").environ, "PYTHONDONTWRITEBYTECODE": "1"})

    # rebuild the in-memory state the verifier works on
    table_path = case_dir / "measurements.csv"
    table = io_mod.read_table(table_path)
    header = io_mod.normalize_header(table["header"])
    specs = spec_mod.load(case_dir)
    columns = rc.match_fields(header, specs["fields"])
    for column in columns:
        column["spec"].setdefault("name", column["header"])
    cells = rc.build_cell_status(table["rows"], columns)
    key_indexes = [i for i, c in enumerate(columns) if c["spec"].get("key")] or list(range(len(columns)))
    rows_model = [{"index": i, "cells": cells[i],
                   "values": [rc.value_of(c) for c in cells[i]]} for i in range(len(cells))]
    dedupe_result = dedupe_mod.detect(rows_model, key_indexes, specs["fields"])
    kept = dedupe_result["kept_rows"]
    fences = rc.flag_outliers(cells, columns, kept)
    meta = {"file": table_path.name, "sha256": hashlib.sha256(table_path.read_bytes()).hexdigest(),
            "encoding": table["encoding"], "delimiter": table["delimiter"]}
    report = rc.build_qc_report(kept, cells, columns, dedupe_result, meta, fences, len(cells))
    snap = {"source": table_path.name,
            "sha256": hashlib.sha256(table_path.read_bytes()).hexdigest(),
            "bytes": table_path.stat().st_size, "snapshot": "raw/measurements.csv"}

    clean = verify_mod.verify(out_dir / "cleaned.csv", cells, columns, kept, report,
                              dedupe_result, snap, out_dir, specs)

    failures: list[str] = []

    def check(condition: bool, message: str) -> None:
        if not condition:
            failures.append(message)

    print(f"rows_in={clean['rows_in']} rows_out={clean['rows_out']} "
          f"checks={clean['checks']}")
    check(clean["status"] == "pass", f"clean run should verify, got {clean['status']}")
    check(clean["checks"]["no_imputation"], "clean run must report no imputation")
    check(clean["checks"]["values_rederived"], "clean run must re-derive every value")
    check(clean["checks"]["report_matches_table"], "clean run report must match the table")
    check(clean["checks"]["rows_accounted"], "clean run must account for every row")
    check(clean["checks"]["snapshot_intact"], "clean run must keep the snapshot intact")

    # 1. fill one missing cell with a number
    tampered = copy.deepcopy(cells)
    target = None
    for row in tampered:
        for cell in row:
            if cell["status"] == "missing":
                cell["value"] = "0"
                target = cell
                break
        if target:
            break
    bad = verify_mod.verify(out_dir / "cleaned.csv", tampered, columns, kept, report,
                            dedupe_result, snap, out_dir, specs)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(impute)     -> {sorted(kinds)}")
    check("value_invented" in kinds, "a filled-in missing value must be caught")

    # 2. keep both rows of a duplicate key
    tampered_kept = sorted(set(kept) | {3})
    bad = verify_mod.verify(out_dir / "cleaned.csv", cells, columns, tampered_kept, report,
                            dedupe_result, snap, out_dir, specs)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(duplicate)  -> {sorted(kinds)}")
    check("duplicate_key_left" in kinds, "two kept rows with one key must be caught")

    # 3. a cleaned value that does not follow from its raw string
    tampered = copy.deepcopy(cells)
    for row in tampered:
        for cell in row:
            if cell["status"] == "ok" and cell["value"] not in (None, ""):
                cell["value"] = str(cell["value"]) + "9"
                break
        else:
            continue
        break
    bad = verify_mod.verify(out_dir / "cleaned.csv", tampered, columns, kept, report,
                            dedupe_result, snap, out_dir, specs)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(value)      -> {sorted(kinds)}")
    check("value_not_derived" in kinds, "a value not derived from raw must be caught")

    # 4. a report number that disagrees with the table
    tampered_report = copy.deepcopy(report)
    first = next(iter(tampered_report["fields"]))
    tampered_report["fields"][first]["non_empty"] += 1
    bad = verify_mod.verify(out_dir / "cleaned.csv", cells, columns, kept, tampered_report,
                            dedupe_result, snap, out_dir, specs)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(report)     -> {sorted(kinds)}")
    check("report_mismatch" in kinds, "a report number that disagrees must be caught")

    # 5. a row that vanished without a record
    tampered_kept = [i for i in kept if i != 0]
    bad = verify_mod.verify(out_dir / "cleaned.csv", cells, columns, tampered_kept, report,
                            dedupe_result, snap, out_dir, specs)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(dropped)    -> {sorted(kinds)}")
    check("row_unaccounted" in kinds, "an unexplained dropped row must be caught")

    # 6. the raw snapshot changed after the fact
    snap_broken = dict(snap)
    snap_broken["sha256"] = "0" * 64
    bad = verify_mod.verify(out_dir / "cleaned.csv", cells, columns, kept, report,
                            dedupe_result, snap_broken, out_dir, specs)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(snapshot)   -> {sorted(kinds)}")
    check("snapshot_changed" in kinds, "a changed raw snapshot must be caught")

    print()
    if failures:
        print("SELFTEST FAILED")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("SELFTEST PASSED: clean table verifies, six tamperings are caught")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
