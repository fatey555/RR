"""Baseline vs parser, measured on things the parser actually changes.

Baseline = what a base agent gets with no layout work: PyMuPDF blocks in library
order, concatenated page by page.

Metrics are only computed where they are meaningful:
  * 串栏 (column reversions) is measured on pages the parser found to be
    multi-column, using the parser's own gutter — a single-column page has no
    columns to violate, so counting there measures nothing.
  * header/footer leak counts running-matter strings left in the body.
  * content preservation is a word-multiset Jaccard against the raw page text, so
    a "cleaner" output that silently dropped text is visible as a low score.
  * structure yield counts what the baseline cannot produce at all.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import parse_pdf  # noqa: E402

WORD_RE = re.compile(r"[A-Za-z][A-Za-z'\-]+")
PAGE_NUMBER_RE = re.compile(r"^[\s\-–—]*\d{1,4}[\s\-–—]*$")


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"\d+", "#", text)).strip().lower()


def running_matter(doc) -> set[str]:
    """Short strings repeating in the page margins — headers, footers, journal lines."""
    seen: dict[str, set[int]] = {}
    for pno in range(doc.page_count):
        page = doc[pno]
        height = page.rect.height
        for block in page.get_text("blocks"):
            y0, y1, text = block[1], block[3], str(block[4]).strip()
            if not text or len(text) > 60 or "\n" in text:
                continue
            if y1 <= 0.10 * height or y0 >= 0.90 * height:
                seen.setdefault(normalize(text), set()).add(pno)
    return {k for k, v in seen.items() if len(v) >= 3}


def baseline_rows(doc) -> list[dict]:
    """Library-order blocks: the naive extraction a base agent performs."""
    rows = []
    for pno in range(doc.page_count):
        for block in doc[pno].get_text("blocks"):
            x0, y0, x1, y1, text = block[0], block[1], block[2], block[3], str(block[4])
            for piece in text.splitlines():
                piece = piece.strip()
                if piece:
                    rows.append({"page": pno + 1, "x0": x0, "x1": x1,
                                 "y0": y0, "y1": y1, "text": piece})
    return rows


def skill_rows(model: dict) -> list[dict]:
    return [
        {"page": b["page"], "x0": b["bbox"][0], "x1": b["bbox"][2],
         "y0": b["bbox"][1], "y1": b["bbox"][3], "text": b["text"],
         "column": b.get("column", -1), "full_width": b.get("full_width", False)}
        for b in model["blocks"]
        if b["kind"] in {"body", "heading", "caption", "list", "footnote"}
    ]


def column_of(row: dict, gutters: list[list[float]]) -> int:
    """Column index from the parser's gutter; -1 when the row spans a gutter."""
    for g0, g1 in gutters:
        if row["x0"] < g0 and row["x1"] > g1:
            return -1
    centre = (row["x0"] + row["x1"]) / 2
    index = 0
    for g0, g1 in gutters:
        if centre > (g0 + g1) / 2:
            index += 1
    return index


def reversions(sequence: list[int]) -> int:
    """How often the stream re-enters a column it already left."""
    highest = -1
    count = 0
    for value in sequence:
        if value < highest:
            count += 1
        highest = max(highest, value)
    return count


def jaccard(actual: Counter, reference: Counter) -> float:
    inter = sum((actual & reference).values())
    union = sum((actual | reference).values())
    return inter / union if union else 1.0


def evaluate(pdf: Path) -> dict:
    doc = pymupdf.open(str(pdf))
    headers = running_matter(doc)

    started = time.time()
    model = parse_pdf.parse(pdf, do_ocr=False)
    skill_seconds = time.time() - started

    base = baseline_rows(doc)
    skill = skill_rows(model)

    # --- 串栏, on multi-column pages only -------------------------------------
    multi = [
        p for p in model["pages"]
        if p.get("columns", 1) >= 2 and p.get("gutters")
    ]
    multi_page_numbers = {p["page"] for p in multi}
    gutters_by_page = {p["page"]: p["gutters"] for p in multi}

    def reversion_stats(rows: list[dict], use_own_column: bool) -> tuple[int, int]:
        total = 0
        pages_hit = 0
        for pno, gutters in gutters_by_page.items():
            seq = []
            for row in rows:
                if row["page"] != pno:
                    continue
                col = row.get("column", -1) if use_own_column else column_of(row, gutters)
                if col is not None and col >= 0:
                    seq.append(col)
            if len(seq) < 6:
                continue
            r = reversions(seq)
            total += r
            if r:
                pages_hit += 1
        return total, pages_hit

    base_rev, base_rev_pages = reversion_stats(base, use_own_column=False)
    skill_rev, skill_rev_pages = reversion_stats(skill, use_own_column=True)

    # --- header/footer leak --------------------------------------------------
    def leak(rows: list[dict]) -> int:
        return sum(
            1 for row in rows
            if normalize(row["text"]) in headers and not PAGE_NUMBER_RE.match(row["text"])
        )

    # --- content preservation ------------------------------------------------
    raw_words: Counter = Counter()
    for pno in range(doc.page_count):
        raw_words.update(WORD_RE.findall(doc[pno].get_text("text")))

    base_words: Counter = Counter()
    for row in base:
        base_words.update(WORD_RE.findall(row["text"]))
    # The parser reports table text structurally, not as prose lines, so content
    # preservation has to count both channels or it would score the design as loss.
    skill_words: Counter = Counter()
    for row in skill:
        skill_words.update(WORD_RE.findall(row["text"]))
    for table in model["tables"]:
        for cells in table["cells"]:
            for cell in cells:
                if cell and cell != "\x00":
                    skill_words.update(WORD_RE.findall(str(cell)))
    for formula in model["formulas"]:
        skill_words.update(WORD_RE.findall(formula["plain"]))

    # --- structure yield -----------------------------------------------------
    paragraphs = [p for s in model["sections"] for p in s.get("paragraphs", [])]
    hyphen_tail = sum(1 for p in paragraphs if p["text"].rstrip().endswith("-"))
    numbered_headings = sum(1 for s in model["sections"] if s.get("level", 1) > 1)
    numbered_formulas = sum(1 for f in model["formulas"] if f.get("equation_number"))

    return {
        "document": pdf.name,
        "pages": doc.page_count,
        "multi_column_pages": len(multi),
        "baseline": {
            "rows": len(base),
            "column_reversions": base_rev,
            "pages_with_reversions": base_rev_pages,
            "headerfooter_leak": leak(base),
            "content_jaccard": round(jaccard(base_words, raw_words), 4),
            "seconds": 0.0,
        },
        "skill": {
            "rows": len(skill),
            "column_reversions": skill_rev,
            "pages_with_reversions": skill_rev_pages,
            "headerfooter_leak": leak(skill),
            "content_jaccard": round(jaccard(skill_words, raw_words), 4),
            "seconds": round(skill_seconds, 2),
        },
        "structure": {
            "sections": len(model["sections"]),
            "nested_sections": numbered_headings,
            "sections_with_page_locator": sum(1 for s in model["sections"] if s.get("page")),
            "paragraphs": len(paragraphs),
            "paragraphs_ending_hyphen": hyphen_tail,
            "tables": model["quality"]["tables"],
            "tables_with_merged_cells": model["quality"]["tables_with_merged_cells"],
            "figures": model["quality"]["figures"],
            "formulas": model["quality"]["display_formulas"],
            "numbered_formulas": numbered_formulas,
            "inline_math": model["quality"]["inline_math_runs"],
            "scanned_pages": len(model["quality"]["scanned_pages"]),
        },
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("pdfs", nargs="+")
    ap.add_argument("--out", default=None)
    ap.add_argument("--out-json", default=None)
    args = ap.parse_args()

    results = [evaluate(Path(p)) for p in args.pdfs]

    def delta(b: float, s: float) -> str:
        if b == 0:
            return "—" if s == 0 else f"{s:g} (was 0)"
        return f"{(s - b) / b * 100:+.0f}%"

    lines = [
        "# Baseline vs pdflit",
        "",
        "| metric | " + " | ".join(r["document"] for r in results) + " |",
        "|---|" + "|".join(["---"] * len(results)) + "|",
    ]

    def row(label: str, fn) -> None:
        lines.append("| " + label + " | " + " | ".join(fn(r) for r in results) + " |")

    row("pages / multi-column pages", lambda r: f"{r['pages']} / {r['multi_column_pages']}")
    row("column reversions (lower better)",
        lambda r: f"{r['baseline']['column_reversions']} → {r['skill']['column_reversions']} "
                  f"({delta(r['baseline']['column_reversions'], r['skill']['column_reversions'])})")
    row("pages with reversions (lower better)",
        lambda r: f"{r['baseline']['pages_with_reversions']} → {r['skill']['pages_with_reversions']}")
    row("header/footer leak (lower better)",
        lambda r: f"{r['baseline']['headerfooter_leak']} → {r['skill']['headerfooter_leak']}")
    row("content preservation (higher better)",
        lambda r: f"{r['baseline']['content_jaccard']:.3f} → {r['skill']['content_jaccard']:.3f}")
    row("rows", lambda r: f"{r['baseline']['rows']} → {r['skill']['rows']}")
    row("parse seconds", lambda r: f"{r['skill']['seconds']}")
    row("sections (parser)", lambda r: str(r["structure"]["sections"]))
    row("  nested sections", lambda r: str(r["structure"]["nested_sections"]))
    row("  with page locator", lambda r: str(r["structure"]["sections_with_page_locator"]))
    row("paragraphs (parser)", lambda r: str(r["structure"]["paragraphs"]))
    row("  ending in a hyphen", lambda r: str(r["structure"]["paragraphs_ending_hyphen"]))
    row("tables (parser)", lambda r: str(r["structure"]["tables"]))
    row("  with merged cells", lambda r: str(r["structure"]["tables_with_merged_cells"]))
    row("figures with caption (parser)", lambda r: str(r["structure"]["figures"]))
    row("display formulas (parser)", lambda r: str(r["structure"]["formulas"]))
    row("  numbered", lambda r: str(r["structure"]["numbered_formulas"]))
    row("inline math runs (parser)", lambda r: str(r["structure"]["inline_math"]))

    report = "\n".join(lines) + "\n"
    print(report)
    if args.out:
        Path(args.out).write_text(report, encoding="utf-8")
    if args.out_json:
        Path(args.out_json).write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
