"""Self-test: the polish must verify, and unsafe edits must be refused.

Five assertions, each aimed at a way an automated polish goes wrong:

  1. the preservation guard refuses a rule that changes hedge strength;
  2. removing a hedge from the finished text is caught (claim_profile_changed);
  3. changing a number in the finished text is caught (protected_token_changed);
  4. a changed sentence with no edit record is caught (edit_without_record);
  5. an edit record for an unchanged sentence is caught (record_without_edit).

    python tools/selftest.py
"""
from __future__ import annotations

import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "examples"))

import make_demo_draft      # noqa: E402
import polish as polish_mod  # noqa: E402
import segment               # noqa: E402
import verify as verify_mod  # noqa: E402


def main() -> int:
    work = ROOT / "out" / "selftest"
    make_demo_draft.build(work)
    text = (work / "draft.md").read_text(encoding="utf-8")

    units = segment.segment(text)
    results = polish_mod.polish_all(units)
    advisories = [a for sub in results for a in sub["advisories"]]
    report = verify_mod.verify(units, results, advisories)

    failures: list[str] = []

    def check(condition: bool, message: str) -> None:
        if not condition:
            failures.append(message)

    print(f"sentences={len(units)} changed={report['changed_sentences']} "
          f"edits={report['edits_applied']} rejected={report['edits_rejected_by_guard']}")
    print(f"verification={report['status']} errors={report['counts']['errors']} "
          f"advisories={report['advisories']}")

    check(report["status"] == "pass", f"clean polish should verify, got {report['status']}")
    check(report["edits_applied"] > 0, "the demo draft must produce edits")
    check(report["advisories"] > 0, "the overclaim should surface as an advisory, not an edit")

    # ---- 1. the guard must refuse a strength-changing rule ----------------
    unsafe = {
        "id": "TEST-UNSAFE-HEDGE", "type": "semantic",
        "reason": "把 may indicate 改成 indicates（会加强结论）",
        "apply": lambda t: (t.replace("may indicate", "indicates"),
                            t if "may indicate" in t else None),
    }
    guarded = polish_mod.polish_unit(
        next(u for u in units if "may indicate" in u["protected"]), [unsafe])
    rejected = guarded["rejected"]
    print(f"guard(unsafe rule) -> {[r['rule_id'] for r in rejected]} "
          f"{[p['kind'] for r in rejected for p in r['problems']]}")
    check(bool(rejected), "the guard must refuse a hedge-strengthening edit")
    check(any(p["kind"] == "hedge_strength_changed"
              for r in rejected for p in r["problems"]),
          "the refusal must name hedge_strength_changed")
    check("may indicate" in guarded["after"],
          "the refused edit must not reach the polished text")

    # ---- 2. a hedge removed from the finished text -----------------------
    tampered = copy.deepcopy(results)
    for item in tampered:
        if "may indicate" in item["after"]:
            item["after"] = item["after"].replace("may indicate", "indicates")
            break
    bad = verify_mod.verify(units, tampered, advisories)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(hedge)     -> {sorted(kinds)}")
    check("claim_profile_changed" in kinds, "a removed hedge must be caught")

    # ---- 3. a protected number changed -----------------------------------
    tampered = copy.deepcopy(results)
    for item in tampered:
        if "91.3" in item["after"]:
            item["after"] = item["after"].replace("91.3", "93.1")
            break
    bad = verify_mod.verify(units, tampered, advisories)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(number)    -> {sorted(kinds)}")
    check("protected_token_changed" in kinds or "new_number_introduced" in kinds,
          "a changed number must be caught")

    # ---- 4. a changed sentence with no record ----------------------------
    tampered = copy.deepcopy(results)
    for item in tampered:
        if item["changed"] and item["edits"]:
            item["edits"] = []
            break
    bad = verify_mod.verify(units, tampered, advisories)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(no-record) -> {sorted(kinds)}")
    check("edit_without_record" in kinds, "an unexplained change must be caught")

    # ---- 5. a record for an unchanged sentence ---------------------------
    tampered = copy.deepcopy(results)
    for item in tampered:
        if not item["changed"]:
            item["edits"] = [{"sentence_id": item["sentence_id"], "rule_id": "FAKE",
                              "edit_type": "format", "reason": "test",
                              "before": item["before"], "after": item["after"]}]
            break
    bad = verify_mod.verify(units, tampered, advisories)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(fake-record)-> {sorted(kinds)}")
    check("record_without_edit" in kinds, "a record with no change must be caught")

    print()
    if failures:
        print("SELFTEST FAILED")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("SELFTEST PASSED: guard refuses unsafe edits, four tamperings are caught")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
