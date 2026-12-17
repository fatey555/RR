"""Write a Methods and Experiments section from supplied experimental materials.

    python src/run_case.py --input /input --output /app/output

Pipeline: harvest facts -> parameter table (+conflicts) -> six-group coverage and
gap questions -> draft from facts only -> verify every number against the
materials -> export.

Outputs
    section.md         the drafted section, every value carrying 〔file:line〕
    params.md/.csv     the parameter table with sources and conflict status
    claims.json        sentence -> facts mapping (what each sentence rests on)
    gaps.json          what the materials do not report, as questions for the author
    verification.json  invented-number / citation / conflict checks
    result.json        contract-shaped answer plus status and uncertainty
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import draft as draft_mod      # noqa: E402
import elements as elements_mod  # noqa: E402
import harvest as harvest_mod  # noqa: E402
import params as params_mod    # noqa: E402
import verify as verify_mod    # noqa: E402

FIELD_MAP = {
    "section": "section",
    "methods": "section",
    "experiments": "section",
    "draft": "section",
    "manuscript": "section",
    "params": "parameters",
    "parameters": "parameters",
    "parameter_table": "parameters",
    "gaps": "gaps",
    "confirmation": "gaps",
    "claims": "claims",
    "sources": "claims",
    "fact_map": "claims",
    "verification": "verification",
    "checks": "verification",
    "coverage": "coverage",
    "materials": "materials",
}

DEFAULT_FIELDS = ["section", "parameters", "gaps", "claims", "verification"]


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


def build_result(case, draft, table, elements, verification, harvest, artifacts) -> dict:
    values = {
        "section": draft["markdown"],
        "parameters": table["rows"],
        "gaps": elements["gaps"],
        "claims": draft["claims"],
        "verification": verification,
        "coverage": {
            "elements_present": elements["present"],
            "elements_total": elements["total"],
            "coverage": elements["coverage"],
            "groups": [{"group": g["group"], "label": g["label"], "coverage": g["coverage"]}
                       for g in elements["groups"]],
        },
        "materials": harvest["files"],
    }

    FUZZY_HINTS = [
        (('section', 'method', 'experiment', 'text', 'markdown'), 'section'),
        (('param', 'table', 'setting'), 'parameters'),
        (('gap', 'missing', 'uncertain'), 'gaps'),
        (('claim', 'source', 'evidence'), 'claims'),
        (('verif', 'check', 'validate'), 'verification'),
        (('cover', 'element'), 'coverage'),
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

    errors = verification["counts"]["errors"]
    status = "ok"
    if not draft["claims"]:
        status = "failed"
    elif errors or elements["gaps"]:
        status = "partial"

    uncertainty = []
    if elements["gaps"]:
        uncertainty.append({
            "kind": "unreported_elements",
            "detail": f"{len(elements['gaps'])} required element(s) are not reported by the "
                      f"materials; each is listed in gaps.json with a question for the author",
            "elements": [g["element"] for g in elements["gaps"]][:30],
        })
    for conflict in table["conflicts"]:
        uncertainty.append({
            "kind": "material_conflict",
            "detail": f"{conflict['parameter']} disagrees across materials: "
                      f"{' / '.join(conflict['values'])}",
        })
    if errors:
        uncertainty.append({
            "kind": "verification_errors",
            "detail": f"{errors} check(s) failed; see verification.json",
            "by_kind": verification["counts"]["by_kind"],
        })
    for warning in harvest["warnings"]:
        uncertainty.append({"kind": "harvest_warning", "detail": warning})

    return {
        "case_id": case.get("case_id") or case.get("id"),
        "status": status,
        "outputs": outputs,
        "evidence": {
            "convention": "every value in the section carries 〔file:line〕 pointing at the material it came from",
            "claims": len(draft["claims"]),
            "numbers_checked": verification["numbers_checked"],
            "citations_checked": verification["citations_checked"],
            "materials_read": len(harvest["files"]),
            "facts_harvested": len(harvest["facts"]),
        },
        "uncertainty": uncertainty,
        "unresolved_fields": unresolved,
        "quality": {
            "facts": len(harvest["facts"]),
            "parameters": len(table["rows"]),
            "conflicts": len(table["conflicts"]),
            "element_coverage": elements["coverage"],
            "gaps": len(elements["gaps"]),
            "claims": len(draft["claims"]),
            "verification_status": verification["status"],
        },
        "artifacts": artifacts,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Draft a Methods/Experiments section from materials.")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--materials", nargs="*", default=None,
                    help="extra material directories (default: the input directory)")
    ap.add_argument("--title", default="")
    args = ap.parse_args()

    input_dir = Path(args.input)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    extra = [Path(p) for p in (args.materials or [])]
    logs: list[str] = []
    started = time.time()

    case = load_case(input_dir)
    log(f"input={input_dir} output={output_dir}", logs)

    harvested = harvest_mod.harvest(input_dir, extra)
    log(f"materials read: {len(harvested['files'])} files, "
        f"{len(harvested['facts'])} facts", logs)
    for entry in harvested["files"]:
        log(f"  {entry['file']}: {entry['facts']} fact(s) [{entry['kind']}]", logs)

    if not harvested["facts"]:
        result = {
            "case_id": case.get("case_id") or case.get("id"),
            "status": "failed",
            "reason": "no facts could be harvested: the materials held no config, log, code or data notes",
            "outputs": {}, "evidence": {},
            "uncertainty": [{"kind": "missing_input", "detail": "nothing to write from"}],
        }
        (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                                encoding="utf-8")
        (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
        log("FAILED: no facts harvested", logs)
        return 0

    table = params_mod.build_table(harvested["facts"])
    table["_raw_facts"] = harvested["facts"]
    log(f"parameters: {len(table['rows'])} rows, {len(table['conflicts'])} conflict(s)", logs)

    analysis = elements_mod.analyse(table)
    log(f"element coverage: {analysis['present']}/{analysis['total']} "
        f"({analysis['coverage']:.0%}), gaps={len(analysis['gaps'])}", logs)

    draft = draft_mod.compose(table, analysis, title=args.title)
    log(f"draft: {len(draft['claims'])} claim(s), {len(draft['markdown'])} characters", logs)

    material_sizes = verify_mod.material_file_sizes(input_dir, extra)
    verification = verify_mod.verify(draft, table, analysis, material_sizes)
    log(f"verification: {verification['status']} "
        f"(numbers={verification['numbers_checked']}, "
        f"errors={verification['counts']['errors']})", logs)

    (output_dir / "section.md").write_text(draft["markdown"], encoding="utf-8")
    (output_dir / "params.md").write_text(params_mod.to_markdown(table), encoding="utf-8")
    (output_dir / "params.csv").write_text(params_mod.to_csv(table), encoding="utf-8")
    (output_dir / "claims.json").write_text(
        json.dumps(draft["claims"], indent=2, ensure_ascii=False), encoding="utf-8")
    (output_dir / "gaps.json").write_text(
        json.dumps(analysis["gaps"], indent=2, ensure_ascii=False), encoding="utf-8")
    (output_dir / "verification.json").write_text(
        json.dumps(verification, indent=2, ensure_ascii=False), encoding="utf-8")

    artifacts = {
        "section_markdown": "section.md", "params_markdown": "params.md",
        "params_csv": "params.csv", "claims": "claims.json", "gaps": "gaps.json",
        "verification": "verification.json",
    }
    result = build_result(case, draft, table, analysis, verification, harvested, artifacts)
    result["run"] = {"command": "python src/run_case.py --input <case> --output <out>",
                     "seconds": round(time.time() - started, 2)}
    (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                            encoding="utf-8")
    log(f"done in {round(time.time() - started, 2)}s status={result['status']}", logs)
    (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
