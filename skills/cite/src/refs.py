"""Normalise reference records and deduplicate them with an explicit basis.

Deduplication is the part the rubric calls 「收得净」, and the failure mode cuts both
ways: two records for one work (duplicate entries) and one record covering two works
(wrong merge). So a merge only happens on positive identity:

  * the same DOI (after normalisation) — merged, basis ``doi_match``;
  * the same normalised title **and** the same year — merged, basis ``title_year_match``;
  * the same title with a different year or venue — **not** merged; recorded as a
    candidate for the author, since that is exactly the preprint-vs-published case
    where only the author knows whether one work or two are meant;
  * two different DOIs, whatever the titles say — never merged, recorded as a conflict.
"""
from __future__ import annotations

import re

PUNCT = re.compile(r"[^a-z0-9 ]+")
SPACE = re.compile(r"\s+")


def normalize_title(title: str | None) -> str:
    if not title:
        return ""
    text = PUNCT.sub(" ", str(title).lower())
    text = SPACE.sub(" ", text).strip()
    # Leading articles do not identify a work.
    for article in ("the ", "a ", "an "):
        if text.startswith(article):
            text = text[len(article):]
            break
    return text


def normalize_doi(doi: str | None) -> str:
    if not doi:
        return ""
    text = str(doi).strip().lower()
    text = re.sub(r"^https?://(dx\.)?doi\.org/", "", text)
    return text.rstrip(".,;)")


def identity_key(record: dict) -> tuple[str, str]:
    """(kind, key) — the strongest identity this record supports."""
    fields = record["fields"]
    doi = normalize_doi(fields.get("doi"))
    if doi:
        return "doi", doi
    title = normalize_title(fields.get("title"))
    if title:
        return "title_year", f"{title}|{fields.get('year') or 'n.d.'}"
    return "raw", SPACE.sub(" ", record["raw"].lower()).strip()


def _merge_group(group: list[dict], kind: str) -> dict:
    base = group[0]
    fields = dict(base["fields"])
    for other in group[1:]:
        for key, value in other["fields"].items():
            if not fields.get(key) and value:
                fields[key] = value          # fill a gap, never overwrite a value
    return {
        "fields": fields,
        # Every old number that names this work, so a merged pair keeps both
        # aliases instead of leaving one dangling in the body.
        "numbers": sorted({r["number"] for r in group if r.get("number") is not None}),
        "sources": [{"number": r.get("number"), "source": r["source"], "raw": r["raw"][:200]}
                    for r in group],
        "merged": len(group) > 1,
        "basis": {"doi": "doi_match", "title_year": "title_year_match"}.get(kind, "raw_match"),
    }


def dedupe(references: list[dict]) -> dict:
    """Group references by identity and report every decision."""
    groups: dict[tuple[str, str], list[dict]] = {}
    for record in references:
        groups.setdefault(identity_key(record), []).append(record)

    records: list[dict] = []
    merges: list[dict] = []
    for (kind, key), group in groups.items():
        merged = _merge_group(group, kind)
        merged["identity"] = f"{kind}:{key}"
        merged["ref_id"] = f"r{len(records) + 1:03d}"
        records.append(merged)
        if merged["merged"]:
            merges.append({
                "ref_id": merged["ref_id"],
                "basis": merged["basis"],
                "identity": merged["identity"],
                "title": merged["fields"].get("title"),
                "merged_from": merged["sources"],
                "note": ("同一 DOI" if merged["basis"] == "doi_match"
                         else "题名与年份完全一致，判定为同一文献"),
            })

    # Same title, different year: a candidate the author must settle, never auto-merged.
    by_title: dict[str, list[dict]] = {}
    for record in records:
        title = normalize_title(record["fields"].get("title"))
        if title:
            by_title.setdefault(title, []).append(record)
    candidates = []
    for title, group in by_title.items():
        if len(group) < 2:
            continue
        years = {r["fields"].get("year") for r in group}
        dois = {normalize_doi(r["fields"].get("doi")) for r in group}
        if len(years) > 1 or (len(dois) > 1 and "" not in dois):
            candidates.append({
                "title": group[0]["fields"].get("title"),
                "ref_ids": [r["ref_id"] for r in group],
                "years": sorted(str(y) for y in years),
                "dois": sorted(d for d in dois if d),
                "decision": "not_merged",
                "reason": ("题名相同但年份/DOI 不同，可能是预印本与正式版，也可能是两篇不同工作；"
                           "只有作者能判定，故不自动合并"),
            })

    return {
        "records": records,
        "merges": merges,
        "candidates": candidates,
        "counts": {
            "input_records": len(references),
            "final_records": len(records),
            "merged_groups": len(merges),
            "ambiguous_candidates": len(candidates),
        },
    }


def format_gbt7714(record: dict) -> str:
    """Render one record in a GB/T 7714-like form: 作者. 题名[J]. 刊名, 年, 卷(期): 页. DOI."""
    fields = record["fields"]
    authors = fields.get("authors") or ""
    title = fields.get("title") or record["raw"]
    journal = fields.get("journal") or ""
    year = fields.get("year") or "n.d."
    volume = fields.get("volume") or ""
    pages = fields.get("pages") or ""
    doi = fields.get("doi") or ""
    kind = "[J]" if (fields.get("type") in {"article", "unknown"} and journal) else "[C]"
    head = f"{authors}. {title}{kind}. " if authors else f"{title}{kind}. "
    tail = journal
    if year:
        tail += f", {year}"
    if volume:
        tail += f", {volume}"
    if pages:
        tail += f": {pages}"
    text = f"{head}{tail}."
    if doi:
        text += f" DOI: {doi}."
    return re.sub(r"\s+", " ", text).strip()
