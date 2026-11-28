"""Check the polished text against the original.

Six checks, each aimed at a way an automated polish goes wrong:

  * ``protected_token_changed`` — a number, unit, citation, reference or formula
    did not survive. This is the check that makes "no data was touched" a fact.
  * ``claim_profile_changed`` — hedge strength, negation, causality, correlation
    or quantifiers differ. This is the rubric's "限定强度守恒".
  * ``edit_without_record`` — a sentence changed but no edit explains how.
  * ``record_without_edit`` — an edit claims a change that is not in the text.
  * ``edit_record_incomplete`` — an edit lacks a type or a reason.
  * ``no_improvement`` — no rule fired, so the "polished" text is the original.

It also reports how many detections the pass removed, which is the only honest
"quality" number this skill can claim on its own.
"""
from __future__ import annotations

import re

import preserve
import segment

NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?")


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", str(text)).strip()


def verify(units: list[dict], results: list[dict], advisories: list[dict]) -> dict:
    errors: list[dict] = []
    warnings: list[dict] = []

    before_tokens = segment.token_multiset(units)
    after_tokens: dict[str, int] = {}
    for item in results:
        for token in item["tokens"]:
            key = token["original"]
            after_tokens[key] = after_tokens.get(key, 0) + 1

    for original, count in before_tokens.items():
        got = after_tokens.get(original, 0)
        if got != count:
            errors.append({
                "kind": "protected_token_changed",
                "owner": "document",
                "detail": f"受保护片段 {original!r} 出现 {count} 次，润色后 {got} 次",
            })
    for original in after_tokens:
        if original not in before_tokens:
            errors.append({"kind": "protected_token_changed", "owner": "document",
                           "detail": f"润色后新增了受保护片段 {original!r}"})

    by_id = {item["sentence_id"]: item for item in results}
    for unit in units:
        item = by_id.get(unit["sentence_id"])
        if item is None:
            errors.append({"kind": "edit_without_record", "owner": unit["sentence_id"],
                           "detail": "该句在润色结果中缺失"})
            continue
        problems = preserve.compare(preserve.profile(item["before"]),
                                    preserve.profile(item["after"]))
        for problem in problems:
            errors.append({"kind": "claim_profile_changed", "owner": unit["sentence_id"],
                           "detail": problem["detail"]})
        if item["changed"] and not item["edits"]:
            errors.append({"kind": "edit_without_record", "owner": unit["sentence_id"],
                           "detail": "句子有变化但没有修改记录"})
        if not item["changed"] and item["edits"]:
            errors.append({"kind": "record_without_edit", "owner": unit["sentence_id"],
                           "detail": f"有 {len(item['edits'])} 条修改记录但文本未变"})
        for edit in item["edits"]:
            if not edit.get("edit_type") or not edit.get("reason") or not edit.get("rule_id"):
                errors.append({"kind": "edit_record_incomplete", "owner": unit["sentence_id"],
                               "detail": f"修改记录缺少类型/理由/规则：{edit.get('rule_id')}"})

    total_edits = sum(len(item["edits"]) for item in results)
    changed = sum(1 for item in results if item["changed"])
    rejected = sum(len(item["rejected"]) for item in results)
    if total_edits == 0:
        warnings.append({"kind": "no_improvement",
                         "detail": "没有任何规则命中；润色文本与原文相同"})

    # A para that gained a number the original did not have is a fabrication,
    # even if the token check somehow passed.
    before_numbers = set(NUMBER_RE.findall(" ".join(u["original"] for u in units)))
    after_numbers = set(NUMBER_RE.findall(" ".join(i["after"] for i in results)))
    for number in sorted(after_numbers - before_numbers):
        errors.append({"kind": "new_number_introduced", "owner": "document",
                       "detail": f"润色后出现了原文没有的数字 {number!r}"})

    counts: dict[str, int] = {}
    for error in errors:
        counts[error["kind"]] = counts.get(error["kind"], 0) + 1

    return {
        "status": "pass" if not errors else "needs_fix",
        "sentences": len(units),
        "changed_sentences": changed,
        "edits_applied": total_edits,
        "edits_rejected_by_guard": rejected,
        "advisories": len(advisories),
        "errors": errors,
        "warnings": warnings,
        "counts": {"errors": len(errors), "by_kind": counts, "warnings": len(warnings)},
    }
