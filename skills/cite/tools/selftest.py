"""Self-test: the managed manuscript must hold together, and five tamperings must fail.

Each negative case is a way a citation manager quietly corrupts a manuscript:

  1. swap two numbers in the mapping      -> numbering_not_first_appearance
  2. leave a record the body never cites  -> orphan_reference
  3. strip a required field               -> metadata_incomplete
  4. merge two entries with no basis      -> merge_basis_missing
  5. mix superscript and bracketed markers -> style_inconsistent

    python tools/selftest.py
"""
from __future__ import annotations

import copy
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# 自测不得在 Skill 包内留下 __pycache__：包是只读产物。
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "examples"))

import make_demo_case     # noqa: E402
import parse as parse_mod  # noqa: E402
import refs as refs_mod    # noqa: E402
import renumber as renumber_mod  # noqa: E402
import verify as verify_mod  # noqa: E402


def run_case(work: Path) -> tuple[dict, dict, dict, dict]:
    parsed = parse_mod.load(work)
    deduped = refs_mod.dedupe(parsed["references"])
    mapping = renumber_mod.build_mapping(parsed["body"], deduped["records"])
    body, changes = renumber_mod.rewrite_body(parsed["body"], mapping)
    report = verify_mod.verify(parsed, deduped, mapping, body, changes)
    return parsed, deduped, mapping, report


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="selftest-"))
    make_demo_case.build(work)
    parsed, deduped, mapping, report = run_case(work)

    failures: list[str] = []

    def check(condition: bool, message: str) -> None:
        if not condition:
            failures.append(message)

    print(f"citations={len(parsed['citations'])} records_in={deduped['counts']['input_records']} "
          f"records_out={deduped['counts']['final_records']}")
    print(f"merged_groups={deduped['counts']['merged_groups']} "
          f"ambiguous={deduped['counts']['ambiguous_candidates']} "
          f"dangling={mapping['dangling']} orphans={mapping['orphans']}")
    print(f"verification={report['status']} errors={report['counts']['by_kind']} "
          f"warnings={report['counts']['warnings']}")

    # The demo's deliberate faults must be reported, not silently fixed or hidden.
    check(report["counts"]["by_kind"].get("dangling_citation") == 1,
          "the dangling citation [9] must be reported")
    check(report["counts"]["by_kind"].get("orphan_reference") == 1,
          "the orphan entry [8] must be reported")
    check(any(w["kind"] == "weak_claim_match" for w in report["warnings"]),
          "the deliberately mismatched citation must be flagged")
    # And the two things the skill *should* fix must be fixed.
    check(deduped["counts"]["final_records"] == deduped["counts"]["input_records"] - 1,
          "the duplicate DOI pair must collapse to one record")
    check(not report["counts"]["by_kind"].get("numbering_gap"),
          "renumbering must leave consecutive numbers")
    check(not report["counts"]["by_kind"].get("numbering_not_first_appearance"),
          "renumbering must follow first appearance")
    check(deduped["counts"]["ambiguous_candidates"] == 1,
          "the same-title-different-year pair must be left as an author decision")

    # ---- 1. a swapped mapping -------------------------------------------
    # Swap two old numbers that map to *different* new numbers; aliases of a merged
    # record deliberately share one value, so swapping those would change nothing.
    tampered = copy.deepcopy(mapping)
    distinct = {}
    for old, new in tampered["mapping"].items():
        distinct.setdefault(new, old)
    targets = list(distinct.values())[:2]
    if len(targets) == 2:
        first, second = targets
        tampered["mapping"][first], tampered["mapping"][second] = (
            tampered["mapping"][second], tampered["mapping"][first])
    body, changes = renumber_mod.rewrite_body(parsed["body"], tampered)
    bad = verify_mod.verify(parsed, deduped, tampered, body, changes)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(mapping)  -> {sorted(kinds)}")
    check("numbering_not_first_appearance" in kinds, "a swapped mapping must be caught")

    # ---- 2. an uncited record -------------------------------------------
    deduped2 = copy.deepcopy(deduped)
    extra = copy.deepcopy(deduped2["records"][0])
    extra["numbers"] = [77]
    extra["ref_id"] = "r999"
    deduped2["records"].append(extra)
    mapping2 = renumber_mod.build_mapping(parsed["body"], deduped2["records"])
    bad = verify_mod.verify(parsed, deduped2, mapping2, parsed["body"], [])
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(orphan)   -> {sorted(kinds)}")
    check("orphan_reference" in kinds, "an uncited record must be caught")

    # ---- 3. a stripped field --------------------------------------------
    deduped3 = copy.deepcopy(deduped)
    deduped3["records"][0]["fields"]["authors"] = None
    mapping3 = renumber_mod.build_mapping(parsed["body"], deduped3["records"])
    bad = verify_mod.verify(parsed, deduped3, mapping3, parsed["body"], [])
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(metadata) -> {sorted(kinds)}")
    check("metadata_incomplete" in kinds, "a missing required field must be caught")

    # ---- 4. a merge with no basis ---------------------------------------
    deduped4 = copy.deepcopy(deduped)
    if deduped4["merges"]:
        deduped4["merges"][0]["basis"] = ""
    bad = verify_mod.verify(parsed, deduped4, mapping, parsed["body"], [])
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(merge)    -> {sorted(kinds)}")
    check("merge_basis_missing" in kinds, "an unexplained merge must be caught")

    # ---- 5. mixed marker styles -----------------------------------------
    parsed5 = copy.deepcopy(parsed)
    parsed5["citations"][0]["superscript"] = True
    if not any(not c.get("superscript") for c in parsed5["citations"]):
        parsed5["citations"].append({**parsed5["citations"][0], "superscript": False})
    bad = verify_mod.verify(parsed5, deduped, mapping, parsed["body"], [])
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(style)    -> {sorted(kinds)}")
    check("style_inconsistent" in kinds, "mixed marker styles must be caught")

    print()
    if failures:
        print("SELFTEST FAILED")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("SELFTEST PASSED: faults reported, fixes applied, five tamperings caught")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
