"""Parse one PDF into a document model: ordered text, sections, tables, formulas.

    python parse_pdf.py input.pdf -o document.json

The model is the single artifact every downstream answer is derived from, and
every element in it carries a page and a bbox so a reader can go back to the
page and check it.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import traceback
from collections import Counter
from pathlib import Path

import pymupdf

if __package__ in (None, ""):                 # allow `python parse_pdf.py`
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from pdfparse import layout, structure         # noqa: E402
from pdfparse import mathex, ocr as ocr_mod, tablex  # noqa: E402


def _line_dict(line: layout.Line, line_id: str) -> dict:
    data = line.to_dict()
    data["id"] = line_id
    data["source"] = line.source if hasattr(line, "source") else "text"
    return data


def parse(pdf_path: str | Path, do_ocr: bool = True, max_pages: int | None = None,
          tables: bool = True) -> dict:
    pdf_path = Path(pdf_path)
    warnings: list[str] = []
    doc = pymupdf.open(str(pdf_path))

    if doc.is_encrypted:
        if not doc.authenticate(""):
            return {
                "source": {"path": str(pdf_path), "error": "encrypted", "needs_password": True},
                "status": "failed",
                "warnings": ["PDF is encrypted and the empty password was refused."],
            }
        warnings.append("PDF was encrypted and opened with the empty owner password.")

    page_count = doc.page_count if max_pages is None else min(doc.page_count, max_pages)
    pages_lines: dict[int, list[layout.Line]] = {}
    page_meta: dict[int, dict] = {}
    ocr_used: dict[int, list[dict]] = {}

    for pno in range(page_count):
        page = doc[pno]
        page_meta[pno] = {
            "page": pno + 1,
            "width": round(page.rect.width, 1),
            "height": round(page.rect.height, 1),
        }
        lines = layout.extract_lines(page, pno)
        scanned = False
        if do_ocr and ocr_mod.needs_ocr(page):
            scanned = True
            result = ocr_mod.ocr_page(page)
            if result and "error" in result[0]:
                warnings.append(f"page {pno + 1}: {result[0]['error']}")
            elif result:
                ocr_used[pno] = result
                for i, item in enumerate(result):
                    line = layout.Line(
                        page=pno,
                        bbox=tuple(item["bbox"]),
                        spans=[],
                        text=item["text"],
                        size=0.0,
                    )
                    line.kind = "body"
                    line.reason = f"ocr conf={item['confidence']}"
                    line.source = "ocr"
                    line.order = i
                    lines.append(line)
            page_meta[pno]["scanned"] = scanned
        page_meta[pno]["scanned"] = scanned
        pages_lines[pno] = lines

    base = layout.body_size(pages_lines)
    heights = {pno: meta["height"] for pno, meta in page_meta.items()}
    layout.mark_running_headers_footers(pages_lines, heights)
    layout.mark_footnotes(pages_lines, heights, base)

    # Tables first: a table's internal column gaps would otherwise be read as
    # page gutters and shred the reading order of the page that holds it.
    tables = tablex.detect_tables(doc) if tables else []
    table_rects: dict[int, list[tuple]] = {}
    for table in tables:
        table_rects.setdefault(table["page"] - 1, []).append(tuple(table["bbox"]))

    # Text inside a detected table belongs to the table, not to the prose flow.
    # Keeping it in both places makes a table read as alternating columns.
    # A caption is never table content, even when the table box that PyMuPDF
    # reports reaches over it.
    caption_re = re.compile(
        r"^\s*(?:Figure|Fig\.|FIGURE|Table|TABLE)\s*([0-9]+[A-Za-z]?)\s*[.:|]"
    )
    for pno, rects in table_rects.items():
        for line in pages_lines.get(pno, []):
            if caption_re.match(line.text):
                continue
            # A heading that happens to sit over a table box is still a heading.
            if line.size >= base + 0.8:
                continue
            cx = (line.x0 + line.x1) / 2
            cy = (line.y0 + line.y1) / 2
            for rx0, ry0, rx1, ry1 in rects:
                if rx0 - 1 <= cx <= rx1 + 1 and ry0 - 1 <= cy <= ry1 + 1:
                    line.kind = "table"
                    line.reason = "inside a detected table region"
                    break

    ordered_all: list[layout.Line] = []
    columns_per_page: dict[int, int] = {}
    for pno in range(page_count):
        page = doc[pno]
        gutters = layout.find_gutters(pages_lines[pno], page.rect.width,
                                      exclude=table_rects.get(pno, ()))
        n_cols, lines = layout.assign_columns(pages_lines[pno], gutters)
        columns_per_page[pno] = n_cols
        ordered_all.extend(layout.order_reading(lines, n_cols))
        page_meta[pno]["columns"] = n_cols
        page_meta[pno]["gutters"] = [[round(a, 1), round(b, 1)] for a, b in gutters]

    structure.classify_lines(ordered_all, base)

    blocks: list[dict] = []
    counters: Counter[int] = Counter()
    for line in ordered_all:
        if line.kind == "heading-number":
            continue
        counters[line.page] += 1
        blocks.append(_line_dict(line, f"p{line.page + 1}-l{counters[line.page]}"))

    sections, special = structure.group_sections(ordered_all, base)
    metadata = structure.extract_metadata(pages_lines, base)
    figures = structure.detect_figures(doc, pages_lines)
    formulas = mathex.find_display_formulas(pages_lines, base)
    inline = mathex.inline_math_spans(ordered_all)

    # Tables replace the blanket text lines that describe them, so the JSON has
    # one representation of a table rather than two overlapping ones.
    for table in tables:
        table["id"] = f"table-{tables.index(table) + 1}"

    kinds = Counter(b["kind"] for b in blocks)
    body_chars = sum(len(b["text"]) for b in blocks if b["kind"] == "body")

    quality = {
        "pages": page_count,
        "lines_total": len(blocks),
        "lines_by_kind": dict(kinds),
        "body_characters": body_chars,
        "body_font_size": round(base, 2),
        "columns_by_page": {f"p{p + 1}": c for p, c in columns_per_page.items()},
        "multi_column_pages": sum(1 for c in columns_per_page.values() if c > 1),
        "scanned_pages": sorted(p + 1 for p, m in page_meta.items() if m.get("scanned")),
        "ocr_pages": sorted(p + 1 for p in ocr_used),
        "tables": len(tables),
        "tables_with_merged_cells": sum(1 for t in tables if t["has_merged_cells"]),
        "figures": len(figures),
        "display_formulas": len(formulas),
        "inline_math_runs": len(inline),
        "numbered_formulas": sum(1 for f in formulas if f["equation_number"]),
        "sections": len(sections),
    }

    abstract_text = ""
    abstract_evidence = None
    if special.get("abstract_section"):
        sec = special["abstract_section"]
        abstract_text = " ".join(p["text"] for p in sec.to_dict()["paragraphs"])
        abstract_evidence = {"page": sec.page + 1, "bbox": sec.bbox, "section": sec.title}

    references = []
    if special.get("references_section"):
        for para in special["references_section"].to_dict()["paragraphs"]:
            references.append(para)

    return {
        "source": {
            "path": str(pdf_path),
            "filename": pdf_path.name,
            "sha256": hashlib.sha256(pdf_path.read_bytes()).hexdigest(),
            "bytes": pdf_path.stat().st_size,
        },
        "status": "ok",
        "metadata": metadata,
        "pages": [page_meta[p] for p in sorted(page_meta)],
        "blocks": blocks,
        "sections": [s.to_dict() for s in sections],
        "abstract": {"text": abstract_text, "evidence": abstract_evidence},
        "references": references,
        "tables": tables,
        "figures": figures,
        "formulas": formulas,
        "inline_math": inline,
        "quality": quality,
        "warnings": warnings,
        "parser": {
            "name": "pdflit",
            "version": "1.0.0",
            "engine": f"PyMuPDF {pymupdf.__doc__.split('MuPDF')[1].split('library')[0].strip() if pymupdf.__doc__ else '?'}",
        },
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Parse a research PDF into a document model.")
    ap.add_argument("pdf")
    ap.add_argument("-o", "--out", default=None, help="output JSON path (default: stdout)")
    ap.add_argument("--no-ocr", action="store_true", help="skip the OCR fallback")
    ap.add_argument("--max-pages", type=int, default=None)
    ap.add_argument("--no-tables", action="store_true", help="skip table geometry (faster)")
    ap.add_argument("--indent", type=int, default=2)
    args = ap.parse_args()

    try:
        model = parse(args.pdf, do_ocr=not args.no_ocr, max_pages=args.max_pages,
                      tables=not args.no_tables)
    except Exception:
        model = {
            "source": {"path": args.pdf},
            "status": "failed",
            "warnings": ["parser crashed", traceback.format_exc(limit=3)],
        }
    text = json.dumps(model, ensure_ascii=False, indent=args.indent)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        print(text)
    return 0 if model.get("status") == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
