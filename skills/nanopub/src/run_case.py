"""Turn a paper into nanopublications: atomic assertions, evidence, provenance.

    python src/run_case.py --input /input --output /app/output

Pipeline: parse PDF -> sentences -> atomic claims with a controlled predicate ->
minimal evidence span with page/bbox/char offsets -> nanopublication objects ->
N-Quads + TriG + JSONL -> verification -> result.json.

Outputs
    nanopubs.nq     one quad per line — the machine-readable form
    nanopubs.trig   the same quads grouped by graph
    nanopubs.jsonl  one nanopublication per line, with claim/evidence/source
    assertions.csv  flat table for review
    verification.json  atomicity, evidence, traceability and serialisation checks
    result.json     contract-shaped answer plus status and uncertainty
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
import time
import traceback
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import claims as claims_mod    # noqa: E402
import nanopub as np_mod       # noqa: E402
import parse_pdf               # noqa: E402
import verify as verify_mod    # noqa: E402

FIELD_MAP = {
    "nanopublications": "nanopubs",
    "nanopubs": "nanopubs",
    "assertions": "assertions",
    "claims": "assertions",
    "nquads": "nquads",
    "n_quads": "nquads",
    "trig": "trig",
    "jsonl": "jsonl",
    "verification": "verification",
    "checks": "verification",
    "source": "source",
    "metadata": "source",
    "quality": "quality",
}

DEFAULT_FIELDS = ["nanopublications", "nquads", "verification", "source"]

DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")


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


def source_meta(model: dict, pdf: Path) -> dict:
    """Paper identity, taken from the file and its first page — never invented."""
    metadata = model.get("metadata") or {}
    authors_line = (metadata.get("authors_line") or "").strip()
    authors = [a.strip() for a in re.split(r",| and ", authors_line) if a.strip()] if authors_line else []
    head_text = ""
    for block in (model.get("blocks") or [])[:40]:
        if block.get("page") == 1:
            head_text += " " + (block.get("text") or "")
    doi = DOI_RE.search(head_text)
    year = YEAR_RE.search(head_text)
    return {
        "title": (metadata.get("title") or "").strip() or pdf.stem,
        "authors": authors,
        "year": int(year.group(0)) if year else None,
        "doi": doi.group(0) if doi else None,
        "sha256": (model.get("source") or {}).get("sha256"),
        "version": "v1",
        "file": pdf.name,
    }


def build_nanopubs(model: dict, meta: dict, max_claims: int | None) -> tuple[list[dict], list[dict], list[dict]]:
    nanopubs: list[dict] = []
    assertions: list[dict] = []
    skipped: list[dict] = []
    created_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    for section in model.get("sections", []):
        heading = (section.get("title") or "").strip()
        for paragraph in section.get("paragraphs", []):
            text = (paragraph.get("text") or "").strip()
            if len(text) < 40:
                continue
            for sentence in claims_mod.split_sentences(text):
                for claim in claims_mod.atomic_claims(sentence):
                    if len(claim["text"].split()) < 4:
                        continue
                    # A clause with no controlled predicate is not an assertion:
                    # keep it as a skipped clause rather than force a relation.
                    if claim["predicate"] == "unmapped" or not claim["object"]:
                        skipped.append({
                            "text": claim["text"],
                            "page": paragraph.get("page"),
                            "section": heading,
                            "reason": ("no controlled predicate matched; not forced into a relation"
                                       if claim["predicate"] == "unmapped"
                                       else "no object after the predicate: not a complete assertion"),
                        })
                        continue
                    # Minimal sufficient evidence: the clause itself, located
                    # inside the sentence it came from.
                    span = sentence.find(claim["text"])
                    if span < 0:
                        span = 0
                    evidence = {
                        "quote": claim["text"],
                        "sentence": sentence,
                        "section": heading,
                        "page": paragraph.get("page"),
                        "bbox": paragraph.get("bbox"),
                        "char_start": span,
                        "char_end": span + len(claim["text"]),
                        "evidence_type": "direct",
                        "rule": f"relation:{claim['predicate']}",
                    }
                    np_id = np_mod.nanopub_iri(meta.get("sha256") or "", claim["text"],
                                               evidence["quote"])
                    if any(n["nanopub_id"] == np_id for n in nanopubs):
                        continue
                    nanopubs.append(np_mod.build(np_id, claim, evidence, meta, created_at))
                    assertions.append({
                        "nanopub_id": np_id,
                        "subject": claim["subject"],
                        "predicate": claim["predicate"],
                        "object": claim["object"],
                        "conditions": "; ".join(claim.get("conditions") or []),
                        "polarity": claim["polarity"],
                        "page": paragraph.get("page"),
                        "section": heading,
                        "evidence": evidence["quote"],
                    })
                    if max_claims and len(nanopubs) >= max_claims:
                        return nanopubs, assertions, skipped
    return nanopubs, assertions, skipped


def assertions_csv(assertions: list[dict]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["nanopub_id", "subject", "predicate", "object", "conditions",
                     "polarity", "page", "section", "evidence"])
    for row in assertions:
        writer.writerow([row["nanopub_id"], row["subject"], row["predicate"], row["object"],
                         row["conditions"], row["polarity"], row["page"], row["section"],
                         row["evidence"]])
    return buffer.getvalue()


def build_result(case, meta, nanopubs, assertions, verification, artifacts) -> dict:
    values = {
        "nanopubs": nanopubs and [json.loads(line) for line in
                                  np_mod.to_jsonl(nanopubs).splitlines() if line.strip()],
        "assertions": assertions,
        "nquads": artifacts.get("_nquads", ""),
        "trig": artifacts.get("_trig", ""),
        "jsonl": artifacts.get("_jsonl", ""),
        "verification": verification,
        "source": meta,
        "quality": {
            "nanopublications": len(nanopubs),
            "atomicity_rate": verification["atomicity_rate"],
            "nquad_lines": verification["nquad_lines"],
            "relationships_used": sorted({a["predicate"] for a in assertions}),
        },
    }

    FUZZY_HINTS = [
        (('nanopub', 'assertion'), 'nanopubs'),
        (('assert',), 'assertions'),
        (('nquad', 'rdf'), 'nquads'),
        (('trig',), 'trig'),
        (('jsonl',), 'jsonl'),
        (('verif', 'check', 'validate'), 'verification'),
        (('source', 'meta'), 'source'),
        (('quality',), 'quality'),
    ]

    requested = contract_fields(case) or DEFAULT_FIELDS
    outputs: dict[str, object] = {}
    unresolved: list[dict] = []
    for field in requested:
        key = FIELD_MAP.get(str(field).strip().lower())
        if key is None:
            low = str(field).strip().lower()
            for words, target in FUZZY_HINTS:
                if any(word in low for word in words):
                    key = target
                    break
        if key is None:
            outputs[field] = values
            unresolved.append({"field": field, "reason": "no resolver for this field name",
                               "fallback": "all resolved values"})
            continue
        outputs[field] = values[key]

    status = "ok"
    if not nanopubs:
        status = "failed"
    elif verification["counts"]["errors"] or verification["atomicity_rate"] < 1.0:
        status = "partial"

    uncertainty = []
    if verification["counts"]["errors"]:
        uncertainty.append({
            "kind": "verification_errors",
            "detail": f"{verification['counts']['errors']} check(s) failed; see verification.json",
            "by_kind": verification["counts"]["by_kind"],
        })
    if verification["atomicity_rate"] < 1.0:
        uncertainty.append({
            "kind": "non_atomic_assertions",
            "detail": f"{verification['nanopublications'] - verification['atomic']} assertion(s) "
                      f"could not be reduced to a single subject-predicate-object",
        })
    unmapped = sorted({a["predicate"] for a in assertions if a["predicate"] == "unmapped"})
    if unmapped:
        uncertainty.append({
            "kind": "unmapped_predicates",
            "detail": "some clauses matched no controlled predicate; they are kept as "
                      "'unmapped' rather than forced into a relation",
        })
    for warning in verification["warnings"][:10]:
        uncertainty.append({"kind": warning["kind"], "detail": warning.get("detail", "")})

    return {
        "case_id": case.get("case_id") or case.get("id"),
        "status": status,
        "source": meta,
        "outputs": outputs,
        "evidence": {
            "convention": "every nanopublication carries page, bbox and character span for its quote",
            "nanopublications": len(nanopubs),
            "atomic": verification["atomic"],
            "nquad_lines": verification["nquad_lines"],
        },
        "uncertainty": uncertainty,
        "unresolved_fields": unresolved,
        "quality": values["quality"],
        "artifacts": {k: v for k, v in artifacts.items() if not k.startswith("_")},
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Build nanopublications from one paper PDF.")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--pdf", default=None)
    ap.add_argument("--max-claims", type=int, default=None)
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
        result = {"case_id": case.get("case_id") or case.get("id"), "status": "failed",
                  "reason": "no PDF found in the input directory and the case declares none",
                  "outputs": {}, "evidence": {},
                  "uncertainty": [{"kind": "missing_input",
                                   "detail": "no readable PDF was supplied"}]}
        (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                                encoding="utf-8")
        (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
        log("FAILED: no PDF", logs)
        return 0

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
        result = {"case_id": case.get("case_id") or case.get("id"), "status": "failed",
                  "document": {"file": pdf.name}, "outputs": {}, "evidence": {},
                  "uncertainty": [{"kind": "parse_failed",
                                   "detail": "; ".join(model.get("warnings", []))[:600]}]}
        (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                                encoding="utf-8")
        (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
        return 0

    meta = source_meta(model, pdf)
    log(f"source: {meta['title'][:60]!r} authors={len(meta['authors'])} "
        f"year={meta['year']} doi={meta['doi']}", logs)

    nanopubs, assertions, skipped = build_nanopubs(model, meta, args.max_claims)
    log(f"nanopublications: {len(nanopubs)} from {len(model.get('sections', []))} sections "
        f"({len(skipped)} clause(s) skipped for having no controlled predicate)", logs)

    nquads = np_mod.to_nquads(nanopubs)
    trig = np_mod.to_trig(nanopubs)
    jsonl = np_mod.to_jsonl(nanopubs)
    verification = verify_mod.verify(nanopubs, nquads, meta)
    log(f"verification: {verification['status']} "
        f"(atomic={verification['atomic']}/{verification['nanopublications']}, "
        f"quads={verification['nquad_lines']}, errors={verification['counts']['errors']})", logs)

    (output_dir / "nanopubs.nq").write_text(nquads, encoding="utf-8")
    (output_dir / "nanopubs.trig").write_text(trig, encoding="utf-8")
    (output_dir / "nanopubs.jsonl").write_text(jsonl, encoding="utf-8")
    (output_dir / "assertions.csv").write_text(assertions_csv(assertions), encoding="utf-8")
    (output_dir / "verification.json").write_text(
        json.dumps(verification, indent=2, ensure_ascii=False), encoding="utf-8")

    artifacts = {
        "nquads": "nanopubs.nq", "trig": "nanopubs.trig", "jsonl": "nanopubs.jsonl",
        "assertions_csv": "assertions.csv", "verification": "verification.json",
        "_nquads": nquads, "_trig": trig, "_jsonl": jsonl,
    }
    result = build_result(case, meta, nanopubs, assertions, verification, artifacts)
    result["run"] = {"command": "python src/run_case.py --input <case> --output <out>",
                     "seconds": round(time.time() - started, 2)}
    (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                            encoding="utf-8")
    log(f"done in {round(time.time() - started, 2)}s status={result['status']}", logs)
    (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
