"""Draft an Introduction and Related Work from this paper's facts plus a corpus.

    python src/run_case.py --input /input --output /app/output

Pipeline: load this paper's material and the corpus -> group related work by route ->
compose the four parts with an evidence record per sentence -> verify every citation
and every restatement -> export.

Outputs
    introduction.md    the draft: background, related work, gap, contributions
    claims.json        every sentence with its evidence (corpus snippet / self field / judgment)
    groups.json        related work grouped by route with claim, conditions and limitation
    coverage.json      which corpus items are cited, which are not
    verification.json  citation, verbatim, gap-basis, contribution, boilerplate checks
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

import group as group_mod      # noqa: E402
import materials as materials_mod  # noqa: E402
import verify as verify_mod    # noqa: E402
import write as write_mod      # noqa: E402

FIELD_MAP = {
    "introduction": "introduction",
    "draft": "introduction",
    "manuscript": "introduction",
    "related_work": "groups",
    "groups": "groups",
    "claims": "claims",
    "evidence": "claims",
    "coverage": "coverage",
    "citations": "coverage",
    "verification": "verification",
    "checks": "verification",
}

DEFAULT_FIELDS = ["introduction", "claims", "verification"]

BOILERPLATE = (
    "近年来，该方向受到广泛关注。"
)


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


def build_result(case, draft, groups, verification, coverage, artifacts) -> dict:
    values = {
        "introduction": draft["markdown"],
        "groups": groups,
        "claims": draft["claims"],
        "coverage": coverage,
        "verification": verification,
    }

    FUZZY_HINTS = [
        (('introduction', 'intro', 'text', 'markdown'), 'introduction'),
        (('group', 'related'), 'groups'),
        (('claim', 'source', 'evidence'), 'claims'),
        (('cover', 'element'), 'coverage'),
        (('verif', 'check', 'validate'), 'verification'),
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
    if not draft["claims"]:
        status = "failed"
    elif verification["counts"]["errors"] or len(verification["sections_present"]) < 4:
        status = "partial"

    uncertainty = []
    if verification["counts"]["errors"]:
        uncertainty.append({
            "kind": "verification_errors",
            "detail": f"{verification['counts']['errors']} 项检查未通过",
            "by_kind": verification["counts"]["by_kind"],
        })
    missing = [s for s in ("background", "related", "gap", "contribution")
               if s not in verification["sections_present"]]
    if missing:
        uncertainty.append({
            "kind": "sections_missing",
            "detail": f"材料不足以生成以下部分：{missing}",
        })
    uncited = [w for w in verification["warnings"] if w["kind"] == "uncited_corpus_item"]
    if uncited:
        uncertainty.append({
            "kind": "uncited_corpus_items",
            "detail": f"{len(uncited)} 条语料未被引用；可能是与本主题无关，也可能是漏引",
            "items": [w["owner"] for w in uncited],
        })
    judgments = [c for c in draft["claims"] if c["kind"] == "judgment"]
    if judgments:
        uncertainty.append({
            "kind": "author_judgment",
            "detail": f"{len(judgments)} 句被标记为作者判断，需作者确认后才能作为事实",
            "claims": [c["claim_id"] for c in judgments],
        })

    return {
        "case_id": case.get("case_id") or case.get("id"),
        "status": status,
        "outputs": outputs,
        "evidence": {
            "convention": "每条句子带证据：语料转述为原文句子，本文事实指向材料字段，其余标为作者判断",
            "claims": len(draft["claims"]),
            "corpus_claims": sum(1 for c in draft["claims"] if c["kind"] == "corpus"),
            "self_claims": sum(1 for c in draft["claims"] if c["kind"] == "self"),
            "coverage": coverage["coverage"],
        },
        "uncertainty": uncertainty,
        "unresolved_fields": unresolved,
        "quality": {
            "claims": len(draft["claims"]),
            "groups": len(groups),
            "sections_present": len(verification["sections_present"]),
            "coverage": coverage["coverage"],
            "verification_status": verification["status"],
        },
        "artifacts": artifacts,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Draft an introduction and related work.")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    args = ap.parse_args()

    input_dir = Path(args.input)
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    logs: list[str] = []
    started = time.time()

    case = load_case(input_dir)
    log(f"input={input_dir} output={output_dir}", logs)

    try:
        loaded = materials_mod.load(input_dir)
    except Exception:
        loaded = {"self": {}, "corpus": [], "warnings": ["loader crashed",
                                                         traceback.format_exc(limit=3)]}
        log("loader crashed", logs)

    for note in loaded["warnings"]:
        log(f"warning: {note}", logs)
    log(f"self material from {loaded['self'].get('source')!r}; "
        f"corpus items={len(loaded['corpus'])}", logs)

    if not loaded["corpus"]:
        result = {"case_id": case.get("case_id") or case.get("id"), "status": "failed",
                  "reason": "no related-work corpus was found; an introduction cannot be "
                            "written without the works it must cite",
                  "outputs": {}, "evidence": {},
                  "uncertainty": [{"kind": "missing_input",
                                   "detail": "; ".join(loaded["warnings"])[:400]}]}
        (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                                encoding="utf-8")
        (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
        log("FAILED: no corpus", logs)
        return 0

    groups = group_mod.build_groups(loaded["corpus"])
    log(f"groups: {[(g['route'], g['size']) for g in groups]}", logs)

    draft = write_mod.compose(loaded["self"], loaded["corpus"], groups)
    log(f"draft: {len(draft['claims'])} claims across "
        f"{len([s for s in draft['sections'].values() if s])} sections", logs)

    verification = verify_mod.verify(draft, loaded["corpus"], loaded["self"])
    coverage = {
        "corpus_items": len(loaded["corpus"]),
        "cited_items": verification["cited_items"],
        "coverage": verification["coverage"],
        "uncited": [w["owner"] for w in verification["warnings"]
                    if w["kind"] == "uncited_corpus_item"],
    }
    log(f"verification: {verification['status']} "
        f"(claims={verification['claims']}, coverage={coverage['coverage']:.0%}, "
        f"errors={verification['counts']['errors']})", logs)

    (output_dir / "introduction.md").write_text(draft["markdown"], encoding="utf-8")
    (output_dir / "claims.json").write_text(json.dumps(draft["claims"], indent=2,
                                                       ensure_ascii=False), encoding="utf-8")
    (output_dir / "groups.json").write_text(json.dumps(groups, indent=2, ensure_ascii=False),
                                            encoding="utf-8")
    (output_dir / "coverage.json").write_text(json.dumps(coverage, indent=2, ensure_ascii=False),
                                              encoding="utf-8")
    (output_dir / "verification.json").write_text(
        json.dumps(verification, indent=2, ensure_ascii=False), encoding="utf-8")

    artifacts = {
        "introduction": "introduction.md", "claims": "claims.json",
        "groups": "groups.json", "coverage": "coverage.json",
        "verification": "verification.json",
    }
    result = build_result(case, draft, groups, verification, coverage, artifacts)
    result["run"] = {"command": "python src/run_case.py --input <case> --output <out>",
                     "seconds": round(time.time() - started, 2)}
    (output_dir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False),
                                            encoding="utf-8")
    log(f"done in {round(time.time() - started, 2)}s status={result['status']}", logs)
    (output_dir / "run.log").write_text("\n".join(logs) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
