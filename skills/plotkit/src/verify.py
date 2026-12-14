"""Check the figures against the data, and the manifest against the files on disk.

The rubric's core demand is that every visual element corresponds to the source data.
So this module re-computes every element from the raw records and compares it with the
manifest that was written when the figure was drawn:

  * ``panel_values_mismatch`` — a box statistic, histogram count, correlation or
    regression coefficient in the manifest does not re-derive from the data;
  * ``axis_does_not_cover_data`` — a drawn axis excludes points it is supposed to show;
  * ``palette_low_contrast`` — two series colours are too close (ΔE or grayscale);
  * ``font_too_small`` — a font size below the floor;
  * ``export_spec_mismatch`` — PNG pixel size disagrees with width × dpi, vector file
    missing, or DPI below 300;
  * ``labels_missing`` — a panel without axis labels or a caption without n;
  * ``chart_type_invalid`` — a chart type that does not fit the data shape;
  * ``figure_file_broken`` — a rendered file is missing or unreadable.
"""
from __future__ import annotations

import math
import struct
from pathlib import Path

import numpy as np

import dataio

ALLOWED_KINDS = {"distribution", "correlation", "scatter"}
MIN_DPI = 300
MIN_DELTA_E = 15.0
MIN_LUMINANCE = 0.08
MIN_FONT_PT = 7.0


def _quartiles(values):
    arr = np.asarray(values, dtype=float)
    q1, med, q3 = np.percentile(arr, [25, 50, 75])
    iqr = q3 - q1
    lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    inside = arr[(arr >= lo) & (arr <= hi)]
    return {"q1": float(q1), "median": float(med), "q3": float(q3),
            "whisker_low": float(inside.min()) if inside.size else float(q1),
            "whisker_high": float(inside.max()) if inside.size else float(q3),
            "n_fliers": int(np.sum((arr < lo) | (arr > hi)))}


def _png_size(path: Path):
    with path.open("rb") as handle:
        head = handle.read(24)
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    width, height = struct.unpack(">II", head[16:24])
    return [int(width), int(height)]


def _numeric(record, column, profile):
    """profile here is the per-column profile map; numeric_value wants one column."""
    return dataio.numeric_value(record, column, profile.get(column, {}))


def verify(manifest: list[dict], datasets: list[dict], out_dir: Path) -> dict:
    errors: list[dict] = []
    checks = {k: True for k in ("panels_match_data", "axis_covers_data", "palette_contrast",
                                "font_floor", "export_spec", "labels_present",
                                "chart_type_valid", "files_readable", "captions_present")}
    by_name = {entry["name"]: entry for entry in datasets}

    def fail(kind: str, owner: str, detail: str, check: str) -> None:
        errors.append({"kind": kind, "owner": owner, "detail": detail})
        checks[check] = False

    for figure in manifest:
        owner = figure.get("id")
        if figure.get("kind") not in ALLOWED_KINDS:
            fail("chart_type_invalid", owner, f"不支持的图型 {figure.get('kind')}", "chart_type_valid")
        entry = by_name.get(figure.get("dataset"))
        if entry is None:
            fail("panel_values_mismatch", owner, "图对应的数据集未找到", "panels_match_data")
            continue
        records = entry["records"]
        profile = entry["profile"]

        # ---- files --------------------------------------------------
        files = figure.get("files") or {}
        if not files.get("png") or not files.get("pdf") or not files.get("svg"):
            fail("export_spec_mismatch", owner, "缺少 PNG/PDF/SVG 之一", "export_spec")
        png_path = out_dir / files.get("png", "")
        if png_path.is_file():
            size = _png_size(png_path)
            expected = [round(figure.get("width_mm", 0) / 25.4 * figure.get("dpi", 0)),
                        round(figure.get("height_mm", 0) / 25.4 * figure.get("dpi", 0))]
            if size is None:
                fail("figure_file_broken", owner, "PNG 无法解析", "files_readable")
            elif abs(size[0] - expected[0]) > 1 or abs(size[1] - expected[1]) > 1:
                fail("export_spec_mismatch", owner,
                     f"PNG 像素 {size} 与 width×dpi 期望 {expected} 不一致", "export_spec")
        else:
            fail("figure_file_broken", owner, f"PNG 不存在: {files.get('png')}", "files_readable")
        pdf_path = out_dir / files.get("pdf", "")
        if pdf_path.is_file():
            if not pdf_path.read_bytes()[:5].startswith(b"%PDF"):
                fail("figure_file_broken", owner, "PDF 文件头无效", "files_readable")
        else:
            fail("figure_file_broken", owner, "PDF 不存在", "files_readable")
        svg_path = out_dir / files.get("svg", "")
        if svg_path.is_file():
            if b"<svg" not in svg_path.read_bytes()[:2000]:
                fail("figure_file_broken", owner, "SVG 缺少 <svg> 根元素", "files_readable")
        else:
            fail("figure_file_broken", owner, "SVG 不存在", "files_readable")
        if figure.get("dpi", 0) < MIN_DPI:
            fail("export_spec_mismatch", owner, f"dpi={figure.get('dpi')} < {MIN_DPI}", "export_spec")

        # ---- font ----------------------------------------------------
        font = figure.get("font") or {}
        if font.get("min_pt", 0) < MIN_FONT_PT:
            fail("font_too_small", owner, f"最小字号 {font.get('min_pt')} < {MIN_FONT_PT}",
                 "font_floor")

        # ---- palette contrast ---------------------------------------
        palette = [item.get("hex") for item in figure.get("palette", [])]
        if len(palette) > 1:
            contrast = figure.get("contrast") or {}
            if contrast.get("min_delta_e") is not None and contrast["min_delta_e"] < MIN_DELTA_E:
                fail("palette_low_contrast", owner,
                     f"最小色彩差 ΔE={contrast['min_delta_e']:.1f} < {MIN_DELTA_E}",
                     "palette_contrast")
            if contrast.get("min_gray_luminance_diff") is not None \
                    and contrast["min_gray_luminance_diff"] < MIN_LUMINANCE:
                fail("palette_low_contrast", owner,
                     f"灰度亮度差 {contrast['min_gray_luminance_diff']:.3f} < {MIN_LUMINANCE}",
                     "palette_contrast")

        # ---- caption ------------------------------------------------
        caption = figure.get("caption") or ""
        if not caption or "n=" not in caption:
            fail("labels_missing", owner, "图注缺失或未包含样本量 n=", "captions_present")

        # ---- panels vs data -----------------------------------------
        for panel in figure.get("panels", []):
            pid = panel.get("panel_id")
            if not panel.get("x_label") or not panel.get("y_label"):
                fail("labels_missing", pid, "缺少坐标轴标目", "labels_present")
            ptype = panel.get("type")
            if ptype == "boxplot":
                for group, stats in (panel.get("stats") or {}).items():
                    values = []
                    for record in records:
                        g = record.get(panel.get("x"))
                        if dataio._is_missing(g) or str(g).strip() != str(group):
                            continue
                        v = _numeric(record, panel.get("y"), profile)
                        if v is not None:
                            values.append(v)
                    if not values:
                        fail("panel_values_mismatch", pid, f"组 {group} 无数据", "panels_match_data")
                        continue
                    recomputed = _quartiles(values)
                    for key in ("q1", "median", "q3"):
                        if abs(float(stats.get(key, 0)) - recomputed[key]) > 1e-9:
                            fail("panel_values_mismatch", pid,
                                 f"组 {group} 的 {key}={stats.get(key)} 与重算 {recomputed[key]} 不一致",
                                 "panels_match_data")
                    if int(stats.get("n", 0)) != len(values):
                        fail("panel_values_mismatch", pid,
                             f"组 {group} 的 n={stats.get('n')} 与重算 {len(values)} 不一致",
                             "panels_match_data")
                axis = panel.get("axis") or {}
                if axis.get("ylim"):
                    all_values = []
                    for record in records:
                        v = _numeric(record, panel.get("y"), profile)
                        if v is not None:
                            all_values.append(v)
                    if all_values and (min(all_values) < axis["ylim"][0] - 1e-9
                                       or max(all_values) > axis["ylim"][1] + 1e-9):
                        fail("axis_does_not_cover_data", pid, "y 轴范围未覆盖数据", "axis_covers_data")
            elif ptype == "histogram":
                values = [v for v in (_numeric(r, panel.get("y"), profile) for r in records)
                          if v is not None]
                hist = panel.get("hist") or {}
                edges = hist.get("edges") or []
                if edges:
                    counts, _ = np.histogram(values, bins=np.asarray(edges, dtype=float))
                    if [int(c) for c in counts] != [int(c) for c in hist.get("counts", [])]:
                        fail("panel_values_mismatch", pid, "直方图计数与重算不一致", "panels_match_data")
            elif ptype == "heatmap":
                matrix = panel.get("matrix")
                columns = panel.get("columns") or []
                if matrix and len(columns) == len(matrix):
                    from scipy import stats as sps
                    for i in range(len(columns)):
                        for j in range(i + 1, len(columns)):
                            x, y = [], []
                            for record in records:
                                a = _numeric(record, columns[i], profile)
                                b = _numeric(record, columns[j], profile)
                                if a is None or b is None:
                                    continue
                                x.append(a)
                                y.append(b)
                            expected = matrix[i][j]
                            if expected is None:
                                continue
                            if len(x) >= 5:
                                r = float(sps.spearmanr(x, y).statistic)
                                if abs(r - expected) > 1e-6:
                                    fail("panel_values_mismatch", pid,
                                         f"相关 {columns[i]}~{columns[j]} 与重算不一致",
                                         "panels_match_data")
            elif ptype == "scatter":
                stats = panel.get("stats") or {}
                color_col = (panel.get("encoding") or {}).get("color")
                grouped = color_col not in (None, "", "none")
                x, y = [], []
                for record in records:
                    a = _numeric(record, panel.get("x"), profile)
                    b = _numeric(record, panel.get("y"), profile)
                    if a is None or b is None:
                        continue
                    if grouped and dataio._is_missing(record.get(color_col)):
                        continue
                    x.append(a)
                    y.append(b)
                if len(x) >= 3 and "slope" in stats:
                    slope, intercept = np.polyfit(np.asarray(x), np.asarray(y), 1)
                    if abs(float(slope) - float(stats["slope"])) > 1e-6:
                        fail("panel_values_mismatch", pid, "回归斜率与重算不一致", "panels_match_data")
                    axis = panel.get("axis") or {}
                    if axis.get("xlim") and (min(x) < axis["xlim"][0] - 1e-9
                                             or max(x) > axis["xlim"][1] + 1e-9):
                        fail("axis_does_not_cover_data", pid, "x 轴未覆盖数据", "axis_covers_data")
                    if axis.get("ylim") and (min(y) < axis["ylim"][0] - 1e-9
                                             or max(y) > axis["ylim"][1] + 1e-9):
                        fail("axis_does_not_cover_data", pid, "y 轴未覆盖数据", "axis_covers_data")

    counts: dict[str, int] = {}
    for error in errors:
        counts[error["kind"]] = counts.get(error["kind"], 0) + 1
    return {
        "status": "pass" if not errors else "needs_fix",
        "figures": len(manifest),
        "checks": checks,
        "errors": errors,
        "counts": {"errors": len(errors), "by_kind": counts},
    }
