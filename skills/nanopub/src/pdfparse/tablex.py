"""Table structure recovery with merged-cell detection.

PyMuPDF finds table regions; this module turns a region into a real grid with
rowspan/colspan so a Markdown or HTML consumer gets cell ownership rather than a
flattened list of lines. Both ruled and borderless tables are attempted, and the
better-scoring result wins.
"""
from __future__ import annotations

import html
import re
from collections import defaultdict

import pymupdf

MIN_CONFIDENCE = 0.55


def _cluster(values: list[float], tol: float = 3.0) -> list[float]:
    """Collapse near-identical coordinates into one grid line."""
    out: list[float] = []
    for value in sorted(values):
        if not out or value - out[-1] > tol:
            out.append(value)
    return out


def _index_of(value: float, grid: list[float], tol: float = 3.0) -> int:
    best, best_d = 0, 1e9
    for i, g in enumerate(grid):
        d = abs(g - value)
        if d < best_d:
            best, best_d = i, d
    return best if best_d <= tol * 3 else -1


def _table_to_grid(table) -> tuple[list[list[str | None]], list[list[int]], list[list[int]], list[list[int]]]:
    """Return cells, rowspans and colspans as parallel matrices."""
    rows = table.rows
    n_rows = len(rows)
    # Column grid from every cell's x edges.
    xs: list[float] = []
    ys: list[float] = []
    for row in rows:
        for cell in row.cells:
            if cell:
                xs.extend([cell[0], cell[2]])
                ys.extend([cell[1], cell[3]])
    if not xs:
        return [], [], [], []
    xg = _cluster(xs)
    yg = _cluster(ys)
    n_cols = max(1, len(xg) - 1)

    cells: list[list[str | None]] = [[None] * n_cols for _ in range(n_rows)]
    rowspan = [[1] * n_cols for _ in range(n_rows)]
    colspan = [[1] * n_cols for _ in range(n_rows)]

    for ri, row in enumerate(rows):
        for cell in row.cells:
            if not cell:
                continue
            c0 = _index_of(cell[0], xg)
            c1 = _index_of(cell[2], xg)
            if c0 < 0 or c1 < 0 or c1 <= c0:
                continue
            span = max(1, c1 - c0)
            for c in range(c0, min(n_cols, c1)):
                colspan[ri][c] = span if c == c0 else 0
            # A cell taller than one grid row implies a vertical merge.
            r0 = _index_of(cell[1], yg)
            r1 = _index_of(cell[3], yg)
            if r0 >= 0 and r1 >= 0 and r1 - r0 > 1:
                for r in range(ri + 1, min(n_rows, ri + (r1 - r0))):
                    for c in range(c0, min(n_cols, c1)):
                        rowspan[ri][c] = max(rowspan[ri][c], r1 - r0)
                        cells[r][c] = "\x00"      # covered by the merge above
                        colspan[r][c] = 0
    return cells, rowspan, colspan, [n_rows, n_cols]


def _fill_values(table, cells: list[list[str | None]], n_rows: int, n_cols: int) -> None:
    try:
        values = table.extract()
    except Exception:
        values = []
    for ri in range(min(n_rows, len(values))):
        row_vals = values[ri]
        ci = 0
        for value in row_vals:
            if ci >= n_cols:
                break
            if cells[ri][ci] is None:
                cells[ri][ci] = value
                ci += 1
            elif cells[ri][ci] == "\x00":
                ci += 1


def to_markdown(cells, rowspan, colspan) -> str:
    if not cells:
        return ""
    n_cols = len(cells[0])
    lines = []
    header = cells[0]
    lines.append("| " + " | ".join(_md_cell(header[c]) for c in range(n_cols)) + " |")
    lines.append("|" + "|".join(["---"] * n_cols) + "|")
    for r in range(1, len(cells)):
        row = [_md_cell(cells[r][c]) for c in range(n_cols) if colspan[r][c] != 0]
        if row:
            lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def _md_cell(value: str | None) -> str:
    if value in (None, "\x00"):
        return ""
    return str(value).replace("|", "\\|").replace("\n", " ").strip()


def to_html(cells, rowspan, colspan) -> str:
    if not cells:
        return ""
    out = ["<table>"]
    for r in range(len(cells)):
        out.append("  <tr>")
        for c in range(len(cells[r])):
            if colspan[r][c] == 0:
                continue
            attrs = ""
            if colspan[r][c] > 1:
                attrs += f' colspan="{colspan[r][c]}"'
            if rowspan[r][c] > 1:
                attrs += f' rowspan="{rowspan[r][c]}"'
            value = "" if cells[r][c] in (None, "\x00") else html.escape(str(cells[r][c]))
            tag = "th" if r == 0 else "td"
            out.append(f"    <{tag}{attrs}>{value}</{tag}>")
        out.append("  </tr>")
    out.append("</table>")
    return "\n".join(out)


def detect_tables(doc) -> list[dict]:
    """Find tables on every page, returning grid + Markdown + HTML + evidence.

    The borderless ("text") strategy costs seconds per dense page, so it only
    runs where the ruled strategy found nothing and the page actually carries
    enough text to reconstruct a grid from.
    """
    found: list[dict] = []
    for pno in range(doc.page_count):
        page = doc[pno]
        best_by_bbox: dict[tuple, dict] = {}
        strategies = ["lines"]
        try:
            text_len = len(page.get_text("text").strip())
        except Exception:
            text_len = 0

        for strategy in strategies:
            for table in _safe_tables(page, strategy):
                _consider(best_by_bbox, table, strategy, pno)
        if not best_by_bbox and text_len >= 300:
            for table in _safe_tables(page, "text"):
                _consider(best_by_bbox, table, "text", pno)
        found.extend(best_by_bbox.values())

    for item in found:
        item.pop("_area", None)
    # Drop low-confidence borderless guesses that overlap a better table.
    kept: list[dict] = []
    for item in sorted(found, key=lambda t: -t["confidence"]):
        if item["confidence"] < MIN_CONFIDENCE:
            continue
        overlap = False
        for other in kept:
            if other["page"] != item["page"]:
                continue
            if _iou(other["bbox"], item["bbox"]) > 0.5:
                overlap = True
                break
        if not overlap:
            kept.append(item)
    kept.sort(key=lambda t: (t["page"], t["bbox"][1], t["bbox"][0]))
    return kept


def _safe_tables(page, strategy: str):
    try:
        return page.find_tables(strategy=strategy).tables
    except Exception:
        return []


def _consider(store: dict, table, strategy: str, pno: int) -> None:
    bbox = tuple(round(v, 1) for v in table.bbox)
    if bbox[2] - bbox[0] < 30 or bbox[3] - bbox[1] < 12:
        return
    cells, rowspan, colspan, dims = _table_to_grid(table)
    if not cells:
        return
    _fill_values(table, cells, dims[0], dims[1])
    filled = sum(1 for r in cells for c in r if c not in (None, "\x00"))
    area = (bbox[2] - bbox[0]) * (bbox[3] - bbox[1])
    confidence = min(1.0, 0.5 + 0.5 * filled / max(1, dims[0] * dims[1]))
    if strategy == "text":
        confidence *= 0.9              # borderless detection is less certain
    candidate = {
        "page": pno + 1,
        "bbox": list(bbox),
        "rows": dims[0],
        "cols": dims[1],
        "strategy": strategy,
        "confidence": round(confidence, 3),
        "cells": cells,
        "markdown": to_markdown(cells, rowspan, colspan),
        "html": to_html(cells, rowspan, colspan),
        "has_merged_cells": any(
            colspan[r][c] > 1 or rowspan[r][c] > 1
            for r in range(dims[0]) for c in range(dims[1])
        ),
        "_area": area,
    }
    prev = store.get(bbox)
    if prev is None or candidate["confidence"] >= prev["confidence"]:
        store[bbox] = candidate


def _iou(a, b) -> float:
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    ix0, iy0 = max(ax0, bx0), max(ay0, by0)
    ix1, iy1 = min(ax1, bx1), min(ay1, by1)
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter = (ix1 - ix0) * (iy1 - iy0)
    area_a = (ax1 - ax0) * (ay1 - ay0)
    area_b = (bx1 - bx0) * (by1 - by0)
    return inter / max(1e-6, area_a + area_b - inter)
