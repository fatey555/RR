"""Decide which test fits the data, run it, and keep the reasoning that chose it.

The choice is made from the data, not fixed in advance:

  * two groups — Student t when both are normal and variances are equal, Welch t when
    variances differ, Mann-Whitney when a small group departs from normality;
  * three or more groups — ANOVA (or Welch ANOVA when variances differ) with pairwise
    post-hoc comparisons, Kruskal-Wallis when normality fails; pairwise p-values are
    Holm-adjusted within the outcome family;
  * no grouping column — Spearman correlations (Holm within the matrix) and, when an
    outcome is declared, an ordinary least squares regression.

Groups with n < 3 are reported as not testable instead of being forced through a test.
Every decision is recorded with the p-values that justified it, so the choice itself
can be audited.
"""
from __future__ import annotations

import math
import re

import stats_core as sc
import datasets as ds

ALPHA = sc.ALPHA


def holm(p_values: list[float]) -> list[float]:
    """Holm-Bonferroni adjusted p-values, monotone and capped at 1."""
    n = len(p_values)
    order = sorted(range(n), key=lambda i: p_values[i])
    adjusted = [0.0] * n
    running = 0.0
    for rank, index in enumerate(order):
        value = min(1.0, p_values[index] * (n - rank))
        running = max(running, value)
        adjusted[index] = running
    return adjusted


def request_from(case: dict, task_text: str) -> dict:
    """Read the analysis request from case.json keys or the task text; never guess silently."""
    request = {"outcome": None, "group": None, "pairs": None, "source": "auto"}
    for key in ("outcome", "target", "dependent", "response", "y", "measure"):
        value = case.get(key)
        if isinstance(value, str) and value:
            request["outcome"] = value
            request["source"] = f"case.{key}"
            break
    for key in ("group", "groups", "by", "treatment", "class", "factor", "exposure"):
        value = case.get(key)
        if isinstance(value, str) and value:
            request["group"] = value
            request["source"] = f"case.{key}"
            break
    for key in ("compare", "comparisons", "contrasts"):
        value = case.get(key)
        if isinstance(value, list):
            request["pairs"] = value
            break
    return request


def categorical_columns(profiles: dict) -> list[str]:
    out = []
    for name, prof in profiles.items():
        if prof["numeric"]:
            continue
        if 2 <= prof["n_unique"] <= 12 and prof["n_present"] >= 6:
            out.append(name)
    return out


def numeric_columns(profiles: dict) -> list[str]:
    """Numeric measures only. Identifier columns (id, row index) are not measures."""
    return [name for name, prof in profiles.items()
            if prof["numeric"] and not prof.get("identifier")]


def choose_test(groups: list[list[float]], names: list[str]) -> dict:
    """Apply the documented decision rule and return the rule plus the test result."""
    data = [g for g in groups]
    normality = [sc.normality(g) for g in data]
    variance = sc.equal_variance(data)
    variance_ratio = sc.variance_ratio(data)
    n_min = min(len(g) for g in data)
    normal_flags = [item.get("normal") for item in normality]
    small = any(len(g) < 30 for g in data)
    normal_ok = all(flag is not False for flag in normal_flags)
    if not small:
        # with n >= 30 per group the central limit theorem is what carries the t-test
        normal_ok = True

    assumption = {
        "normality": [{"group": names[i], **normality[i]} for i in range(len(names))],
        "variance": variance, "variance_ratio": variance_ratio,
        "min_group_n": n_min,
        "rule": None,
    }

    if len(data) == 2:
        if n_min < 3:
            assumption["rule"] = "n < 3 in a group: not testable"
            return {"test": None, "assumption": assumption, "reason": assumption["rule"]}
        if normal_ok and variance.get("equal") is not False:
            result = sc.student_t(data[0], data[1])
            assumption["rule"] = "两正态且方差齐（Levene 不显著）→ Student t（合并方差）"
        elif normal_ok:
            result = sc.welch_t(data[0], data[1])
            assumption["rule"] = "两正态但方差不齐 → Welch t"
        else:
            result = sc.mann_whitney(data[0], data[1])
            assumption["rule"] = "小样本组偏离正态 → Mann-Whitney U"
        return {"test": result, "assumption": assumption}

    if len(data) < 2:
        assumption["rule"] = "fewer than two groups"
        return {"test": None, "assumption": assumption, "reason": assumption["rule"]}
    if n_min < 3:
        assumption["rule"] = "n < 3 in a group: not testable"
        return {"test": None, "assumption": assumption, "reason": assumption["rule"]}

    if normal_ok and variance.get("equal") is not False:
        result = sc.anova(data)
        assumption["rule"] = "各组正态且方差齐 → 单因素 ANOVA，事后两两 Welch t（Holm）"
        posthoc_test = "welch"
    elif normal_ok:
        result = welch_anova(data)
        assumption["rule"] = "各组正态但方差不齐 → Welch ANOVA，事后两两 Welch t（Holm）"
        posthoc_test = "welch"
    else:
        result = sc.kruskal(data)
        assumption["rule"] = "有组偏离正态 → Kruskal-Wallis，事后两两 Mann-Whitney（Holm）"
        posthoc_test = "mann"
    result["assumption_rule"] = assumption["rule"]
    return {"test": result, "assumption": assumption, "posthoc_test": posthoc_test}


def welch_anova(groups: list[list[float]]) -> dict:
    k = len(groups)
    n = [len(g) for g in groups]
    means = [sc.mean(g) for g in groups]
    variances = [sc.variance(g) for g in groups]
    if any(v is None or v <= 0 for v in variances):
        return sc.kruskal(groups)
    weights = [n[i] / variances[i] for i in range(k)]
    total = sum(weights)
    weighted_mean = sum(weights[i] * means[i] for i in range(k)) / total
    ss = sum(weights[i] * (means[i] - weighted_mean) ** 2 for i in range(k))
    term = sum((1 - weights[i] / total) ** 2 / (n[i] - 1) for i in range(k))
    f = (ss / (k - 1)) / (1 + 2 * (k - 2) / (k ** 2 - 1) * term)
    df1 = k - 1
    df2 = (k ** 2 - 1) / (3 * term) if term > 0 else None
    p = float(sc.sps.f.sf(f, df1, df2)) if sc.HAVE_SCIPY and df2 else None
    grand = sc.mean([x for g in groups for x in g])
    eta2 = sc.eta_squared(groups)
    return {"name": "Welch ANOVA", "test": "welch_anova", "statistic": f, "df_between": df1,
            "df_within": df2, "p": p, "k": k, "n": sum(n),
            "effect": {"name": "eta squared", "value": eta2,
                       "ci": sc.bootstrap_ci(groups, sc.eta_squared)},
            "summary": [{"n": n[i], "mean": means[i], "sd": math.sqrt(variances[i])}
                        for i in range(k)]}


def pairwise(groups: list[list[float]], names: list[str], method: str) -> list[dict]:
    """All pairwise comparisons with Holm adjustment inside this family."""
    out = []
    for i in range(len(groups)):
        for j in range(i + 1, len(groups)):
            if method == "mann":
                result = sc.mann_whitney(groups[i], groups[j])
                effect = result.get("effect")
            else:
                result = sc.welch_t(groups[i], groups[j])
                effect = sc.hedges_g(groups[i], groups[j])
            out.append({
                "pair": [names[i], names[j]],
                "test": result.get("test"),
                "statistic": result.get("statistic"),
                "df": result.get("df"),
                "p": result.get("p"),
                "difference": result.get("difference"),
                "ci": result.get("ci"),
                "n1": result.get("n1"), "n2": result.get("n2"),
                "effect": effect,
            })
    pvals = [item["p"] for item in out if item.get("p") is not None]
    if pvals:
        adjusted = holm(pvals)
        it = iter(adjusted)
        for item in out:
            item["p_holm"] = next(it) if item.get("p") is not None else None
    return out


def group_comparison(records: list[dict], outcome: str, group_by: str,
                     unit: str | None, profiles: dict | None = None) -> dict:
    profiles = profiles or {}
    pairs = []
    for record in records:
        g = record.get(group_by)
        if ds._is_missing(g):
            continue
        value = ds.numeric_value(record, outcome, profiles.get(outcome, {}))
        if value is None:
            continue
        pairs.append((str(g).strip(), value))
    names = sorted({g for g, _ in pairs})
    groups = [[v for gg, v in pairs if gg == name] for name in names]
    chosen = choose_test(groups, names)
    analysis = {
        "kind": "group_comparison", "outcome": outcome, "group": group_by, "unit": unit,
        "groups": names,
        "n_by_group": {names[i]: len(groups[i]) for i in range(len(names))},
        "missing_rows": sum(1 for r in records
                            if ds.numeric_value(r, outcome, profiles.get(outcome, {})) is None
                            or ds._is_missing(r.get(group_by))),
        "assumption": chosen["assumption"],
    }
    test = chosen.get("test")
    if test is None:
        analysis["status"] = "not_testable"
        analysis["reason"] = chosen.get("reason")
        return analysis

    analysis["test"] = test
    if len(groups) == 2:
        if chosen.get("posthoc_test") is None and test.get("test") in {"welch_t", "student_t"}:
            analysis["effect"] = sc.hedges_g(groups[0], groups[1])
        elif test.get("test") == "mann_whitney_u":
            analysis["effect"] = test.get("effect")
    else:
        analysis["posthoc"] = pairwise(groups, names, chosen.get("posthoc_test", "welch"))
        analysis["posthoc_adjustment"] = "Holm within this outcome's pairwise family"
    analysis["meets_alpha"] = bool(test.get("p") is not None and test["p"] < ALPHA)
    analysis["status"] = "tested"
    return analysis


def correlation_family(records: list[dict], columns: list[str], min_n: int = 5,
                      profiles: dict | None = None) -> list[dict]:
    profiles = profiles or {}
    results = []
    for i in range(len(columns)):
        for j in range(i + 1, len(columns)):
            x, y = [], []
            for record in records:
                a = ds.numeric_value(record, columns[i], profiles.get(columns[i], {}))
                b = ds.numeric_value(record, columns[j], profiles.get(columns[j], {}))
                if a is None or b is None:
                    continue
                x.append(a)
                y.append(b)
            if len(x) < min_n:
                continue
            res = sc.spearman_r(x, y)
            results.append({"pair": [columns[i], columns[j]], "kind": "correlation",
                            **res, "n": len(x)})
    pvals = [item["p"] for item in results if item.get("p") is not None]
    if pvals:
        adjusted = holm(pvals)
        it = iter(adjusted)
        for item in results:
            item["p_holm"] = next(it) if item.get("p") is not None else None
    for item in results:
        item["interpretation"] = "|rho| < 0.3 弱，0.3–0.6 中，> 0.6 强（经验判读，非形式检验）"
    return results


def regression_records(records: list[dict], predictors: list[str], outcome: str,
                      profiles: dict | None = None) -> dict:
    profiles = profiles or {}
    rows, y = [], []
    used = 0
    for record in records:
        values = [ds.numeric_value(record, p, profiles.get(p, {})) for p in predictors]
        target = ds.numeric_value(record, outcome, profiles.get(outcome, {}))
        if target is None or any(v is None for v in values):
            continue
        rows.append(values)
        y.append(target)
        used += 1
    if used < len(predictors) + 2:
        return {"available": False, "note": f"complete cases={used} too few for {len(predictors)} predictors"}
    res = sc.ols(predictors, rows, y)
    res["predictors"] = predictors
    res["outcome"] = outcome
    res["complete_cases"] = used
    res["missing_or_incomplete_rows"] = len(records) - used
    return res


def build_plan(loaded: dict, case: dict, task_text: str) -> dict:
    """Choose analyses from the data shape and any declared outcome/group."""
    request = request_from(case, task_text)
    datasets = loaded["datasets"]
    plan = {"request": request, "analyses": [], "notes": []}
    if not datasets:
        plan["notes"].append("没有数据集")
        return plan
    for entry in datasets:
        records = entry["_records"]
        profiles = entry["profile"]
        numeric = numeric_columns(profiles)
        categorical = categorical_columns(profiles)
        group_by = request.get("group") if request.get("group") in categorical else (
            categorical[0] if categorical else None)
        outcome = request.get("outcome") if request.get("outcome") in numeric else None

        for name in numeric:
            if group_by and name != group_by:
                plan["analyses"].append({
                    "dataset": entry["name"], "id": f"{entry['name']}::{name}~{group_by}",
                    **group_comparison(records, name, group_by,
                                       (profiles[name].get("unit") or None), profiles),
                })
        if not group_by and len(numeric) >= 2:
            if outcome:
                predictors = [c for c in numeric if c != outcome]
                plan["analyses"].append({
                    "dataset": entry["name"], "id": f"{entry['name']}::regression~{outcome}",
                    "kind": "regression", **regression_records(records, predictors, outcome, profiles),
                })
            corr = correlation_family(records, numeric, profiles=profiles)
            if corr:
                plan["analyses"].append({
                    "dataset": entry["name"], "id": f"{entry['name']}::correlations",
                    "kind": "correlation_family", "pairs": corr,
                    "pairs_n": len(corr),
                    "adjustment": "Holm across the correlation matrix",
                })
    return plan
