"""Generate a small synthetic two-column paper for the demo and the self-test.

Shipping a real PDF inside the skill is impossible (skill resources must be UTF-8
text), and shipping somebody else's paper would leak a binary into a text-only
bundle. Generating the document instead makes the demo reproducible: the same
code always produces the same bytes, so the demo output can be re-derived and
checked by anyone.

The generated page deliberately carries every structure the parser claims to
handle: a running header, a footnote, two text columns, a table whose header
cell spans two columns, a numbered display formula, and a figure with a caption.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pymupdf

PAGE_W, PAGE_H = 612.0, 792.0
MARGIN = 54.0
GUTTER = 18.0
COL_W = (PAGE_W - 2 * MARGIN - GUTTER) / 2
LEFT_X = MARGIN
RIGHT_X = MARGIN + COL_W + GUTTER

BODY = 9.5
LEADING = 12.0

LOREM = (
    "Measurement of the transition temperature in the thin-film samples was "
    "carried out with a four-probe arrangement under a helium atmosphere. "
    "Each sample was annealed for two hours before the measurement started."
)
LOREM2 = (
    "The observed shift in the critical value is consistent with the predicted "
    "dependence on film thickness, although the scatter at the smallest "
    "thicknesses remains larger than the quoted uncertainty."
)


def _header(page, number: int) -> None:
    page.insert_text((LEFT_X, 34), "Journal of Synthetic Reproductions 12 (2026) 1-4",
                     fontsize=7.5, fontname="helv")
    page.insert_text((PAGE_W - MARGIN - 12, 34), str(number), fontsize=7.5, fontname="helv")


def _footer(page) -> None:
    page.insert_text((LEFT_X, PAGE_H - 30), "Preprint submitted for reproduction testing.",
                     fontsize=7.0, fontname="helv")


def _column_text(page, x: float, y: float, paragraphs: list[str], width: float) -> float:
    for text in paragraphs:
        rect = pymupdf.Rect(x, y, x + width, PAGE_H - 60)
        remaining = page.insert_textbox(rect, text, fontsize=BODY, fontname="tiro",
                                        align=0, lineheight=1.25)
        used = (PAGE_H - 60) - y - remaining if remaining >= 0 else LEADING * 6
        y += used + LEADING * 0.6
    return y


def build(path: Path) -> Path:
    doc = pymupdf.open()
    page = doc.new_page(width=PAGE_W, height=PAGE_H)
    _header(page, 1)

    # Title block spanning both columns.
    page.insert_textbox(pymupdf.Rect(MARGIN, 60, PAGE_W - MARGIN, 96),
                        "Thickness dependence of the transition temperature "
                        "in thin-film samples",
                        fontsize=16, fontname="tibo", align=1)
    page.insert_textbox(pymupdf.Rect(MARGIN, 100, PAGE_W - MARGIN, 118),
                        "A. Author, B. Author and C. Author", fontsize=10,
                        fontname="tiro", align=1)
    page.insert_textbox(pymupdf.Rect(MARGIN, 118, PAGE_W - MARGIN, 132),
                        "Institute of Synthetic Physics, Example University",
                        fontsize=8.5, fontname="tiro", align=1)

    y = 150
    page.insert_text((LEFT_X, y), "Abstract", fontsize=10.5, fontname="tibo")
    y += 14
    page.insert_textbox(pymupdf.Rect(LEFT_X, y, PAGE_W - MARGIN, y + 40),
                        "We report a reproducible measurement of the transition "
                        "temperature as a function of film thickness. The data are "
                        "consistent with a linear shift of 0.42 K per nanometre.",
                        fontsize=8.5, fontname="tiro", align=0, lineheight=1.25)

    # Two columns of body text.
    y = 210
    page.insert_text((LEFT_X, y), "1  Introduction", fontsize=11, fontname="tibo")
    y += 16
    _column_text(page, LEFT_X, y, [LOREM, LOREM2], COL_W)

    page.insert_text((RIGHT_X, 210), "2  Methods", fontsize=11, fontname="tibo")
    _column_text(page, RIGHT_X, 226, [LOREM2, LOREM], COL_W)

    # Numbered display formula in the right column.
    fy = 470
    page.insert_textbox(pymupdf.Rect(RIGHT_X, fy - 8, RIGHT_X + COL_W, fy + 12),
                        "Tc(d) = Tc0 - a d", fontsize=10, fontname="tiit", align=1)
    page.insert_text((RIGHT_X + COL_W - 26, fy + 2), "(1)", fontsize=9.5, fontname="tiro")

    # Figure with a caption, left column.
    page.draw_rect(pymupdf.Rect(LEFT_X, 470, LEFT_X + COL_W, 540),
                   color=(0.3, 0.3, 0.3), width=0.8)
    page.insert_text((LEFT_X + 8, 508), "measured data", fontsize=7.5, fontname="helv")
    page.insert_textbox(pymupdf.Rect(LEFT_X, 544, LEFT_X + COL_W, 580),
                        "Figure 1: Transition temperature against thickness. "
                        "The line is the fit described by Eq. (1).",
                        fontsize=8.5, fontname="tiro", lineheight=1.2)

    # Footnote on page one.
    page.draw_line(pymupdf.Point(LEFT_X, 700), pymupdf.Point(LEFT_X + 90, 700),
                   color=(0.4, 0.4, 0.4), width=0.5)
    page.insert_textbox(pymupdf.Rect(LEFT_X, 706, LEFT_X + COL_W, 760),
                        "1 Present address: Department of Examples, Sample City.",
                        fontsize=7.0, fontname="tiro", lineheight=1.2)
    _footer(page)

    # Second page carries the table: a spanning header cell plus two body rows.
    page2 = doc.new_page(width=PAGE_W, height=PAGE_H)
    _header(page2, 2)
    page2.insert_text((LEFT_X, 80), "3  Results", fontsize=11, fontname="tibo")
    page2.insert_textbox(pymupdf.Rect(LEFT_X, 96, PAGE_W - MARGIN, 140),
                         "Table 1 lists the fitted parameters for each thickness. "
                         "The second column reports the standard error.",
                         fontsize=BODY, fontname="tiro", lineheight=1.25)

    top, row_h = 170.0, 20.0
    x_edges = [LEFT_X, LEFT_X + 120, LEFT_X + 240, LEFT_X + 380]
    y_edges = [top, top + row_h, top + 2 * row_h, top + 3 * row_h]
    # The header row deliberately has no divider at x_edges[2], so its two cells
    # span two columns each: that is the merged-cell case the parser must report.
    for i, x in enumerate(x_edges):
        y_start = top if i != 2 else top + row_h
        page2.draw_line(pymupdf.Point(x, y_start), pymupdf.Point(x, y_edges[-1]),
                        color=(0, 0, 0), width=0.7)
    for y in y_edges:
        page2.draw_line(pymupdf.Point(x_edges[0], y), pymupdf.Point(x_edges[-1], y),
                        color=(0, 0, 0), width=0.7)

    page2.insert_text((x_edges[0] + 4, top + 14), "Thickness (nm)", fontsize=8.5, fontname="tibo")
    page2.insert_text((x_edges[1] + 4, top + 14), "Fitted parameters", fontsize=8.5, fontname="tibo")
    page2.insert_text((x_edges[0] + 4, top + row_h + 14), "Tc (K)", fontsize=8.5, fontname="tibo")
    page2.insert_text((x_edges[1] + 4, top + row_h + 14), "a (K/nm)", fontsize=8.5, fontname="tibo")
    for r, (t, tc, a) in enumerate([("12", "88.4", "0.42"), ("24", "83.1", "0.39")]):
        yy = top + row_h * (r + 2) + 14
        page2.insert_text((x_edges[0] + 4, yy), t, fontsize=8.5, fontname="tiro")
        page2.insert_text((x_edges[1] + 4, yy), tc, fontsize=8.5, fontname="tiro")
        page2.insert_text((x_edges[2] + 4, yy), a, fontsize=8.5, fontname="tiro")

    page2.insert_textbox(pymupdf.Rect(LEFT_X, y_edges[-1] + 34, PAGE_W - MARGIN, y_edges[-1] + 70),
                         "Table 1: Fitted parameters per thickness.",
                         fontsize=8.5, fontname="tiro", lineheight=1.2)
    _footer(page2)

    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path))
    doc.close()
    return path


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "demo-paper.pdf")
    print(build(out))
