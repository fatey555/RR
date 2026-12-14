"""Self-test: clean analysis must verify; seven wrong statistics must fail.

  * use ANOVA when normality failed          -> method_mismatch
  * report a p-value that does not recompute -> p_not_reproducible
  * CI excludes 0 but p >= 0.05              -> ci_inconsistent
  * a two-group test without an effect size  -> effect_missing
  * post-hoc p-values without Holm           -> multiplicity_uncorrected
  * a comparison with no group n             -> n_missing
  * claim significance when p >= 0.05        -> interpretation_unguarded

    python3 tools/selftest.py
"""
from __future__ import annotations

import copy
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "examples"))
sys.dont_write_bytecode = True

import analyze as analyze_mod      # noqa: E402
import datasets as ds_mod          # noqa: E402
import interpret as interpret_mod  # noqa: E402
import make_demo_case              # noqa: E402
import verify as verify_mod        # noqa: E402


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="statkit-selftest-"))
    case_dir = work / "case"
    make_demo_case.build(case_dir)
    loaded = ds_mod.load_all(case_dir)
    plan = analyze_mod.build_plan(loaded, {"case_id": "selftest"}, "")
    statements = interpret_mod.interpret(plan)
    records = {e["name"]: e["_records"] for e in loaded["datasets"]}
    profiles = {e["name"]: e["profile"] for e in loaded["datasets"]}

    # recompute p for the clean pass
    import stats_core as sc
    recomputed = {}
    for analysis in plan["analyses"]:
        if analysis.get("kind") != "group_comparison" or analysis.get("status") != "tested":
            continue
        recs = records.get(analysis.get("dataset"), [])
        prof = profiles.get(analysis.get("dataset"), {})
        outcome, group_by = analysis["outcome"], analysis["group"]
        pairs = []
        for record in recs:
            g = record.get(group_by)
            if ds_mod._is_missing(g):
                continue
            v = ds_mod.numeric_value(record, outcome, prof.get(outcome, {}))
            if v is not None:
                pairs.append((str(g).strip(), v))
        names = sorted({g for g, _ in pairs})
        groups = [[v for gg, v in pairs if gg == n] for n in names]
        name = (analysis.get("test") or {}).get("test")
        fn = {"student_t": lambda: sc.student_t(groups[0], groups[1]),
              "welch_t": lambda: sc.welch_t(groups[0], groups[1]),
              "mann_whitney_u": lambda: sc.mann_whitney(groups[0], groups[1]),
              "anova": lambda: sc.anova(groups),
              "welch_anova": lambda: analyze_mod.welch_anova(groups),
              "kruskal_wallis": lambda: sc.kruskal(groups)}.get(name)
        recomputed[analysis["id"]] = fn().get("p") if fn else None

    clean = verify_mod.verify(plan, statements, recomputed, loaded, True)

    failures: list[str] = []

    def check(condition: bool, message: str) -> None:
        if not condition:
            failures.append(message)

    print(f"analyses={len(plan['analyses'])} statements={len(statements)}")
    print(f"verification={clean['status']} checks={clean['checks']}")
    check(clean["status"] == "pass", f"clean analysis should verify, got {clean['status']}")
    for name, value in clean["checks"].items():
        check(value, f"clean run check failed: {name}")

    # 1. ANOVA used where normality failed
    tampered = copy.deepcopy(plan)
    target = next(a for a in tampered["analyses"]
                  if a.get("kind") == "group_comparison" and a.get("status") == "tested")
    target["test"]["test"] = "student_t" if len(target.get("groups", [])) == 2 else "anova"
    target["assumption"]["normality"][0]["normal"] = False
    target["assumption"]["min_group_n"] = min(target["n_by_group"].values())
    bad = verify_mod.verify(tampered, statements, recomputed, loaded, True)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(method)     -> {sorted(kinds)}")
    check("method_mismatch" in kinds, "a test contradicting assumptions must be caught")

    # 2. a p-value that does not recompute
    tampered = copy.deepcopy(plan)
    target = next(a for a in tampered["analyses"]
                  if a.get("kind") == "group_comparison" and a.get("status") == "tested")
    target["test"]["p"] = float(target["test"]["p"]) * 0.5 + 1e-6 if target["test"]["p"] else 0.0001
    bad = verify_mod.verify(tampered, statements, recomputed, loaded, True)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(p-value)    -> {sorted(kinds)}")
    check("p_not_reproducible" in kinds, "a p-value that does not recompute must be caught")

    # 3. CI excludes 0 while p >= 0.05
    tampered = copy.deepcopy(plan)
    target = next(a for a in tampered["analyses"]
                  if a.get("kind") == "group_comparison" and a.get("status") == "tested")
    target["test"]["p"] = 0.5
    target["test"]["ci"] = [1.0, 2.0]
    target["n_by_group"] = {"g1": 10, "g2": 10}
    target["groups"] = ["g1", "g2"]
    bad = verify_mod.verify(tampered, statements, recomputed, loaded, True)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(ci)         -> {sorted(kinds)}")
    check("ci_inconsistent" in kinds, "an interval inconsistent with p must be caught")

    # 4. a two-group comparison without an effect size
    two_group = {
        "id": "x::y~g", "dataset": "x", "kind": "group_comparison", "outcome": "y",
        "group": "g", "groups": ["a", "b"], "n_by_group": {"a": 10, "b": 10},
        "missing_rows": 0, "status": "tested",
        "assumption": {"normality": [{"group": "a", "normal": True, "p": 0.5},
                                     {"group": "b", "normal": True, "p": 0.5}],
                       "variance": {"equal": True, "p": 0.5}, "min_group_n": 10},
        "test": {"test": "student_t", "p": 0.03, "ci": [0.1, 0.2]},
    }
    plan4 = {"analyses": [two_group]}
    bad = verify_mod.verify(plan4, [], {"x::y~g": 0.03}, loaded, True)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(effect)     -> {sorted(kinds)}")
    check("effect_missing" in kinds, "a comparison without an effect must be caught")

    # 5. post-hoc p-values without Holm
    tampered = copy.deepcopy(plan)
    for a in tampered["analyses"]:
        for item in a.get("posthoc", []) or []:
            item.pop("p_holm", None)
    bad = verify_mod.verify(tampered, statements, recomputed, loaded, True)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(holm)       -> {sorted(kinds)}")
    check("multiplicity_uncorrected" in kinds, "uncorrected post-hoc p must be caught")

    # 6. a comparison with no group n
    tampered = copy.deepcopy(plan)
    target = next(a for a in tampered["analyses"]
                  if a.get("kind") == "group_comparison" and a.get("status") == "tested")
    target["n_by_group"] = {}
    bad = verify_mod.verify(tampered, statements, recomputed, loaded, True)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(n)          -> {sorted(kinds)}")
    check("n_missing" in kinds, "a comparison without group n must be caught")

    # 7. over-claiming significance
    tampered_statements = copy.deepcopy(statements)
    tampered_statements[0]["significant"] = not bool(tampered_statements[0].get("significant"))
    bad = verify_mod.verify(plan, tampered_statements, recomputed, loaded, True)
    kinds = set(bad["counts"]["by_kind"])
    print(f"tamper(overclaim)  -> {sorted(kinds)}")
    check("interpretation_unguarded" in kinds, "an over-claimed significance must be caught")

    print()
    if failures:
        print("SELFTEST FAILED")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("SELFTEST PASSED: clean analysis verifies, seven wrong statistics are caught")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
