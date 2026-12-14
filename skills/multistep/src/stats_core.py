"""Statistical primitives used by the planner: tests, effect sizes and intervals.

Every function returns the numbers together with the names and degrees of freedom it
used, so a report can be reproduced from the JSON alone. scipy and numpy are used when
present (the runtime declares ``scientific-python``); when they are missing the
descriptive layer still works and inferential functions raise, which the caller turns
into an honest ``partial`` status instead of a silent wrong answer.
"""
from __future__ import annotations

import math
import random

try:
    import numpy as np
    from scipy import stats as sps
    HAVE_SCIPY = True
except Exception:                                    # pragma: no cover - optional
    np = None
    sps = None
    HAVE_SCIPY = False

ALPHA = 0.05
SEED = 20261214


def _arr(values):
    return [float(v) for v in values if v is not None]


def mean(values):
    data = _arr(values)
    return sum(data) / len(data) if data else None


def variance(values, ddof=1):
    data = _arr(values)
    if len(data) < 2:
        return None
    m = sum(data) / len(data)
    return sum((x - m) ** 2 for x in data) / (len(data) - ddof)


def sd(values):
    v = variance(values)
    return math.sqrt(v) if v is not None else None


def quantile(values, q):
    data = sorted(_arr(values))
    if not data:
        return None
    if len(data) == 1:
        return data[0]
    pos = (len(data) - 1) * q
    low = int(math.floor(pos))
    high = int(math.ceil(pos))
    if low == high:
        return data[low]
    return data[low] + (data[high] - data[low]) * (pos - low)


def descriptive(values) -> dict:
    data = _arr(values)
    n = len(data)
    if n == 0:
        return {"n": 0}
    m = sum(data) / n
    s = sd(data)
    out = {
        "n": n, "mean": m, "sd": s, "se": (s / math.sqrt(n)) if s is not None else None,
        "median": quantile(data, 0.5), "q1": quantile(data, 0.25), "q3": quantile(data, 0.75),
        "iqr": (quantile(data, 0.75) - quantile(data, 0.25)) if n > 1 else None,
        "min": min(data), "max": max(data),
    }
    if n >= 3:
        m3 = sum((x - m) ** 3 for x in data) / n
        m2 = sum((x - m) ** 2 for x in data) / n
        out["skew"] = (m3 / (m2 ** 1.5)) if m2 > 0 else 0.0
    return out


# ------------------------------------------------------------------ assumptions
def normality(values) -> dict:
    """Shapiro–Wilk for n <= 5000; otherwise D'Agostino. Reports what was run."""
    data = _arr(values)
    if not HAVE_SCIPY:
        return {"available": False, "test": None, "p": None, "normal": None,
                "note": "scipy unavailable; normality not tested"}
    if len(data) < 3:
        return {"available": True, "test": "none", "p": None, "normal": None,
                "note": "n < 3: normality cannot be tested"}
    try:
        if len(data) <= 5000:
            stat, p = sps.shapiro(data)
            test = "Shapiro-Wilk"
        else:
            stat, p = sps.normaltest(data)
            test = "D'Agostino"
    except Exception as exc:
        return {"available": True, "test": "error", "p": None, "normal": None, "note": str(exc)}
    return {"available": True, "test": test, "statistic": float(stat), "p": float(p),
            "normal": bool(p >= ALPHA), "alpha": ALPHA,
            "note": "p < 0.05 视为偏离正态"}


def equal_variance(groups: list[list[float]]) -> dict:
    """Levene (median-centered, i.e. Brown–Forsythe) on the given groups."""
    data = [_arr(g) for g in groups if len(_arr(g)) >= 2]
    if not HAVE_SCIPY or len(data) < 2:
        return {"available": False, "test": None, "p": None, "equal": None}
    try:
        stat, p = sps.levene(*data, center="median")
    except Exception as exc:
        return {"available": True, "test": "error", "p": None, "equal": None, "note": str(exc)}
    return {"available": True, "test": "Levene (median)", "statistic": float(stat),
            "p": float(p), "equal": bool(p >= ALPHA), "alpha": ALPHA}


def variance_ratio(groups: list[list[float]]) -> float | None:
    data = [_arr(g) for g in groups if len(_arr(g)) >= 2]
    variances = [variance(g) for g in data]
    variances = [v for v in variances if v is not None and v > 0]
    if len(variances) < 2:
        return None
    return max(variances) / min(variances)


# ------------------------------------------------------------------ tests
def welch_t(a, b) -> dict:
    x, y = _arr(a), _arr(b)
    n1, n2 = len(x), len(y)
    m1, m2 = mean(x), mean(y)
    v1, v2 = variance(x), variance(y)
    se2 = v1 / n1 + v2 / n2
    se = math.sqrt(se2)
    diff = m1 - m2
    t = diff / se if se > 0 else float("inf")
    df = (se2 ** 2) / ((v1 / n1) ** 2 / (n1 - 1) + (v2 / n2) ** 2 / (n2 - 1)) if se2 > 0 else n1 + n2 - 2
    p = float(2 * sps.t.sf(abs(t), df)) if HAVE_SCIPY else None
    tcrit = float(sps.t.ppf(1 - ALPHA / 2, df)) if HAVE_SCIPY else 1.96
    ci = [diff - tcrit * se, diff + tcrit * se]
    return {"name": "Welch t", "test": "welch_t", "statistic": t, "df": df, "p": p,
            "difference": diff, "ci": ci, "n1": n1, "n2": n2, "se": se,
            "summary": {"mean1": m1, "mean2": m2, "sd1": math.sqrt(v1), "sd2": math.sqrt(v2)}}


def student_t(a, b) -> dict:
    x, y = _arr(a), _arr(b)
    n1, n2 = len(x), len(y)
    m1, m2 = mean(x), mean(y)
    v1, v2 = variance(x), variance(y)
    df = n1 + n2 - 2
    sp2 = ((n1 - 1) * v1 + (n2 - 1) * v2) / df if df > 0 else 0.0
    se = math.sqrt(sp2 * (1 / n1 + 1 / n2))
    diff = m1 - m2
    t = diff / se if se > 0 else float("inf")
    p = float(2 * sps.t.sf(abs(t), df)) if HAVE_SCIPY else None
    tcrit = float(sps.t.ppf(1 - ALPHA / 2, df)) if HAVE_SCIPY else 1.96
    return {"name": "Student t (pooled)", "test": "student_t", "statistic": t, "df": df,
            "p": p, "difference": diff, "ci": [diff - tcrit * se, diff + tcrit * se],
            "n1": n1, "n2": n2, "se": se, "pooled_sd": math.sqrt(sp2),
            "summary": {"mean1": m1, "mean2": m2, "sd1": math.sqrt(v1), "sd2": math.sqrt(v2)}}


def mann_whitney(a, b) -> dict:
    x, y = _arr(a), _arr(b)
    if not HAVE_SCIPY:
        return {"name": "Mann-Whitney U", "test": "mann_whitney_u", "p": None,
                "note": "scipy unavailable"}
    res = sps.mannwhitneyu(x, y, alternative="two-sided")
    u = float(res.statistic)
    n1, n2 = len(x), len(y)
    r_rb = 2 * u / (n1 * n2) - 1 if n1 * n2 else None
    # large-sample approximation for the rank-biserial CI (a bootstrap here is slow)
    ci = None
    if r_rb is not None and n1 * n2 > 0:
        se_rb = math.sqrt((n1 + n2 + 1) / (3.0 * n1 * n2))
        ci = [max(-1.0, r_rb - 1.96 * se_rb), min(1.0, r_rb + 1.96 * se_rb)]
    return {"name": "Mann-Whitney U", "test": "mann_whitney_u", "statistic": u,
            "p": float(res.pvalue), "n1": n1, "n2": n2,
            "effect": {"name": "rank-biserial", "value": r_rb, "ci": ci},
            "summary": {"median1": quantile(x, .5), "median2": quantile(y, .5)}}


def _d_ci_noncentral(d: float, n1: int, n2: int, alpha: float = ALPHA) -> list[float] | None:
    """Two-sided CI for Cohen's d by inverting the noncentral t distribution."""
    if not HAVE_SCIPY or n1 < 2 or n2 < 2:
        return None
    df = n1 + n2 - 2
    se_factor = math.sqrt(1.0 / n1 + 1.0 / n2)
    t_obs = d / se_factor
    try:
        from scipy.optimize import brentq
        from scipy.stats import nct
        hi = brentq(lambda delta: nct.cdf(t_obs, df, delta) - alpha / 2, -200, 200)
        lo = brentq(lambda delta: nct.cdf(t_obs, df, delta) - (1 - alpha / 2), -200, 200)
        return [lo * se_factor, hi * se_factor]
    except Exception:
        return None


def rank_biserial(a, b) -> float | None:
    x, y = _arr(a), _arr(b)
    if not HAVE_SCIPY:
        return None
    try:
        u = float(sps.mannwhitneyu(x, y, alternative="two-sided").statistic)
    except Exception:
        return None
    return 2 * u / (len(x) * len(y)) - 1 if x and y else None


def anova(groups: list[list[float]]) -> dict:
    data = [_arr(g) for g in groups]
    k = len(data)
    n = sum(len(g) for g in data)
    if not HAVE_SCIPY or k < 2 or n <= k:
        return {"name": "one-way ANOVA", "test": "anova", "p": None,
                "note": "scipy unavailable or too few groups"}
    res = sps.f_oneway(*data)
    grand = mean([x for g in data for x in g])
    ss_between = sum(len(g) * (mean(g) - grand) ** 2 for g in data)
    ss_total = sum((x - grand) ** 2 for g in data for x in g)
    ss_within = ss_total - ss_between
    eta2 = ss_between / ss_total if ss_total > 0 else None
    omega2 = ((ss_between - (k - 1) * (ss_within / (n - k)))
              / (ss_total + ss_within / (n - k))) if n > k and ss_total >= 0 else None
    return {"name": "one-way ANOVA", "test": "anova", "statistic": float(res.statistic),
            "p": float(res.pvalue), "df_between": k - 1, "df_within": n - k, "k": k, "n": n,
            "effect": {"name": "eta squared", "value": eta2, "omega_squared": omega2,
                       "ci": bootstrap_ci(data, eta_squared, seed=SEED)},
            "summary": [{"n": len(g), "mean": mean(g), "sd": sd(g)} for g in data]}


def eta_squared(groups: list[list[float]]) -> float | None:
    data = [_arr(g) for g in groups]
    grand = mean([x for g in data for x in g])
    ss_between = sum(len(g) * (mean(g) - grand) ** 2 for g in data)
    ss_total = sum((x - grand) ** 2 for g in data for x in g)
    return ss_between / ss_total if ss_total > 0 else None


def kruskal(groups: list[list[float]]) -> dict:
    data = [_arr(g) for g in groups]
    if not HAVE_SCIPY or len(data) < 2:
        return {"name": "Kruskal-Wallis", "test": "kruskal_wallis", "p": None,
                "note": "scipy unavailable or too few groups"}
    res = sps.kruskal(*data)
    n = sum(len(g) for g in data)
    k = len(data)
    eps2 = (float(res.statistic) - k + 1) / (n - k) if n > k else None
    return {"name": "Kruskal-Wallis", "test": "kruskal_wallis", "statistic": float(res.statistic),
            "p": float(res.pvalue), "k": k, "n": n,
            "effect": {"name": "epsilon squared", "value": eps2,
                       "ci": bootstrap_ci(data, lambda g: (0 if not HAVE_SCIPY else
                                                           (sps.kruskal(*g).statistic - len(g) + 1)
                                                           / max(1, (sum(map(len, g)) - len(g)))),
                                          seed=SEED)},
            "summary": [{"n": len(g), "median": quantile(g, .5), "iqr": descriptive(g).get("iqr")}
                        for g in data]}


# ------------------------------------------------------------------ effect sizes
def hedges_g(a, b, direction_positive=True) -> dict:
    """Standardised mean difference with the Hedges correction and a t-based CI."""
    x, y = _arr(a), _arr(b)
    n1, n2 = len(x), len(y)
    if n1 < 2 or n2 < 2:
        return {"name": "Hedges g", "value": None, "ci": None, "note": "n < 2"}
    v1, v2 = variance(x), variance(y)
    sp = math.sqrt(((n1 - 1) * v1 + (n2 - 1) * v2) / (n1 + n2 - 2))
    d = (mean(x) - mean(y)) / sp if sp > 0 else None
    if d is None:
        return {"name": "Hedges g", "value": None, "ci": None,
                "note": "pooled SD is zero; effect size undefined"}
    j = 1 - 3 / (4 * (n1 + n2) - 9) if (n1 + n2) > 4 else 1.0
    g = d * j
    se_d = math.sqrt((n1 + n2) / (n1 * n2) + d ** 2 / (2 * (n1 + n2)))
    ci_d = _d_ci_noncentral(d, n1, n2)
    ci_g = [value * j for value in ci_d] if ci_d else None
    return {"name": "Hedges g", "value": g, "cohens_d": d, "correction_j": j,
            "se_approx": se_d, "ci": ci_g,
            "ci_method": "noncentral-t inversion",
            "direction": "positive means group 1 > group 2",
            "interpretation": _magnitude(g)}


def cohens_d(a, b) -> float | None:
    x, y = _arr(a), _arr(b)
    n1, n2 = len(x), len(y)
    if n1 < 2 or n2 < 2:
        return None
    v1, v2 = variance(x), variance(y)
    sp = math.sqrt(((n1 - 1) * v1 + (n2 - 1) * v2) / (n1 + n2 - 2))
    return (mean(x) - mean(y)) / sp if sp > 0 else None


def _magnitude(value: float | None) -> str:
    if value is None:
        return "undefined"
    size = abs(value)
    if size < 0.2:
        return "negligible"
    if size < 0.5:
        return "small"
    if size < 0.8:
        return "medium"
    return "large"


def cramers_v(table: list[list[int]]) -> dict:
    if not HAVE_SCIPY:
        return {"name": "Cramer's V", "value": None, "ci": None}
    try:
        chi2, p, dof, expected = sps.chi2_contingency(table)
    except ValueError as exc:
        return {"name": "Cramer's V", "value": None, "ci": None, "note": str(exc)}
    n = sum(sum(row) for row in table)
    v = math.sqrt(chi2 / (n * (min(len(table), len(table[0])) - 1))) if n > 0 else None
    return {"name": "Cramer's V", "value": v, "chi2": float(chi2), "df": int(dof),
            "p": float(p), "n": n, "ci": None}


def pearson_r(x, y) -> dict:
    xs, ys = _arr(x), _arr(y)
    if not HAVE_SCIPY or len(xs) < 3:
        return {"name": "Pearson r", "value": None, "p": None, "ci": None}
    res = sps.pearsonr(xs, ys)
    r, p = float(res.statistic if hasattr(res, "statistic") else res[0]), float(res.pvalue if hasattr(res, "pvalue") else res[1])
    n = len(xs)
    ci = _fisher_ci(r, n)
    return {"name": "Pearson r", "value": r, "p": p, "n": n, "ci": ci}


def spearman_r(x, y) -> dict:
    xs, ys = _arr(x), _arr(y)
    if not HAVE_SCIPY or len(xs) < 3:
        return {"name": "Spearman rho", "value": None, "p": None, "ci": None}
    res = sps.spearmanr(xs, ys)
    r = float(res.statistic if hasattr(res, "statistic") else res[0])
    p = float(res.pvalue if hasattr(res, "pvalue") else res[1])
    return {"name": "Spearman rho", "value": r, "p": p, "n": len(xs),
            "ci": _fisher_ci(r, len(xs))}


def _fisher_ci(r: float, n: int) -> list[float] | None:
    if n <= 3 or abs(r) >= 0.999999:
        return None
    z = math.atanh(max(-0.999999, min(0.999999, r)))
    se = 1 / math.sqrt(n - 3)
    return [math.tanh(z - 1.96 * se), math.tanh(z + 1.96 * se)]


# ------------------------------------------------------------------ bootstrap
def bootstrap_ci(groups: list[list[float]], statistic, seed: int = SEED,
                 n_boot: int = 600, alpha: float = ALPHA) -> list[float] | None:
    """Percentile bootstrap CI over resampled groups; deterministic seed."""
    if not HAVE_SCIPY or not groups:
        return None
    rng = np.random.default_rng(seed)
    arrays = [np.asarray(_arr(g)) for g in groups]
    values = []
    for _ in range(n_boot):
        sample = [rng.choice(arr, size=len(arr), replace=True) for arr in arrays]
        try:
            value = statistic([list(s) for s in sample])
        except Exception:
            continue
        if value is not None and math.isfinite(value):
            values.append(float(value))
    if len(values) < 10:
        return None
    values.sort()
    lo = values[int(0.025 * len(values))]
    hi = values[int(0.975 * len(values)) - 1]
    return [lo, hi]


# ------------------------------------------------------------------ regression
def ols(x_columns: list[str], rows: list[list[float]], y: list[float]) -> dict:
    """Ordinary least squares with SE, t, p, CI, R² and the F test."""
    if not HAVE_SCIPY:
        return {"available": False}
    X = np.asarray(rows, dtype=float)
    Y = np.asarray(_arr(y), dtype=float)
    n, p = X.shape
    Xd = np.column_stack([np.ones(n), X])
    beta, *_ = np.linalg.lstsq(Xd, Y, rcond=None)
    fitted = Xd @ beta
    resid = Y - fitted
    dof = max(1, n - Xd.shape[1])
    rss = float(np.sum(resid ** 2))
    sigma2 = rss / dof
    cov = sigma2 * np.linalg.pinv(Xd.T @ Xd)
    se = np.sqrt(np.diag(cov))
    t = beta / np.where(se > 0, se, np.nan)
    pvals = 2 * sps.t.sf(np.abs(t), dof)
    tcrit = float(sps.t.ppf(1 - ALPHA / 2, dof))
    tss = float(np.sum((Y - Y.mean()) ** 2))
    r2 = 1 - rss / tss if tss > 0 else None
    adj = 1 - (1 - r2) * (n - 1) / (n - Xd.shape[1]) if r2 is not None else None
    k = Xd.shape[1] - 1
    f_stat = ((tss - rss) / k) / (rss / dof) if k > 0 and rss > 0 else None
    f_p = float(sps.f.sf(f_stat, k, dof)) if f_stat is not None else None
    coefs = []
    names = ["(intercept)"] + list(x_columns)
    for i, name in enumerate(names):
        coefs.append({
            "term": name, "estimate": float(beta[i]), "se": float(se[i]),
            "t": float(t[i]) if np.isfinite(t[i]) else None,
            "p": float(pvals[i]) if np.isfinite(pvals[i]) else None,
            "ci": [float(beta[i] - tcrit * se[i]), float(beta[i] + tcrit * se[i])],
        })
    rb = bootstrap_ci([Y.tolist()], lambda _: None, seed=SEED, n_boot=1) if False else None
    return {"available": True, "n": n, "k": k, "r2": r2, "adj_r2": adj,
            "f": f_stat, "f_p": f_p, "dof": dof, "sigma": math.sqrt(sigma2),
            "coefficients": coefs}
