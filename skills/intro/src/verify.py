"""Check the draft against the corpus and this paper's own material.

Six checks, each a way an introduction goes wrong:

  * ``unknown_citation`` — a `[n]` that names no corpus item. An introduction may not
    cite a work it was not given.
  * ``evidence_not_verbatim`` — a restatement of another work that is not a verbatim
    sentence of that item. Paraphrase is where misattribution hides.
  * ``claim_without_citation`` — a related-work or gap sentence with no citation, so
    the reader cannot tell whose work is being described.
  * ``gap_without_basis`` — a gap statement that does not point at the cited works'
    limitations.
  * ``contribution_unsupported`` — a contribution with no field of this paper's
    material behind it.
  * ``boilerplate_background`` — "近年来受到广泛关注"-style filler with no citation.

An item nobody cites is reported as a warning, not a failure: leaving a work out can
be a deliberate choice, but the author should know it happened.
"""
from __future__ import annotations

import re

CITATION = re.compile(r"\[\s*(\d{1,3})\s*\]")
BOILERPLATE = re.compile(
    r"(?i)(?:近年来[^。]{0,20}(?:广泛关注|备受关注|日益重要)|受到[^。]{0,10}广泛关注|"
    r"has\s+attracted\s+(?:much|extensive|wide(?:spread)?)\s+attention|"
    r"plays?\s+an\s+important\s+role|is\s+of\s+great\s+significance)"
)


def verify(draft: dict, corpus: list[dict], self_material: dict) -> dict:
    errors: list[dict] = []
    warnings: list[dict] = []
    by_number = {item["number"]: item for item in corpus}

    cited_numbers: set[int] = set()
    for claim in draft["claims"]:
        section = claim["section"]
        text = claim["text"]
        numbers = [int(n) for n in CITATION.findall(text)]
        cited_numbers.update(numbers)

        for number in numbers:
            if number not in by_number:
                errors.append({"kind": "unknown_citation", "owner": claim["claim_id"],
                               "detail": f"[{number}] 不在语料中，不得引用未提供的工作"})

        # Only statements about *other* work need a citation; a sentence about this
        # paper's own approach is a self claim and is checked against the material.
        if section in {"related", "gap"} and not numbers and claim["kind"] == "corpus":
            errors.append({"kind": "claim_without_citation", "owner": claim["claim_id"],
                           "detail": f"{section} 段落中的句子没有引用：{text[:60]}"})

        for evidence in claim["evidence"]:
            if evidence.get("kind") != "corpus":
                continue
            item = by_number.get(evidence.get("number"))
            if item is None:
                continue
            snippet = evidence.get("snippet") or ""
            haystack = f"{item['title']} {item['abstract']}"
            if snippet and snippet not in haystack:
                errors.append({
                    "kind": "evidence_not_verbatim", "owner": claim["claim_id"],
                    "detail": f"[{item['number']}] 的转述不是原文：{snippet[:60]!r}",
                })

        if section == "gap" and not numbers and claim["kind"] == "corpus":
            errors.append({"kind": "gap_without_basis", "owner": claim["claim_id"],
                           "detail": "研究空白没有指向任何已引工作的限制"})

        if section == "contribution":
            self_evidence = [e for e in claim["evidence"] if e.get("kind") == "self"]
            if not self_evidence:
                errors.append({"kind": "contribution_unsupported", "owner": claim["claim_id"],
                               "detail": "贡献条目没有对应本文材料的字段"})

        if section == "background" and BOILERPLATE.search(text) and not numbers:
            errors.append({"kind": "boilerplate_background", "owner": claim["claim_id"],
                           "detail": "背景句是空转铺垫且无引用支撑"})

    uncited = [item for item in corpus if item["number"] not in cited_numbers]
    for item in uncited:
        warnings.append({"kind": "uncited_corpus_item", "owner": f"[{item['number']}]",
                         "detail": f"语料中的《{item['title']}》未被引用；若有意省略请在正文说明"})

    counts: dict[str, int] = {}
    for error in errors:
        counts[error["kind"]] = counts.get(error["kind"], 0) + 1

    sections_present = [k for k, v in draft["sections"].items() if v]
    return {
        "status": "pass" if not errors else "needs_fix",
        "claims": len(draft["claims"]),
        "sections_present": sections_present,
        "cited_items": len(cited_numbers),
        "corpus_items": len(corpus),
        "coverage": round(len(cited_numbers) / len(corpus), 3) if corpus else 0.0,
        "errors": errors,
        "warnings": warnings,
        "counts": {"errors": len(errors), "by_kind": counts, "warnings": len(warnings)},
    }
