"""Captions that can be read without the paper: what is drawn, how many observations,
where the data came from, and what the marks mean.
"""
from __future__ import annotations


def caption_for(figure: dict, entry: dict, cjk: bool, index: int) -> str:
    kind = figure["kind"]
    dataset = entry["name"]
    n_rows = entry["n_rows"]

    if kind == "distribution":
        panels = figure["panels"]
        if panels and panels[0]["type"] == "boxplot":
            names = panels[0].get("groups") or []
            group = figure.get("group")
            counts = []
            for name in names:
                total = panels[0]["stats"][name]["n"]
                counts.append(f"{name} {total}")
            if cjk:
                return (f"图 {index}。各数值变量按 {group} 分组的分布（箱线图）。"
                        f"箱体为四分位距（Q1–Q3），中位线为中位数，须线为 1.5×IQR 内的最远数据点，"
                        f"超出须线的点标为离群值（不删除）。各组样本量 n=({('，'.join(counts))})；"
                        f"总行数 {n_rows}，缺失值按可用观测处理、未填补。数据来源：{dataset}。")
            return (f"Figure {index}. Distribution of each numeric variable by {group} (boxplot). "
                    f"Boxes show the interquartile range (Q1–Q3), the line is the median, whiskers "
                    f"extend to the furthest point within 1.5×IQR and points beyond are marked as "
                    f"outliers (kept, not removed). n per group: {', '.join(counts)}; "
                    f"{n_rows} rows in total. Missing values were excluded from each panel, not imputed. "
                    f"Source: {dataset}.")
        if cjk:
            cols = "、".join(p.get("y") for p in panels)
            return (f"图 {index}。数值变量的分布（直方图，{cols}）。"
                    f"柱高为频数，分箱边界见 figure_manifest.json；n={n_rows}。"
                    f"缺失值未填补。数据来源：{dataset}。")
        cols = ", ".join(p.get("y") for p in panels)
        return (f"Figure {index}. Histograms of the numeric variables ({cols}). "
                f"Bar height is the count; bin edges are in figure_manifest.json; n={n_rows}. "
                f"Missing values were not imputed. Source: {dataset}.")

    if kind == "correlation":
        columns = figure["matrix"]["columns"]
        if cjk:
            return (f"图 {index}。{('、'.join(columns))} 之间的 Spearman 相关系数矩阵。"
                    f"每对变量使用成对完整观测；对角线为 1；总行数 n={n_rows}，"
                    f"每对变量的逐对 n 见 figure_manifest.json 的矩阵。"
                    f"ρ 只表示单调关联强度，不表示因果。数据来源：{dataset}。")
        return (f"Figure {index}. Spearman correlation matrix of {', '.join(columns)}. "
                f"Each cell uses pairwise-complete observations; the diagonal is 1; "
                f"rows n={n_rows}, pairwise n is stored in figure_manifest.json. "
                f"ρ is monotone association, not causation. "
                f"Source: {dataset}.")

    if kind == "scatter":
        panel = figure["panels"][0]
        stats = panel.get("stats") or {}
        n = stats.get("n", 0)
        r = stats.get("spearman_r")
        p = stats.get("spearman_p")
        r_text = f"ρ={r:.2f}" if r is not None else "ρ=NA"
        p_text = f"p={p:.2g}" if p is not None else ""
        group = figure.get("group")
        if cjk:
            return (f"图 {index}。{panel['y']} 对 {panel['x']} 的散点图"
                    f"{('，按 ' + group + ' 着色') if group else ''}。"
                    f"虚线为最小二乘拟合；{r_text} {p_text}，n={n}。"
                    f"缺失值按成对完整观测处理。数据来源：{dataset}。")
        return (f"Figure {index}. {panel['y']} against {panel['x']}"
                f"{(' coloured by ' + group) if group else ''}. "
                f"Dashed line is the least-squares fit; {r_text} {p_text}, n={n}. "
                f"Pairs with missing values were dropped pairwise. Source: {dataset}.")

    return f"Figure {index}. {figure.get('title')}. Source: {dataset}."


def plan_notes(figure: dict, cjk: bool) -> dict:
    """The recommendation and what was rejected, so the choice itself is auditable."""
    kind = figure["kind"]
    if kind == "distribution" and figure["panels"] and figure["panels"][0]["type"] == "boxplot":
        rec = "boxplot（分组比较分布）"
        why = "有分组列与数值变量，需同时看中心、离散与尾部；箱线图把 Q1/Q3/中位数与离群点同时显示"
        rejected = ["bar+error bar：掩盖分布形状与偏度，且须线口径易被误读",
                    "pie：分组是顺序无关的类别，角度会夸大差异",
                    "pie 不用于数值分布" if cjk else "pie for numeric distribution"]
    elif kind == "distribution":
        rec = "histogram"
        why = "无分组列，目的是看分布形态，直方图直接呈现频数"
        rejected = ["pie：连续变量不能用角度编码"]
    elif kind == "correlation":
        rec = "heatmap (Spearman)"
        why = "多变量之间要看两两关联；Spearman 对偏态/离群更稳健，热图能在同一色标下比较"
        rejected = ["scatter matrix：变量 >4 时不可读，且难以直接读相关系数",
                    "Pearson：对非正态与离群敏感，故用 Spearman"]
    else:
        rec = "scatter + OLS line"
        why = "两个连续变量的关系用位置编码（x, y），散点不丢失单个观测，叠加拟合线给出趋势"
        rejected = ["line chart：数据不是时间序列，连线会暗示不存在的顺序",
                    "bar：把连续变量切成类别会丢掉分辨率"]
    return {"recommended": rec, "why": why, "rejected_alternatives": rejected}
