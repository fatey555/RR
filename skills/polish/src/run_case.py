"""Polish an academic draft while proving the claims did not move.

    python src/run_case.py --input /input --output /app/output

Pipeline: read the draft -> segment into sentences and protect numbers/citations/
references/math -> apply deterministic rules under a preservation guard -> record
every applied and every refused edit -> verify -> export.

Outputs
    polished.md        the polished text
    edits.json         one record per applied edit: rule, type, before, after, reason
    rejected.json      edits the guard refused, with the reason
    advisories.json    semantic suggestions that are the author's call, never applied
    verification.json  token preservation, claim-profile preservation, edit-log consistency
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

import polish as polish_mod    # noqa: E402
import segment                 # noqa: E402
import verify as verify_mod    # noqa: E402

DRAFT_SUFFIXES = {".md", ".txt", ".tex", ".markdown"}
SKIP_NAMES = {"task.md", "case.json", "readme.md", "input.json"}

FIELD_MAP = {
    "polished": "polished",
    "polished_text": "polished",
    "text": "polished",
    "edits": "edits",
    "change_log": "edits",
    "revisions": "edits",
    "rejected": "rejected",
    "advisories": "advisories",
    "suggestions": "advisories",
    "verification": "verification",
    "checks": "verification",
    "metrics": "metrics",
}

DEFAULT_FIELDS = ["polished", "edits", "verification"]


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


def find_draft(input_dir: Path, case: dict) -> Path | None:
    """The draft is the prose file in the case, never the task statement."""
    for value in _walk(case):
        if isinstance(value, str) and Path(value).suffix.lower() in DRAFT_SUFFIXES:
            for candidate in (input_dir / value, input_dir / Path(value).name):
                if candidate.is_file() and candidate.name.lower() not in SKIP_NAMES:
                    return candidate
    candidates = [
        p for p in sorted(input_dir.rglob("*"))
        if p.is_file() and p.suffix.lower() in DRAFT_SUFFIXES
        and p.name.lower() not in SKIP_NAMES
    ]
    return candidates[0] if candidates else None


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


def build_result(case, draft_path, polished, results, verification, advisories, artifacts) -> dict:
    edits = [edit for item in results for edit in item["edits"]]
    rejected = [r for sub in results for r in sub["rejected"]]
    values = {
        "polished": polished,
        "edits": edits,
        "rejected": rejected,
        "advisories": advisories,
        "verification": verification,
        "metrics": {
            "sentences": verification["sentences"],
            "changed_sentences": verification["changed_sentences"],
            "edits_applied": verification["edits_applied"],
            "edits_rejected_by_guard": verification["edits_rejected_by_guard"],
            "advisories": verification["advisories"],
            "edit_types": _counts(edit["edit_type"] for edit in edits),
        },
    }

    requested = contract_fields(case) or DEFAULT_FIELDS
    outputs: dict[str, object] = {}
    unresolved: list[dict] = []
    for field in requested:
        key = FIELD_MAP.get(str(field).strip().lower())
        if key is None:
            outputs[field] = None
            unresolved.append({"field": field,
                               "reason": "no resolver for this field name; not guessed"})
            continue
        outputs[field] = values[key]

    status = "ok"
    if not results:
        status = "failed"
    elif verification["counts"]["errors"]:
        status = "partial"

    uncertainty = []
    if rejected:
        uncertainty.append({
            "kind": "edits_refused_by_guard",
            "detail": f"{len(rejected)} 处候选修改会改变限定强度/否定/因果/量词，已拒绝并记录，"
                      f"未写入润色文本",
            "rules": sorted({r["rule_id"] for r in rejected}),
        })
    if advisories:
        uncertainty.append({
            "kind": "author_decisions_pending",
            "detail": f"{len(advisories)} 处语义建议（过度断言、口语化强调等）需作者决定，"
                      f"本 Skill 不自行改写",
            "kinds": sorted({a["kind"] for a in advisories}),
        })
    if verification["counts"]["errors"]:
        uncertainty.append({
            "kind": "verification_errors",
            "detail": f"{verification['counts']['errors']} 项检查未通过",
            "by_kind": verification["counts"]["by_kind"],
        })
    if verification["edits_applied"] == 0:
        uncertainty.append({"kind": "no_improvement",
                            "detail": "没有规则命中；润色文本与原文一致"})

    return {
        "case_id": case.get("case_id") or case.get("id"),
        "status": status,
        "input": {"file": draft_path.name, "path": str(draft_path)},
        "outputs": outputs,
        "evidence": {
            "convention": "每条修改记录含 rule_id / edit_type / reason / before / after，可逐条判断该不该改",
            "sentences": verification["sentences"],
            "edits": verification["edits_applied"],
            "rejected": verification["edits_rejected_by_guard"],
        },
        "uncertainty": uncertainty,
        "unresolved_fields": unresolved,
        "quality": {
            "sentences": verification["sentences"],
            "changed_sentences": verification["changed_sentences"],
            "edits_applied": verification["edits_applied"],
            "edits_rejected_by_guard": verification["edits_rejected_by_guard"],
            "advisories": verification["advisories"],
            "verification_status": verification["status"],
        },
        "artifacts": artifacts,
    }


def _counts(values) -> dict[str, int]:
    out: dict[str, int] = {}
    for value in values:
        out[value] = out.get(value, 0) + 1
    return dict(sorted(out.items()))


def main() -> int:
    ap = argparse.ArgumentParser(description="Polish an academic draft, preservingly.")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--draft", default=None, help="explicit draft path")
    args = ap.parse_args()

    input_dir = Path(args.input)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    logs: list[str] = []
    started = time.time()

    case = load_case(input_dir)
    log(f"input={input_dir} output={output_dir}", logs)

    draft = Path(args.draft) if args.draft else find_draft(input_dir, case)
    if draft is None:
        result = {"case_id": case.get("case_id") or case.get("id"), "status": "failed",
                  "reason": "no draft file found in the input directory",
                  "outputs": {}, "evidence": {},
                  "uncertainty": [{"kind": "missing_input",
                                   "detail": "no .md/.txt draft was supplied"}]}
        (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                                encoding="utf-8")
        (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
        log("FAILED: no draft", logs)
        return 2

    log(f"draft={draft} ({draft.stat().st_size} bytes)", logs)
    try:
        text = draft.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        result = {"case_id": case.get("case_id") or case.get("id"), "status": "failed",
                  "reason": f"{draft.name} is not valid UTF-8",
                  "outputs": {}, "evidence": {}, "uncertainty": []}
        (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                                encoding="utf-8")
        (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
        return 1

    units = segment.segment(text)
    log(f"sentences: {len(units)} across {len({u['paragraph_index'] for u in units})} paragraphs", logs)
    if not units:
        result = {"case_id": case.get("case_id") or case.get("id"), "status": "failed",
                  "reason": "the draft contains no sentences to polish",
                  "outputs": {}, "evidence": {}, "uncertainty": []}
        (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                                encoding="utf-8")
        (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
        return 1

    try:
        results = polish_mod.polish_all(units)
    except Exception:
        log("polish engine crashed; writing a failed result rather than a half-edited draft", logs)
        result = {"case_id": case.get("case_id") or case.get("id"), "status": "failed",
                  "reason": "polish engine crashed",
                  "outputs": {}, "evidence": {},
                  "uncertainty": [{"kind": "engine_crash",
                                   "detail": traceback.format_exc(limit=4)[:600]}]}
        (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                                encoding="utf-8")
        (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
        return 1

    polished = polish_mod.render(results)
    advisories = [item for sub in results for item in sub["advisories"]]
    verification = verify_mod.verify(units, results, advisories)
    log(f"edits: applied={verification['edits_applied']} "
        f"rejected_by_guard={verification['edits_rejected_by_guard']} "
        f"changed={verification['changed_sentences']}/{verification['sentences']}", logs)
    log(f"verification: {verification['status']} (errors={verification['counts']['errors']})", logs)

    edits = [edit for item in results for edit in item["edits"]]
    rejected = [r for item in results for r in item["rejected"]]

    (output_dir / "polished.md").write_text(polished, encoding="utf-8")
    (output_dir / "edits.json").write_text(json.dumps(edits, indent=2, ensure_ascii=False),
                                           encoding="utf-8")
    (output_dir / "rejected.json").write_text(json.dumps(rejected, indent=2, ensure_ascii=False),
                                              encoding="utf-8")
    (output_dir / "advisories.json").write_text(json.dumps(advisories, indent=2, ensure_ascii=False),
                                                encoding="utf-8")
    (output_dir / "verification.json").write_text(
        json.dumps(verification, indent=2, ensure_ascii=False), encoding="utf-8")

    artifacts = {
        "polished": "polished.md", "edits": "edits.json", "rejected": "rejected.json",
        "advisories": "advisories.json", "verification": "verification.json",
    }
    result = build_result(case, draft, polished, results, verification, advisories, artifacts)
    result["run"] = {"command": "python src/run_case.py --input <case> --output <out>",
                     "seconds": round(time.time() - started, 2)}
    (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                            encoding="utf-8")
    log(f"done in {round(time.time() - started, 2)}s status={result['status']}", logs)
    (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
    return 0 if result["status"] != "failed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
