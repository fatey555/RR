"""Verify the notes against the paper they claim to summarise.

Four checks, each aimed at a specific way an automated summary goes wrong:

  * **quote_not_verbatim** — a note's text is not a verbatim substring of the
    paragraph it points at. This is the check that makes "extractive" a fact
    rather than a claim: a paraphrase has nowhere to hide.
  * **anchor_unresolved** — the anchor names a section or paragraph that does not
    exist, or lacks a page/bbox. An anchor that cannot be followed is not an anchor.
  * **outline_not_aligned** — the outline's section titles are not an in-order
    subsequence of the paper's own headings. This is the machine check behind the
    rubric's "对得上": a generic template reordered against the paper fails it.
  * **card_field_unsupported** — a card field marked present has no anchor, or a
    field marked not_reported has no question/explanation for the reader.
"""
from __future__ import annotations

import re

NORM = re.compile(r"\s+")


def _norm(text: str) -> str:
    return NORM.sub(" ", str(text)).strip()


def verify(model: dict, units: list[dict], card: dict, outline: list[dict],
           notes: list[dict]) -> dict:
    errors: list[dict] = []
    warnings: list[dict] = []

    sections = model.get("sections", [])
    by_unit = {u["unit_id"]: u for u in units}

    # ---- anchors resolve and quotes are verbatim -------------------------
    quotes_checked = 0
    anchors_checked = 0

    def check_anchor(owner: str, anchor: dict) -> None:
        nonlocal quotes_checked, anchors_checked
        anchors_checked += 1
        if not anchor:
            errors.append({"kind": "anchor_missing", "owner": owner,
                           "detail": "no anchor object"})
            return
        section_index = anchor.get("section_index")
        if not isinstance(section_index, int) or not (0 <= section_index < len(sections)):
            errors.append({"kind": "anchor_unresolved", "owner": owner,
                           "detail": f"section_index {section_index!r} is out of range"})
            return
        section = sections[section_index]
        paragraph_index = anchor.get("paragraph_index")
        paragraphs = section.get("paragraphs", [])
        if not isinstance(paragraph_index, int) or not (0 <= paragraph_index < len(paragraphs)):
            errors.append({"kind": "anchor_unresolved", "owner": owner,
                           "detail": f"paragraph_index {paragraph_index!r} is out of range "
                                     f"for section {section_index}"})
            return
        if anchor.get("page") in (None, ""):
            errors.append({"kind": "anchor_unresolved", "owner": owner,
                           "detail": "anchor has no page"})
        bbox = anchor.get("bbox")
        if not (isinstance(bbox, list) and len(bbox) == 4):
            errors.append({"kind": "anchor_unresolved", "owner": owner,
                           "detail": "anchor has no bbox"})
        paragraph_text = paragraphs[paragraph_index].get("text") or ""
        quote = anchor.get("quote") or ""
        quotes_checked += 1
        if not quote:
            errors.append({"kind": "quote_missing", "owner": owner, "detail": "empty quote"})
        elif _norm(quote) not in _norm(paragraph_text):
            errors.append({"kind": "quote_not_verbatim", "owner": owner,
                           "detail": f"quote not found in section {section_index} "
                                     f"paragraph {paragraph_index}: {quote[:80]!r}"})

    for field in card["fields"]:
        for index, anchor in enumerate(field.get("anchors") or []):
            check_anchor(f"card:{field['field']}[{index}]", anchor)
    for entry in outline:
        if entry.get("anchor"):
            check_anchor(f"outline:{entry['section_index']}", entry["anchor"])
    for note in notes:
        if not note.get("anchor"):
            errors.append({"kind": "anchor_missing", "owner": f"note:{note['note_id']}",
                           "detail": "note carries no anchor"})
            continue
        check_anchor(f"note:{note['note_id']}", note["anchor"])

    # ---- outline follows the paper's own heading order -------------------
    paper_titles = [_norm(s.get("title") or "") for s in sections]
    outline_titles = [_norm(e.get("title") or "") for e in outline]
    position = 0
    aligned = 0
    for title in outline_titles:
        try:
            found = paper_titles.index(title, position)
        except ValueError:
            errors.append({"kind": "outline_not_aligned", "owner": "outline",
                           "detail": f"section {title!r} is not a later heading of the paper; "
                                     f"the outline must follow the paper's order"})
            continue
        position = found + 1
        aligned += 1
    alignment = round(aligned / len(outline_titles), 3) if outline_titles else 0.0
    if outline_titles and aligned < len(outline_titles):
        warnings.append({"kind": "outline_partial",
                         "detail": f"{len(outline_titles) - aligned} outline entr(y/ies) "
                                   f"did not match a heading in order"})

    # ---- card fields are either supported or explained -------------------
    for field in card["fields"]:
        if field["status"] == "present" and not field.get("anchors"):
            errors.append({"kind": "card_field_unsupported", "owner": f"card:{field['field']}",
                           "detail": "field is marked present but carries no anchor"})
        if field["status"] == "not_reported" and not field.get("question"):
            errors.append({"kind": "card_field_unsupported", "owner": f"card:{field['field']}",
                           "detail": "field is not reported but states no question for the reader"})

    counts: dict[str, int] = {}
    for error in errors:
        counts[error["kind"]] = counts.get(error["kind"], 0) + 1

    return {
        "status": "pass" if not errors else "needs_fix",
        "anchors_checked": anchors_checked,
        "quotes_checked": quotes_checked,
        "outline_alignment": alignment,
        "card_coverage": card["coverage"],
        "notes": len(notes),
        "errors": errors,
        "warnings": warnings,
        "counts": {"errors": len(errors), "by_kind": counts, "warnings": len(warnings)},
    }
