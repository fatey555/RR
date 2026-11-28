"""Check that the manuscript and the reference list agree, in both directions.

Six checks, each a real way a citation manager goes wrong:

  * ``dangling_citation`` — the body cites a number with no entry;
  * ``orphan_reference`` — an entry nobody cites;
  * ``numbering_not_first_appearance`` — numbers do not follow the order a reader
    meets them;
  * ``numbering_gap`` — new numbers are not 1..n;
  * ``style_inconsistent`` — markers mix bracketed, superscript and separators;
  * ``metadata_incomplete`` — an entry lacks the fields its type needs.

Plus two that are judgement calls and are reported, not failed:

  * ``weak_claim_match`` — the citing sentence shares almost no wording with the
    cited title, so the citation may be attached to the wrong claim;
  * ``merge_basis_missing`` — a merged entry does not say why it was merged.
"""
from __future__ import annotations

import re

STOPWORDS = {
    "the", "a", "an", "of", "and", "in", "on", "for", "with", "to", "by", "from",
    "is", "are", "was", "were", "we", "our", "this", "these", "that", "those",
    "as", "at", "it", "its", "be", "been", "using", "used", "based", "results",
    "result", "study", "paper", "work", "show", "shows", "shown", "can", "may",
}


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[A-Za-z][A-Za-z\-]{3,}", str(text).lower())
    return {w for w in words if w not in STOPWORDS}


def verify(parsed: dict, deduped: dict, mapping: dict, rewritten_body: str,
           changes: list[dict]) -> dict:
    errors: list[dict] = []
    warnings: list[dict] = []
    records = deduped["records"]
    record_numbers = {r.get("number") for r in records if r.get("number") is not None}

    for number in mapping["dangling"]:
        errors.append({"kind": "dangling_citation", "owner": f"[{number}]",
                       "detail": f"正文引用了 [{number}]，但参考文献列表中没有该条目"})
    for number in mapping["orphans"]:
        errors.append({"kind": "orphan_reference", "owner": f"[{number}]",
                       "detail": f"参考文献 [{number}] 在正文中从未被引用"})

    # First-appearance order and consecutive numbering.
    order = [n for n in mapping["first_appearance"] if n is not None]
    for index, old in enumerate(order, start=1):
        if mapping["mapping"].get(old) != index:
            errors.append({"kind": "numbering_not_first_appearance", "owner": f"[{old}]",
                           "detail": f"按首现应为 {index}，实际映射为 {mapping['mapping'].get(old)}"})
    # Consecutive numbering: measured on records, not on the alias mapping, since a
    # merged duplicate legitimately has two old numbers pointing at one new number.
    record_numbers_new = sorted(set(mapping["record_number"].values()))
    if record_numbers_new and record_numbers_new != list(range(1, len(record_numbers_new) + 1)):
        errors.append({"kind": "numbering_gap", "owner": "list",
                       "detail": f"重排后编号不连续：{record_numbers_new}"})

    # Marker style: bracketed or superscript, and a consistent separator.
    superscript = sum(1 for c in parsed["citations"] if c.get("superscript"))
    bracketed = sum(1 for c in parsed["citations"] if c.get("kind") == "numeric") - superscript
    if superscript and bracketed:
        errors.append({"kind": "style_inconsistent", "owner": "body",
                       "detail": f"正文混用上标引用（{superscript} 处）与普通方括号（{bracketed} 处）"})
    mixed = [c["marker"] for c in parsed["citations"]
             if c.get("kind") == "numeric" and (";" in c["marker"] or "，" in c["marker"])]
    if mixed:
        warnings.append({"kind": "separator_inconsistent", "owner": "body",
                         "detail": f"分隔符不统一：{mixed[:5]}"})

    # Metadata completeness per type.
    required = ("authors", "title", "year")
    for record in records:
        fields = record["fields"]
        missing = [f for f in required if not fields.get(f)]
        if fields.get("type") in {"article", "unknown"} and not fields.get("journal"):
            missing.append("journal")
        if missing:
            errors.append({"kind": "metadata_incomplete", "owner": record["ref_id"],
                           "detail": f"缺少字段：{', '.join(missing)}（题名：{fields.get('title')!r}）"})

    for merge in deduped["merges"]:
        if not merge.get("basis"):
            errors.append({"kind": "merge_basis_missing", "owner": merge["ref_id"],
                           "detail": "合并了条目但没有给出依据"})

    # Claim <-> citation topical match, as a review item only.
    # A merged record keeps its aliases in "numbers"; the flat "number" field is gone.
    by_number = {}
    for record in records:
        for number in record.get("numbers") or []:
            by_number[number] = record
    for citation in parsed["citations"]:
        if citation.get("kind") != "numeric":
            continue
        sentence_tokens = _tokens(citation.get("sentence") or "")
        for number in citation["numbers"]:
            record = by_number.get(number)
            if record is None:
                continue
            title_tokens = _tokens(record["fields"].get("title") or "")
            if not sentence_tokens or not title_tokens:
                continue
            overlap = len(sentence_tokens & title_tokens)
            if overlap == 0:
                warnings.append({
                    "kind": "weak_claim_match",
                    "owner": f"[{number}] line {citation['line']}",
                    "detail": f"引用句与被引题名无共同关键词，可能挂错了位置："
                              f"{(citation.get('sentence') or '')[:80]!r}",
                })

    counts: dict[str, int] = {}
    for error in errors:
        counts[error["kind"]] = counts.get(error["kind"], 0) + 1

    return {
        "status": "pass" if not errors else "needs_fix",
        "citations": len(parsed["citations"]),
        "records": len(records),
        "renumbered_markers": len(changes),
        "errors": errors,
        "warnings": warnings,
        "counts": {"errors": len(errors), "by_kind": counts, "warnings": len(warnings)},
    }
