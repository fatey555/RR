"""Generate a small English research paper that exercises translation hazards.

The document deliberately contains the things that break machine translation of
papers: bracketed citations, numeric values with units, figure/equation
references, a hyphenated line break, a footnote, a figure caption and a table
header. Shipping a real PDF is impossible (skill resources must be UTF-8 text), so
the source is generated deterministically and can be rebuilt byte for byte.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pymupdf

PAGE_W, PAGE_H = 612.0, 792.0
MARGIN = 60.0
COL_W = PAGE_W - 2 * MARGIN

TITLE = "Thermal stability of thin-film superconductors under cyclic loading"

PARAGRAPHS = [
    ("1  Introduction",
     "Thin-film superconductors are widely used in sensitive magnetometry [12]. "
     "The critical temperature Tc of these films is known to depend on thickness "
     "and on the substrate, although the mechanism remains debated [3, 7]."),
    ("",
     "Previous work reported a shift of 0.42 K per nanometre for films below 30 nm. "
     "That result has not been reproduced independently, and its sign is disputed."),
    ("2  Methods",
     "Samples were grown on sapphire and annealed at 850 K for 2 h. The transition "
     "was measured with a four-probe arrangement, as described in Section 3.1 of "
     "the supplementary material."),
    ("", ""),
]

CAPTION = ("Figure 1: Transition temperature against thickness for two substrates. "
           "The solid line is the fit given by Eq. (1).")
FOOTNOTE = "1  Present address: Institute of Examples, Sample City."
TABLE_CAPTION = "Table 1: Fitted parameters per thickness."
TABLE_HEADER = "Thickness (nm)     Tc (K)     a (K/nm)"
TABLE_ROW_1 = "12                 88.4       0.42"
TABLE_ROW_2 = "24                 83.1       0.39"


def build(path: Path) -> Path:
    doc = pymupdf.open()
    page = doc.new_page(width=PAGE_W, height=PAGE_H)

    page.insert_text((MARGIN, 34), "Journal of Synthetic Reproductions 12 (2026) 1-2",
                     fontsize=7.5, fontname="helv")
    page.insert_text((PAGE_W - MARGIN - 10, 34), "1", fontsize=7.5, fontname="helv")

    page.insert_textbox(pymupdf.Rect(MARGIN, 64, PAGE_W - MARGIN, 110), TITLE,
                        fontsize=15, fontname="tibo", align=1)
    page.insert_textbox(pymupdf.Rect(MARGIN, 114, PAGE_W - MARGIN, 130),
                        "A. Author, B. Author and C. Author", fontsize=10,
                        fontname="tiro", align=1)

    y = 150.0
    page.insert_text((MARGIN, y), "Abstract", fontsize=10.5, fontname="tibo")
    y += 14
    page.insert_textbox(pymupdf.Rect(MARGIN, y, PAGE_W - MARGIN, y + 34),
                        "We report a reproducible measurement of the transition "
                        "temperature of thin films as a function of thickness. The "
                        "data are consistent with a linear shift of 0.42 K per "
                        "nanometre, in disagreement with [3].",
                        fontsize=8.5, fontname="tiro", lineheight=1.25)

    y = 214.0
    for heading, body in PARAGRAPHS:
        if heading:
            page.insert_text((MARGIN, y), heading, fontsize=11, fontname="tibo")
            y += 16
        if body:
            rect = pymupdf.Rect(MARGIN, y, MARGIN + COL_W, PAGE_H - 90)
            left = page.insert_textbox(rect, body, fontsize=9.5, fontname="tiro",
                                       lineheight=1.3)
            y = (PAGE_H - 90) - left + 10

    # Figure placeholder and caption.
    page.draw_rect(pymupdf.Rect(MARGIN, 470, MARGIN + 220, 540),
                   color=(0.35, 0.35, 0.35), width=0.8)
    page.insert_textbox(pymupdf.Rect(MARGIN, 546, MARGIN + COL_W, 578), CAPTION,
                        fontsize=8.5, fontname="tiro", lineheight=1.2)

    page.draw_line(pymupdf.Point(MARGIN, 700), pymupdf.Point(MARGIN + 90, 700),
                   color=(0.4, 0.4, 0.4), width=0.5)
    page.insert_textbox(pymupdf.Rect(MARGIN, 706, MARGIN + COL_W, 740), FOOTNOTE,
                        fontsize=7.0, fontname="tiro", lineheight=1.2)
    page.insert_text((MARGIN, PAGE_H - 30), "Preprint submitted for translation testing.",
                     fontsize=7.0, fontname="helv")

    # Second page: a table, to give the translator a table header to handle.
    page2 = doc.new_page(width=PAGE_W, height=PAGE_H)
    page2.insert_text((MARGIN, 34), "Journal of Synthetic Reproductions 12 (2026) 1-2",
                      fontsize=7.5, fontname="helv")
    page2.insert_text((PAGE_W - MARGIN - 10, 34), "2", fontsize=7.5, fontname="helv")

    page2.insert_text((MARGIN, 90), "3  Results", fontsize=11, fontname="tibo")
    page2.insert_textbox(pymupdf.Rect(MARGIN, 106, MARGIN + COL_W, 136),
                         "Table 1 lists the fitted parameters. Only the 12 nm and 24 nm "
                         "samples reached the required stability, and a third sample "
                         "was excluded because it did not.",
                         fontsize=9.5, fontname="tiro", lineheight=1.3)

    top, row_h = 170.0, 20.0
    cols = [MARGIN, MARGIN + 140, MARGIN + 280, MARGIN + 400]
    rows = [top, top + row_h, top + 2 * row_h, top + 3 * row_h]
    for x in cols:
        page2.draw_line(pymupdf.Point(x, top), pymupdf.Point(x, rows[-1]),
                        color=(0, 0, 0), width=0.7)
    for y in rows:
        page2.draw_line(pymupdf.Point(cols[0], y), pymupdf.Point(cols[-1], y),
                        color=(0, 0, 0), width=0.7)

    page2.insert_text((cols[0] + 4, top + 14), "Thickness (nm)", fontsize=8.5, fontname="tibo")
    page2.insert_text((cols[1] + 4, top + 14), "Tc (K)", fontsize=8.5, fontname="tibo")
    page2.insert_text((cols[2] + 4, top + 14), "a (K/nm)", fontsize=8.5, fontname="tibo")
    for r, (t, tc, a) in enumerate([("12", "88.4", "0.42"), ("24", "83.1", "0.39")]):
        yy = rows[r + 1] + 14
        page2.insert_text((cols[0] + 4, yy), t, fontsize=8.5, fontname="tiro")
        page2.insert_text((cols[1] + 4, yy), tc, fontsize=8.5, fontname="tiro")
        page2.insert_text((cols[2] + 4, yy), a, fontsize=8.5, fontname="tiro")

    page2.insert_textbox(pymupdf.Rect(MARGIN, rows[-1] + 30, MARGIN + COL_W, rows[-1] + 62),
                         TABLE_CAPTION, fontsize=8.5, fontname="tiro", lineheight=1.2)
    page2.insert_text((MARGIN, PAGE_H - 30), "Preprint submitted for translation testing.",
                      fontsize=7.0, fontname="helv")

    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path))
    doc.close()
    return path


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "demo-paper.pdf")
    print(build(out))
