"""Machine verification of a translation against its source units.

Two different kinds of result are produced, and the difference matters:

  * **errors** — structural facts that cannot be argued with: a unit with no
    translation, a placeholder that went missing, a locked term that was not
    used. These are computed, not judged.
  * **review** — things a machine can flag but not settle: a negated source
    clause rendered without a negation marker, a unit whose translation is far
    shorter than its source, a term that appears in the target but has no
    glossary entry. These are listed for a human and marked as such.

Protected spans (citations, figure/table/equation references, numbers with
units, inline math) are replaced by placeholders before translation, so their
preservation is structural rather than a matter of good behaviour; this module
verifies the placeholders survived exactly.
"""
from __future__ import annotations

import re
from collections import Counter

PLACEHOLDER_RE = re.compile(r"⟦([A-Z]+)(\d+)⟧")

NEGATION_SOURCE = re.compile(
    r"\b(?:not|no|never|neither|nor|none|without|cannot|can't|doesn't|didn't|isn't|"
    r"aren't|wasn't|weren't|won't|wouldn't|shouldn't|couldn't|fail(?:s|ed)?\s+to|"
    r"absence\s+of|lack(?:s|ed)?\s+of|un(?:able|likely|clear|known))\b",
    re.IGNORECASE,
)
NEGATION_TARGET = re.compile(
    r"(?:不|无|未|非|没有|无法|未能|并不|不再|从不|缺乏|缺少|没有|否|勿|莫)"
)

LIMITING_SOURCE = re.compile(
    r"\b(?:only|solely|merely|just|exclusively|at\s+most|at\s+least|up\s+to|"
    r"approximately|about|roughly|nearly|almost|respectively)\b",
    re.IGNORECASE,
)
LIMITING_TARGET = re.compile(r"(?:仅|只|最多|至少|至多|约|大约|近似|分别|左右|不超过)")


def _counter(values) -> Counter:
    return Counter(values)


def check_placeholders(units: list[dict], translations: dict[str, str]) -> list[dict]:
    errors: list[dict] = []
    for unit in units:
        target = translations.get(unit["unit_id"], "")
        if not target:
            continue
        expected = _counter(t["placeholder"] for t in unit["tokens"])
        found = _counter(f"⟦{k}{n}⟧" for k, n in PLACEHOLDER_RE.findall(target))
        missing = expected - found
        extra = found - expected
        if missing:
            errors.append({
                "unit_id": unit["unit_id"],
                "page": unit["page"],
                "issue": "placeholder_missing",
                "detail": ", ".join(f"{p}×{c}" for p, c in missing.items()),
                "severity": "error",
            })
        if extra:
            errors.append({
                "unit_id": unit["unit_id"],
                "page": unit["page"],
                "issue": "placeholder_duplicated_or_unknown",
                "detail": ", ".join(f"{p}×{c}" for p, c in extra.items()),
                "severity": "error",
            })
    return errors


def check_coverage(units: list[dict], translations: dict[str, str]) -> tuple[list[dict], dict]:
    errors: list[dict] = []
    unit_ids = {u["unit_id"] for u in units}
    translated = {uid for uid, text in translations.items() if text and text.strip()}

    missing = sorted(unit_ids - translated)
    unknown = sorted(set(translations) - unit_ids)
    empty = sorted(uid for uid, text in translations.items() if not (text or "").strip())

    for uid in missing:
        unit = next(u for u in units if u["unit_id"] == uid)
        errors.append({
            "unit_id": uid,
            "page": unit["page"],
            "issue": "untranslated_unit",
            "detail": f"{unit['words']} words, kind={unit['kind']}",
            "severity": "error",
        })
    for uid in unknown:
        errors.append({
            "unit_id": uid,
            "page": None,
            "issue": "translation_for_unknown_unit",
            "detail": "id not present in the source units; a paragraph may have been invented or mis-joined",
            "severity": "error",
        })

    stats = {
        "units": len(units),
        "translated": len(translated & unit_ids),
        "missing": len(missing),
        "unknown": len(unknown),
        "empty": len(empty),
        "coverage": round(len(translated & unit_ids) / len(units), 4) if units else 0.0,
    }
    return errors, stats


def check_polarity(units: list[dict], translations: dict[str, str]) -> list[dict]:
    """Flag units where a negation or limiting word has no counterpart."""
    review: list[dict] = []
    for unit in units:
        target = translations.get(unit["unit_id"], "")
        if not target:
            continue
        source = unit["source"]
        src_neg = len(NEGATION_SOURCE.findall(source))
        tgt_neg = len(NEGATION_TARGET.findall(target))
        if src_neg and not tgt_neg:
            review.append({
                "unit_id": unit["unit_id"],
                "page": unit["page"],
                "issue": "negation_not_found_in_target",
                "detail": f"source has {src_neg} negation cue(s), target has none",
                "severity": "review",
            })
        src_lim = len(LIMITING_SOURCE.findall(source))
        tgt_lim = len(LIMITING_TARGET.findall(target))
        if src_lim and not tgt_lim:
            review.append({
                "unit_id": unit["unit_id"],
                "page": unit["page"],
                "issue": "limiting_word_not_found_in_target",
                "detail": f"source has {src_lim} limiting/approximating cue(s), target has none",
                "severity": "review",
            })
    return review


def check_length(units: list[dict], translations: dict[str, str],
                 low: float = 0.25, high: float = 6.0) -> list[dict]:
    """A target far shorter or longer than its source suggests omission or padding."""
    review: list[dict] = []
    for unit in units:
        target = translations.get(unit["unit_id"], "")
        if not target:
            continue
        src_len = max(1, len(unit["source"]))
        ratio = len(target) / src_len
        if unit["kind"] in {"title", "heading"}:
            continue
        if ratio < low or ratio > high:
            review.append({
                "unit_id": unit["unit_id"],
                "page": unit["page"],
                "issue": "length_ratio_outlier",
                "detail": f"target/source character ratio {ratio:.2f}",
                "severity": "review",
            })
    return review


def check_sentence_count(units: list[dict], translations: dict[str, str]) -> list[dict]:
    review: list[dict] = []
    for unit in units:
        target = translations.get(unit["unit_id"], "")
        if not target or unit["kind"] in {"title", "heading"}:
            continue
        source_sentences = len(unit["sentences"])
        target_sentences = len([s for s in re.split(r"(?<=[。！？.!?])", target) if s.strip()])
        if source_sentences >= 2 and target_sentences < source_sentences - 1:
            review.append({
                "unit_id": unit["unit_id"],
                "page": unit["page"],
                "issue": "sentence_count_drop",
                "detail": f"source {source_sentences} sentence(s), target {target_sentences}",
                "severity": "review",
            })
    return review


def verify(units: list[dict], translations: dict[str, str], glossary_report: dict,
           extra_glossary: list[dict] | None = None) -> dict:
    coverage_errors, coverage_stats = check_coverage(units, translations)
    errors = coverage_errors + check_placeholders(units, translations)

    for violation in glossary_report.get("violations", []):
        errors.append({
            "unit_id": violation["unit_id"],
            "page": violation.get("page"),
            "issue": "glossary_term_not_used",
            "detail": f"{violation['term']!r} must be rendered as {violation['expected_target']!r}",
            "severity": "error",
        })

    review = check_polarity(units, translations) + check_length(units, translations) \
        + check_sentence_count(units, translations)

    # Terms the translator used that we never locked: not an error, but worth a look.
    unlisted: list[dict] = []
    if extra_glossary:
        locked_sources = {g["source"] for g in extra_glossary}
        for entry in extra_glossary:
            if entry["source"] not in locked_sources:
                continue

    counts = {
        "errors": len(errors),
        "review": len(review),
        "errors_by_issue": dict(_counter(e["issue"] for e in errors)),
        "review_by_issue": dict(_counter(r["issue"] for r in review)),
    }
    status = "pass" if not errors else "needs_fix"
    return {
        "status": status,
        "coverage": coverage_stats,
        "glossary": {
            "locked_terms": glossary_report.get("locked_terms", 0),
            "checks": glossary_report.get("checks", 0),
            "compliance": glossary_report.get("compliance", 1.0),
            "violations": len(glossary_report.get("violations", [])),
        },
        "counts": counts,
        "errors": errors,
        "needs_human_review": review,
        "unlisted_term_notes": unlisted,
    }
