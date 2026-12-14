"""Machine checks on the statistics: was the test the right one, and can the numbers be reproduced?

  * ``method_mismatch`` — the test used contradicts the assumption results recorded
    for it (normal + equal variance must give a t/ANOVA, non-normal a rank test);
  * ``p_not_reproducible`` — re-running the same test on the same data gives a
    different p-value, so the report's number does not follow from the data;
  * ``ci_inconsistent`` — the mean-difference interval excludes zero but p >= 0.05
    (or the reverse);
  * ``effect_missing`` — a tested comparison has no effect size;
  * ``multiplicity_uncorrected`` — a family of pairwise tests has no Holm correction,
    or an adjusted p is smaller than the raw p;
  * ``n_missing`` — a comparison does not say how many observations each group had
    or how many rows were dropped as incomplete;
  * ``interpretation_unguarded`` — the sentence claims significance when p >= 0.05.
"""
from __future__ import annotations

ALPHA = 0.05


def _expected_test(assumption: dict, k: int) -> str | None:
    n_min = assumption.get("min_group_n")
    if n_min is not None and n_min < 3:
        return None
    normals = assumption.get("normality", [])
    normal_flags = [item.get("normal") for item in normals]
    small = n_min is not None and n_min < 30
    normal_ok = all(flag is not False for flag in normal_flags) or not small
    variance = assumption.get("variance") or {}
    equal = variance.get("equal")
    if k == 2:
        if normal_ok and equal is not False:
            return "student_t"
        if normal_ok:
            return "welch_t"
        return "mann_whitney_u"
    if normal_ok and equal is not False:
        return "anova"
    if normal_ok:
        return "welch_anova"
    return "kruskal_wallis"


def verify(plan: dict, statements: list[dict], recomputed: dict, loaded: dict,
           duplicates_reported: bool) -> dict:
    errors: list[dict] = []
    checks = {
        "method_matched": True, "p_reproducible": True, "ci_consistent": True,
        "effects_present": True, "multiplicity_applied": True, "n_reported": True,
        "interpretation_guarded": True, "duplicates_reported": bool(duplicates_reported),
    }

    for analysis in plan.get("analyses", []):
        if analysis.get("kind") != "group_comparison":
            continue
        owner = analysis.get("id")
        n_by_group = analysis.get("n_by_group") or {}
        if not n_by_group or analysis.get("missing_rows") is None:
            checks["n_reported"] = False
            errors.append({"kind": "n_missing", "owner": owner,
                           "detail": "分组比较缺少 n_by_group 或 missing_rows"})
        if analysis.get("status") != "tested":
            continue
        test = analysis.get("test") or {}
        assumption = analysis.get("assumption") or {}
        k = len(analysis.get("groups", []))
        expected = _expected_test(assumption, k)
        if expected and test.get("test") != expected:
            checks["method_matched"] = False
            errors.append({"kind": "method_mismatch", "owner": owner,
                           "detail": f"假设检验结果指向 {expected}，实际使用 {test.get('test')}"})
        p = test.get("p")
        recomputed_p = recomputed.get(owner)
        if p is not None and recomputed_p is not None and abs(float(p) - recomputed_p) > 1e-9:
            checks["p_reproducible"] = False
            errors.append({"kind": "p_not_reproducible", "owner": owner,
                           "detail": f"报告 p={p}，重算 p={recomputed_p}"})
        if k == 2 and "ci" in test and test.get("ci"):
            lo, hi = test["ci"]
            excludes_zero = (lo > 0) or (hi < 0)
            significant = p is not None and p < ALPHA
            if excludes_zero != significant:
                checks["ci_consistent"] = False
                errors.append({"kind": "ci_inconsistent", "owner": owner,
                               "detail": f"CI [{lo:.4g}, {hi:.4g}] 与 p={p} 的显著性不一致"})
            if not analysis.get("effect"):
                checks["effects_present"] = False
                errors.append({"kind": "effect_missing", "owner": owner,
                               "detail": "两样本比较缺少效应量"})
        posthoc = analysis.get("posthoc")
        if posthoc:
            for item in posthoc:
                if item.get("p") is not None and item.get("p_holm") is None:
                    checks["multiplicity_applied"] = False
                    errors.append({"kind": "multiplicity_uncorrected", "owner": owner,
                                   "detail": f"{item.get('pair')} 缺少 Holm 校正"})
                if item.get("p") is not None and item.get("p_holm") is not None \
                        and item["p_holm"] + 1e-12 < item["p"]:
                    checks["multiplicity_applied"] = False
                    errors.append({"kind": "multiplicity_uncorrected", "owner": owner,
                                   "detail": f"{item.get('pair')} 校正后 p 小于原始 p"})
        if k >= 3 and not (analysis.get("effect") or test.get("effect") or posthoc):
            checks["effects_present"] = False
            errors.append({"kind": "effect_missing", "owner": owner,
                           "detail": "多组检验缺少效应量"})

    # correlation families
    for analysis in plan.get("analyses", []):
        if analysis.get("kind") != "correlation_family":
            continue
        for item in analysis.get("pairs", []):
            if item.get("p") is not None and item.get("p_holm") is None:
                checks["multiplicity_applied"] = False
                errors.append({"kind": "multiplicity_uncorrected", "owner": analysis.get("id"),
                               "detail": f"{item.get('pair')} 缺少 Holm 校正"})

    # statements must not over-claim
    by_id = {a.get("id"): a for a in plan.get("analyses", [])}
    for statement in statements:
        analysis = by_id.get(statement.get("id"))
        if not analysis or analysis.get("kind") != "group_comparison":
            continue
        p = (analysis.get("test") or {}).get("p")
        if p is None:
            continue
        significant = p < ALPHA
        if bool(statement.get("significant")) != significant:
            checks["interpretation_guarded"] = False
            errors.append({"kind": "interpretation_unguarded", "owner": statement.get("id"),
                           "detail": f"结论显著性（{statement.get('significant')}）与 p={p} 不一致"})

    counts: dict[str, int] = {}
    for error in errors:
        counts[error["kind"]] = counts.get(error["kind"], 0) + 1
    return {
        "status": "pass" if not errors else "needs_fix",
        "checks": checks,
        "errors": errors,
        "counts": {"errors": len(errors), "by_kind": counts},
    }
