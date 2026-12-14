"""Turn statistics into statements a researcher can check — and keep the guards on.

Three things go wrong when a number becomes a sentence: significance is reported as
"proved", an interval is read as a range of individuals, and a p-value is quoted
without the effect and the assumptions behind it. So every sentence produced here
carries the numbers it is based on, and the guards are explicit:

    significant   p < 0.05 on the stated test
    direction     sign of the estimate
    magnitude     threshold on the effect size (reported, with the thresholds named)
    caveat        assumptions that failed, or small n
"""
from __future__ import annotations

ALPHA = 0.05

MAGNITUDE_BANDS = {
    "d": [(0.2, "可忽略"), (0.5, "小"), (0.8, "中"), (float("inf"), "大")],
    "eta": [(0.01, "可忽略"), (0.06, "小"), (0.14, "中"), (float("inf"), "大")],
    "r": [(0.1, "可忽略"), (0.3, "弱"), (0.5, "中"), (float("inf"), "强")],
}


def _band(value: float | None, kind: str) -> str:
    if value is None:
        return "无法判定（效应量缺失或未定义）"
    size = abs(value)
    for threshold, label in MAGNITUDE_BANDS[kind]:
        if size < threshold:
            return label
    return "大"


def _fmt(value, digits=4) -> str:
    if value is None:
        return "NA"
    if isinstance(value, float):
        return f"{value:.{digits}g}"
    return str(value)


def statement_for(analysis: dict) -> dict:
    """One guarded sentence per analysis, with the fields the verifier checks."""
    if analysis.get("status") == "not_testable":
        return {
            "id": analysis.get("id"), "text": "该比较不可检验：" + str(analysis.get("reason")),
            "significant": False, "caveats": [analysis.get("reason") or "not_testable"],
            "kind": "not_testable",
        }

    test = analysis.get("test") or {}
    p = test.get("p")
    alpha = ALPHA
    significant = bool(p is not None and p < alpha)
    outcome = analysis.get("outcome") or "(变量)"
    group = analysis.get("group") or "(分组)"
    n_by_group = analysis.get("n_by_group") or {}
    n_text = "、".join(f"{k}={v}" for k, v in n_by_group.items())
    unit = analysis.get("unit")
    unit_text = f"，单位 {unit}" if unit else ""

    caveats = []
    assumption = analysis.get("assumption") or {}
    normals = [item for item in assumption.get("normality", []) if item.get("normal") is False]
    if normals:
        caveats.append("部分组正态性检验 p<0.05（" +
                       "、".join(f"{item['group']} p={_fmt(item.get('p'))}" for item in normals) + "）")
    variance = assumption.get("variance") or {}
    if variance.get("equal") is False:
        caveats.append(f"方差不齐（Levene p={_fmt(variance.get('p'))}）")
    if assumption.get("min_group_n", 0) < 30:
        caveats.append(f"最小组样本量 {assumption.get('min_group_n')} < 30")

    effect_text = ""
    effect = analysis.get("effect")
    if not effect and test.get("effect"):
        effect = test.get("effect")
    if effect:
        name = effect.get("name") or "效应量"
        value = effect.get("value")
        ci = effect.get("ci")
        kind = "eta" if name in {"eta squared", "epsilon squared"} else (
            "r" if "r" in name else "d")
        band = _band(value, kind)
        effect_text = (f"{name}={_fmt(value)}（95% CI {_fmt(ci[0]) if ci else 'NA'}–"
                       f"{_fmt(ci[1]) if ci else 'NA'}，按经验阈值属{band}）")
    elif analysis.get("posthoc"):
        pairs = analysis["posthoc"]
        sig_pairs = [p for p in pairs
                     if p.get("p_holm") is not None and p["p_holm"] < alpha]
        effect_text = (f"事后 Holm 校正的比较中 {len(sig_pairs)}/{len(pairs)} 对显著")

    verdict = "存在统计显著差异" if significant else "未达到统计显著差异（p ≥ 0.05）"
    if analysis.get("test", {}).get("p") is None:
        verdict = "检验未能给出 p 值（缺少 scipy 或样本不足）"

    parts = [f"变量 {outcome} 按 {group} 分组{unit_text}：{verdict}",
             f"检验 {test.get('name', test.get('test'))} 的统计量 {_fmt(test.get('statistic'))}，"
             f"p={_fmt(p)}，各组样本量 {n_text}"]
    if effect_text:
        parts.append(effect_text)
    if caveats:
        parts.append("注意：" + "；".join(caveats))
    parts.append("统计显著只说明在给定 α 与检验下不太可能由抽样波动造成，不等同于实际重要性；"
                 "置信区间描述的是估计量的精度，不是个体取值范围")

    return {"id": analysis.get("id"), "text": "；".join(parts) + "。",
            "significant": significant, "p": p, "effect": effect, "caveats": caveats}


def interpret(plan: dict) -> list[dict]:
    statements = []
    for analysis in plan.get("analyses", []):
        if analysis.get("kind") == "group_comparison":
            statements.append(statement_for(analysis))
        elif analysis.get("kind") == "correlation_family":
            pairs = analysis.get("pairs", [])
            sig = [p for p in pairs if p.get("p_holm") is not None and p["p_holm"] < ALPHA]
            statements.append({
                "id": analysis.get("id"),
                "text": f"相关矩阵：{len(pairs)} 对 Spearman 相关，经 Holm 校正后 {len(sig)} 对 p<0.05。"
                        f"相关系数只表示单调关联强度，不表示因果。",
                "significant": bool(sig), "caveats": []})
        elif analysis.get("kind") == "regression":
            if analysis.get("available") is False:
                statements.append({"id": analysis.get("id"),
                                   "text": "回归样本不足：" + str(analysis.get("note")),
                                   "significant": False, "caveats": ["insufficient cases"]})
                continue
            r2 = analysis.get("r2")
            f_p = analysis.get("f_p")
            sig = bool(f_p is not None and f_p < ALPHA)
            statements.append({
                "id": analysis.get("id"),
                "text": f"回归 {analysis.get('outcome')} ~ 预测变量：n={analysis.get('n')}，"
                        f"R²={_fmt(r2)}，调整 R²={_fmt(analysis.get('adj_r2'))}，"
                        f"F={_fmt(analysis.get('f'))}，p={_fmt(f_p)}，"
                        f"{'整体模型显著' if sig else '整体模型未达显著'}。"
                        f"系数与置信区间见 analyses.json；R² 描述解释比例，不表示因果。",
                "significant": sig, "caveats": []})
    return statements
