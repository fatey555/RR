"""Map a parsed document onto whatever output contract the case declares.

The platform supplies ``/input/case.json`` per case and its ``output_contract``
names the fields the answer must carry. Rather than guessing one fixed schema,
this module resolves each requested field by name against the document model and
records, for every field, the page and bbox it came from plus how confident the
mapping is. A field it cannot resolve is reported as ``null`` with a reason
instead of being filled with something plausible.
"""
from __future__ import annotations

import re
from pathlib import Path

# A field name -> (resolver, confidence) table. Matching is normalised, so
# "Title", "paper_title" and "TITLE" all reach the same resolver.
def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(name).strip().lower()).strip("_")


def _abstract(model: dict):
    text = model.get("abstract", {}).get("text") or ""
    return text or None, model.get("abstract", {}).get("evidence"), "high" if text else "low"


def _sections(model: dict):
    return model.get("sections") or None, {"pages": sorted({s["page"] for s in model.get("sections", [])})}, "high"


def _full_text(model: dict):
    pages: dict[int, list[str]] = {}
    for block in model.get("blocks", []):
        pages.setdefault(block["page"], []).append(block["text"])
    joined = "\n\n".join("\n".join(pages[p]) for p in sorted(pages))
    return (joined or None), {"pages": sorted(pages)}, "high"


def _tables(model: dict):
    tables = model.get("tables") or []
    if not tables:
        return None, None, "low"
    return [
        {
            "id": t["id"],
            "page": t["page"],
            "bbox": t["bbox"],
            "rows": t["rows"],
            "cols": t["cols"],
            "has_merged_cells": t["has_merged_cells"],
            "confidence": t["confidence"],
            "markdown": t["markdown"],
            "html": t["html"],
        }
        for t in tables
    ], {"pages": sorted({t["page"] for t in tables})}, "high"


def _formulas(model: dict):
    formulas = model.get("formulas") or []
    if not formulas:
        return None, None, "low"
    return [
        {
            "id": f["id"],
            "page": f["page"],
            "bbox": f["bbox"],
            "equation_number": f["equation_number"],
            "markup": f["markup"],
            "plain": f["plain"],
        }
        for f in formulas
    ], {"pages": sorted({f["page"] for f in formulas})}, "high"


def _figures(model: dict):
    figures = model.get("figures") or []
    if not figures:
        return None, None, "low"
    return figures, {"pages": sorted({f["page"] for f in figures})}, "high"


def _references(model: dict):
    refs = model.get("references") or []
    return (refs or None), ({"pages": sorted({r["page"] for r in refs})} if refs else None), "medium"


def _page_count(model: dict):
    pages = model.get("quality", {}).get("pages")
    return pages, ({"pages": [1]} if pages else None), "high"


def _title(model: dict):
    meta = model.get("metadata", {})
    return meta.get("title") or None, (
        {"page": meta.get("title_page"), "bbox": meta.get("title_bbox")} if meta.get("title") else None
    ), "medium" if meta.get("title") else "low"


def _authors(model: dict):
    meta = model.get("metadata", {})
    return meta.get("authors_line") or None, (
        {"page": meta.get("authors_page"), "bbox": meta.get("authors_bbox")}
        if meta.get("authors_line") else None
    ), "low" if meta.get("authors_line") else "low"


RESOLVERS = {
    "title": _title, "paper_title": _title, "document_title": _title,
    "authors": _authors, "author": _authors,
    "abstract": _abstract, "summary": _abstract,
    "sections": _sections, "section_hierarchy": _sections, "outline": _sections,
    "full_text": _full_text, "text": _full_text, "body_text": _full_text,
    "tables": _tables, "table": _tables,
    "formulas": _formulas, "equations": _formulas, "math": _formulas,
    "figures": _figures, "figures_and_captions": _figures, "captions": _figures,
    "references": _references, "bibliography": _references,
    "page_count": _page_count, "pages": _page_count,
}


def contract_fields(case: dict) -> list[str]:
    """Field names the case asks for, in declaration order."""
    contract = case.get("output_contract")
    if not contract:
        return []
    if isinstance(contract, dict):
        fields = contract.get("fields") or contract.get("required") or []
        if isinstance(fields, dict):
            return list(fields)
        if isinstance(fields, list):
            return [f if isinstance(f, str) else f.get("name", "") for f in fields]
        return []
    if isinstance(contract, list):
        return [f if isinstance(f, str) else f.get("name", "") for f in contract]
    return []


def build_result(case: dict, model: dict, artifacts: dict) -> dict:
    """Assemble result.json: contract fields + evidence + honest status."""
    fields = contract_fields(case)
    unresolved: list[dict] = []
    evidence: dict[str, dict] = {}
    outputs: dict[str, object] = {}

    requested = fields or [
        "title", "authors", "abstract", "sections", "tables",
        "formulas", "figures", "references", "full_text", "page_count",
    ]

    for field in requested:
        if not field:
            continue
        key = _norm(field)
        resolver = RESOLVERS.get(key)
        if resolver is None:
            outputs[field] = None
            unresolved.append({
                "field": field,
                "reason": "no resolver for this field name; not guessed",
            })
            continue
        value, where, confidence = resolver(model)
        outputs[field] = value
        if where:
            evidence[field] = {**where, "confidence": confidence}
        if value is None:
            unresolved.append({
                "field": field,
                "reason": "document does not contain this element, or it was not recovered",
                "confidence": confidence,
            })

    quality = model.get("quality", {})
    warnings = list(model.get("warnings", []))

    status = "ok"
    if model.get("status") != "ok":
        status = "failed"
    elif unresolved or quality.get("scanned_pages"):
        status = "partial"

    uncertainty = []
    if quality.get("scanned_pages"):
        uncertainty.append({
            "kind": "ocr_used",
            "detail": "pages without a text layer were read by OCR; recognised text is marked source=ocr",
            "pages": quality["scanned_pages"],
        })
    for table in model.get("tables", []):
        if table["confidence"] < 0.7:
            uncertainty.append({
                "kind": "low_confidence_table",
                "detail": f"table {table['id']} reconstructed with confidence {table['confidence']}",
                "page": table["page"],
            })
    if quality.get("pages", 0) == 0:
        uncertainty.append({"kind": "empty_document", "detail": "no pages could be read"})

    return {
        "case_id": case.get("case_id") or case.get("id"),
        "status": status,
        "document": {
            "file": model.get("source", {}).get("filename"),
            "path": model.get("source", {}).get("path"),
            "sha256": model.get("source", {}).get("sha256"),
            "pages": quality.get("pages"),
        },
        "outputs": outputs,
        "evidence": evidence,
        "uncertainty": uncertainty,
        "unresolved_fields": unresolved,
        "warnings": warnings,
        "quality": quality,
        "artifacts": artifacts,
        "parser": model.get("parser"),
    }


def detect_pdf(search_roots: list[Path], case: dict | None = None) -> Path | None:
    """Locate the input PDF: declared in the case, else the only PDF present."""
    if case:
        for value in _walk_values(case):
            if isinstance(value, str) and value.lower().endswith(".pdf"):
                for root in search_roots:
                    candidate = root / value
                    if candidate.is_file():
                        return candidate
                    candidate = root / Path(value).name
                    if candidate.is_file():
                        return candidate
    for root in search_roots:
        if not root.is_dir():
            continue
        pdfs = sorted(root.rglob("*.pdf"))
        if pdfs:
            return pdfs[0]
    return None


def _walk_values(node):
    if isinstance(node, dict):
        for value in node.values():
            yield from _walk_values(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk_values(value)
    else:
        yield node
