"""Manage a manuscript's citations: dedupe, renumber, and prove the two sides agree.

    python src/run_case.py --input /input --output /app/output

Pipeline: parse body + references -> dedupe with an explicit basis -> renumber by
first appearance -> rewrite body and list together -> verify both directions ->
export.

Outputs
    manuscript.md      the manuscript with renumbered markers
    references.md      the reference list in new-number order
    citations.json     every citation: marker, numbers, line, the sentence it sits in
    merges.json        merged entries with their basis, and ambiguity left for the author
    verification.json  dangling/orphan/numbering/style/metadata/claim-match checks
    result.json        contract-shaped answer plus status and uncertainty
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

import parse as parse_mod      # noqa: E402
import refs as refs_mod        # noqa: E402
import renumber as renumber_mod  # noqa: E402
import verify as verify_mod    # noqa: E402

FIELD_MAP = {
    "manuscript": "manuscript",
    "body": "manuscript",
    "references": "references",
    "bibliography": "references",
    "citations": "citations",
    "merges": "merges",
    "dedupe": "merges",
    "candidates": "candidates",
    "ambiguities": "candidates",
    "verification": "verification",
    "checks": "verification",
    "mapping": "mapping",
    "renumbering": "mapping",
}

DEFAULT_FIELDS = ["manuscript", "references", "citations", "verification"]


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


def build_result(case, manuscript, references_md, parsed, deduped, mapping, changes,
                 verification, artifacts) -> dict:
    values = {
        "manuscript": manuscript,
        "references": references_md,
        "citations": parsed["citations"],
        "merges": deduped["merges"],
        "candidates": deduped["candidates"],
        "verification": verification,
        "mapping": mapping["mapping"],
    }

    FUZZY_HINTS = [
        (('manuscript', 'paper', 'text'), 'manuscript'),
        (('reference', 'bib'), 'references'),
        (('citation', 'intext'), 'citations'),
        (('merge', 'dedup'), 'merges'),
        (('candidate', 'missing'), 'candidates'),
        (('verif', 'check', 'validate'), 'verification'),
        (('mapping', 'map'), 'mapping'),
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
    if not parsed["references"]:
        status = "failed"
    elif verification["counts"]["errors"]:
        status = "partial"

    uncertainty = []
    if verification["counts"]["errors"]:
        uncertainty.append({
            "kind": "consistency_errors",
            "detail": f"{verification['counts']['errors']} 项一致性检查未通过",
            "by_kind": verification["counts"]["by_kind"],
        })
    if deduped["candidates"]:
        uncertainty.append({
            "kind": "ambiguous_duplicates",
            "detail": f"{len(deduped['candidates'])} 组题名相同但年份/DOI 不同，可能是预印本与正式版，"
                      f"也可能是两篇不同工作；本 Skill 不自动合并",
            "titles": [c["title"] for c in deduped["candidates"]][:10],
        })
    weak = [w for w in verification["warnings"] if w["kind"] == "weak_claim_match"]
    if weak:
        uncertainty.append({
            "kind": "weak_claim_match",
            "detail": f"{len(weak)} 处引用与被引题名无共同关键词，可能挂错位置，需人工确认",
            "locations": [w["owner"] for w in weak][:12],
        })
    if mapping["dangling"]:
        uncertainty.append({
            "kind": "dangling_citations_left_visible",
            "detail": "无法解析的引用编号保留在正文里，未静默删除",
            "numbers": mapping["dangling"],
        })
    for warning in parsed["warnings"]:
        uncertainty.append({"kind": "parse_note", "detail": warning})

    return {
        "case_id": case.get("case_id") or case.get("id"),
        "status": status,
        "input": {"file": parsed["manuscript"].name if parsed["manuscript"] else None},
        "outputs": outputs,
        "evidence": {
            "convention": "每条引用带行号与所在句子；每条文献带来源（manuscript/bibtex/json）与原始行",
            "citations": len(parsed["citations"]),
            "records": len(deduped["records"]),
            "renumbered_markers": len(changes),
            "merged_groups": len(deduped["merges"]),
        },
        "uncertainty": uncertainty,
        "unresolved_fields": unresolved,
        "quality": {
            "citations": len(parsed["citations"]),
            "records_in": deduped["counts"]["input_records"],
            "records_out": deduped["counts"]["final_records"],
            "merged_groups": deduped["counts"]["merged_groups"],
            "ambiguous_candidates": deduped["counts"]["ambiguous_candidates"],
            "renumbered_markers": len(changes),
            "dangling": len(mapping["dangling"]),
            "orphans": len(mapping["orphans"]),
            "verification_status": verification["status"],
        },
        "artifacts": artifacts,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Manage citations: dedupe, renumber, verify.")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--manuscript", default=None)
    args = ap.parse_args()

    input_dir = Path(args.input)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    logs: list[str] = []
    started = time.time()

    case = load_case(input_dir)
    log(f"input={input_dir} output={output_dir}", logs)

    try:
        parsed = parse_mod.load(input_dir, args.manuscript)
    except Exception:
        parsed = {"manuscript": None, "body": "", "citations": [], "references": [],
                  "warnings": ["parser crashed", traceback.format_exc(limit=3)]}
        log("parser crashed", logs)

    if parsed["manuscript"] is None:
        result = {"case_id": case.get("case_id") or case.get("id"), "status": "failed",
                  "reason": "no manuscript found in the input directory",
                  "outputs": {}, "evidence": {},
                  "uncertainty": [{"kind": "missing_input",
                                   "detail": "; ".join(parsed.get("warnings", []))[:400]}]}
        (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                                encoding="utf-8")
        (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
        log("FAILED: no manuscript", logs)
        return 0

    log(f"manuscript={parsed['manuscript'].name} body_lines="
        f"{len(parsed['body'].splitlines())} citations={len(parsed['citations'])} "
        f"reference_records={len(parsed['references'])}", logs)
    for note in parsed["warnings"]:
        log(f"note: {note}", logs)

    if not parsed["references"]:
        result = {"case_id": case.get("case_id") or case.get("id"), "status": "failed",
                  "reason": "no reference records were found (no list section and no .bib/.json)",
                  "outputs": {}, "evidence": {}, "uncertainty": []}
        (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                                encoding="utf-8")
        (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
        return 0

    deduped = refs_mod.dedupe(parsed["references"])
    log(f"dedupe: {deduped['counts']['input_records']} -> {deduped['counts']['final_records']} "
        f"(merged_groups={deduped['counts']['merged_groups']}, "
        f"ambiguous={deduped['counts']['ambiguous_candidates']})", logs)

    mapping = renumber_mod.build_mapping(parsed["body"], deduped["records"])
    log(f"renumber: first_appearance={len(mapping['first_appearance'])} "
        f"dangling={mapping['dangling']} orphans={mapping['orphans']}", logs)

    new_body, changes = renumber_mod.rewrite_body(parsed["body"], mapping)
    ordered = renumber_mod.order_records(deduped["records"], mapping)
    log(f"rewrote {len(changes)} marker(s)", logs)

    lines = []
    for record in ordered:
        number = record.get("new_number")
        prefix = f"[{number}] " if number is not None else "[?] "
        lines.append(prefix + refs_mod.format_gbt7714(record))
    references_md = "\n\n".join(lines) + "\n"

    manuscript = new_body.rstrip() + "\n\n## References\n\n" + references_md

    verification = verify_mod.verify(parsed, deduped, mapping, new_body, changes)
    log(f"verification: {verification['status']} "
        f"(errors={verification['counts']['errors']}, "
        f"warnings={verification['counts']['warnings']})", logs)

    (output_dir / "manuscript.md").write_text(manuscript, encoding="utf-8")
    (output_dir / "references.md").write_text(references_md, encoding="utf-8")
    (output_dir / "citations.json").write_text(
        json.dumps(parsed["citations"], indent=2, ensure_ascii=False), encoding="utf-8")
    (output_dir / "merges.json").write_text(json.dumps({
        "merged": deduped["merges"], "candidates": deduped["candidates"],
        "mapping": mapping["mapping"], "dangling": mapping["dangling"],
        "orphans": mapping["orphans"], "marker_changes": changes,
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    (output_dir / "verification.json").write_text(
        json.dumps(verification, indent=2, ensure_ascii=False), encoding="utf-8")

    artifacts = {
        "manuscript": "manuscript.md", "references": "references.md",
        "citations": "citations.json", "merges": "merges.json",
        "verification": "verification.json",
    }
    result = build_result(case, manuscript, references_md, parsed, deduped, mapping,
                          changes, verification, artifacts)
    result["run"] = {"command": "python src/run_case.py --input <case> --output <out>",
                     "seconds": round(time.time() - started, 2)}
    (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                            encoding="utf-8")
    log(f"done in {round(time.time() - started, 2)}s status={result['status']}", logs)
    (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
