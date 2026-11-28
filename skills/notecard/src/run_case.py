"""Turn one paper PDF into section-aligned, anchored, searchable notes.

    python src/run_case.py --input /input --output /app/output

Pipeline: parse PDF -> paragraph units with section context -> rhetorical roles ->
six-field card -> section-aligned outline -> knowledge points -> index -> verify ->
export.

Outputs
    notes.md        human-readable notes: card, outline, knowledge points
    card.json       the six-field paper card, each field anchored or marked unreported
    outline.json    one entry per paper section, in the paper's own order
    notes.jsonl     one note per line, for search and downstream reuse
    index.json      term -> note ids
    verification.json  anchor, verbatim-quote, outline-order and card checks
    result.json     contract-shaped answer plus status and uncertainty
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import notes as notes_mod    # noqa: E402
import parse_pdf             # noqa: E402
import verify as verify_mod  # noqa: E402

FIELD_MAP = {
    "card": "card",
    "paper_card": "card",
    "fields": "card",
    "outline": "outline",
    "sections": "outline",
    "section_summary": "outline",
    "notes": "notes",
    "knowledge_points": "notes",
    "note_list": "notes",
    "index": "index",
    "search_index": "index",
    "verification": "verification",
    "checks": "verification",
    "notes_markdown": "notes_markdown",
    "markdown": "notes_markdown",
}

DEFAULT_FIELDS = ["card", "outline", "notes", "verification"]


def log(message: str, sink: list[str]) -> None:
    line = f"[{time.strftime('%Y-%m-%dT%H:%M:%S')}] {message}"
    print(line)
    sink.append(line)


def load_case(input_dir: Path) -> dict:
    for name in ("case.json", "input.json", "task.json"):
        path = input_dir / name
        if path.is_file():
            try:
                return json.loads(path.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError as exc:
                return {"_case_error": f"{name} is not valid JSON: {exc}"}
    return {}


def find_pdf(input_dir: Path, case: dict) -> Path | None:
    for value in _walk(case):
        if isinstance(value, str) and value.lower().endswith(".pdf"):
            for candidate in (input_dir / value, input_dir / Path(value).name):
                if candidate.is_file():
                    return candidate
    pdfs = sorted(input_dir.rglob("*.pdf")) if input_dir.is_dir() else []
    return pdfs[0] if pdfs else None


def _walk(node):
    if isinstance(node, dict):
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)
    else:
        yield node


def contract_fields(case: dict) -> list[str]:
    contract = case.get("output_contract")
    if not contract:
        return []
    if isinstance(contract, dict):
        fields = contract.get("fields") or contract.get("required") or []
    elif isinstance(contract, list):
        fields = contract
    else:
        fields = []
    if isinstance(fields, dict):
        return list(fields)
    return [f if isinstance(f, str) else f.get("name", "") for f in fields if f]


def build_result(case, model, card, outline, note_list, verification, artifacts) -> dict:
    values = {
        "card": card,
        "outline": outline,
        "notes": note_list,
        "index": artifacts.get("_index", {}),
        "verification": verification,
        "notes_markdown": artifacts.get("_markdown", ""),
    }

    requested = contract_fields(case) or DEFAULT_FIELDS
    outputs: dict[str, object] = {}
    unresolved: list[dict] = []
    for field in requested:
        key = FIELD_MAP.get(str(field).strip().lower())
        if key is None:
            outputs[field] = None
            unresolved.append({"field": field, "reason": "no resolver for this field name; not guessed"})
            continue
        outputs[field] = values[key]

    missing_fields = [f["label"] for f in card["fields"] if f["status"] == "not_reported"]
    status = "ok"
    if not note_list:
        status = "failed"
    elif verification["counts"]["errors"] or missing_fields:
        status = "partial"

    uncertainty = []
    if missing_fields:
        uncertainty.append({
            "kind": "card_fields_not_reported",
            "detail": f"{len(missing_fields)} card field(s) have no supporting paragraph in the "
                      f"paper; each keeps its question instead of a fabricated answer",
            "fields": missing_fields,
        })
    if verification["counts"]["errors"]:
        uncertainty.append({
            "kind": "verification_errors",
            "detail": f"{verification['counts']['errors']} check(s) failed; see verification.json",
            "by_kind": verification["counts"]["by_kind"],
        })
    if verification["outline_alignment"] < 1.0:
        uncertainty.append({
            "kind": "outline_alignment",
            "detail": f"outline follows the paper's headings at {verification['outline_alignment']:.0%}",
        })
    for warning in model.get("warnings", []):
        uncertainty.append({"kind": "parse_warning", "detail": warning})
    quality = model.get("quality", {})
    if quality.get("scanned_pages"):
        uncertainty.append({
            "kind": "ocr_used",
            "detail": "pages without a text layer were read by OCR; quotes from them are recognised, not extracted",
            "pages": quality["scanned_pages"],
        })

    return {
        "case_id": case.get("case_id") or case.get("id"),
        "status": status,
        "document": {
            "file": (model.get("source") or {}).get("filename"),
            "pages": quality.get("pages"),
            "sections": len(model.get("sections", [])),
        },
        "outputs": outputs,
        "evidence": {
            "convention": "every note carries section, page, bbox and paragraph index; its text is a verbatim sentence",
            "anchors_checked": verification["anchors_checked"],
            "quotes_checked": verification["quotes_checked"],
            "outline_alignment": verification["outline_alignment"],
        },
        "uncertainty": uncertainty,
        "unresolved_fields": unresolved,
        "quality": {
            "sections": len(model.get("sections", [])),
            "outline_entries": len(outline),
            "notes": len(note_list),
            "card_coverage": card["coverage"],
            "card_fields_present": card["present"],
            "card_fields_total": card["total"],
            "outline_alignment": verification["outline_alignment"],
            "verification_status": verification["status"],
        },
        "artifacts": {k: v for k, v in artifacts.items() if not k.startswith("_")},
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Build structured, anchored notes from one paper PDF.")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--pdf", default=None)
    ap.add_argument("--title", default="")
    ap.add_argument("--no-ocr", action="store_true")
    ap.add_argument("--max-pages", type=int, default=None)
    args = ap.parse_args()

    input_dir = Path(args.input)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    logs: list[str] = []
    started = time.time()

    case = load_case(input_dir)
    log(f"input={input_dir} output={output_dir}", logs)

    pdf = Path(args.pdf) if args.pdf else find_pdf(input_dir, case)
    if pdf is None:
        result = {
            "case_id": case.get("case_id") or case.get("id"),
            "status": "failed",
            "reason": "no PDF found in the input directory and the case declares none",
            "outputs": {}, "evidence": {},
            "uncertainty": [{"kind": "missing_input", "detail": "no readable PDF was supplied"}],
        }
        (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                                encoding="utf-8")
        (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
        log("FAILED: no PDF", logs)
        return 2

    log(f"pdf={pdf} ({pdf.stat().st_size} bytes)", logs)
    try:
        model = parse_pdf.parse(pdf, do_ocr=not args.no_ocr, max_pages=args.max_pages,
                                tables=False)
    except Exception:
        model = {"source": {"path": str(pdf), "filename": pdf.name}, "status": "failed",
                 "warnings": ["parser crashed", traceback.format_exc(limit=4)],
                 "quality": {}, "blocks": [], "sections": []}
        log("parser crashed; writing a failed result rather than a guess", logs)

    if model.get("status") != "ok" or not model.get("sections"):
        result = {
            "case_id": case.get("case_id") or case.get("id"),
            "status": "failed",
            "document": {"file": pdf.name, "path": str(pdf)},
            "outputs": {}, "evidence": {},
            "uncertainty": [{"kind": "parse_failed",
                             "detail": "; ".join(model.get("warnings", []))[:600]}],
        }
        (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                                encoding="utf-8")
        (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
        return 1

    # The document title is parsed as a heading; it is not a section of the paper.
    doc_title = ((model.get("metadata") or {}).get("title") or "").strip().lower()
    if doc_title and model.get("sections"):
        first = model["sections"][0]
        if (first.get("title") or "").strip().lower() == doc_title:
            model["sections"] = model["sections"][1:]

    units = notes_mod.build_units(model)
    log(f"units: {len(units)} paragraphs across {len(model['sections'])} sections", logs)

    card = notes_mod.build_card(units)
    log(f"card: {card['present']}/{card['total']} fields present "
        f"({card['coverage']:.0%})", logs)

    outline = notes_mod.build_outline(model, units)
    log(f"outline: {len(outline)} entries", logs)

    knowledge = notes_mod.build_knowledge_points(units)
    log(f"knowledge points: {len(knowledge)}", logs)

    index = notes_mod.build_index(knowledge)
    markdown = notes_mod.to_markdown(args.title or (model.get("metadata") or {}).get("title") or "",
                                    card, outline, knowledge)

    verification = verify_mod.verify(model, units, card, outline, knowledge)
    log(f"verification: {verification['status']} "
        f"(anchors={verification['anchors_checked']}, "
        f"quotes={verification['quotes_checked']}, "
        f"alignment={verification['outline_alignment']:.0%}, "
        f"errors={verification['counts']['errors']})", logs)

    (output_dir / "notes.md").write_text(markdown, encoding="utf-8")
    (output_dir / "card.json").write_text(json.dumps(card, indent=2, ensure_ascii=False),
                                          encoding="utf-8")
    (output_dir / "outline.json").write_text(json.dumps(outline, indent=2, ensure_ascii=False),
                                             encoding="utf-8")
    (output_dir / "notes.jsonl").write_text(
        "\n".join(json.dumps(n, ensure_ascii=False) for n in knowledge) + "\n", encoding="utf-8")
    (output_dir / "index.json").write_text(json.dumps(index, indent=2, ensure_ascii=False),
                                           encoding="utf-8")
    (output_dir / "verification.json").write_text(
        json.dumps(verification, indent=2, ensure_ascii=False), encoding="utf-8")

    artifacts = {
        "notes_markdown": "notes.md", "card": "card.json", "outline": "outline.json",
        "notes_jsonl": "notes.jsonl", "index": "index.json",
        "verification": "verification.json",
        "_index": index, "_markdown": markdown,
    }
    result = build_result(case, model, card, outline, knowledge, verification, artifacts)
    result["run"] = {"command": "python src/run_case.py --input <case> --output <out>",
                     "seconds": round(time.time() - started, 2)}
    (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                            encoding="utf-8")
    log(f"done in {round(time.time() - started, 2)}s status={result['status']}", logs)
    (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
    return 0 if result["status"] != "failed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
