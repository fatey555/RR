"""Choose the figure, draw it, and write down what each visual element encodes.

Every number that reaches the canvas is computed here and written to the manifest
right next to the element it belongs to: the box statistics for a boxplot, the bin
counts for a histogram, the correlation matrix for a heatmap, the slope and r for a
scatter. That is what lets the verifier re-compute each element from the source data
and say "the picture and the data agree" — or find the one that does not.

Palette is Okabe–Ito (colour-blind safe). Grayscale readability and colour distance
are computed, not assumed. Output is 183 mm wide at 300 dpi as PNG plus vector PDF
and SVG, with TrueType fonts embedded in the PDF.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

try:
    from scipy import stats as sps
    HAVE_SCIPY = True
except Exception:                                    # pragma: no cover
    sps = None
    HAVE_SCIPY = False

PALETTE = ["#000000", "#E69F00", "#F0E442", "#0072B2", "#CC79A7"]
PALETTE_NAMES = ["black", "orange", "yellow", "blue", "reddish purple"]
DPI = 300
WIDTH_MM = 183.0
MIN_FONT_PT = 7.0
DELTA_E_THRESHOLD = 15.0
LUMINANCE_THRESHOLD = 0.08
CJK_FONTS = ["Noto Sans SC", "Noto Sans CJK SC", "Microsoft YaHei", "SimHei",
             "WenQuanYi Micro Hei", "Source Han Sans SC", "PingFang SC", "Arial Unicode MS"]


# ------------------------------------------------------------------ colour science
def _srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_to_rgb(value: str) -> tuple[float, float, float]:
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def rgb_to_lab(rgb) -> tuple[float, float, float]:
    r, g, b = (_srgb_to_linear(c) for c in rgb)
    x = r * 0.4124564 + g * 0.3575761 + b * 0.1804375
    y = r * 0.2126729 + g * 0.7151522 + b * 0.0721750
    z = r * 0.0193339 + g * 0.1191920 + b * 0.9503041
    def f(t):
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
    fx, fy, fz = f(x / 0.95047), f(y / 1.0), f(z / 1.08883)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def delta_e(a: str, b: str) -> float:
    la, aa, ba = rgb_to_lab(hex_to_rgb(a))
    lb, ab, bb = rgb_to_lab(hex_to_rgb(b))
    return math.sqrt((la - lb) ** 2 + (aa - ab) ** 2 + (ba - bb) ** 2)


def luminance(value: str) -> float:
    """Relative luminance (0 black .. 1 white) — the grayscale value of the colour."""
    r, g, b = (_srgb_to_linear(c) for c in hex_to_rgb(value))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_report(colors: list[str]) -> dict:
    pairs = []
    for i in range(len(colors)):
        for j in range(i + 1, len(colors)):
            pairs.append({"a": colors[i], "b": colors[j], "delta_e": delta_e(colors[i], colors[j]),
                          "luminance_diff": abs(luminance(colors[i]) - luminance(colors[j]))})
    min_e = min((p["delta_e"] for p in pairs), default=None)
    min_l = min((p["luminance_diff"] for p in pairs), default=None)
    return {"pairs": pairs, "min_delta_e": min_e, "min_gray_luminance_diff": min_l,
            "threshold_delta_e": DELTA_E_THRESHOLD,
            "threshold_gray_luminance": LUMINANCE_THRESHOLD}


# ------------------------------------------------------------------ fonts
def pick_font() -> dict:
    names = {f.name for f in font_manager.fontManager.ttflist}
    for candidate in CJK_FONTS:
        if candidate in names:
            return {"family": candidate, "cjk": True}
    return {"family": "DejaVu Sans", "cjk": False}


# ------------------------------------------------------------------ statistics
def quantile(values, q: float):
    v = sorted(values)
    n = len(v)
    if n == 0:
        return None
    if n == 1:
        return v[0]
    k = (n - 1) * q
    f = int(math.floor(k))
    c = min(f + 1, n - 1)
    return v[f] + (v[c] - v[f]) * (k - f)


def box_stats(values) -> dict:
    v = sorted(float(x) for x in values)
    n = len(v)
    if n == 0:
        return {"n": 0}
    q1, med, q3 = quantile(v, 0.25), quantile(v, 0.5), quantile(v, 0.75)
    iqr = q3 - q1
    lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    inside = [x for x in v if lo <= x <= hi]
    fliers = [x for x in v if x < lo or x > hi]
    return {"n": n, "q1": q1, "median": med, "q3": q3,
            "whisker_low": min(inside) if inside else q1,
            "whisker_high": max(inside) if inside else q3,
            "n_fliers": len(fliers), "fliers": fliers[:20]}


def histogram(values, bins: int | None = None) -> dict:
    v = np.asarray([float(x) for x in values], dtype=float)
    if v.size == 0:
        return {"n": 0, "counts": [], "edges": []}
    if bins is None:
        bins = int(min(30, max(8, math.ceil(math.log2(max(2, v.size)) + 1))))
    counts, edges = np.histogram(v, bins=bins)
    return {"n": int(v.size), "counts": [int(c) for c in counts],
            "edges": [float(e) for e in edges]}


def spearman_matrix(columns: list[str], profile: dict, records: list[dict]) -> dict:
    import dataio
    k = len(columns)
    matrix = [[1.0 if i == j else None for j in range(k)] for i in range(k)]
    ns = [[0] * k for _ in range(k)]
    if not HAVE_SCIPY:
        return {"available": False, "columns": columns, "r": matrix, "n": ns}
    for i in range(k):
        for j in range(i + 1, k):
            x, y = [], []
            for record in records:
                a = dataio.numeric_value(record, columns[i], profile[columns[i]])
                b = dataio.numeric_value(record, columns[j], profile[columns[j]])
                if a is None or b is None:
                    continue
                x.append(a)
                y.append(b)
            if len(x) >= 5:
                r = float(sps.spearmanr(x, y).statistic)
                matrix[i][j] = matrix[j][i] = r
                ns[i][j] = ns[j][i] = len(x)
    return {"available": True, "columns": columns, "r": matrix, "n": ns}


def scatter_stats(x: list[float], y: list[float]) -> dict:
    if len(x) < 3:
        return {"n": len(x)}
    xs = np.asarray(x, dtype=float)
    ys = np.asarray(y, dtype=float)
    slope, intercept = (np.polyfit(xs, ys, 1)[0], np.polyfit(xs, ys, 1)[1])
    fitted = slope * xs + intercept
    ss_res = float(np.sum((ys - fitted) ** 2))
    ss_tot = float(np.sum((ys - ys.mean()) ** 2))
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else None
    out = {"n": len(x), "slope": float(slope), "intercept": float(intercept), "r2": r2,
           "x_min": float(xs.min()), "x_max": float(xs.max()),
           "y_min": float(ys.min()), "y_max": float(ys.max())}
    if HAVE_SCIPY:
        sp = sps.spearmanr(xs, ys)
        out["spearman_r"] = float(sp.statistic)
        out["spearman_p"] = float(sp.pvalue)
        if len(x) > 3 and abs(out["spearman_r"]) < 0.999999:
            z = math.atanh(out["spearman_r"])
            se = 1 / math.sqrt(len(x) - 3)
            out["spearman_ci"] = [math.tanh(z - 1.96 * se), math.tanh(z + 1.96 * se)]
    return out


# ------------------------------------------------------------------ planning
def _label(name: str, unit: str | None) -> str:
    return f"{name} ({unit})" if unit else name


def plan_figures(entry: dict, case: dict, cjk: bool) -> list[dict]:
    records = entry["records"]
    profile = entry["profile"]
    numeric = [c for c, p in profile.items() if p["numeric"] and not p["identifier"]]
    categorical = [c for c, p in profile.items()
                   if not p["numeric"] and not p["identifier"] and 2 <= p["n_unique"] <= 12
                   and p["n_present"] >= 6]
    group_all = categorical[0] if categorical else None
    group = group_all
    notes = []
    if group_all and profile[group_all]["n_unique"] > len(PALETTE):
        notes.append("分组类别数超过可灰度区分的配色容量（5），已改用不分组图型并说明原因")
        group = None
    figures = []
    import re as _re
    slug = _re.sub(r"[^A-Za-z0-9]+", "_", entry["name"]).strip("_")[:24]

    # figure 1 — distribution (boxplot by group, else histogram)
    cols = numeric[:6]
    if cols:
        panels = []
        if group:
            for col in cols:
                groups = {}
                for record in records:
                    g = record.get(group)
                    v = _num(record, col, profile)
                    if dataio_missing(g) or v is None:
                        continue
                    groups.setdefault(str(g).strip(), []).append(v)
                stats = {name: box_stats(vals) for name, vals in sorted(groups.items())}
                panels.append({"type": "boxplot", "x": group, "y": col,
                               "groups": sorted(groups), "stats": stats,
                               "whisker": "1.5×IQR (Tukey)", "legend": True})
            fig_id = f"{slug}__fig1_distribution_by_group"
            title = "各数值变量按分组分布（箱线图）" if cjk else "Distribution by group (boxplot)"
        else:
            for col in cols:
                vals = [v for v in (dataio_num(record, col, profile) for record in records)
                        if v is not None]
                panels.append({"type": "histogram", "y": col, "hist": histogram(vals),
                               "legend": False})
            fig_id = f"{slug}__fig1_distribution"
            title = "各数值变量分布（直方图）" if cjk else "Distributions (histogram)"
        figures.append({"id": fig_id, "kind": "distribution", "title": title,
                        "panels": panels, "group": group,
                        "n_rows": len(records), "dataset": entry["name"], "notes": notes})

    # figure 2 — correlation heatmap
    if len(numeric) >= 2:
        matrix = spearman_matrix(numeric[:12], profile, records)
        figures.append({"id": f"{slug}__fig2_correlation_heatmap", "kind": "correlation",
                        "title": "变量间 Spearman 相关矩阵" if cjk else "Spearman correlation",
                        "matrix": matrix, "panels": [{"type": "heatmap", "columns": numeric[:12],
                                                      "legend": True}], "group": None,
                        "n_rows": len(records), "dataset": entry["name"]})

    # figure 3 — scatter with trend
    if len(numeric) >= 2:
        pair = None
        for key in ("x", "y"):
            pass
        cx, cy = case.get("x"), case.get("y")
        if isinstance(cx, str) and isinstance(cy, str) and cx in numeric and cy in numeric:
            pair = (cx, cy)
        else:
            best = None
            for i in range(len(numeric)):
                for j in range(i + 1, len(numeric)):
                    x, y = [], []
                    for record in records:
                        a = dataio_num(record, numeric[i], profile)
                        b = dataio_num(record, numeric[j], profile)
                        if a is None or b is None:
                            continue
                        x.append(a)
                        y.append(b)
                    if len(x) >= 5 and HAVE_SCIPY:
                        try:
                            r = abs(float(sps.spearmanr(x, y).statistic))
                        except Exception:
                            continue
                        if best is None or r > best[0]:
                            best = (r, numeric[i], numeric[j], x, y)
            pair = (best[1], best[2]) if best else None
        if pair:
            x, y = [], []
            for record in records:
                a = dataio_num(record, pair[0], profile)
                b = dataio_num(record, pair[1], profile)
                if a is None or b is None:
                    continue
                if group and dataio_missing(record.get(group)):
                    continue
                x.append(a)
                y.append(b)
            figures.append({"id": f"{slug}__fig3_scatter", "kind": "scatter",
                            "title": f"{pair[1]} vs {pair[0]}",
                            "panels": [{"type": "scatter", "x": pair[0], "y": pair[1],
                                        "stats": scatter_stats(x, y), "legend": bool(group)}],
                            "group": group, "n_rows": len(records),
                            "xy": list(pair), "dataset": entry["name"]})
    return figures


def _num(record, column, profile):
    raw = record.get(column)
    if dataio_missing(raw):
        return None
    try:
        value = float(str(raw).strip().replace(",", ""))
    except (TypeError, ValueError):
        return None
    if value in set(profile[column].get("sentinel_values") or []):
        return None
    return value


def dataio_num(record, column, profile):
    return _num(record, column, profile)


def dataio_missing(value) -> bool:
    return value is None or str(value).strip().lower() in {
        "", "na", "n/a", "nan", "null", "none", "-", "?", "--"}


# ------------------------------------------------------------------ rendering
def _apply_style(font_family: str) -> dict:
    plt.rcParams.update({
        "font.family": font_family,
        "font.size": 8.0,
        "axes.titlesize": 9.0,
        "axes.labelsize": 8.0,
        "xtick.labelsize": 7.0,
        "ytick.labelsize": 7.0,
        "legend.fontsize": 7.0,
        "figure.titlesize": 10.0,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "axes.grid": False,
        "axes.spines.top": False,
        "axes.spines.right": False,
    })
    return {"base": 8.0, "title": 9.0, "label": 8.0, "tick": 7.0, "legend": 7.0,
            "figure_title": 10.0}


def render_figure(figure: dict, entry: dict, out_dir: Path, font: dict, case: dict) -> dict:
    """Draw one figure; return the manifest entry with its files, sizes and encodings."""
    font_family = font["family"]
    cjk = font["cjk"]
    sizes = _apply_style(font_family)
    kind = figure["kind"]
    fig_dir = out_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    palette_used = []
    manifest = {"id": figure["id"], "kind": kind, "title": figure["title"]}

    if kind == "distribution":
        panels = figure["panels"]
        n = len(panels)
        cols_n = 2 if n > 1 else 1
        rows_n = math.ceil(n / cols_n)
        w_mm = WIDTH_MM
        h_mm = min(240.0, 60.0 * rows_n + 18.0)
        fig = plt.figure(figsize=(w_mm / 25.4, h_mm / 25.4), layout="constrained")
        manifest["width_mm"] = w_mm
        manifest["height_mm"] = h_mm
        manifest_panels = []
        for index, panel in enumerate(panels):
            ax = fig.add_subplot(rows_n, cols_n, index + 1)
            if panel["type"] == "boxplot":
                names = panel["groups"]
                stats = [{"label": str(name),
                          "med": panel["stats"][name]["median"],
                          "q1": panel["stats"][name]["q1"],
                          "q3": panel["stats"][name]["q3"],
                          "whislo": panel["stats"][name]["whisker_low"],
                          "whishi": panel["stats"][name]["whisker_high"],
                          "fliers": panel["stats"][name]["fliers"]}
                         for name in names]
                colors = [PALETTE[i % len(PALETTE)] for i in range(len(names))]
                palette_used = colors
                bp = ax.bxp(stats, showfliers=True, patch_artist=True, widths=0.55,
                            medianprops={"color": "black", "linewidth": 0.8},
                            whiskerprops={"linewidth": 0.8}, capprops={"linewidth": 0.8},
                            flierprops={"markersize": 2.0, "marker": "o",
                                        "markerfacecolor": "none"})
                for patch, color in zip(bp["boxes"], colors):
                    patch.set_facecolor(color)
                    patch.set_alpha(0.55)
                    patch.set_edgecolor("black")
                ax.set_ylabel(panel["y"], fontsize=sizes["label"])
                ax.set_xlabel(panel["x"], fontsize=sizes["label"])
                all_vals = []
                for name in names:
                    s = panel["stats"][name]
                    all_vals.extend([s["whisker_low"], s["whisker_high"], s["q1"], s["q3"]]
                                    + s["fliers"])
                if all_vals:
                    lo, hi = min(all_vals), max(all_vals)
                    pad = (hi - lo) * 0.05 if hi > lo else 1.0
                    ax.set_ylim(lo - pad, hi + pad)
                    panel["axis"] = {"ylim": [lo - pad, hi + pad], "scale": "linear"}
                manifest_panels.append({
                    "panel_id": f"{figure['id']}::p{index + 1}", "type": "boxplot",
                    "x": panel["x"], "y": panel["y"], "groups": names,
                    "stats": panel["stats"], "whisker": panel["whisker"],
                    "legend": panel["legend"],
                    "encoding": {"x": panel["x"], "y": panel["y"], "color": panel["x"]},
                    "axis": panel.get("axis", {}),
                    "x_label": panel["x"], "y_label": panel["y"],
                })
            else:  # histogram
                hist = panel["hist"]
                edges = hist["edges"]
                if len(edges) >= 2:
                    ax.bar(edges[:-1], hist["counts"], width=np.diff(edges),
                           align="edge", color="#56B4E9", edgecolor="black", linewidth=0.4)
                    ax.set_xlabel(panel["y"], fontsize=sizes["label"])
                    ax.set_ylabel("count" if not cjk else "频数", fontsize=sizes["label"])
                    xlim = [edges[0], edges[-1]]
                    ax.set_xlim(*xlim)
                    panel["axis"] = {"xlim": xlim, "scale": "linear"}
                    panel["x_label"] = panel["y"]
                    panel["y_label"] = "count" if not cjk else "频数"
                manifest_panels.append({
                    "panel_id": f"{figure['id']}::p{index + 1}", "type": "histogram",
                    "y": panel["y"], "hist": hist, "legend": False,
                    "encoding": {"x": panel["y"], "y": "count"},
                    "axis": panel.get("axis", {}),
                    "x_label": panel.get("x_label"), "y_label": panel.get("y_label"),
                })
            ax.set_title(f"{panel.get('y')}" if panel["type"] == "boxplot" else panel["y"],
                         fontsize=sizes["title"])
        fig.suptitle(figure["title"], fontsize=sizes["figure_title"])
        manifest["panels"] = manifest_panels

    elif kind == "correlation":
        matrix = figure["matrix"]
        cols = matrix["columns"]
        k = len(cols)
        fig_w = WIDTH_MM if k >= 6 else 120.0
        fig = plt.figure(figsize=(fig_w / 25.4, (fig_w * 0.9) / 25.4), layout="constrained")
        ax = fig.add_subplot(111)
        data = np.asarray([[np.nan if v is None else v for v in row] for row in matrix["r"]],
                          dtype=float)
        im = ax.imshow(data, cmap="RdBu_r", vmin=-1, vmax=1)
        ax.set_xticks(range(k))
        ax.set_yticks(range(k))
        ax.set_xticklabels(cols, rotation=45, ha="right", fontsize=sizes["tick"])
        ax.set_yticklabels(cols, fontsize=sizes["tick"])
        cbar = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
        cbar.set_label("Spearman ρ", fontsize=sizes["label"])
        if k <= 10:
            for i in range(k):
                for j in range(k):
                    if not np.isnan(data[i, j]):
                        ax.text(j, i, f"{data[i, j]:.2f}", ha="center", va="center",
                                fontsize=sizes["tick"], color="black")
        fig.suptitle(figure["title"], fontsize=sizes["figure_title"])
        manifest["width_mm"] = fig_w
        manifest["height_mm"] = fig_w * 0.9
        manifest["panels"] = [{
            "panel_id": f"{figure['id']}::p1", "type": "heatmap", "columns": cols,
            "matrix": matrix["r"], "n": matrix["n"], "legend": True,
            "encoding": {"x": "column", "y": "column", "color": "Spearman ρ"},
            "x_label": "variable", "y_label": "variable", "axis": {},
        }]

    elif kind == "scatter":
        panel = figure["panels"][0]
        fig = plt.figure(figsize=(WIDTH_MM / 25.4, 120 / 25.4), layout="constrained")
        ax = fig.add_subplot(111)
        entry_records = entry["records"]
        profile = entry["profile"]
        xs, ys, groups_ = [], [], []
        for record in entry_records:
            a = _num(record, panel["x"], profile)
            b = _num(record, panel["y"], profile)
            if a is None or b is None:
                continue
            xs.append(a)
            ys.append(b)
            g = record.get(figure["group"]) if figure.get("group") else None
            if figure.get("group") and (g is None or dataio_missing(g)):
                xs.pop(); ys.pop()
                continue
            groups_.append(str(g).strip() if g is not None and not dataio_missing(g) else "")
        if figure.get("group"):
            uniq = sorted({g for g in groups_ if g})
            for i, name in enumerate(uniq[:len(PALETTE)]):
                sel = [j for j, g in enumerate(groups_) if g == name]
                ax.scatter([xs[j] for j in sel], [ys[j] for j in sel], s=8,
                           color=PALETTE[i % len(PALETTE)], label=name, alpha=0.7,
                           edgecolors="none")
            palette_used = [PALETTE[i % len(PALETTE)] for i in range(len(uniq[:len(PALETTE)]))]
            ax.legend(frameon=False, fontsize=sizes["legend"], markerscale=2)
        else:
            ax.scatter(xs, ys, s=8, color=PALETTE[5], alpha=0.7, edgecolors="none")
        stats_ = panel["stats"]
        if stats_.get("slope") is not None and len(xs) >= 3:
            x0, x1 = min(xs), max(xs)
            ax.plot([x0, x1], [stats_["slope"] * x0 + stats_["intercept"],
                               stats_["slope"] * x1 + stats_["intercept"]],
                    color="black", linewidth=0.9, linestyle="--")
            note = f"n={stats_.get('n')}"
            if stats_.get("spearman_r") is not None:
                note += f"  ρ={stats_['spearman_r']:.2f}"
                if stats_.get("spearman_p") is not None:
                    note += f"  p={stats_['spearman_p']:.2g}"
            ax.text(0.02, 0.97, note, transform=ax.transAxes, fontsize=sizes["legend"],
                    va="top")
        ax.set_xlabel(panel["x"], fontsize=sizes["label"])
        ax.set_ylabel(panel["y"], fontsize=sizes["label"])
        xlim = [min(xs), max(xs)] if xs else [0, 1]
        ylim = [min(ys), max(ys)] if ys else [0, 1]
        ax.set_xlim(xlim)
        ax.set_ylim(ylim)
        ax.set_title(f"{panel['y']} vs {panel['x']}", fontsize=sizes["title"])
        fig.suptitle(figure["title"], fontsize=sizes["figure_title"])
        manifest["width_mm"] = WIDTH_MM
        manifest["height_mm"] = 120.0
        panel["axis"] = {"xlim": xlim, "ylim": ylim, "scale": "linear"}
        manifest["panels"] = [{
            "panel_id": f"{figure['id']}::p1", "type": "scatter",
            "x": panel["x"], "y": panel["y"], "stats": stats_,
            "legend": bool(figure.get("group")),
            "encoding": {"x": panel["x"], "y": panel["y"],
                         "color": figure.get("group") or "none"},
            "x_label": panel["x"], "y_label": panel["y"], "axis": panel["axis"],
        }]

    base = figure["id"]
    png = fig_dir / f"{base}.png"
    pdf = fig_dir / f"{base}.pdf"
    svg = fig_dir / f"{base}.svg"
    fig.savefig(png, dpi=DPI)
    fig.savefig(pdf, dpi=DPI)
    fig.savefig(svg, dpi=DPI)
    plt.close(fig)

    from PIL import Image
    with Image.open(png) as img:
        px = list(img.size)
    manifest["files"] = {
        "png": png.relative_to(out_dir).as_posix(),
        "pdf": pdf.relative_to(out_dir).as_posix(),
        "svg": svg.relative_to(out_dir).as_posix(),
    }
    manifest["dpi"] = DPI
    manifest["px"] = px
    manifest["palette"] = [{"hex": color, "name": PALETTE_NAMES[i % len(PALETTE_NAMES)]}
                           for i, color in enumerate(palette_used)]
    manifest["contrast"] = contrast_report(palette_used) if len(palette_used) > 1 else {}
    manifest["font"] = {"family": font_family, "cjk": cjk,
                        "sizes_pt": sizes, "min_pt": min(sizes.values())}
    return manifest
