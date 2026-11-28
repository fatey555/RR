"""Apply the rules under a hard preservation guard, and record every decision.

For each candidate edit the engine computes the claim profile of the sentence
before and after. An edit that would change hedge strength, negation, causality,
correlation or quantifiers is **rejected and logged**, not applied. The guard runs
on the restored text (with real numbers and citations in place) so a rule cannot
hide a change behind a placeholder.
"""
from __future__ import annotations

import re

import preserve
import rules as rules_mod
import segment


def _restore(text: str, tokens: list[dict]) -> str:
    return segment.restore(text, tokens)


def polish_unit(unit: dict, all_rules: list[dict] | None = None) -> dict:
    """Polish one sentence; return the new text plus what was applied or refused."""
    all_rules = all_rules if all_rules is not None else rules_mod.ALL_RULES
    text = unit["protected"]
    before_text = text
    edits: list[dict] = []
    rejected: list[dict] = []

    for rule in all_rules:
        candidate, matched_before = rule["apply"](text)
        if matched_before is None or candidate == text:
            continue

        old_profile = preserve.profile(_restore(text, unit["tokens"]))
        new_profile = preserve.profile(_restore(candidate, unit["tokens"]))
        problems = preserve.compare(old_profile, new_profile)
        if problems:
            rejected.append({
                "sentence_id": unit["sentence_id"],
                "rule_id": rule["id"],
                "reason": problems[0]["detail"],
                "problems": problems,
                "proposed": _restore(candidate, unit["tokens"]),
            })
            continue

        edits.append({
            "sentence_id": unit["sentence_id"],
            "rule_id": rule["id"],
            "edit_type": rule["type"],
            "reason": rule["reason"],
            "before": _restore(matched_before, unit["tokens"]),
            "after": _restore(candidate, unit["tokens"]),
        })
        text = candidate

    advisories = [
        {"sentence_id": unit["sentence_id"], **item}
        for item in rules_mod.advisories(_restore(text, unit["tokens"]))
    ]

    return {
        "sentence_id": unit["sentence_id"],
        "paragraph_index": unit["paragraph_index"],
        "before": _restore(before_text, unit["tokens"]),
        "after": _restore(text, unit["tokens"]),
        "changed": text != before_text,
        "edits": edits,
        "rejected": rejected,
        "advisories": advisories,
        "tokens": unit["tokens"],
    }


def polish_all(units: list[dict]) -> list[dict]:
    return [polish_unit(unit) for unit in units]


def render(results: list[dict]) -> str:
    """Rebuild the polished document, keeping paragraph boundaries."""
    paragraphs: dict[int, list[str]] = {}
    for item in results:
        paragraphs.setdefault(item["paragraph_index"], []).append(item["after"])
    blocks = []
    for index in sorted(paragraphs):
        blocks.append(" ".join(paragraphs[index]))
    return "\n\n".join(blocks) + "\n"
